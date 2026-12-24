"""The time limit per task (issue 28): pc/freefall_pc/features/time_limit.py, end to end
through bridge.py with the fake model and the fake native client. The limits are
shortened by a test feature; the behaviour is the same at minutes."""
import json
import sys
import time

import pytest

from freefall.config import Config
from freefall_pc.features import time_limit

from harness import script_client

posix = pytest.mark.skipif(sys.platform == "win32", reason="stand-in clients are POSIX scripts")
# One step and a 1.5 s wait per turn, never done: runs until the time limit.
STEPS = [f"scroll 10 10 0 {n}\nwait 1500\n" for n in range(1, 13)]


def short(tmp_path, allowance=2, warn=1, grace=1.5):
    path = tmp_path / "short.py"
    path.write_text("from freefall_pc.features import time_limit as t\n"
                    f"t.DEFAULT_S, t.WARN_S, t.GRACE_S = {allowance}, {warn}, {grace}\n",
                    encoding="utf-8")
    return path


def states(w):
    return [e["state"] for e in w.events if e["kind"] == "time_left"]


def test_the_limit_warns_holds_and_ends_cleanly(bridge, tmp_path):
    w = bridge.start(scripts={"demo": STEPS}, features=[short(tmp_path)])
    first = w.wait_kind("time_left")
    assert first["state"] == "running" and first["limit"] == 2 and first["can_continue"] is True
    assert w.finish(timeout=30) == 0
    assert states(w) == ["running", "warning", "holding", "ended"]
    ended = [e for e in w.events if e["kind"] == "time_left"][-1]
    assert ended["text"].startswith("Time limit reached after ")
    assert "scroll 10 10 0 1" in ended["text"] and ended["text"].endswith("The rest of the task did not run.")
    assert ended["steps"][0] == "scroll 10 10 0 1"
    assert w.kinds()[-1] == "stopped" and "done" not in w.kinds()
    # Every step the client got ran and was acknowledged: nothing was cut half way.
    sent = [c["cmd_id"] for m in w.trace("to_client", "computer.commands") for c in m["data"]["cmds"]]
    assert {r["cmd_id"] for r in w.results()} == set(sent)
    assert len(ended["steps"]) == sum(1 for line in w.commands() if line.startswith("scroll"))


def test_what_was_typed_is_not_in_the_words_at_the_end(bridge, tmp_path):
    """They go on to a desk's table, its files and the test log (pc/features/Desks.cs)."""
    typed = ['type "hunter2"\nwait 1500\n', 'press h\nwait 1500\n'] + STEPS
    w = bridge.start(scripts={"demo": typed}, features=[short(tmp_path, allowance=4)])
    assert w.finish(timeout=30) == 0
    ended = [e for e in w.events if e["kind"] == "time_left"][-1]
    assert ended["steps"][:2] == ["type (text left out)", "press (text left out)"], ended
    assert "hunter2" not in json.dumps(ended), ended


def test_continue_extends_the_same_task(bridge, tmp_path):
    w = bridge.start(scripts={"demo": STEPS}, features=[short(tmp_path)])
    w.wait_for(lambda e: e["kind"] == "time_left" and e["state"] == "warning")
    w.send("time_continue")
    assert w.finish(timeout=30) == 0
    # running, warning, then Continue: running again, and the second period ends.
    assert states(w) == ["running", "warning", "running", "warning", "holding", "ended"]
    assert len({m["data"]["task_id"] for m in w.trace("to_client", "task.updated")}) == 1


def test_continue_while_held_sends_the_held_step(bridge, tmp_path):
    w = bridge.start(scripts={"demo": STEPS}, features=[short(tmp_path, allowance=1, warn=0.5, grace=4)])
    w.wait_for(lambda e: e["kind"] == "time_left" and e["state"] == "holding")
    time.sleep(1.8)  # a step comes and is held
    held = len(w.events)
    assert "step" not in [e["kind"] for e in w.events[w.events.index(w.wait_kind("time_left")):]][-3:]
    w.send("time_continue")
    w.wait_for(lambda e: e["kind"] == "step" and w.events.index(e) >= held)
    w.send("stop")
    assert w.finish(timeout=30) == 0
    resumed = w.events[held:]
    assert [e["state"] for e in resumed if e["kind"] == "time_left"][0] == "running"
    assert "held step" not in w.stderr


def test_continue_has_no_ceiling(bridge, tmp_path):
    # The original has no ceiling: Continue works as often as the person chooses it.
    w = bridge.start(scripts={"demo": STEPS}, features=[short(tmp_path)])
    for n in range(1, 4):
        w.wait_for(lambda e, n=n: states(w).count("warning") >= n)
        w.send("time_continue")
    assert w.finish(timeout=40) == 0
    assert states(w) == ["running", "warning"] * 4 + ["holding", "ended"]
    assert all(e["can_continue"] for e in w.events if e["kind"] == "time_left")


def test_stop_still_ends_at_once(bridge, tmp_path):
    w = bridge.start(scripts={"demo": STEPS}, features=[short(tmp_path, allowance=60)])
    w.wait_kind("step")
    w.send("stop")
    assert w.finish(timeout=10) == 0
    assert w.kinds()[-1] == "stopped" and states(w) == ["running"]


@pytest.mark.parametrize("value", [-1, 600.0, True, "120", None])
def test_a_time_limit_that_is_not_a_whole_number_of_seconds_is_refused(bridge, value):
    w = bridge.start(time_limit=value)
    assert w.finish() == 1
    assert w.texts("error") == ["Choose a time limit in Settings."]


def test_any_time_limit_and_none_are_accepted(bridge):
    # Any whole number of seconds; 0 is no limit: no clock, no warning, the task runs to its end.
    w = bridge.start(time_limit=0)
    assert w.finish() == 0, w.events
    assert "time_left" not in w.kinds() and "done" in w.kinds()
    w = bridge.start(time_limit=7)
    assert w.finish() == 0, w.events
    assert [e["limit"] for e in w.events if e["kind"] == "time_left"][:1] == [7]


@posix
def test_the_client_gets_no_limit_of_its_own(bridge, tmp_path):
    args = tmp_path / "args"
    client = script_client(tmp_path, f"open({str(args)!r}, 'w').write(json.dumps(sys.argv))\n")
    w = bridge.start(client=client, time_limit=300)
    w.finish(timeout=20)
    argv = json.loads(args.read_text())
    assert int(argv[argv.index("--seconds") + 1]) == time_limit.NO_LIMIT_S


@pytest.mark.parametrize("mode", ["background", "drive"])
@pytest.mark.parametrize("limit,turns", [(None, 40), (120, 40), (300, 100), (600, 200), (1800, 600), (7200, 2400)])
def test_the_time_ends_a_typed_task_before_the_turn_budget_does(mode, limit, turns):
    """3 turns a minute ended a two-minute task after ten turns: under half a minute with a quick model."""
    req = dict(mode=mode) if limit is None else dict(mode=mode, time_limit=limit)
    cfg = Config()
    time_limit.limits(cfg, req)
    assert cfg.max_turns == turns
    assert cfg.max_seconds >= time_limit.NO_LIMIT_S  # the worker is the clock


@pytest.mark.parametrize("extra", [dict(mode="background", desk={"endpoint": "x"}), dict(mode="background", guide_act={}),
                                   dict(mode="dry-run"), dict(mode="guide")], ids=["desk", "guide step", "dry run", "guide"])
@pytest.mark.parametrize("limit,turns", [(120, 6), (300, 15), (600, 30), (1800, 90), (7200, 360)])
def test_the_others_keep_three_turns_a_minute(extra, limit, turns):
    cfg = Config()
    time_limit.limits(cfg, dict(extra, time_limit=limit))
    assert cfg.max_turns == turns
    assert cfg.max_seconds >= time_limit.NO_LIMIT_S


def test_no_limit_gives_a_typed_task_as_many_turns_as_the_longest_time():
    """It gave ten in Drive, fewer than five minutes did, while the review says the task runs until it is done."""
    no_limit, longest = Config(), Config()
    time_limit.limits(no_limit, dict(mode="drive", time_limit=0))
    time_limit.limits(longest, dict(mode="drive", time_limit=1800))
    assert no_limit.max_turns == longest.max_turns == 600


def test_no_limit_keeps_the_brains_turn_budget_where_nothing_acts():
    cfg = Config()
    time_limit.limits(cfg, dict(mode="dry-run", time_limit=0))
    assert cfg.max_turns == Config().turns_for("dry-run")


@pytest.mark.parametrize("limit,turns", [(None, 40), (300, 100), (0, 600)])
def test_a_task_live_hands_on_has_the_turns_of_a_typed_one(limit, turns):
    req = dict(mode="background", live={"provider": "fake"})
    cfg = Config()
    time_limit.limits(cfg, req if limit is None else dict(req, time_limit=limit))
    assert cfg.max_turns == turns
    assert cfg.max_seconds == (time_limit.DEFAULT_S if limit is None else limit or time_limit.NO_LIMIT_S)


def test_live_has_no_session_limit_and_its_tasks_keep_the_allowance():
    cfg = Config()
    time_limit.limits(cfg, dict(mode="dry-run", live={"provider": "fake"}))
    assert cfg.max_seconds == time_limit.DEFAULT_S


def test_continue_raises_the_running_brains_turn_budget():
    class Brain:
        def __init__(self):
            self.cfg = Config(max_turns=6)

    class Session:
        planning = Brain()

    class Hub:
        sessions = {Session()}

    class Ctx:
        config = Config(max_turns=6)
        hub = Hub()
    ctx = Ctx()
    time_limit._more_turns(ctx, 15)
    assert ctx.config.max_turns == 21 and next(iter(Hub.sessions)).planning.cfg.max_turns == 21


def test_waiting_for_the_persons_ok_takes_nothing_from_the_time(monkeypatch):
    import asyncio
    from freefall_pc.features import time_limit
    from freefall_pc.context import TaskContext
    clock = [100.0]
    monkeypatch.setattr(time_limit, "now", lambda: clock[0])
    ctx = TaskContext({"time_limit": 60}, None)
    said, words, stopped = [], [], []
    monkeypatch.setattr(ctx, "emit", lambda kind, text="", **data: (said.append((data["state"], data["seconds"])), words.append(text)))
    monkeypatch.setattr(ctx, "stop", lambda: stopped.append(True))

    async def go():
        time_limit.start(ctx)
        time_limit.connected(ctx, {})
        clock[0] += 20
        with time_limit.waiting(ctx):
            clock[0] += 500   # the person was away
            await asyncio.sleep(0.25)
            assert said == [("running", 60)] and not stopped
            await time_limit.extend(ctx, {})   # "Add 1 minute" while it waits
            assert said[-1] == ("running", 100)
        assert said[-1] == ("running", 100)
        # From here the time counts again.
        clock[0] += 130
        await asyncio.sleep(1.2)
        assert stopped and words[-1].startswith("Time limit reached after 2 minutes")
        ctx.state["time_limit"]["watch"].cancel()
    asyncio.run(go())
