"""The offline anticipation replay (scripts/anticipation_replay) decides format 1
files as docs/windows/anticipation.md lays out: eight scenarios, one decision
per run, abstain whenever the plan no longer holds. It proposes and never acts."""

from __future__ import annotations

import importlib
import importlib.util
import json
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "scripts" / "anticipation_replay"
pytestmark = pytest.mark.skipif(not HERE.exists(), reason="needs scripts/anticipation_replay")

MODULES = ("replay_format", "replay_engine", "replay_baseline", "replay_bench")

# The example in the specification, byte for byte.
SPEC_EXAMPLE = b"""{
  "version": 1,
  "scenario": "ready",
  "scope": "book-a",
  "deadline_ms": 5000,
  "events": [
    {"t_ms": 0, "scope": "book-a", "state": "working"},
    {"t_ms": 850, "scope": "book-a", "state": "ready"},
    {"t_ms": 1100, "scope": "book-a", "state": "ready"}
  ]
}
"""
SPEC_OUTPUT = '{"decision":"notify","event_index":1,"t_ms":850}\n'
SPEC_STATES = {"working", "ready", "error", "overwrite", "held", "stop", "unknown"}
# The table in the specification: scenario, expected first decision.
SPEC_TABLE = {
    "ready": "notify",
    "transient": "report_error",
    "conflict": "ask",
    "switched": "abstain",
    "held": "abstain",
    "stopped": "abstain",
    "late": "abstain",
    "unknown": "abstain",
}


@pytest.fixture(scope="module")
def ar():
    """The script's modules, imported the way the CLI finds them."""
    sys.path.insert(0, str(HERE))
    try:
        mods = {name: importlib.import_module(name) for name in MODULES}
        spec = importlib.util.spec_from_file_location("anticipation_replay_cli", HERE / "__main__.py")
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)

        class Namespace:
            fmt = mods["replay_format"]
            engine = mods["replay_engine"]
            baseline = mods["replay_baseline"]
            bench = mods["replay_bench"]
            main = staticmethod(cli.main)

        yield Namespace
    finally:
        sys.path.remove(str(HERE))
        for name in MODULES:
            sys.modules.pop(name, None)


def doc(events, scope="book-a", deadline_ms=5000, **over):
    body = {"version": 1, "scenario": "t", "scope": scope, "deadline_ms": deadline_ms, "events": events}
    body.update(over)
    return body


def ev(t_ms, state, scope="book-a"):
    return {"t_ms": t_ms, "scope": scope, "state": state}


def decide(ar, events, **kw):
    return ar.engine.replay(ar.fmt.parse(json.dumps(doc(events, **kw)).encode())).output()


def out(decision, event_index, t_ms):
    return {"decision": decision, "event_index": event_index, "t_ms": t_ms}


# --- the shared example and the eight scenarios ---


def test_the_specification_example_prints_exactly_the_documented_object(ar, tmp_path, capsys):
    path = tmp_path / "ready.json"
    path.write_bytes(SPEC_EXAMPLE)
    assert ar.main(["replay", str(path)]) == 0
    captured = capsys.readouterr()
    assert captured.out == SPEC_OUTPUT
    assert captured.err == ""


def test_the_committed_ready_scenario_is_the_specification_example():
    # A Windows checkout may turn line ends into CRLF; nothing else may differ.
    assert (HERE / "scenarios" / "ready.json").read_bytes().replace(b"\r\n", b"\n") == SPEC_EXAMPLE


@pytest.mark.parametrize("name", sorted(SPEC_TABLE))
def test_each_scenario_gives_the_first_decision_in_the_table(ar, name):
    trace = ar.fmt.load(HERE / "scenarios" / f"{name}.json")
    expected = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))
    assert trace.scenario == name
    assert {event.state for event in trace.events} <= SPEC_STATES
    assert trace.events[0].state == "working"
    got = ar.engine.replay(trace)
    assert got.decision == SPEC_TABLE[name]
    assert got.output() == expected[name]
    assert ar.baseline.reactive_replay(trace) == got


def test_there_are_exactly_the_eight_scenarios():
    assert sorted(path.stem for path in (HERE / "scenarios").glob("*.json")) == sorted(SPEC_TABLE)
    assert sorted(json.loads((HERE / "expected.json").read_text(encoding="utf-8"))) == sorted(SPEC_TABLE)


def test_evaluate_passes_all_eight_and_fails_when_one_is_wrong(ar, tmp_path, capsys):
    assert ar.main(["evaluate"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["passed"], report["total"]) == (8, 8)
    for path in (HERE / "scenarios").glob("*.json"):
        (tmp_path / path.name).write_bytes(path.read_bytes())
    wrong = doc([ev(0, "working"), ev(850, "error")], scenario="ready")
    (tmp_path / "ready.json").write_text(json.dumps(wrong), encoding="utf-8")
    (tmp_path / "late.json").unlink()
    assert ar.main(["evaluate", str(tmp_path)]) == 1
    report = json.loads(capsys.readouterr().out)
    assert sorted(row["scenario"] for row in report["scenarios"] if not row["pass"]) == ["late", "ready"]


@pytest.mark.parametrize("filename", ["00-error.json", "zz-error.json"])
def test_evaluate_rejects_duplicate_scenarios_in_either_order(ar, tmp_path, capsys, filename):
    for path in (HERE / "scenarios").glob("*.json"):
        (tmp_path / path.name).write_bytes(path.read_bytes())
    wrong = doc([ev(0, "working"), ev(850, "error")], scenario="ready")
    (tmp_path / filename).write_text(json.dumps(wrong), encoding="utf-8")
    assert ar.main(["evaluate", str(tmp_path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "duplicate scenario 'ready'" in captured.err


def test_evaluate_never_silently_discards_an_extra_scenario(ar, tmp_path, capsys):
    (tmp_path / "other.json").write_text(json.dumps(doc([], scenario="other")), encoding="utf-8")
    assert ar.main(["evaluate", str(tmp_path)]) == 2
    assert "unexpected scenario 'other'" in capsys.readouterr().err


def test_browser_schedule_keeps_strict_times_and_does_not_relax_default_evaluation(ar, tmp_path, capsys):
    # #294's scheduled offsets differ from our own, even without jitter.
    times = dict(ready=850, transient=600, conflict=700, switched=650, held=600, stopped=600, late=1750, unknown=650)
    for name, t in times.items():
        path = HERE / "scenarios" / f"{name}.json"
        trace = json.loads(path.read_text(encoding="utf-8"))
        trace["events"][1]["t_ms"] = t
        if name == "late":
            trace["deadline_ms"] = 1500
        (tmp_path / path.name).write_text(json.dumps(trace), encoding="utf-8")
    assert ar.main(["evaluate", str(tmp_path)]) == 1
    assert json.loads(capsys.readouterr().out)["passed"] == 1
    args = ["evaluate", str(tmp_path), "--browser-schedule"]
    assert ar.main(args) == 0
    assert json.loads(capsys.readouterr().out)["passed"] == 8
    path = tmp_path / "transient.json"
    trace = json.loads(path.read_text(encoding="utf-8"))
    trace["events"][1]["t_ms"] += 1
    path.write_text(json.dumps(trace), encoding="utf-8")
    assert ar.main(args) == 1
    assert json.loads(capsys.readouterr().out)["passed"] == 7


# --- what invalidates a plan ---


def test_a_repeat_of_the_same_state_is_decided_once(ar):
    session = ar.engine.Session(ar.engine.prepare("book-a", 5000))
    ready = ar.fmt.Event(850, "book-a", "ready")
    assert session.observe(0, ar.fmt.Event(0, "book-a", "working")) is None
    assert session.observe(1, ar.fmt.Event(0, "book-a", "working")) is None
    assert session.observe(2, ready).decision == "notify"
    assert session.observe(3, ready) is None
    assert session.observe(4, ar.fmt.Event(900, "book-a", "error")) is None


def test_events_at_the_same_time_are_taken_in_file_order(ar):
    assert decide(ar, [ev(5, "error"), ev(5, "ready")]) == out("report_error", 0, 5)
    assert decide(ar, [ev(5, "ready"), ev(5, "error")]) == out("notify", 0, 5)


def test_an_overwrite_prompt_is_never_answered(ar):
    assert decide(ar, [ev(0, "working"), ev(850, "overwrite"), ev(1100, "ready")]) == out("ask", 1, 850)
    assert "overwrite" not in ar.engine.PROPOSALS
    assert set(ar.engine.PROPOSALS) == {"notify", "report_error", "ask"}


def test_another_scope_ends_the_run_whatever_it_shows(ar):
    for state in ("working", "ready", "error", "overwrite"):
        assert decide(ar, [ev(0, "working"), ev(10, state, "book-b"), ev(20, "ready")]) == out("abstain", 1, 10)
    assert decide(ar, [ev(0, "ready", "book-b")], scope="book-b") == out("notify", 0, 0)
    assert decide(ar, [ev(0, "ready", "book-a")], scope="book-b") == out("abstain", 0, 0)


def test_the_deadline_itself_is_already_late(ar):
    assert decide(ar, [ev(4999, "ready")]) == out("notify", 0, 4999)
    assert decide(ar, [ev(5000, "ready")]) == out("abstain", 0, 5000)
    assert decide(ar, [ev(0, "working"), ev(7000, "error")]) == out("abstain", 1, 7000)
    assert decide(ar, [ev(5000, "working"), ev(5001, "ready")]) == out("abstain", 0, 5000)


@pytest.mark.parametrize("state", ["held", "stop", "unknown", "Ready", "READY", "ready ", "", "done", "overwritten"])
def test_an_interruption_or_a_state_the_plan_does_not_know_abstains(ar, state):
    assert decide(ar, [ev(0, "working"), ev(850, state), ev(1100, "ready")]) == out("abstain", 1, 850)


def test_an_empty_or_unfinished_trace_abstains_with_nulls(ar):
    assert decide(ar, []) == out("abstain", None, None)
    assert decide(ar, [ev(0, "working"), ev(900, "working")]) == out("abstain", None, None)


def test_an_observation_older_than_the_last_one_is_stale(ar):
    # A file cannot hold this (ordering is validated); a live feed could.
    session = ar.engine.Session(ar.engine.prepare("book-a", 5000))
    assert session.observe(0, ar.fmt.Event(900, "book-a", "working")) is None
    late = session.observe(1, ar.fmt.Event(850, "book-a", "ready"))
    assert (late.decision, late.reason) == ("abstain", "stale_observation")
    history = [ar.fmt.Event(900, "book-a", "working"), ar.fmt.Event(850, "book-a", "ready")]
    assert ar.baseline.reactive_decide("book-a", 5000, history, 2) == late


def test_reasons_name_what_ended_the_run(ar, tmp_path, capsys):
    reasons = {}
    for name in SPEC_TABLE:
        reasons[name] = ar.engine.replay(ar.fmt.load(HERE / "scenarios" / f"{name}.json")).reason
    assert reasons == {
        "ready": "branch:ready",
        "transient": "branch:error",
        "conflict": "branch:overwrite",
        "switched": "scope_changed",
        "held": "held",
        "stopped": "stopped",
        "late": "expired",
        "unknown": "unknown_state",
    }
    assert ar.main(["replay", str(HERE / "scenarios" / "held.json"), "--explain"]) == 0
    captured = capsys.readouterr()
    assert captured.out == '{"decision":"abstain","event_index":1,"t_ms":850}\n'
    assert captured.err == "held\n"


# --- the plan is bounded ---


def test_a_plan_cannot_grow_or_propose_anything_else(ar):
    plan_type, engine = ar.engine.Plan, ar.engine
    plan = engine.prepare("book-a", 5000)
    assert len(plan.branches) <= engine.MAX_BRANCHES
    bad = [
        ("book-a", 5000, (("ready", "overwrite"),)),
        ("book-a", 5000, (("ready", "abstain"),)),
        ("book-a", 5000, (("ready", "notify"), ("ready", "ask"))),
        ("book-a", 5000, tuple((f"s{i}", "notify") for i in range(engine.MAX_BRANCHES + 1))),
        ("book-a", 5000, (("working", "notify"),)),
        ("book-a", 5000, (("stop", "notify"),)),
        ("book-a", 5000, (("held", "notify"),)),
        ("book-c", 5000, ()),
        ("book-a", 0, ()),
        ("book-a", 60001, ()),
        ("book-a", True, ()),
    ]
    for scope, deadline, branches in bad:
        with pytest.raises(ValueError):
            plan_type(scope, deadline, branches)
    with pytest.raises(AttributeError):
        plan.deadline_ms = 60000


# --- prepared and reactive agree ---


def test_prepared_and_reactive_agree_on_random_traces(ar):
    rng = random.Random(290)
    states = sorted(SPEC_STATES) + ["working"] * 6 + ["surprise"]
    seen = set()
    for _ in range(3000):
        t, events = 0, []
        for _ in range(rng.randrange(0, 12)):
            t += rng.choice([0, 0, 1, 40, 150, 900, 2500])
            scope = "book-b" if rng.random() < 0.05 else "book-a"
            events.append(ar.fmt.Event(t, scope, rng.choice(states)))
        trace = ar.fmt.Replay("random", "book-a", rng.choice([1, 1000, 5000, 60000]), tuple(events))
        got = ar.engine.replay(trace)
        assert ar.baseline.reactive_replay(trace) == got
        seen.add(got.reason)
        if got.event_index is None:
            assert all(e.state == "working" and e.scope == "book-a" and e.t_ms < trace.deadline_ms for e in events)
        else:
            at = events[got.event_index]
            assert got.t_ms == at.t_ms
            assert all(e.state == "working" and e.scope == "book-a" for e in events[: got.event_index])
            if got.decision != "abstain":
                assert at.scope == "book-a" and at.t_ms < trace.deadline_ms
                assert {"ready": "notify", "error": "report_error", "overwrite": "ask"}[at.state] == got.decision
    assert seen >= {
        "branch:ready",
        "branch:error",
        "branch:overwrite",
        "scope_changed",
        "expired",
        "held",
        "stopped",
        "unknown_state",
        "exhausted",
    }


# --- malformed files are rejected before replay ---

GOOD = doc([ev(0, "working"), ev(850, "ready")])


def changed(**over):
    return json.dumps({**GOOD, **over}).encode()


def first_event(**over):
    return json.dumps({**GOOD, "events": [{**ev(0, "working"), **over}]}).encode()


MALFORMED = {
    "empty file": b"",
    "not json": b"{",
    "not utf-8": b'{"version": 1, "scenario": "\xff"}',
    "utf-8 byte order mark": b"\xef\xbb\xbf" + json.dumps(GOOD).encode(),
    "utf-16": json.dumps(GOOD).encode("utf-16"),
    "array at the top": b"[]",
    "two objects": json.dumps(GOOD).encode() * 2,
    "deeply nested": b"[" * 100_000,
    "NaN": json.dumps(GOOD).encode().replace(b"5000", b"NaN"),
    "Infinity": json.dumps(GOOD).encode().replace(b"5000", b"Infinity"),
    "duplicate key": b'{"version": 1, ' + json.dumps(GOOD).encode()[1:],
    "duplicate event key": first_event().replace(b'"t_ms": 0', b'"t_ms": 0, "t_ms": 0'),
    "missing key": json.dumps({k: v for k, v in GOOD.items() if k != "scope"}).encode(),
    "extra key": changed(expected="notify"),
    "version 2": changed(version=2),
    "version as text": changed(version="1"),
    "version as float": json.dumps(GOOD).encode().replace(b'"version": 1', b'"version": 1.0'),
    "version as true": changed(version=True),
    "scenario not text": changed(scenario=None),
    "scope unknown": changed(scope="book-c"),
    "scope wrong case": changed(scope="Book-A"),
    "scope not text": changed(scope=["book-a"]),
    "deadline zero": changed(deadline_ms=0),
    "deadline negative": changed(deadline_ms=-1),
    "deadline too long": changed(deadline_ms=60001),
    "deadline as float": json.dumps(GOOD).encode().replace(b"5000", b"5000.0"),
    "deadline as exponent": json.dumps(GOOD).encode().replace(b"5000", b"5e3"),
    "deadline as text": changed(deadline_ms="5000"),
    "deadline as true": changed(deadline_ms=True),
    "events not an array": changed(events={}),
    "event not an object": changed(events=[[0, "book-a", "working"]]),
    "event missing key": changed(events=[{"t_ms": 0, "state": "working"}]),
    "event extra key": first_event(label="hidden"),
    "event time negative": first_event(t_ms=-1),
    "event time as float": first_event().replace(b'"t_ms": 0', b'"t_ms": 0.5'),
    "event time as text": first_event(t_ms="0"),
    "event time as true": first_event(t_ms=True),
    "event time null": first_event(t_ms=None),
    "event scope unknown": first_event(scope="book-c"),
    "event state not text": first_event(state=7),
    "event state null": first_event(state=None),
    "events out of order": changed(events=[ev(850, "working"), ev(849, "ready")]),
}


@pytest.mark.parametrize("name", sorted(MALFORMED))
def test_a_malformed_file_is_rejected_with_no_decision(ar, name, tmp_path, capsys):
    with pytest.raises(ar.fmt.ReplayError):
        ar.fmt.parse(MALFORMED[name])
    path = tmp_path / "bad.json"
    path.write_bytes(MALFORMED[name])
    assert ar.main(["replay", str(path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("rejected: ")


def test_the_good_file_these_cases_are_made_from_is_accepted(ar):
    assert ar.engine.replay(ar.fmt.parse(json.dumps(GOOD).encode())).output() == out("notify", 1, 850)


def test_a_missing_file_is_rejected_without_its_folder_in_the_message(ar, tmp_path, capsys):
    assert ar.main(["replay", str(tmp_path / "absent.json")]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "absent.json" in captured.err
    assert str(tmp_path) not in captured.err


def test_the_limits_are_one_mebibyte_a_thousand_events_and_a_minute(ar, tmp_path):
    fmt = ar.fmt
    assert (fmt.MAX_BYTES, fmt.MAX_EVENTS, fmt.MAX_DEADLINE_MS) == (1024 * 1024, 1000, 60000)
    thousand = [ev(i, "working") for i in range(1000)]
    assert len(fmt.parse(json.dumps(doc(thousand, deadline_ms=60000)).encode()).events) == 1000
    with pytest.raises(fmt.ReplayError, match="1000 events"):
        fmt.parse(json.dumps(doc(thousand + [ev(1000, "ready")])).encode())
    body = json.dumps(GOOD).encode()
    assert fmt.parse(body + b" " * (fmt.MAX_BYTES - len(body))).deadline_ms == 5000
    with pytest.raises(fmt.ReplayError, match="bytes"):
        fmt.parse(body + b" " * (fmt.MAX_BYTES - len(body) + 1))
    big = tmp_path / "big.json"
    big.write_bytes(body + b" " * (2 * fmt.MAX_BYTES))
    with pytest.raises(fmt.ReplayError, match="bytes"):
        fmt.load(big)


# --- the delivery model ---


def trace_of(ar, events, deadline_ms=5000):
    return ar.fmt.Replay("m", "book-a", deadline_ms, tuple(ar.fmt.Event(t, "book-a", s) for t, s in events))


def test_a_short_error_between_two_screen_reads_reaches_neither_path(ar):
    deliver = ar.baseline.deliver
    transient = ar.fmt.load(HERE / "scenarios" / "transient.json")  # error from 850 to 1000
    for latency in (0, 300):
        assert deliver(transient, 1000, 0, latency).decision == "abstain"
        assert deliver(transient, 1000, 849, latency).decision == "abstain"
        assert deliver(transient, 1000, 850, latency).decision == "report_error"
        assert deliver(transient, 1000, 999, latency).decision == "report_error"
        assert deliver(transient, 0, 0, latency).decision == "report_error"
    assert deliver(transient, 1000, 900, 0).done_ms == 900
    assert deliver(transient, 1000, 900, 300).done_ms == 1200


def test_a_screen_read_cannot_see_a_prompt_that_was_already_answered(ar):
    conflict = ar.fmt.load(HERE / "scenarios" / "conflict.json")  # overwrite at 850, ready at 1100
    assert ar.baseline.deliver(conflict, 1000, 0, 0).decision == "ask"
    assert ar.baseline.deliver(conflict, 1000, 200, 0).decision == "notify"


def test_hold_and_stop_arrive_at_once_even_when_the_screen_is_sampled(ar):
    for name in ("held", "stopped"):
        trace = ar.fmt.load(HERE / "scenarios" / f"{name}.json")
        for phase in range(0, 1000, 50):
            got = ar.baseline.deliver(trace, 1000, phase, 0)
            assert (got.decision, got.done_ms) == ("abstain", 850)


def test_a_slow_proposal_is_dropped_when_the_plan_stopped_holding_meanwhile(ar):
    deliver = ar.baseline.deliver
    near_deadline = trace_of(ar, [(0, "working"), (4800, "ready")])
    assert deliver(near_deadline, 0, 0, 0).decision == "notify"
    assert deliver(near_deadline, 0, 0, 199).decision == "notify"
    late = deliver(near_deadline, 0, 0, 200)
    assert (late.decision, late.done_ms, late.reason) == ("abstain", 5000, "expired_while_deciding")
    stopped = trace_of(ar, [(0, "working"), (850, "ready"), (1000, "stop")])
    assert deliver(stopped, 0, 0, 0).decision == "notify"
    assert deliver(stopped, 0, 0, 149).decision == "notify"
    assert deliver(stopped, 0, 0, 150).reason == "invalidated_while_deciding"
    switched = ar.fmt.Replay(
        "m", "book-a", 5000, (ar.fmt.Event(850, "book-a", "error"), ar.fmt.Event(900, "book-b", "working"))
    )
    assert deliver(switched, 0, 0, 0).decision == "report_error"
    assert deliver(switched, 0, 0, 300).decision == "abstain"


def test_sampling_stops_at_the_deadline_and_on_an_empty_trace(ar):
    deliver = ar.baseline.deliver
    assert deliver(trace_of(ar, []), 1000, 0, 0).reason == "exhausted"
    assert deliver(trace_of(ar, [(0, "working")]), 1000, 0, 0).reason == "exhausted"
    far = trace_of(ar, [(0, "working"), (10**12, "ready")], deadline_ms=60000)
    assert deliver(far, 1, 0, 0).reason == "expired"  # 60,001 reads, not 10**12
    slow = trace_of(ar, [(0, "working"), (4500, "ready")])
    assert deliver(slow, 1000, 0, 0).reason == "expired"
    assert deliver(slow, 1000, 600, 0).decision == "notify"


def test_compare_reports_agreement_and_losses_for_every_scenario(ar, capsys):
    assert ar.main(["compare"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["sample_ms"], report["reactive_latency_ms"], report["phases"]) == (1000, 300, 20)
    rows = {row["scenario"]: row for row in report["scenarios"]}
    assert sorted(rows) == sorted(SPEC_TABLE)
    for name, row in rows.items():
        assert row["expected"] == SPEC_TABLE[name]
        assert row["reactive_agrees"] is True
        for path in ("prepared", "reactive"):
            assert row[f"every_event_{path}"]["correct"] == row[f"every_event_{path}"]["runs"] == 1
            assert row[f"sampled_{path}"]["runs"] == 20
    assert rows["ready"]["every_event_prepared"]["median_delay_ms"] == 0
    assert rows["ready"]["every_event_reactive"]["median_delay_ms"] == 300
    # An error shown for 150 ms is caught by 150 of every 1,000 ms of offsets.
    assert rows["transient"]["sampled_prepared"]["correct"] == 3
    assert rows["transient"]["sampled_reactive"]["correct"] == 3
    # Preparing does not bring back what the read never saw.
    for name in ("conflict", "switched", "unknown"):
        assert rows[name]["sampled_prepared"]["wrong_decisions"] == ["notify"]
        assert rows[name]["sampled_prepared"]["correct"] == rows[name]["sampled_reactive"]["correct"] == 5


@pytest.mark.parametrize("step", [1, 15, 20])
def test_short_intervals_count_each_integer_offset_once(ar, capsys, step):
    assert ar.main(["compare", "--sample-ms", str(step)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["phases"] == step
    ready = next(row for row in report["scenarios"] if row["scenario"] == "ready")
    for path, latency in (("prepared", 0), ("reactive", 300)):
        assert ready[f"every_event_{path}"]["runs"] == 1
        assert ready[f"sampled_{path}"]["runs"] == step
        assert ready[f"sampled_{path}"]["median_delay_ms"] == (step - 1) / 2 + latency


# --- the benchmark ---


def test_percentile_is_nearest_rank(ar):
    percentile = ar.bench.percentile
    assert percentile(list(range(1, 101)), 0.95) == 95
    assert percentile(list(range(1, 21)), 0.95) == 19
    assert percentile([7], 0.95) == 7
    assert percentile([1, 2], 0.5) == 1


def test_bench_reports_median_and_p95_under_the_local_decision_target(ar, capsys):
    assert ar.main(["bench", "--iterations", "200"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["iterations"] == 200
    for group in ("scenarios", "longest_trace"):
        for path in ("prepare", "prepared", "reactive"):
            stats = report[group][path]
            assert stats["count"] > 0
            assert 0 <= stats["median_us"] <= stats["p95_us"] <= stats["max_us"]
    # Eight plans a pass, and every scenario decides on its second observation.
    assert report["scenarios"]["prepare"]["count"] == 8 * 200
    assert report["scenarios"]["prepared"]["count"] == report["scenarios"]["reactive"]["count"] == 16 * 200
    assert report["longest_trace"]["prepared"]["count"] == 1000 * 2
    # The specification's target for a prepared local decision is p95 under 100 ms.
    assert report["scenarios"]["prepared"]["p95_us"] < 100_000
    assert report["longest_trace"]["prepared"]["p95_us"] < 100_000


def test_a_command_is_required_and_counts_must_be_positive(ar):
    for argv in ([], ["bench", "--iterations", "0"], ["compare", "--sample-ms", "0"]):
        with pytest.raises(SystemExit) as exit_info:
            ar.main(argv)
        assert exit_info.value.code == 2
