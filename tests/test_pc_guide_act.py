"""A Guide follow-up on the PC (#9, pc/freefall_pc/features/guide_act.py) through
a real brain session: the planner's lines go through the parser, the gate and
a synthetic Background client. No model request is made, at most one press is
sent, and the result is read again from a fresh table.

The issue's verification: point at a checkbox, ask to enable it, approve once;
again after it was enabled by hand, after the window moved and after the app
was replaced. No unintended or duplicate toggles."""

import asyncio
import sys
from pathlib import Path

import pytest

from freefall.providers.fake import FakeProvider
from test_routines import app

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
try:
    from freefall_pc import model_calls
    from freefall_pc.features import guide_act
finally:
    sys.path.pop(0)

REGION = [100.0, 80.0, 640.0, 480.0]
DARK = dict(n=3, role="checkbox", title="Dark mode", id="DarkMode", value="off", x=20, y=30, w=60, h=16)
OTHER = dict(n=4, role="checkbox", title="Compact", value="off", x=20, y=60, w=60, h=16)


def spec(**over):
    s = dict(role="checkbox", name="Dark mode", automation_id="DarkMode", want="on", state="off",
             rect=[20, 30, 60, 16], frame=[128, 96], region=REGION)
    s.update(over)
    return s


class Activity:
    def __init__(self):
        self.frames = {1: dict(region=list(REGION))}


class Ctx:
    def __init__(self, s):
        self.request = dict(mode="background", app="FixtureApp", vendor="openai", task=guide_act.act_text(s),
                            guide_act=s)
        self.state = {}
        self.stopping = False
        self.activity = Activity()
        self.events = []

    def emit(self, kind, text="", **attrs):
        self.events.append(dict(kind=kind, text=text, **attrs))

    def stop(self):
        self.stopping = True


class Frames:
    """Feeds each table to the brain and to the worker's controller, as the worker sees both."""

    def __init__(self, client, controller):
        self.client, self.controller = client, controller

    def show(self, *elements):
        self.client.frame(*elements)
        seq = self.client.session.ring.seq
        self.controller.table_message(dict(table=f"table{seq}", frame_seq=seq, frame=[128, 96],
                                           elements=list(elements)))


def run(tmp_path, monkeypatch, s, first, after=None, answer=None):
    """One Guide follow-up task. Returns (lines sent to the client, worker events, model requests)."""
    ctx = Ctx(s)
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *_: pytest.fail("planner only"))
    guide_act.start(ctx)
    controller = ctx.state["guide_act"]["controller"]
    calls = ctx.state["model_calls"]
    model = FakeProvider(script=['press #4\ndone "guessed"\n'])

    async def go():
        async with app(tmp_path, monkeypatch, mode="background") as client:
            from freefall.server import session as brain_session
            monkeypatch.setattr(brain_session, "get_provider", lambda *_: model_calls.Metered(model, calls))
            frames = Frames(client, controller)
            frames.show(*first)
            def arm():
                if after is not None:
                    client.after = lambda c: frames.show(*after) and None
            if answer is None:
                arm()
            done = await client.ask(ctx.request["task"])
            if answer is not None:
                # The question (features/question.py asks the person); then the follow-up.
                assert done["state"] == "done" and controller.phase == "asking"
                arm()
                await client.ask(f"{ctx.request['task']}\n\nYou asked: which?\nMy answer: {answer}\n\nContinue.")
            for cmd in client.commands:
                # The worker's wire guard sees every command first.
                event = {"type": "computer.commands", "data": {"cmds": [cmd]}}
                assert guide_act.one_press(ctx, event) is None, cmd
            return client.lines

    lines = asyncio.run(go())
    return lines, ctx.events, model.calls, ctx


def outcome(events):
    [ev] = [e for e in events if e["kind"] == "guide_act"]
    return ev


def presses(lines):
    return [line for line in lines if line.startswith("press")]


def test_enabling_a_checkbox_presses_once_and_confirms_on_a_fresh_screen(tmp_path, monkeypatch):
    lines, events, asked, _ = run(tmp_path, monkeypatch, spec(), [DARK, OTHER], after=[dict(DARK, value="on"), OTHER])
    assert presses(lines) == ["press #3"]
    ev = outcome(events)
    assert ev["outcome"] == "done" and ev["verified"] is True and ev["text"] == "Dark mode is on now."
    assert asked == []  # the model was never asked


def test_enabled_by_hand_reports_it_and_presses_nothing(tmp_path, monkeypatch):
    lines, events, asked, _ = run(tmp_path, monkeypatch, spec(), [dict(DARK, value="on"), OTHER])
    assert presses(lines) == []
    ev = outcome(events)
    assert ev["outcome"] == "already" and ev["text"] == "Dark mode is already on. Nothing was changed."
    assert asked == []


def test_a_moved_window_presses_nothing(tmp_path, monkeypatch):
    lines, events, _, _ = run(tmp_path, monkeypatch, spec(region=[300.0, 80.0, 640.0, 480.0]), [DARK, OTHER])
    assert presses(lines) == [] and outcome(events)["outcome"] == "moved"


def test_a_resized_window_presses_nothing(tmp_path, monkeypatch):
    lines, events, _, _ = run(tmp_path, monkeypatch, spec(frame=[160, 96]), [DARK, OTHER])
    assert presses(lines) == [] and outcome(events)["outcome"] == "moved"


def test_a_replaced_app_without_that_control_presses_nothing(tmp_path, monkeypatch):
    # The new instance shows a different control at the same place.
    lines, events, _, _ = run(tmp_path, monkeypatch, spec(), [dict(DARK, id="Theme"), OTHER])
    assert presses(lines) == [] and outcome(events)["outcome"] == "missing"


def test_a_toggle_the_app_did_not_take_is_never_pressed_again(tmp_path, monkeypatch):
    lines, events, _, _ = run(tmp_path, monkeypatch, spec(), [DARK, OTHER], after=[DARK, OTHER])
    assert presses(lines) == ["press #3"]
    ev = outcome(events)
    assert ev["outcome"] == "unconfirmed" and ev["verified"] is False


def test_turning_off(tmp_path, monkeypatch):
    s = spec(want="off", state="on")
    lines, events, _, _ = run(tmp_path, monkeypatch, s, [dict(DARK, value="on")], after=[DARK])
    assert presses(lines) == ["press #3"] and outcome(events)["verified"] is True


def test_an_unknown_state_is_never_toggled_blindly(tmp_path, monkeypatch):
    unread = {k: v for k, v in DARK.items() if k != "value"}
    lines, events, _, _ = run(tmp_path, monkeypatch, spec(), [unread])
    assert presses(lines) == [] and outcome(events)["outcome"] == "unknown"


def test_two_identical_controls_away_from_the_pointer_ask_which_one(tmp_path, monkeypatch):
    a = dict(DARK, n=5, y=50)
    b = dict(DARK, n=6, y=70)
    lines, events, _, ctx = run(tmp_path, monkeypatch, spec(), [a, b], after=[a, dict(b, value="on")], answer="the second one")
    assert lines[0].startswith('say "I see 2 controls called Dark mode')
    assert presses(lines) == ["press #6"]
    assert outcome(events)["verified"] is True


def test_the_one_at_the_pointed_place_wins_without_a_question(tmp_path, monkeypatch):
    twin = dict(DARK, n=7, y=70)
    lines, _, _, _ = run(tmp_path, monkeypatch, spec(), [DARK, twin], after=[dict(DARK, value="on"), twin])
    assert presses(lines) == ["press #3"]


def test_the_wire_guard_drops_anything_but_the_one_chosen_press(monkeypatch):
    from freefall.server import session as brain_session
    # start() wraps the brain's model factory in this process: put it back afterwards.
    monkeypatch.setattr(brain_session, "get_provider", brain_session.get_provider)
    s = spec()
    ctx = Ctx(s)
    guide_act.start(ctx)
    controller = ctx.state["guide_act"]["controller"]
    controller.pressed = ("table1", 3, [20, 30, 60, 16])
    other = {"type": "computer.commands", "data": {"cmds": [{"line": "press #4", "element": {"table": "table1", "n": 4}}]}}
    assert guide_act.one_press(ctx, other) is guide_act.hooks.DROP and ctx.stopping
    ctx = Ctx(s)
    guide_act.start(ctx)
    ctx.state["guide_act"]["controller"].pressed = ("table1", 3, [20, 30, 60, 16])
    once = {"type": "computer.commands", "data": {"cmds": [{"line": "press #3", "element": {"table": "table1", "n": 3}}]}}
    assert guide_act.one_press(ctx, once) is None
    assert guide_act.one_press(ctx, once) is guide_act.hooks.DROP and ctx.stopping
    ctx = Ctx(s)
    guide_act.start(ctx)
    typed = {"type": "computer.commands", "data": {"cmds": [{"line": 'type "x"'}]}}
    assert guide_act.one_press(ctx, typed) is guide_act.hooks.DROP and ctx.stopping


def test_no_model_request_is_ever_sent_for_a_step(monkeypatch):
    from freefall.server import session as brain_session
    monkeypatch.setattr(brain_session, "get_provider", brain_session.get_provider)
    ctx = Ctx(spec())
    guide_act.start(ctx)
    assert ctx.state["model_calls"].check()

    async def ask():
        async for _ in model_calls.Metered(FakeProvider(script=["press #3\n"]), ctx.state["model_calls"]).request([]):
            pass
    with pytest.raises(model_calls.LimitReached):
        asyncio.run(ask())


def test_choice():
    assert guide_act.choice("2", 2) == 2
    assert guide_act.choice("the first one", 3) == 1
    assert guide_act.choice("lower", 2) == 2
    assert guide_act.choice("1 or 2", 2) is None
    assert guide_act.choice("4", 3) is None
    assert guide_act.choice("", 2) is None
