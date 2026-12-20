"""Local mode of scripts/anticipation_workflows: the same gate, scheduler and
checkers on two explicitly selected local files, read only, touched only after
the #295 replay says notify, and claimed only if the originals did not change."""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "scripts" / "anticipation_workflows"
REPLAY = ROOT / "scripts" / "anticipation_replay"
TRACES = HERE / "traces"
OBSERVED = TRACES / "observed-311"
EXAMPLES = HERE / "examples"
pytestmark = pytest.mark.skipif(not (HERE.exists() and REPLAY.exists()), reason="needs both anticipation scripts")

# #311's offline simulator output (perception_lab.py simulate --smoke --seed 20261220, traces_wpf), byte for byte.
OBSERVED_READY = (
    b'{"version":1,"scenario":"ready","scope":"book-a","deadline_ms":5000,"events":'
    b'[{"t_ms":0,"scope":"book-a","state":"working"},{"t_ms":866,"scope":"book-a","state":"ready"}]}\n'
)
NOT_NOTIFY = [
    *(TRACES / f"{n}.json" for n in ("transient", "conflict", "held", "stopped", "switched", "late", "unknown"))
]
NOT_NOTIFY += [OBSERVED / "late.json", OBSERVED / "conflict.json"]
V1 = b"# Report\n\nIntro: sales rose.\nEnd.\n"
V2 = b"# Report\n\nIntro: sales rose 4%.\nA new section.\nEnd.\n"
LEDGER = b"account,entry,amount_cents\nnorth,n-1,1000\nnorth,n-2,-200\nsouth,s-1,500\nTOTAL,,1300\n"
SUMMARY = b"account,amount_cents\nnorth,800\nsouth,500\nTOTAL,1300\n"


@pytest.fixture(scope="module")
def wf():
    sys.path.insert(0, str(HERE))
    try:

        class Namespace:
            pass

        ns = Namespace()
        for name in ("workflow_local", "workflow_run", "workflow_workers", "workflow_scheduler", "replay_format"):
            setattr(ns, name.removeprefix("workflow_"), importlib.import_module(name))
        yield ns
    finally:
        sys.path.remove(str(HERE))


@pytest.fixture
def pair(tmp_path):
    left, right = tmp_path / "before.md", tmp_path / "after.md"
    left.write_bytes(V1)
    right.write_bytes(V2)
    return left, right


@pytest.fixture
def csvs(tmp_path):
    ledger, summary = tmp_path / "ledger.csv", tmp_path / "summary.csv"
    ledger.write_bytes(LEDGER)
    summary.write_bytes(SUMMARY)
    return ledger, summary


def _cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(HERE), *args], capture_output=True, text=True, encoding="utf-8", timeout=60, cwd=ROOT
    )


def _local(wf, left, right, workflow="revisions", trace=TRACES / "ready.json", workers=4):
    return wf.run.run_local_file(trace, workflow, str(left), str(right), workers)


def _tasks(summary):
    return {t["name"]: t for t in summary["scheduler"]["tasks"]}


class _OsGuard:
    """Stands in for `os` inside workflow_local only; the named calls are replaced."""

    def __init__(self, **replaced):
        self._replaced = replaced

    def __getattr__(self, name):
        return self._replaced.get(name) or getattr(os, name)


def _refusal(wf, left, right, workflow="revisions"):
    with pytest.raises(wf.local.LocalInputError) as err:
        _local(wf, left, right, workflow)
    return err.value.code


# --- the traces ------------------------------------------------------------


def test_observed_311_traces_are_kept_byte_for_byte(wf):
    assert (OBSERVED / "ready.json").read_bytes() == OBSERVED_READY
    for path in OBSERVED.glob("*.json"):
        assert b"\r" not in path.read_bytes()
        wf.replay_format.load(path)  # #295's own reader accepts each one
    assert sorted(p.stem for p in OBSERVED.glob("*.json")) == ["conflict", "late", "ready"]


def test_trace_folders_are_pinned_to_lf():
    out = subprocess.run(
        ["git", "check-attr", "eol", "--", "scripts/anticipation_workflows/traces/ready.json",
         "scripts/anticipation_workflows/traces/observed-311/ready.json",
         "scripts/anticipation_workflows/examples/ledger.csv"],
        capture_output=True, text=True, cwd=ROOT,
    )  # fmt: skip
    if out.returncode != 0:
        pytest.skip("not a git checkout")
    assert out.stdout.count(": eol: lf") == 3, out.stdout


# --- the shared contract on the command line -------------------------------


@pytest.mark.parametrize("trace", [TRACES / "ready.json", OBSERVED / "ready.json"], ids=["requested", "observed-311"])
def test_cli_revisions_of_a_report_draft(trace):
    v1, v2 = EXAMPLES / "report-draft-v1.md", EXAMPLES / "report-draft-v2.md"
    before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in (v1, v2)]
    proc = _cli(
        "--trace", str(trace), "--workflow", "revisions", "--left", str(v1), "--right", str(v2), "--show-review"
    )
    assert proc.returncode == 0, proc.stderr
    s = json.loads(proc.stdout)
    assert s["mode"] == "local" and s["outcome"] == "review_ready" and s["accept"] and s["claimed_output"]
    assert s["data_accessed"] and s["originals_unchanged"] is True and s["sandbox_removed"] is True
    assert (s["verified"]["added"], s["verified"]["changed"], s["verified"]["rebuilt"]) == (1, 2, True)
    assert s["scheduler"]["overlap"] == {**s["scheduler"]["overlap"], "tasks": ["intake-rev-1", "intake-rev-2"]}
    assert s["scheduler"]["overlap"]["proven"] and _tasks(s)["recheck"]["state"] == "succeeded"
    for role, path in (("left", v1), ("right", v2)):
        got = s["inputs"][role]
        assert got["selected"] == "explicit_argument" and got["type"] == ".md"
        assert got["bytes"] == path.stat().st_size and got["sha256"] == s["verified"][got["artifact"]]["sha256"]
    assert "not proof of authorization" in s["replay_is"]
    assert proc.stderr.startswith("# Revision review (draft)\n")
    # Provenance and counts only: no path, file name or document text in the summary.
    for bad in (str(EXAMPLES), "report-draft", "renewal", "Q3", "\\"):
        assert bad not in proc.stdout
    assert [(p.read_bytes(), p.stat().st_mtime_ns) for p in (v1, v2)] == before


def test_cli_paired_csv_on_the_same_scheduler():
    proc = _cli(
        "--trace", str(OBSERVED / "ready.json"), "--workflow", "exports",
        "--left", str(EXAMPLES / "ledger.csv"), "--right", str(EXAMPLES / "summary.csv"), "--compact",
    )  # fmt: skip
    assert proc.returncode == 0, proc.stderr
    s = json.loads(proc.stdout)
    assert s["outcome"] == "review_ready" and s["verified"]["reconciled"] and s["verified"]["total_cents"] == 727400
    assert s["scheduler"]["budget_ms"] == 5000 - 866
    assert "north" not in proc.stdout and proc.stderr == ""  # the review only on --show-review


def test_cli_refuses_partial_or_mixed_options(pair, tmp_path):
    left, right = pair
    ready = str(TRACES / "ready.json")
    assert _cli("--trace", ready, "--left", str(left)).returncode == 2
    assert _cli("--trace", ready, "--left", str(left), "--right", str(right), "--fault", "none").returncode == 2
    proc = _cli("--trace", ready, "--workflow", "revisions", "--left", str(left), "--right", str(tmp_path / "x.md"))
    assert proc.returncode == 2 and proc.stdout == "" and proc.stderr == "rejected: right: missing\n"


def test_library_matches_the_cli(wf, pair):
    left, right = pair
    s, review = _local(wf, left, right)
    proc = _cli(
        "--trace", str(TRACES / "ready.json"), "--workflow", "revisions", "--left", str(left), "--right", str(right)
    )
    c = json.loads(proc.stdout)
    assert s["verified"] == c["verified"] and s["inputs"] == c["inputs"] and s["review"] == c["review"]
    assert review is not None and len(review) == s["review"]["bytes"]


# --- the gate comes before any data access ---------------------------------


@pytest.mark.parametrize("trace", NOT_NOTIFY, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_a_trace_that_does_not_notify_touches_no_input(wf, monkeypatch, pair, trace):
    def no_access(*a, **k):
        raise AssertionError("an input was touched")

    monkeypatch.setattr(wf.local, "os", _OsGuard(lstat=no_access, open=no_access, stat=no_access, fstat=no_access))
    monkeypatch.setattr(wf.run, "select_pair", no_access)
    s, review = _local(wf, *pair, trace=trace)
    assert s["outcome"] == s["replay"]["decision"] != "notify"
    assert s["data_accessed"] is False and s["inputs"] is None and s["scheduler"] is None and review is None
    assert s["claimed_output"] is False and s["accept"]


def test_late_and_conflict_traces_ignore_even_missing_inputs(tmp_path):
    for name, want in (("late", "abstain"), ("conflict", "ask")):
        proc = _cli(
            "--trace", str(OBSERVED / f"{name}.json"), "--workflow", "revisions",
            "--left", str(tmp_path / "no-1.md"), "--right", str(tmp_path / "no-2.md"), "--compact",
        )  # fmt: skip
        s = json.loads(proc.stdout)
        assert proc.returncode == 0 and s["outcome"] == want and s["data_accessed"] is False


def test_a_bad_trace_is_refused_before_the_inputs(wf, tmp_path, pair):
    bad = tmp_path / "t.json"
    bad.write_bytes(OBSERVED_READY.replace(b'"deadline_ms"', b'"path":"C:/x","deadline_ms"'))
    with pytest.raises(wf.run.ReplayError):
        wf.run.run_local_file(bad, "revisions", str(tmp_path / "missing-1.md"), str(tmp_path / "missing-2.md"))


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("\\\\server\\share\\a.txt", "remote_or_device_path"),
        ("//server/share/a.txt", "remote_or_device_path"),
        ("\\\\?\\C:\\a.txt", "remote_or_device_path"),
        ("\\\\.\\PhysicalDrive0", "remote_or_device_path"),
        ("https://example.invalid/a.txt", "url"),
        ("file:///tmp/a.txt", "url"),
        ("C:a.txt", "drive_relative"),
        ("C:\\notes\\a.txt:hidden", "alternate_stream"),
        ("CON", "device_name"),
        ("docs/nul.txt", "device_name"),
        ("C:\\docs\\COM1.md", "device_name"),
        ("/dev/null", "device_path"),
        ("/proc/self/environ", "device_path"),
        ("a\x00.txt", "bad_path"),
        ("", "bad_path"),
    ],
)
def test_path_text_is_refused_before_the_trace_is_read(wf, tmp_path, text, code):
    missing_trace = tmp_path / "never-read.json"  # reading it would raise ReplayError instead
    with pytest.raises(wf.local.LocalInputError) as err:
        wf.run.run_local_file(missing_trace, "revisions", text, "b.txt")
    assert (err.value.role, err.value.code) == ("left", code)
    assert text not in str(err.value) or not text


# --- what is refused once the gate opens -----------------------------------


def test_links_and_redirected_folders_are_refused(wf, pair, tmp_path):
    left, right = pair
    link = tmp_path / "link.md"
    real_dir = tmp_path / "real"
    real_dir.mkdir()
    (real_dir / "x.md").write_bytes(V1)
    try:
        link.symlink_to(left)
        (tmp_path / "via").symlink_to(real_dir, target_is_directory=True)
    except OSError:
        pytest.skip("cannot make a symlink here")
    assert _refusal(wf, link, right) == "link"
    assert _refusal(wf, tmp_path / "via" / "x.md", right) == "redirected"


def test_types_sizes_and_identity_are_bounded(wf, pair, tmp_path, csvs):
    left, right = pair
    ledger, summary = csvs
    folder = tmp_path / "folder.md"
    folder.mkdir()
    assert _refusal(wf, folder, right) == "not_a_regular_file"
    assert _refusal(wf, ledger, right) == "incompatible_type"
    assert _refusal(wf, left, right, workflow="exports") == "incompatible_type"
    txt = tmp_path / "after.txt"
    txt.write_bytes(V2)
    assert _refusal(wf, left, txt) == "incompatible_type"  # the pair must be one type
    empty = tmp_path / "empty.md"
    empty.write_bytes(b"")
    assert _refusal(wf, empty, right) == "empty"
    big = tmp_path / "big.md"
    big.write_bytes(b"x\n" * (wf.local.MAX_INPUT_BYTES // 2 + 1))
    assert _refusal(wf, big, right) == "too_large"
    assert _refusal(wf, left, left) == "same_file"
    other = tmp_path / "hard.md"
    try:
        os.link(left, other)
    except OSError:
        pytest.skip("cannot make a hard link here")
    assert _refusal(wf, other, right) == "hard_linked"


def test_a_fifo_is_refused_without_blocking(wf, pair, tmp_path):
    if not hasattr(os, "mkfifo"):
        pytest.skip("no FIFOs here")
    fifo = tmp_path / "pipe.md"
    os.mkfifo(fifo)
    assert _refusal(wf, fifo, pair[1]) == "not_a_regular_file"


@pytest.mark.parametrize(
    ("left_bytes", "reason"),
    [
        (V1.replace(b"\n", b"\r\n"), "verify-rev-1:malformed"),
        (b"# Report\x00\n", "intake-rev-1:binary"),
        (b"\xff\xfe report\n", "verify-rev-1:not_utf8"),
        (b"no final newline", "verify-rev-1:malformed"),
        (b"x\n" * 4001, "intake-rev-1:too_many_lines"),
    ],
    ids=["crlf", "nul", "not-utf8", "no-newline", "too-many-lines"],
)
def test_content_the_checkers_refuse_is_withheld(wf, pair, left_bytes, reason):
    left, right = pair
    left.write_bytes(left_bytes)
    s, review = _local(wf, left, right)
    assert s["outcome"] == "withheld" and s["reason"] == reason and review is None and not s["claimed_output"]
    assert s["sandbox_removed"] is True and s["accept"] is False


def test_paired_csv_must_follow_the_schema_and_reconcile(wf, csvs):
    ledger, summary = csvs
    s, _ = _local(wf, ledger, summary, workflow="exports")
    assert s["outcome"] == "review_ready" and s["verified"]["accounts"] == 2
    summary.write_bytes(SUMMARY.replace(b"north,800", b"north,900").replace(b"TOTAL,1300", b"TOTAL,1400"))
    s, _ = _local(wf, ledger, summary, workflow="exports")
    assert s["reason"] == "reconcile:conflicting"
    summary.write_bytes(b"account;amount_cents\nnorth;800\n")
    s, _ = _local(wf, ledger, summary, workflow="exports")
    assert s["reason"] == "verify-summary:malformed"
    ledger.write_bytes(LEDGER.replace(b"TOTAL,,1300", b"TOTAL,,1301"))
    s, _ = _local(wf, ledger, csvs[1], workflow="exports")
    assert s["reason"] == "verify-ledger:totals_mismatch"


# --- stale, replaced, edited: invalidation ---------------------------------


def test_an_edit_after_selection_is_caught_at_intake(wf, pair):
    left, right = pair
    prep = wf.run.prepare_local(TRACES / "ready.json", "revisions", str(left), str(right))
    right.write_bytes(V2 + b"late edit\n")
    s, review = wf.run.execute_local(prep)
    assert s["reason"] == "intake-rev-2:source_changed" and review is None
    assert _tasks(s)["recheck"]["state"] == "invalidated"


def test_a_replaced_or_removed_file_is_caught_at_intake(wf, pair, tmp_path):
    left, right = pair
    prep = wf.run.prepare_local(TRACES / "ready.json", "revisions", str(left), str(right))
    swap = tmp_path / "swap.md"
    swap.write_bytes(V2)
    os.replace(swap, right)  # same name, same bytes, a different file
    s, _ = wf.run.execute_local(prep)
    assert s["reason"] == "intake-rev-2:source_replaced"
    prep = wf.run.prepare_local(TRACES / "ready.json", "revisions", str(left), str(right))
    left.unlink()
    s, _ = wf.run.execute_local(prep)
    assert s["reason"] == "intake-rev-1:source_missing"


def test_an_edit_during_the_run_withholds_the_verified_review(wf, monkeypatch, pair):
    left, right = pair
    registry = dict(wf.local.LOCAL_REGISTRY)

    def draft_then_edit(ctx):
        out = wf.workers.draft_revision_review(ctx)
        # Same size, so only the bytes (and the time) give it away.
        right.write_bytes(V2.replace(b"4%", b"5%"))
        return out

    registry["draft_revision_review"] = draft_then_edit
    monkeypatch.setattr(wf.run, "LOCAL_REGISTRY", registry)
    s, review = _local(wf, left, right)
    t = _tasks(s)
    assert t["review"]["state"] == "succeeded"  # the copy was consistent...
    assert s["reason"] == "recheck:source_changed" and s["outcome"] == "withheld"  # ...the original was not
    assert review is None and s["verified"] is None and s["originals_unchanged"] is None


def test_a_held_open_file_is_retried_then_refused(wf, monkeypatch, pair):
    calls = []

    def locked(path, flags, *a):
        calls.append(flags)
        raise PermissionError("sharing violation")

    monkeypatch.setattr(wf.local, "os", _OsGuard(open=locked))
    s, _ = _local(wf, *pair)
    assert s["reason"].endswith(":locked") and s["outcome"] == "withheld"
    assert len(calls) >= wf.local.OPEN_TRIES
    assert all(not f & (os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC) for f in calls)


def test_originals_stay_unchanged_and_can_be_read_only(wf, pair):
    left, right = pair
    for p in pair:
        p.chmod(0o444)
    before = [(p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_mode) for p in pair]
    s, _ = _local(wf, left, right)
    assert s["outcome"] == "review_ready"
    assert [(p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_mode) for p in pair] == before
    assert sorted(x.name for x in left.parent.iterdir()) == ["after.md", "before.md"]


# --- the same scheduler and checks -----------------------------------------


def test_local_mode_reuses_the_synthetic_checkers_and_scheduler(wf):
    local, synthetic = wf.local.LOCAL_REGISTRY, wf.workers.REGISTRY
    shared = set(synthetic) - {"write_fixture", "watch_artifact"}
    assert set(local) == shared | {"intake_input", "recheck_sources"}
    assert all(local[k] is synthetic[k] for k in shared)
    assert wf.run.Scheduler is wf.scheduler.Scheduler


def test_one_worker_cannot_prove_the_intakes_overlap(wf, monkeypatch, pair):
    monkeypatch.setattr(wf.scheduler, "RENDEZVOUS_TIMEOUT_S", 0.2)
    s, review = _local(wf, *pair, workers=1)
    assert s["reason"].endswith(":no_overlap") and review is None and not s["scheduler"]["overlap"]["proven"]


def test_the_trace_deadline_still_bounds_local_work(wf, pair, tmp_path):
    doc = json.loads(OBSERVED_READY)
    doc["events"][1]["t_ms"] = 4999  # 1 ms left
    trace = tmp_path / "edge.json"
    trace.write_text(json.dumps(doc), encoding="utf-8")
    s, review = _local(wf, *pair, trace=trace)
    assert s["scheduler"]["budget_ms"] == 1 and review is None
    assert s["outcome"] == "withheld" and s["reason"] == "canceled:deadline"


def test_acceptance_script_passes():
    proc = subprocess.run(
        [sys.executable, str(HERE / "acceptance_local.py")], capture_output=True, text=True, timeout=60, cwd=ROOT
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.rstrip().endswith("passed") and "FAIL" not in proc.stdout
    assert str(ROOT) not in proc.stdout
