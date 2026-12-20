"""One request, end to end: the #295 replay decides, the scheduler does the work.

The decision comes from scripts/anticipation_replay itself (load, then
replay); nothing here repeats its rules. Only `notify` starts work. The
work's time budget is what the trace's deadline leaves after the decision.
`report_error` and `ask` are passed through as proposals, and `abstain` stops.
No workflow output is claimed unless every task, the independent checks
included, succeeded.

Two input modes share that path. Synthetic mode makes its own inputs and can
inject one fault. Local mode takes two files a person named explicitly: their
path text is checked first, the files are not touched unless the replay says
`notify`, and a result is claimed only if both originals are unchanged after
the review was verified.
"""

from __future__ import annotations

import secrets
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPLAY = HERE.parent / "anticipation_replay"
if str(REPLAY) not in sys.path:
    sys.path.insert(0, str(REPLAY))

from replay_engine import replay  # noqa: E402  (#295, used as is)
from replay_format import SCOPES, Replay, ReplayError, load, parse  # noqa: E402,F401
from workflow_local import LOCAL_REGISTRY, LocalSandbox, Source, check_path_text, select_pair  # noqa: E402
from workflow_plans import WORKFLOWS, build, build_local, watchers  # noqa: E402
from workflow_sandbox import Sandbox, sha256  # noqa: E402
from workflow_scheduler import SUCCEEDED, RunResult, Scheduler, WorkflowError  # noqa: E402
from workflow_workers import REGISTRY  # noqa: E402

VERSION = 1
# What a fault-free run should end in, for each replay decision.
EXPECTED = {"notify": "review_ready", "report_error": "report_error", "ask": "ask", "abstain": "abstain"}
# Faults the workflow recovers from on its own; every other fault must withhold.
RECOVERABLE = ("none", "flaky")
REPLAY_IS = "an offline workflow trigger, not proof of authorization, same-session freshness or app identity"


def _verified(workflow: str, run: RunResult) -> dict[str, Any] | None:
    if not run.all_succeeded():
        return None
    r = run.results
    if workflow == "exports":
        return {
            "ledger": {k: r["verify-ledger"][k] for k in ("sha256", "bytes", "rows", "total_cents")},
            "summary": {k: r["verify-summary"][k] for k in ("sha256", "bytes", "rows", "total_cents")},
            "reconciled": r["reconcile"]["matched"],
            "accounts": r["reconcile"]["accounts"],
            "total_cents": r["reconcile"]["total_cents"],
        }
    return {
        "rev-1": {k: r["verify-rev-1"][k] for k in ("sha256", "bytes", "lines")},
        "rev-2": {k: r["verify-rev-2"][k] for k in ("sha256", "bytes", "lines")},
        "added": r["compare"]["added"],
        "removed": r["compare"]["removed"],
        "changed": r["compare"]["changed"],
        "rebuilt": r["check"]["rebuilt"],
    }


def _first_problem(run: RunResult) -> str:
    if run.canceled:
        return "canceled:" + run.canceled
    for rec in run.records:
        if rec.state != SUCCEEDED and not rec.reason.startswith("upstream:"):
            return f"{rec.name}:{rec.reason}"
    return "ok"


def _header(trace: Replay, trace_bytes: bytes, workflow: str, mode: str, decision: Any) -> dict[str, Any]:
    return {
        "version": VERSION,
        "mode": mode,
        "workflow": workflow,
        "trace": {
            "scenario": trace.scenario,
            "scope": trace.scope,
            "events": len(trace.events),
            "sha256": sha256(trace_bytes),
        },
        "replay": decision.output(),
        "replay_reason": decision.reason,
    }


def _passed_through(summary: dict[str, Any], decision: Any) -> None:
    summary.update(
        outcome=decision.decision,
        claimed_output=False,
        reason=decision.reason,
        review=None,
        verified=None,
        scheduler=None,
        sandbox_removed=None,
    )


def _schedule(
    summary: dict[str, Any],
    workflow: str,
    tasks: tuple,
    registry: Any,
    make_box: Callable[[], Sandbox],
    budget_ms: int,
    workers: int,
) -> tuple[RunResult, bytes | None]:
    """Run the graph in a fresh box, and hand out the review only if its bytes are the ones checked."""
    scheduler = Scheduler(registry, workers=workers, budget_s=budget_ms / 1000)
    review: bytes | None = None
    with make_box() as box:
        run = scheduler.run(tasks, box)
        if run.all_succeeded():
            review = box.read("review.md")
            # The bytes handed out are the bytes the checker parsed.
            if sha256(review) != run.results["review"]["sha256"]:
                review = None
    group = watchers(tasks)
    ok = review is not None
    summary.update(
        outcome="review_ready" if ok else "withheld",
        claimed_output=ok,
        reason="verified" if ok else _first_problem(run),
        review={"sha256": sha256(review), "bytes": len(review)} if review else None,
        verified=_verified(workflow, run) if ok else None,
        scheduler={
            "workers": workers,
            "budget_ms": budget_ms,
            "wall_ms": run.wall_ms,
            "canceled_ms": run.canceled_ms,
            "max_concurrency": run.max_concurrency(),
            "overlap": {
                "tasks": list(group),
                "overlap_ms": run.overlap_ms(group),
                # The rendezvous only lets the watchers through together.
                "proven": run.met(group),
            },
            "tasks": [rec.output() for rec in run.records],
        },
        sandbox_removed=box.removed,
    )
    return run, review


def _judge(summary: dict[str, Any], want: str) -> None:
    summary["expected_outcome"] = want
    summary["accept"] = (
        summary["outcome"] == want
        and summary["claimed_output"] == (want == "review_ready")
        and (summary["scheduler"] is None or summary["sandbox_removed"] is True)
        and (want != "review_ready" or summary["scheduler"]["overlap"]["proven"])
    )


def execute(trace: Replay, trace_bytes: bytes, workflow: str, fault: str, workers: int) -> tuple[dict, bytes | None]:
    """Run one synthetic request. Returns the summary and, when one was verified, the review bytes."""
    build(workflow, "check", trace.scope, trace.scope, fault)  # refuse a bad pairing whatever the trace says
    decision = replay(trace)
    summary = _header(trace, trace_bytes, workflow, "synthetic", decision)
    summary["fault"] = fault
    review: bytes | None = None
    if decision.decision != "notify":
        _passed_through(summary, decision)
    else:
        other = next(s for s in SCOPES if s != trace.scope)
        tasks = build(workflow, secrets.token_hex(8), trace.scope, other, fault)
        budget_ms = trace.deadline_ms - decision.t_ms
        _, review = _schedule(summary, workflow, tasks, REGISTRY, Sandbox, budget_ms, workers)
    want = EXPECTED[decision.decision]
    if decision.decision == "notify" and fault not in RECOVERABLE:
        want = "withheld"
    _judge(summary, want)
    return summary, review


def _read_trace(path: Path) -> tuple[Replay, bytes]:
    trace = load(path)  # refuses anything that is not exactly format 1
    with path.open("rb") as handle:
        data = handle.read()
    if parse(data) != trace:
        raise ReplayError("file changed while it was read")
    return trace, data


def run_file(path: Path, workflow: str, fault: str, workers: int) -> tuple[dict, bytes | None]:
    trace, data = _read_trace(path)
    return execute(trace, data, workflow, fault, workers)


# --- two explicitly selected local files -----------------------------------


@dataclass(frozen=True)
class Prepared:
    """A trace that was gated, and the pair it unlocked. `sources` is None when the gate refused."""

    trace: Replay
    trace_bytes: bytes
    workflow: str
    decision: Any
    sources: Mapping[str, Source] | None


def prepare_local(path: Path, workflow: str, left: str, right: str) -> Prepared:
    """Check both path texts, then the trace, then (only on notify) look at the two files.

    Raises ReplayError for a trace that is not format 1, LocalInputError for a
    refused input. Neither message holds a path.
    """
    if workflow not in WORKFLOWS:
        raise WorkflowError(f"workflow must be one of {list(WORKFLOWS)}")
    check_path_text("left", left)
    check_path_text("right", right)
    trace, data = _read_trace(path)
    decision = replay(trace)
    if decision.decision != "notify":
        return Prepared(trace, data, workflow, decision, None)  # the inputs are not touched
    return Prepared(trace, data, workflow, decision, select_pair(workflow, left, right))


def _provenance(prep: Prepared, run: RunResult) -> dict[str, Any]:
    out = {}
    for role, src in prep.sources.items():
        got = run.results.get(f"intake-{src.artifact}")
        out[role] = {
            "selected": "explicit_argument",
            "artifact": src.artifact,
            "type": src.ext,
            "bytes": src.size,
            "sha256": None if got is None else got["sha256"],
        }
    return out


def execute_local(prep: Prepared, workers: int = 4) -> tuple[dict, bytes | None]:
    """Run a prepared pair through the scheduler. Nothing is claimed unless the originals rechecked."""
    summary = _header(prep.trace, prep.trace_bytes, prep.workflow, "local", prep.decision)
    summary["replay_is"] = REPLAY_IS
    review: bytes | None = None
    if prep.sources is None:
        _passed_through(summary, prep.decision)
        summary.update(inputs=None, data_accessed=False, originals_unchanged=None)
    else:
        tasks = build_local(prep.workflow, secrets.token_hex(8), prep.trace.scope)
        budget_ms = prep.trace.deadline_ms - prep.decision.t_ms
        sources = prep.sources
        run, review = _schedule(
            summary, prep.workflow, tasks, LOCAL_REGISTRY, lambda: LocalSandbox(sources), budget_ms, workers
        )
        recheck = run.results.get("recheck")
        summary.update(
            inputs=_provenance(prep, run),
            data_accessed=True,
            originals_unchanged=None if recheck is None else recheck["unchanged"],
        )
    _judge(summary, EXPECTED[prep.decision.decision])
    return summary, review


def run_local_file(path: Path, workflow: str, left: str, right: str, workers: int = 4) -> tuple[dict, bytes | None]:
    return execute_local(prepare_local(path, workflow, left, right), workers)
