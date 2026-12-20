"""Run each case through the real version 1 request, twice, and score it.

1. Launch path. A fresh `python -B -s -P -m freefall.parallel_review` reads the request line on
   stdin and answers on stdout, as the desktop does. Its wall time includes interpreter start, so
   it is reported as launch time and never mixed with app time.
2. App path. The same request bytes go to `parallel_review.request` in this process, with the
   scheduler class wrapped by a subclass that only keeps the RunResult it returns. That gives the
   app time without interpreter start, and the shared scheduler's own evidence: whether both
   loads passed their rendezvous, how long they overlapped and the scheduler's wall time.

The two answers must agree. Nothing here edits the worker or the scheduler.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from prb_cases import CODES, Case, materialize
from prb_oracle import FORMATS, Verdict, check_exports, check_revisions

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
CHILD = ["-B", "-s", "-P", "-m", "freefall.parallel_review"]
CHILD_TIMEOUT_S = 20.0
OUTCOMES = ("successful", "refused", "incorrect", "not_run")


def load_module():
    if str(SRC) not in sys.path:
        sys.path.insert(0, str(SRC))
    from freefall import parallel_review, workflow_scheduler

    for mod in (parallel_review, workflow_scheduler):
        if Path(mod.__file__).resolve().parent != SRC / "freefall":
            raise SystemExit("freefall was imported from outside this checkout; refusing to measure it")
    return parallel_review, workflow_scheduler


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _tree(folder: Path) -> dict:
    out = {}
    for path in sorted(folder.rglob("*")):
        rel = path.relative_to(folder).as_posix()
        out[rel] = "dir" if path.is_dir() else hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def _child_env() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}
    env["PYTHONPATH"] = str(SRC)
    return env


class _Writer(threading.Thread):
    """Rewrites a file in place, same size, between two versions until stopped."""

    def __init__(self, path: Path, versions: tuple[bytes, bytes]):
        super().__init__(daemon=True)
        self.path, self.versions, self.stop, self.writes = path, versions, threading.Event(), 0

    def run(self) -> None:
        with open(self.path, "r+b") as stream:
            while not self.stop.is_set():
                stream.seek(0)
                stream.write(self.versions[self.writes % 2])
                stream.flush()
                self.writes += 1
                time.sleep(0)


def _launch(raw: bytes, cwd: Path) -> dict:
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            [sys.executable, *CHILD],
            input=raw + b"\n",
            capture_output=True,
            timeout=CHILD_TIMEOUT_S,
            cwd=cwd,
            env=_child_env(),
        )
    except subprocess.TimeoutExpired:
        return {"ms": round((time.perf_counter() - t0) * 1000, 3), "problem": "timeout"}
    ms = round((time.perf_counter() - t0) * 1000, 3)
    out = {"ms": ms, "code": proc.returncode, "stdout": proc.stdout, "problem": None}
    if proc.stderr:
        out["problem"] = "stderr"
    elif not proc.stdout.endswith(b"\n") or proc.stdout.count(b"\n") != 1:
        out["problem"] = "not_one_line"
    else:
        try:
            out["doc"] = json.loads(proc.stdout)
        except ValueError:
            out["problem"] = "not_json"
    return out


def _protocol(child: dict) -> tuple[str, object] | str:
    """("ok", review) or ("refused", code), or a problem code."""
    if child["problem"]:
        return child["problem"]
    doc = child["doc"]
    if type(doc) is not dict or doc.get("version") != 1:
        return "bad_reply"
    if doc.get("ok") is True:
        if doc.keys() != {"version", "ok", "review", "parallel", "verified"} or child["code"] != 0:
            return "bad_reply"
        if doc["parallel"] is not True or doc["verified"] is not True or not isinstance(doc["review"], str):
            return "bad_reply"
        return "ok", doc["review"]
    if doc.get("ok") is False and doc.keys() == {"version", "ok", "error"} and child["code"] == 1:
        return "refused", CODES.get(doc["error"], "unknown")
    return "bad_reply"


def _app(review_mod, sched_mod, raw: bytes) -> tuple[tuple, dict]:
    runs = []

    class Recording(sched_mod.Scheduler):
        def run(self, tasks, sandbox):
            result = super().run(tasks, sandbox)
            runs.append(result)
            return result

    original = review_mod.Scheduler
    review_mod.Scheduler = Recording
    t0 = time.perf_counter()
    try:
        answer = ("ok", review_mod.request(raw)["review"])
    except (ValueError, RecursionError, OSError, sched_mod.WorkerFailed) as exc:
        text = str(exc) if isinstance(exc, sched_mod.WorkerFailed) else ""
        answer = ("refused", CODES.get(text, "failed"))
    except Exception:  # noqa: BLE001  any other escape is scored, not raised: it cannot match the child's reply
        answer = ("crashed", None)
    finally:
        ms = round((time.perf_counter() - t0) * 1000, 3)
        review_mod.Scheduler = original
    evidence = {"app_ms": ms}
    if runs:
        run = runs[-1]
        evidence.update(
            met=run.met(("left", "right")),
            overlap_ms=run.overlap_ms(("left", "right")),
            sched_ms=run.wall_ms,
        )
    return answer, evidence


def _verify(case: Case, review: str, right_versions: list[bytes], fmt: str) -> dict:
    if case.workflow == "exports":
        return check_exports(review, case.truth)
    last = None
    for right in right_versions:
        try:
            return check_revisions(review, case.left, right, fmt)
        except Verdict as exc:
            last = exc
    raise last


def run_case(case: Case, review_mod, sched_mod, fmt: str = FORMATS[0]) -> dict:
    row = {"id": case.id, "wf": case.workflow[:3], "cat": case.cat, "exp": case.expect}
    with tempfile.TemporaryDirectory(prefix="prb-") as base:
        folder = Path(base) / f"case {case.id:03d}"
        folder.mkdir()
        left, right, raw = materialize(case, folder)
        if case.stale is not None:
            fresh = folder / "replacement.tmp"
            fresh.write_bytes(case.stale)
            os.replace(fresh, right)
        before = _tree(folder)
        writer = _Writer(right, case.race) if case.race else None
        if writer:
            writer.start()
            while writer.writes == 0:
                time.sleep(0.001)
        try:
            child = _launch(raw, folder)
            app, evidence = _app(review_mod, sched_mod, raw)
        finally:
            if writer:
                writer.stop.set()
                writer.join()
        after = _tree(folder)
        if writer:  # the right file is meant to change in a race; nothing else may
            before.pop(right.name, None)
            after.pop(right.name, None)
        unchanged = after == before
        leaked = any(s.encode() in child.get("stdout", b"") for s in (base, json.dumps(base)[1:-1]))
    row["launch_ms"] = child["ms"]
    row.update(evidence)
    answer = _protocol(child)
    right_versions = list(case.race) if case.race else [case.stale if case.stale is not None else case.right]

    def done(outcome: str, ok: bool, why: str) -> dict:
        row.update(out=outcome, ok=ok, why=why)
        return row

    if isinstance(answer, str):
        return done("incorrect", False, answer)
    if leaked:
        return done("incorrect", False, "path_in_output")
    if app[0] == "crashed":
        return done("incorrect", False, "app_crashed")
    if not case.race and answer != app:
        return done("incorrect", False, "paths_disagree")
    if not unchanged:
        return done("incorrect", False, "input_modified")
    if case.race and app[0] == "ok":
        # In a race the two answers may differ, so each review is checked on its own.
        try:
            _verify(case, app[1], right_versions, fmt)
        except Verdict as exc:
            return done("incorrect", False, "app_" + str(exc))
    kind, value = answer
    if kind == "refused":
        row["err"] = value
        if case.expect == "review":
            return done("refused", False, "false_refusal")
        if case.expect == "refusal" and value not in case.codes:
            return done("refused", False, "wrong_reason")
        return done("refused", True, "ok")
    if case.expect == "refusal":
        return done("incorrect", False, "accepted_invalid")
    try:
        row["excess"] = _verify(case, value, right_versions, fmt)["excess"]
    except Verdict as exc:
        return done("incorrect", False, str(exc))
    if app[0] == "ok" and not (row.get("met") and row.get("overlap_ms", 0) > 0):
        return done("incorrect", False, "no_overlap")
    return done("successful", True, "ok")


def _dist(values: list[float]) -> dict:
    if not values:
        return {"n": 0}
    v = sorted(values)

    def rank(p: float) -> float:
        return v[min(len(v) - 1, max(0, -(-len(v) * p // 100) - 1))]

    return {"n": len(v), "min": v[0], "p50": rank(50), "p90": rank(90), "max": v[-1]}


def scoreboard(
    rows: list[dict], seed: int, smoke: bool, runtime_s: float, review_mod, sched_mod, fmt: str = FORMATS[0]
) -> dict:
    totals = {k: sum(r["out"] == k for r in rows) for k in OUTCOMES}
    by_exp: dict = {}
    for r in rows:
        by_exp.setdefault(r["exp"], dict.fromkeys(OUTCOMES, 0))[r["out"]] += 1
    ran = [r for r in rows if r["out"] != "not_run"]
    sched = [r for r in ran if "sched_ms" in r]
    return {
        "bench": "parallel_review",
        "format": 1,
        "seed": seed,
        "smoke": smoke,
        "review_format": fmt,
        "cases": len(rows),
        "pass": sum(r["ok"] for r in rows),
        "fail": sum(not r["ok"] for r in rows),
        "outcomes": totals,
        "by_expectation": by_exp,
        "failures": [{"id": r["id"], "cat": r["cat"], "why": r["why"]} for r in rows if not r["ok"]],
        "module": {
            "parallel_review": _sha(Path(review_mod.__file__)),
            "workflow_scheduler": _sha(Path(sched_mod.__file__)),
        },
        "host": {
            "os": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "cpus": os.cpu_count(),
        },
        "launch": {"command": "python " + " ".join(CHILD), "ms": _dist([r["launch_ms"] for r in ran])},
        "app": {
            "ms": _dist([r["app_ms"] for r in ran]),
            "scheduler_ms": _dist([r["sched_ms"] for r in sched]),
            "overlap_ms": _dist([r["overlap_ms"] for r in sched if r.get("met")]),
            "met": sum(bool(r.get("met")) for r in sched),
            "scheduled": len(sched),
        },
        "excess_lines": sum(r.get("excess", 0) for r in rows),
        "runtime_s": round(runtime_s, 3),
        "rows": rows,
    }


def run_all(cases: list[Case], seed: int, smoke: bool, budget_s: float, fmt: str = FORMATS[0]) -> dict:
    review_mod, sched_mod = load_module()
    t0 = time.perf_counter()
    rows = []
    for case in cases:
        if time.perf_counter() - t0 > budget_s:
            rows.append(
                {
                    "id": case.id,
                    "wf": case.workflow[:3],
                    "cat": case.cat,
                    "exp": case.expect,
                    "out": "not_run",
                    "ok": False,
                    "why": "budget",
                }
            )
            continue
        rows.append(run_case(case, review_mod, sched_mod, fmt))
    return scoreboard(rows, seed, smoke, time.perf_counter() - t0, review_mod, sched_mod, fmt)
