"""Changing a running task (issue 7): pc/freefall_pc/features/correction.py.

End to end through bridge.py with a model service on loopback (mock_model.py)
and the real native client with its fake backends, in Background: a mock
chart editor whose "Insert chart" button makes one chart, a correction of the
legend after the chart exists and before it is placed, and the old plan's
model reply held back until after the correction. Then the record and its
rules directly: late results dropped by command id, steps of a superseded plan
never reaching the app, what counts as done, uncertain and not started."""
import asyncio
import json
import sys
import threading

import pytest

from freefall_pc import events, hooks
from freefall_pc.context import TaskContext

hooks.load_features()  # into the real registry, before any test swaps it

from freefall_pc.features import correction, question  # noqa: E402
from harness import script_client  # noqa: E402
from mock_model import MockModel  # noqa: E402

posix = pytest.mark.skipif(sys.platform == "win32", reason="script clients are POSIX")

GOAL = "Make a bar chart of the table with the legend on the left"
CHANGE = "Keep the chart, but put the legend on the right"
APP = dict(app="editor", identity="4242-1", mode="background", vendor="openai-compatible", model="m", key="sk")

# The mock editor's buttons, in frame pixels.
INSERT_CHART = "click 200 150"   # makes a chart: the editor's chart count goes up by 1
LEGEND_LEFT = "click 700 300"    # places the legend on the left
LEGEND_RIGHT = "click 900 300"   # places the legend on the right


def fake_client(bridge, tmp_path):
    """The real native client with its fake backends; it names the shared app as the
    Windows client does (see test_routine_tasks.py)."""
    return script_client(tmp_path, f"args = [{APP['app']!r} if a.startswith('pid:') else a for a in sys.argv[1:]]\n"
                                   f"os.execv({str(bridge.client)!r}, [{str(bridge.client)!r}] + args + ['--fake'])\n")


class Editor:
    """The mock editor: its state follows the steps that reached it."""

    def __init__(self, lines):
        self.charts, self.legend = 0, None
        for line in lines:
            if line == INSERT_CHART:
                self.charts += 1
            elif line == LEGEND_LEFT and self.charts:
                self.legend = "left"
            elif line == LEGEND_RIGHT and self.charts:
                self.legend = "right"


class ChartModel(MockModel):
    """Plans the chart. The original plan's second reply (place the legend on the
    left) is held until the test releases it, after the correction; the changed
    task (its request carries the correction) places it on the right."""

    def __init__(self, original, changed):
        super().__init__()
        self.original, self.changed = list(original), list(changed)
        self.turns = {"original": 0, "changed": 0}
        self.second = threading.Event()   # the original plan asked for its second step
        self.release = threading.Event()  # the test lets that reply go
        self.lock = threading.Lock()

    def answer(self, payload):
        if self.is_decision(payload):
            return super().answer(payload)
        which = "changed" if CHANGE in json.dumps(payload) else "original"
        script = self.changed if which == "changed" else self.original
        with self.lock:
            turn = self.turns[which]
            self.turns[which] += 1
        if which == "original" and turn == 1:
            self.second.set()
            self.release.wait(30)
        return script[min(turn, len(script) - 1)] + "\n"

    def plan_texts(self, which):
        return [json.dumps(r["body"]) for r in self.plans() if (CHANGE in json.dumps(r["body"])) == (which == "changed")]


def changes(w, state):
    return [e for e in w.events if e["kind"] == "correction" and e["state"] == state]


@posix
def test_a_correction_keeps_the_chart_and_changes_only_the_placement(bridge, tmp_path):
    model = ChartModel(original=[INSERT_CHART, LEGEND_LEFT, 'done "Chart with the legend on the left"'],
                       changed=[LEGEND_RIGHT, 'done "Chart ready"'])
    with model:
        w = bridge.start(client=fake_client(bridge, tmp_path), base_url=model.url, key_for=model.url, task=GOAL, **APP)
        # The chart exists (the client acknowledged it) and the placement is being planned.
        assert w.wait_kind("completed")["text"] == INSERT_CHART
        assert model.second.wait(30), (w.events, w.stderr)
        w.send("correct", id="c1", text=CHANGE)
        held = w.wait_for(lambda e: e["kind"] == "correction" and e["state"] == "held")
        assert held == {"kind": "correction", "text": CHANGE, "id": "c1", "state": "held"}
        model.release.set()  # the old plan's reply arrives after the correction
        applied = w.wait_for(lambda e: e["kind"] == "correction" and e["state"] == "applied")
        assert w.finish() == 0, (w.events, w.stderr)
    assert applied["id"] == "c1" and applied["done"] == [INSERT_CHART]
    assert applied["uncertain"] == [] and applied["not_started"] == []
    # One chart, and only the revised placement.
    editor = Editor(w.commands())
    assert editor.charts == 1 and editor.legend == "right"
    assert LEGEND_LEFT not in w.commands()
    assert [r["ok"] for r in w.results()] == [True, True, True]
    assert w.kinds()[-1] == "done" and w.texts("summary") == ["Chart ready"]
    assert w.ended()["outcome"] == "done"
    # The changed task kept the goal and the correction together, with the record.
    changed = model.plan_texts("changed")
    assert changed and GOAL in changed[0] and CHANGE in changed[0]
    assert "Steps that ran" in changed[0] and INSERT_CHART in changed[0] and "not approval" in changed[0]
    # The client never saw the original task end until the changed one did.
    states = [(m["data"]["task_id"], m["data"]["state"]) for m in w.trace("to_client", "task.updated")]
    first = states[0][0]
    mine = [s for t, s in states if t == first]
    assert mine[-1] == "done" and set(mine[:-1]) == {"active"}
    # The changed plan started from a frame that came after the correction.
    trace = w.trace()
    last_old = max(i for i, m in enumerate(trace) if m.get("type") == "computer.commands"
                   and m["data"]["cmds"][0]["line"] == INSERT_CHART)
    first_new = min(i for i, m in enumerate(trace) if m.get("type") == "computer.commands"
                    and m["data"]["cmds"][0]["line"] == LEGEND_RIGHT)
    assert any(m.get("type") == "media.frame.meta" for m in trace[last_old:first_new])


@posix
def test_a_step_sent_but_not_acknowledged_is_asked_about_before_it_repeats(bridge, tmp_path):
    # Slow pace: the client waits about a second before each click, so the
    # correction lands while the click is queued and never acknowledged.
    model = ChartModel(original=[INSERT_CHART, 'done "Chart"'], changed=[INSERT_CHART, LEGEND_RIGHT, 'done "Chart ready"'])
    model.second.set()
    with model:
        w = bridge.start(client=fake_client(bridge, tmp_path), base_url=model.url, key_for=model.url, task=GOAL,
                         pace="slow", **APP)
        assert w.wait_kind("step")["text"] == INSERT_CHART
        w.send("correct", id="c1", text=CHANGE)
        applied = w.wait_for(lambda e: e["kind"] == "correction" and e["state"] == "applied")
        assert applied["uncertain"] == [INSERT_CHART] and applied["done"] == []
        # The changed plan repeats it: the person is asked, in the review window.
        asked = w.wait_kind("review")
        assert INSERT_CHART in asked["text"] and "may already have run before you changed the task" in asked["text"]
        w.send("review", id=asked["id"], approve=False)
        model.release.set()
        w.finish()
    changed = model.plan_texts("changed")
    assert "may or may not have taken effect" in changed[0] and INSERT_CHART in changed[0]
    # Declined: the chart button was never pressed again.
    assert w.commands().count(INSERT_CHART) == 1
    assert not any(r["ok"] for r in w.results() if r["cmd_id"] == w.trace("to_client", "computer.commands")[0]["data"]["cmds"][0]["cmd_id"])


@posix
def test_stop_while_a_change_is_under_way_ends_the_task(bridge, tmp_path):
    model = ChartModel(original=[INSERT_CHART, LEGEND_LEFT], changed=[LEGEND_RIGHT, 'done "Chart ready"'])
    with model:
        w = bridge.start(client=fake_client(bridge, tmp_path), base_url=model.url, key_for=model.url, task=GOAL, **APP)
        assert model.second.wait(30)
        w.send("correct", id="c1", text=CHANGE)
        w.send("stop")
        model.release.set()
        assert w.finish(timeout=15) == 0
    assert w.kinds()[-1] == "stopped" and "done" not in w.kinds()
    assert LEGEND_LEFT not in w.commands()


def test_a_dry_run_correction_with_the_demo_model(bridge):
    # The offline demo runs in Dry run: a change before it starts is refused, plainly.
    w = bridge.start(task="Show a simulated example", control=[{"op": "correct", "id": "c0", "text": "Use the left one"}])
    assert w.finish() == 0
    refused = changes(w, "refused")
    assert refused and refused[0]["text"] == "The task has not started yet. Try again in a moment."


# ------------------------------------------------------------ the record and its rules
@pytest.fixture
def ctx(monkeypatch):
    emitted, sent = [], []
    monkeypatch.setattr(events, "report", lambda kind, text="", **a: emitted.append(dict(kind=kind, text=text, **a)))
    c = TaskContext(dict(desktop=True, mode="background", vendor="openai", task=GOAL), None)
    c.emitted, c.sent = emitted, sent
    c.send_to_brain = lambda kind, data=None: sent.append(("brain", kind, data))
    c.send_to_client = lambda kind, data=None: sent.append(("client", kind, data))
    correction.start(c)
    return c


def started(c, tid=1):
    correction.updated(c, {"type": "task.updated", "data": {"task_id": tid, "title": GOAL, "state": "active"}})


def sent(c, *pairs):
    return correction.lines(c, {"type": "computer.commands",
                                "data": {"cmds": [{"cmd_id": i, "line": line} for i, line in pairs]}})


def acked(c, *results):
    return correction.results(c, {"type": "computer.command.results", "data": {"results": list(results)}})


def test_a_late_result_of_a_superseded_plan_is_dropped_by_id(ctx):
    async def go():
        started(ctx)
        sent(ctx, ("c_1", INSERT_CHART))
        assert acked(ctx, {"cmd_id": "c_1", "ok": True}) is None   # in time: passes on
        sent(ctx, ("c_2", LEGEND_LEFT))
        correction.correct(ctx, {"op": "correct", "id": "t1", "text": CHANGE})
        # The client's late answer for c_2 never reaches the brain; one for the live plan does.
        assert acked(ctx, {"cmd_id": "c_2", "ok": True}) is hooks.DROP
        out = acked(ctx, {"cmd_id": "c_2", "ok": True}, {"cmd_id": "c_9", "ok": True})
        assert out["data"]["results"] == [{"cmd_id": "c_9", "ok": True}]
        s = correction._state(ctx)
        assert s["done"] == [INSERT_CHART, LEGEND_LEFT] and s["uncertain"] == []
        assert ("completed", LEGEND_LEFT) in [(e["kind"], e["text"]) for e in ctx.emitted]
        for task in asyncio.all_tasks() - {asyncio.current_task()}:
            task.cancel()
    asyncio.run(go())


def test_the_freeze_comes_first_and_the_old_plan_never_reaches_the_app(ctx):
    async def go():
        started(ctx)
        sent(ctx, ("c_1", INSERT_CHART))
        correction.correct(ctx, {"op": "correct", "id": "t1", "text": CHANGE})
        # Synchronously, in order: the client drops its queue, the UI hears, the brain stops the plan.
        assert ctx.sent[:2] == [("client", "computer.label.updated", {"label": "Paused"}),
                                ("brain", "task.dismiss", {"task_id": 1})]
        assert [(e["kind"], e["state"]) for e in ctx.emitted] == [("correction", "held")]
        assert sent(ctx, ("c_2", LEGEND_LEFT), ("c_3", 'say "Placing it"')) is hooks.DROP
        # The old task's end is never shown to the client.
        assert correction.updated(ctx, {"type": "task.updated", "data": {"task_id": 1, "title": GOAL,
                                                                          "state": "stopped"}}) is hooks.DROP
        correction.ACK_WAIT_S, wait = 0.05, correction.ACK_WAIT_S
        try:
            ctx.hub = None  # no brain session: with an uncertain step it must not go on
            await asyncio.sleep(0.2)
        finally:
            correction.ACK_WAIT_S = wait
        s = correction._state(ctx)
        assert s["uncertain"] == [INSERT_CHART] and s["not_started"] == [LEGEND_LEFT]
        assert ctx.stopping and ("brain", "input.text.append") not in [x[:2] for x in ctx.sent]
        assert changes_of(ctx, "refused")
    asyncio.run(go())


def changes_of(c, state):
    return [e for e in c.emitted if e["kind"] == "correction" and e["state"] == state]


class FakeSession:
    owner = True

    def __init__(self):
        self.recheck = []

    def expect_recheck(self, lines):
        self.recheck.append(list(lines))


class FakeHub:
    def __init__(self):
        self.sessions = {FakeSession()}


def test_uncertain_steps_are_rechecked_and_the_request_keeps_goal_and_changes_together(ctx):
    async def go():
        ctx.hub = FakeHub()
        started(ctx)
        sent(ctx, ("c_1", INSERT_CHART))
        acked(ctx, {"cmd_id": "c_1", "ok": True})
        sent(ctx, ("c_2", 'type "Sales"'), ("c_3", LEGEND_LEFT))
        acked(ctx, {"cmd_id": "c_3", "ok": False, "error": "stale_target: the screen changed"})
        correction.ACK_WAIT_S, wait = 0.05, correction.ACK_WAIT_S
        try:
            correction.correct(ctx, {"op": "correct", "id": "t1", "text": CHANGE})
            correction.correct(ctx, {"op": "correct", "id": "t2", "text": "Make it blue"})  # merged
            await asyncio.sleep(0.2)
        finally:
            correction.ACK_WAIT_S = wait
        session = next(iter(ctx.hub.sessions))
        assert session.recheck == [['type "Sales"']]
        request = [d["text"] for where, kind, d in ctx.sent if kind == "input.text.append"]
        assert len(request) == 1
        text = request[0]
        assert text.startswith(GOAL) and "1. " + CHANGE in text and "2. Make it blue" in text
        assert "- " + INSERT_CHART in text and '- type "Sales"' in text and "- " + LEGEND_LEFT in text
        # A third change before the changed task starts waits; the started task reports to both.
        correction.correct(ctx, {"op": "correct", "id": "t3", "text": "Bigger"})
        assert changes_of(ctx, "refused")[-1]["id"] == "t3"
        correction.updated(ctx, {"type": "task.updated", "data": {"task_id": 2, "title": text, "state": "active"}})
        applied = changes_of(ctx, "applied")
        assert [a["id"] for a in applied] == ["t1", "t2"]
        assert applied[0]["done"] == [INSERT_CHART] and applied[0]["uncertain"] == ['type "Sales"']
        assert applied[0]["not_started"] == [LEGEND_LEFT]
        assert question._state(ctx)["current"] == 2  # a question of the changed plan keeps the task open
        assert sent(ctx, ("c_4", LEGEND_RIGHT)) is None  # the changed plan's steps flow again
        for task in asyncio.all_tasks() - {asyncio.current_task()}:
            task.cancel()
    asyncio.run(go())


def test_more_than_five_changes_are_taken(ctx):
    started(ctx)
    correction._state(ctx)["texts"] = ["x"] * 9

    async def change():
        correction.correct(ctx, {"op": "correct", "id": "t", "text": "and one more"})
        for task in asyncio.all_tasks() - {asyncio.current_task()}:
            task.cancel()
    asyncio.run(change())
    assert changes_of(ctx, "refused") == [] and changes_of(ctx, "held")[0]["id"] == "t"


@pytest.mark.parametrize("msg,setup,why", [
    ({"id": "t", "text": "  "}, None, "Type the change first."),
    ({"id": "t", "text": "x", "mode": "dry-run"}, None, "A change can only be text."),
    ({"id": "t", "text": "x", "app": "calc"}, None, "A change can only be text."),
    ({"id": "t", "text": "x"}, "not started", "The task has not started yet."),
    ({"id": "t", "text": "x"}, "ended", "The task already ended."),
    ({"id": "t", "text": "x"}, "question", "Jump Master is waiting for your answer."),
])
def test_refusals_say_why(ctx, msg, setup, why):
    if setup != "not started":
        started(ctx)
    s = correction._state(ctx)
    if setup == "ended":
        correction.updated(ctx, {"type": "task.updated", "data": {"task_id": 1, "title": GOAL, "state": "done"}})
    elif setup == "question":
        question._state(ctx)["waiting"] = True
    correction.correct(ctx, dict(msg, op="correct"))
    refused = changes_of(ctx, "refused")
    assert refused and refused[0]["text"].startswith(why) and refused[0]["id"] == "t"
    assert not s["frozen"] and ctx.sent == []


def test_no_id_is_ignored_and_other_modes_refuse(ctx, monkeypatch):
    started(ctx)
    correction.correct(ctx, {"op": "correct", "text": "x"})
    correction.correct(ctx, {"op": "correct", "id": "x" * 65, "text": "x"})
    assert ctx.emitted == [] and ctx.sent == []
    assert not correction._enabled(TaskContext(dict(desktop=True, mode="background", vendor="controls", task="x"), None))
    # Guide and Drive take a change like the other modes (Guide neither stops nor asks again).
    for mode in ("guide", "drive", "dry-run"):
        assert correction._enabled(TaskContext(dict(desktop=True, mode=mode, vendor="openai", task="x"), None))
    # Tasks that plan their own lines (a step from Guide, a routine, a video search) take no change.
    for field in ("guide_act", "routine", "video_search"):
        c = TaskContext({"desktop": True, "mode": "background", "vendor": "openai", "task": "x", field: {}}, None)
        assert not correction._enabled(c)
    assert correction._enabled(TaskContext(dict(desktop=True, mode="background", vendor="openai", task="x"), None))


def test_what_counts_as_done_uncertain_and_not_started():
    s = correction._state(TaskContext(dict(task="x"), None))
    s["sent"] = {"a": "click 1 1", "b": "click 2 2", "c": "click 3 3", "d": "click 4 4"}
    for r in ({"cmd_id": "a", "ok": True}, {"cmd_id": "b", "ok": False, "error": "bad_command: interrupted by the user"},
              {"cmd_id": "c", "ok": False, "error": "timeout waiting for the app"}, {"cmd_id": "z", "ok": True}):
        correction._settle(s, r)
    assert s["done"] == ["click 1 1"] and s["not_started"] == ["click 2 2"] and s["uncertain"] == ["click 3 3"]
    assert s["sent"] == {"d": "click 4 4"}


def test_the_request_is_text_with_no_risk_words():
    text = correction.follow_up("Draft a note", ["Make it shorter"], ["click 1 1"], ["click 2 2"], ["click 3 3"])
    from freefall.decide.local import risky
    assert not risky(text)
    assert "and do not send it" in correction.follow_up("a " * 3000 + "and do not send it", ["Shorter"], [], [], [])   # the whole task
    assert correction.clean(" a\n b\x00 ") == "a b"
    assert correction.clean(None) is None and correction.clean("") is None


def test_long_change_is_refused_whole_and_the_task_goes_on(ctx):
    started(ctx)
    edge = "x" * 499 + "\U0001F680"
    assert correction.clean(edge) == edge
    assert correction.clean(edge + "!") is None
    correction.correct(ctx, {"op": "correct", "id": "t", "text": edge + " do not click"})
    assert not ctx.stopping and not ctx.sent
    assert not correction._state(ctx)["texts"] and not changes_of(ctx, "held")
    assert "500" in changes_of(ctx, "refused")[0]["text"]
