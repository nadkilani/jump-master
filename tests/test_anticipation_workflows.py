"""The verified workflow scheduler (scripts/anticipation_workflows) runs a fixed
graph of in-process workers on real threads, gated by the #295 replay decision,
and claims an output only when independent checks of the actual bytes pass."""

from __future__ import annotations

import ast
import importlib
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "scripts" / "anticipation_workflows"
REPLAY = ROOT / "scripts" / "anticipation_replay"
TRACES = HERE / "traces"
pytestmark = pytest.mark.skipif(not (HERE.exists() and REPLAY.exists()), reason="needs both anticipation scripts")

# The #295 replay format 1 trace named in the request, byte for byte.
READY = (
    b'{"version":1,"scenario":"ready","scope":"book-a","deadline_ms":5000,"events":'
    b'[{"t_ms":0,"scope":"book-a","state":"working"},{"t_ms":850,"scope":"book-a","state":"ready"}]}\n'
)
NOT_NOTIFY = {
    "transient": ("report_error", "branch:error"),
    "conflict": ("ask", "branch:overwrite"),
    "held": ("abstain", "held"),
    "stopped": ("abstain", "stopped"),
    "switched": ("abstain", "scope_changed"),
    "late": ("abstain", "expired"),
    "unknown": ("abstain", "unknown_state"),
}
# Fault -> (task that must refuse, its reason) for each workflow.
WITHHELD = {
    "exports": {
        "absent": ("watch-ledger", "absent"),
        "late": ("watch-ledger", "late"),
        "corrupted": ("verify-ledger", "corrupted"),
        "stale": ("verify-ledger", "stale"),
        "out_of_scope": ("verify-ledger", "out_of_scope"),
        "conflicting": ("reconcile", "conflicting"),
        "transient": ("verify-ledger", "retries_exhausted:locked"),
    },
    "revisions": {
        "absent": ("watch-rev-2", "absent"),
        "late": ("watch-rev-2", "late"),
        "corrupted": ("verify-rev-2", "corrupted"),
        "stale": ("verify-rev-2", "stale"),
        "out_of_scope": ("verify-rev-2", "out_of_scope"),
        "transient": ("verify-rev-2", "retries_exhausted:locked"),
    },
}


@pytest.fixture(scope="module")
def wf():
    sys.path.insert(0, str(HERE))
    try:
        names = ("workflow_scheduler", "workflow_sandbox", "workflow_workers", "workflow_plans", "workflow_run")
        mods = {name: importlib.import_module(name) for name in names}
        mods["replay_engine"] = importlib.import_module("replay_engine")
        mods["replay_format"] = importlib.import_module("replay_format")

        class Namespace:
            pass

        ns = Namespace()
        for name, mod in mods.items():
            setattr(ns, name.removeprefix("workflow_"), mod)
        yield ns
    finally:
        sys.path.remove(str(HERE))


def _cli(*args: str, timeout: float = 60) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(HERE), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
        cwd=ROOT,
    )


def _run(wf, name: str = "ready", workflow: str = "exports", fault: str = "none", workers: int = 4):
    return wf.run.run_file(TRACES / f"{name}.json", workflow, fault, workers)


def _tasks(summary: dict) -> dict[str, dict]:
    return {t["name"]: t for t in summary["scheduler"]["tasks"]}


# --- the traces ------------------------------------------------------------


def test_ready_trace_is_the_requested_bytes():
    assert (TRACES / "ready.json").read_bytes() == READY


def test_one_strict_format_1_file_per_scenario(wf):
    files = sorted(p.stem for p in TRACES.glob("*.json"))
    assert files == sorted(["ready", *NOT_NOTIFY])
    for path in TRACES.glob("*.json"):
        raw = path.read_bytes()
        doc = json.loads(raw.decode("utf-8"))
        assert set(doc) == {"version", "scenario", "scope", "deadline_ms", "events"}
        assert doc["scenario"] == path.stem and doc["scope"] == "book-a"
        assert all(set(e) == {"t_ms", "scope", "state"} for e in doc["events"])
        assert {e["state"] for e in doc["events"]} <= {
            "working",
            "ready",
            "error",
            "overwrite",
            "held",
            "stop",
            "unknown",
        }
        assert {e["scope"] for e in doc["events"]} <= {"book-a", "book-b"}
        wf.replay_format.load(path)  # #295's own reader accepts it


def test_the_gate_is_the_295_replay_itself(wf):
    assert wf.run.replay is wf.replay_engine.replay
    assert wf.run.load is wf.replay_format.load


def test_the_gate_follows_whatever_the_replay_decides(wf, monkeypatch):
    # If the decision logic were copied here, swapping the replay would not matter.
    real = wf.replay_engine.replay

    def says_ask(trace):
        d = real(trace)
        return type(d)("ask", d.event_index, d.t_ms, "branch:overwrite")

    monkeypatch.setattr(wf.run, "replay", says_ask)
    summary, review = _run(wf)
    assert summary["outcome"] == "ask" and summary["scheduler"] is None and review is None


# --- the demo: one request, two exports ------------------------------------


def test_cli_ready_trace_gives_one_verified_review():
    proc = _cli("--trace", str(TRACES / "ready.json"), "--show-review")
    assert proc.returncode == 0, proc.stderr
    s = json.loads(proc.stdout)
    assert s["replay"] == {"decision": "notify", "event_index": 1, "t_ms": 850}
    assert s["outcome"] == "review_ready" and s["claimed_output"] and s["accept"]
    v = s["verified"]
    assert v["ledger"]["total_cents"] == v["summary"]["total_cents"] == v["total_cents"] == 275550
    assert v["ledger"]["rows"] == 5 and v["summary"]["rows"] == 3 and v["accounts"] == 3 and v["reconciled"]
    sched = s["scheduler"]
    assert sched["overlap"]["proven"] and sched["overlap"]["overlap_ms"] > 0 and sched["max_concurrency"] >= 2
    assert sched["budget_ms"] == 4150
    assert all(t["state"] == "succeeded" and t["start_ms"] <= t["end_ms"] for t in sched["tasks"])
    assert s["sandbox_removed"] is True
    assert proc.stderr.startswith("# Export review (draft)\n")
    assert v["ledger"]["sha256"] in proc.stderr and "| north | 122500 | 122500 |" in proc.stderr


def test_summary_holds_no_paths_or_file_text():
    proc = _cli("--trace", str(TRACES / "ready.json"), "--compact")
    assert proc.returncode == 0
    assert "\n" not in proc.stdout.strip()
    for bad in ("jm-workflow", "/", "\\", "north", "Export review", str(ROOT)):
        assert bad not in proc.stdout


def test_watchers_overlap_and_dependents_follow(wf):
    summary, review = _run(wf)
    t = _tasks(summary)
    for a in ("ledger", "summary"):
        assert t[f"verify-{a}"]["start_ms"] >= t[f"watch-{a}"]["end_ms"]
    assert t["reconcile"]["start_ms"] >= max(t["verify-ledger"]["end_ms"], t["verify-summary"]["end_ms"])
    assert t["review"]["start_ms"] >= t["draft"]["end_ms"]
    # Both watchers passed the rendezvous before either finished: they ran together.
    assert max(t["watch-ledger"]["met_ms"], t["watch-summary"]["met_ms"]) < min(
        t["watch-ledger"]["end_ms"], t["watch-summary"]["end_ms"]
    )
    assert review is not None and summary["review"]["bytes"] == len(review)


def test_same_inputs_same_verified_figures(wf):
    runs = [_run(wf)[0] for _ in range(3)]
    assert all(r["verified"] == runs[0]["verified"] for r in runs)
    assert all(r["review"] == runs[0]["review"] for r in runs)


def test_second_workflow_compares_revisions_on_the_same_scheduler(wf):
    summary, review = _run(wf, workflow="revisions")
    assert summary["accept"] and summary["outcome"] == "review_ready"
    v = summary["verified"]
    assert (v["added"], v["removed"], v["changed"], v["rebuilt"]) == (1, 0, 1, True)
    assert v["rev-1"]["lines"] == 5 and v["rev-2"]["lines"] == 6
    assert summary["scheduler"]["overlap"]["proven"]
    assert review.decode("utf-8").startswith("# Revision review (draft)\n")
    assert b"Section" not in review  # counts and line ranges, not the document's text


# --- no work and no claim unless the replay says notify --------------------


@pytest.mark.parametrize("name", sorted(NOT_NOTIFY))
def test_other_decisions_run_nothing(name):
    proc = _cli("--trace", str(TRACES / f"{name}.json"), "--compact", "--fault", "corrupted")
    assert proc.returncode == 0, proc.stderr
    s = json.loads(proc.stdout)
    decision, reason = NOT_NOTIFY[name]
    assert s["replay"]["decision"] == s["outcome"] == decision and s["reason"] == reason
    assert s["claimed_output"] is False and s["review"] is None and s["verified"] is None
    assert s["scheduler"] is None and s["accept"]


# --- evidence that must not be claimed -------------------------------------


@pytest.mark.parametrize(
    ("workflow", "fault"), [(w, f) for w, faults in WITHHELD.items() for f in faults], ids=lambda x: str(x)
)
def test_bad_evidence_is_withheld(wf, workflow, fault):
    summary, review = _run(wf, workflow=workflow, fault=fault)
    task, reason = WITHHELD[workflow][fault]
    assert summary["outcome"] == "withheld" and summary["reason"] == f"{task}:{reason}"
    assert summary["claimed_output"] is False and review is None and summary["review"] is None
    assert summary["verified"] is None and summary["sandbox_removed"] is True
    assert _tasks(summary)["review"]["state"] != "succeeded"
    assert summary["accept"]


@pytest.mark.parametrize("workflow", ["exports", "revisions"])
def test_cancel_stops_everything_not_started(wf, workflow):
    summary, review = _run(wf, workflow=workflow, fault="canceled")
    assert summary["outcome"] == "withheld" and summary["reason"] == "canceled:stop" and review is None
    t = _tasks(summary)
    target = "ledger" if workflow == "exports" else "rev-2"
    assert t[f"write-{target}"]["state"] == t[f"watch-{target}"]["state"] == "canceled"
    after = [f"verify-{target}"] + [n for n in t if not n.startswith(("watch-", "write-", "verify-"))]
    assert all(t[n]["attempts"] == 0 and t[n]["reason"] == "canceled_before_start" for n in after)
    # The other artifact's chain may finish a step before the stop lands; nothing fails or is claimed.
    assert {rec["state"] for rec in t.values()} <= {"succeeded", "canceled"}
    assert 0 < summary["scheduler"]["canceled_ms"] <= summary["scheduler"]["wall_ms"]


def test_corruption_invalidates_dependents_only(wf):
    summary, _ = _run(wf, fault="corrupted")
    t = _tasks(summary)
    assert t["verify-ledger"]["state"] == "failed" and t["verify-ledger"]["attempts"] == 1
    assert t["verify-summary"]["state"] == "succeeded"  # independent work still finished
    assert t["reconcile"]["reason"] == "upstream:verify-ledger"
    assert t["draft"]["reason"] in ("upstream:verify-ledger", "upstream:reconcile")
    assert all(t[n]["state"] == "invalidated" and t[n]["attempts"] == 0 for n in ("reconcile", "draft", "review"))


def test_conflicting_tables_each_verify_but_do_not_reconcile(wf):
    summary, _ = _run(wf, fault="conflicting")
    t = _tasks(summary)
    assert t["verify-ledger"]["state"] == t["verify-summary"]["state"] == "succeeded"
    assert t["reconcile"]["state"] == "failed" and t["draft"]["state"] == "invalidated"


@pytest.mark.parametrize("workflow", ["exports", "revisions"])
def test_retries_are_bounded(wf, workflow):
    target = "verify-ledger" if workflow == "exports" else "verify-rev-2"
    flaky, _ = _run(wf, workflow=workflow, fault="flaky")
    assert flaky["outcome"] == "review_ready" and _tasks(flaky)[target]["attempts"] == 2
    stuck, _ = _run(wf, workflow=workflow, fault="transient")
    assert _tasks(stuck)[target]["attempts"] == wf.scheduler.MAX_ATTEMPTS == 3


def test_deadline_left_by_the_trace_cancels_and_withholds(tmp_path):
    late_ready = json.loads(READY)
    late_ready["events"][1]["t_ms"] = 4990  # 10 ms left before the deadline
    trace = tmp_path / "edge.json"
    trace.write_text(json.dumps(late_ready), encoding="utf-8")
    proc = _cli("--trace", str(trace), "--compact")
    assert proc.returncode == 1  # safe, but not what the demo should end in
    s = json.loads(proc.stdout)
    assert s["replay"]["decision"] == "notify" and s["scheduler"]["budget_ms"] == 10
    assert s["outcome"] == "withheld" and s["reason"] == "canceled:deadline" and not s["claimed_output"]


def test_one_worker_cannot_prove_overlap(wf, monkeypatch):
    monkeypatch.setattr(wf.scheduler, "RENDEZVOUS_TIMEOUT_S", 0.2)
    summary, review = _run(wf, workers=1)
    assert summary["outcome"] == "withheld" and summary["reason"].endswith(":no_overlap")
    assert summary["scheduler"]["overlap"]["proven"] is False and review is None
    assert summary["accept"] is False


def test_a_draft_that_disagrees_with_the_checks_is_withheld(wf, monkeypatch):
    registry = dict(wf.workers.REGISTRY)

    def wrong_total(ctx):
        out = wf.workers.draft_export_review(ctx)
        data = ctx.sandbox.read("review.md").replace(b"| 275550 |", b"| 275551 |", 1)
        ctx.sandbox.write("review.md", data)
        return {"sha256": wf.sandbox.sha256(data), "bytes": len(data), "was": out["sha256"]}

    registry["draft_export_review"] = wrong_total
    monkeypatch.setattr(wf.run, "REGISTRY", registry)
    summary, review = _run(wf)
    assert summary["reason"] == "review:review_mismatch" and review is None and not summary["claimed_output"]


def test_a_comparison_that_does_not_rebuild_is_withheld(wf, monkeypatch):
    registry = dict(wf.workers.REGISTRY)

    def drops_a_hunk(ctx):
        out = dict(wf.workers.compare_revisions(ctx))
        out["patch"] = out["patch"][:-1]
        return out

    registry["compare_revisions"] = drops_a_hunk
    monkeypatch.setattr(wf.run, "REGISTRY", registry)
    summary, _ = _run(wf, workflow="revisions")
    assert summary["reason"] == "check:patch_does_not_rebuild" and not summary["claimed_output"]


# --- the command line refuses bad input ------------------------------------


@pytest.mark.parametrize(
    "data",
    [
        READY.replace(b'"deadline_ms"', b'"note":"x","deadline_ms"'),  # an extra key
        b"\xef\xbb\xbf" + READY,  # a byte order mark
        READY.replace(b"book-a", b"C:/book", 1),  # a path where a scope goes
        b"\xff\xfe",
        b"",
    ],
)
def test_cli_refuses_a_trace_that_is_not_format_1(tmp_path, data):
    trace = tmp_path / "t.json"
    trace.write_bytes(data)
    proc = _cli("--trace", str(trace))
    assert proc.returncode == 2 and proc.stdout == "" and proc.stderr.startswith("rejected:")


def test_cli_refuses_unknown_options_and_pairings(tmp_path):
    ready = str(TRACES / "ready.json")
    assert _cli("--trace", ready, "--fault", "rm -rf").returncode == 2
    assert _cli("--trace", ready, "--workflow", "shell").returncode == 2
    assert _cli("--trace", ready, "--workers", "9").returncode == 2
    assert _cli("--trace", str(tmp_path / "missing.json")).returncode == 2
    proc = _cli("--trace", ready, "--workflow", "revisions", "--fault", "conflicting")
    assert proc.returncode == 2 and "does not apply" in proc.stderr


def test_trace_text_never_becomes_a_file_name(wf, tmp_path):
    doc = json.loads(READY)
    doc["scenario"] = "../../outside.csv"
    trace = tmp_path / "t.json"
    trace.write_text(json.dumps(doc), encoding="utf-8")
    summary, _ = wf.run.run_file(trace, "exports", "none", 4)
    assert summary["accept"] and summary["trace"]["scenario"] == "../../outside.csv"
    assert not (tmp_path.parent / "outside.csv").exists()


# --- the scheduler on its own ----------------------------------------------


def _sched(wf, registry, workers=4, budget_s=5.0):
    return wf.scheduler.Scheduler(registry, workers=workers, budget_s=budget_s)


def test_rendezvous_needs_real_concurrency(wf):
    T = wf.scheduler.Task
    tasks = [T("a", "meet", rendezvous="g"), T("b", "meet", rendezvous="g"), T("c", "meet", rendezvous="g")]

    def meet(ctx):
        ctx.rendezvous()
        return {"thread": threading.get_ident()}

    run = _sched(wf, {"meet": meet}, workers=3).run(tasks, None)
    assert run.all_succeeded() and run.met(("a", "b", "c"))
    assert len({r["thread"] for r in run.results.values()}) == 3
    assert run.overlap_ms(("a", "b", "c")) > 0 and run.max_concurrency() == 3


def test_rendezvous_fails_without_enough_workers(wf, monkeypatch):
    monkeypatch.setattr(wf.scheduler, "RENDEZVOUS_TIMEOUT_S", 0.1)
    T = wf.scheduler.Task

    def meet(ctx):
        ctx.rendezvous()
        return {}

    run = _sched(wf, {"meet": meet}, workers=1).run(
        [T("a", "meet", rendezvous="g"), T("b", "meet", rendezvous="g")], None
    )
    assert {r.reason for r in run.records} == {"no_overlap"} and not run.met(("a", "b"))


def test_independent_sleeps_overlap_in_wall_time(wf):
    T = wf.scheduler.Task

    def nap(ctx):
        ctx.rendezvous()
        time.sleep(0.15)
        return {}

    run = _sched(wf, {"nap": nap}).run([T(n, "nap", rendezvous="g") for n in "abcd"], None)
    busy = sum(r.end_ms - r.start_ms for r in run.records)
    assert run.all_succeeded() and run.wall_ms < busy / 2  # four naps, well under twice one nap each


def test_failure_invalidates_the_whole_subtree_and_nothing_else(wf):
    T = wf.scheduler.Task
    tasks = [
        T("a", "bad"),
        T("b", "ok", deps=("a",)),
        T("c", "ok", deps=("b",)),
        T("d", "ok", deps=("a", "e")),
        T("e", "ok"),
        T("f", "ok", deps=("e",)),
    ]

    def bad(ctx):
        raise wf.scheduler.WorkerFailed("refused")

    run = _sched(wf, {"ok": lambda ctx: {}, "bad": bad}).run(tasks, None)
    states = {r.name: (r.state, r.reason) for r in run.records}
    assert states["a"] == ("failed", "refused")
    assert states["b"] == ("invalidated", "upstream:a") and states["c"] == ("invalidated", "upstream:b")
    assert states["d"] == ("invalidated", "upstream:a")
    assert states["e"][0] == states["f"][0] == "succeeded"
    assert set(run.results) == {"e", "f"}


def test_retry_only_transient_and_at_most_three_times(wf):
    T, S = wf.scheduler.Task, wf.scheduler
    calls = {"t": 0, "f": 0, "c": 0}

    def transient(ctx):
        calls["t"] += 1
        raise S.TransientError("busy")

    def refused(ctx):
        calls["f"] += 1
        raise S.WorkerFailed("no")

    def crashed(ctx):
        calls["c"] += 1
        raise KeyError("secret detail")

    registry = {"t": transient, "f": refused, "c": crashed}
    run = _sched(wf, registry).run([T("t", "t", attempts=3), T("f", "f", attempts=3), T("c", "c", attempts=3)], None)
    assert calls == {"t": 3, "f": 1, "c": 1}
    assert run.record("t").reason == "retries_exhausted:busy" and run.record("t").attempts == 3
    assert run.record("c").reason == "crashed"  # the exception's text is not passed on


def test_results_returned_after_a_cancel_are_discarded(wf):
    T = wf.scheduler.Task

    def stopper(ctx):
        ctx.cancel_run("stop")
        return {"claim": True}

    def slow(ctx):
        ctx.sleep(5)
        return {"claim": True}

    run = _sched(wf, {"stop": stopper, "slow": slow, "ok": lambda ctx: {}}).run(
        [T("s", "stop"), T("w", "slow"), T("after", "ok", deps=("s",))], None
    )
    assert run.canceled == "stop" and run.results == {}
    assert run.record("w").state == "canceled" and run.wall_ms < 2000
    assert run.record("after").reason == "canceled_before_start"


def test_budget_cancels_running_work(wf):
    T = wf.scheduler.Task

    def slow(ctx):
        ctx.sleep(5)
        return {}

    run = _sched(wf, {"slow": slow}, budget_s=0.05).run([T("a", "slow"), T("b", "slow")], None)
    assert run.canceled == "deadline" and all(r.state == "canceled" for r in run.records) and run.wall_ms < 2000


@pytest.mark.parametrize(
    "tasks",
    [
        [("a", "nope", ())],  # not on the allowlist
        [("a", "ok", ("b",)), ("b", "ok", ("a",))],  # a cycle
        [("a", "ok", ("a",))],
        [("a", "ok", ("missing",))],
        [("a", "ok", ()), ("a", "ok", ())],
        [],
        [(f"t{i}", "ok", ()) for i in range(33)],
    ],
)
def test_bad_graphs_are_refused_before_anything_runs(wf, tasks):
    ran = []
    graph = [wf.scheduler.Task(n, w, deps=d) for n, w, d in tasks]
    with pytest.raises(wf.scheduler.WorkflowError):
        _sched(wf, {"ok": lambda ctx: ran.append(1) or {}}).run(graph, None)
    assert ran == []


def test_bounds_on_attempts_workers_budget_and_groups(wf):
    S = wf.scheduler
    ok = {"ok": lambda ctx: {}}
    for attempts in (0, 4, True):
        with pytest.raises(S.WorkflowError):
            _sched(wf, ok).run([S.Task("a", "ok", attempts=attempts)], None)
    with pytest.raises(S.WorkflowError):
        _sched(wf, ok).run([S.Task("a", "ok", rendezvous="alone")], None)
    for workers in (0, 9):
        with pytest.raises(S.WorkflowError):
            _sched(wf, ok, workers=workers)
    for budget in (0, 61):
        with pytest.raises(S.WorkflowError):
            _sched(wf, ok, budget_s=budget)
    bad = _sched(wf, {"ok": lambda ctx: ["not", "a", "mapping"]}).run([S.Task("a", "ok")], None)
    assert bad.record("a").reason == "bad_result"
    once = _sched(wf, ok)
    once.run([S.Task("a", "ok")], None)
    with pytest.raises(S.WorkflowError):
        once.run([S.Task("a", "ok")], None)


# --- the sandbox and the allowlist -----------------------------------------


@pytest.mark.parametrize(
    "name", ["../x.csv", "a/b.csv", "a\\b.csv", "C:x.csv", "x.exe", "", "CON.csv", ".hidden.csv", "x.csv\n", 7]
)
def test_sandbox_refuses_names_that_are_not_plain(wf, name):
    with wf.sandbox.Sandbox() as box, pytest.raises(wf.sandbox.SandboxError):
        box.write(name, b"x")


def test_sandbox_is_fresh_bounded_and_removed(wf, tmp_path):
    with wf.sandbox.Sandbox() as first, wf.sandbox.Sandbox() as second:
        assert first.names() == second.names() == []
        first.write("a.csv", b"1")
        assert second.names() == [] and first.read("a.csv") == b"1"
        with pytest.raises(wf.sandbox.SandboxError):
            first.write("big.txt", b"x" * (wf.sandbox.MAX_FILE_BYTES + 1))
        outside = tmp_path / "outside.txt"
        outside.write_bytes(b"secret")
        try:
            (first._root / "link.txt").symlink_to(outside)
        except OSError:
            pytest.skip("cannot make a symlink here")
        with pytest.raises(wf.sandbox.SandboxError):
            first.read("link.txt")
    assert first.removed and second.removed
    with pytest.raises(wf.sandbox.SandboxError):
        first.read("a.csv")


def test_allowlist_is_fixed_and_in_process(wf):
    assert set(wf.workers.REGISTRY) == {
        "write_fixture",
        "watch_artifact",
        "verify_csv",
        "reconcile",
        "verify_text",
        "compare_revisions",
        "check_comparison",
        "draft_export_review",
        "draft_revision_review",
        "verify_review",
    }
    used = {t.worker for w in wf.plans.WORKFLOWS for t in wf.plans.build(w, "r", "book-a", "book-b", "none")}
    assert used == set(wf.workers.REGISTRY)


def test_no_process_network_or_dynamic_code_anywhere():
    allowed = {
        "__future__",
        "argparse",
        "collections.abc",
        "concurrent.futures",
        "dataclasses",
        "difflib",
        "hashlib",
        "json",
        "os",
        "pathlib",
        "re",
        "secrets",
        "shutil",
        "sys",
        "tempfile",
        "threading",
        "time",
        "types",
        "typing",
        "replay_engine",
        "replay_format",
        "workflow_plans",
        "workflow_run",
        "workflow_sandbox",
        "workflow_scheduler",
        "workflow_workers",
    }
    banned_builtins = {"eval", "exec", "compile", "__import__", "open"}
    banned_methods = {"system", "popen", "Popen", "spawnv", "startfile", "import_module", "connect", "urlopen"}
    for path in [*HERE.glob("*.py"), ROOT / "src/freefall/workflow_scheduler.py"]:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                extra = {"freefall.workflow_scheduler"} if path == HERE / "workflow_scheduler.py" else set()
                assert {a.name for a in node.names} <= allowed | extra, path.name
            elif isinstance(node, ast.ImportFrom):
                assert node.module in allowed, (path.name, node.module)
            elif isinstance(node, ast.Call):
                fn = node.func
                if isinstance(fn, ast.Name):
                    assert fn.id not in banned_builtins, (path.name, fn.id)
                elif isinstance(fn, ast.Attribute):
                    assert fn.attr not in banned_methods, (path.name, fn.attr)
