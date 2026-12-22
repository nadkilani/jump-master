"""The 0.4.0 worker features: single-use review (issue 1), pause on takeover
(issue 2), no summary after a stale step (issue 6) and the Drive cursor (which
replaced the issue 10 gesture preview). The hooks are called directly with a stand-in brain session; the
native side is tested in clients/core (session.rs) and on Windows by
pc/review_test.py (verify.ps1 -Fixture)."""
import asyncio
import json
import re
from pathlib import Path

import pytest

from freefall_pc import events, hooks
from freefall_pc.activity import Activity
from freefall_pc.context import TaskContext

hooks.load_features()  # into the real registry, before any test swaps it

from freefall_pc.features import pause, review  # noqa: E402

DESKTOP = dict(task="Click Send", vendor="controls", model="controls", desktop=True, mode="background",
               app="freefall-fixture", identity="1-2", approved=True)
REGION = [110.0, 120.0, 440.0, 200.0]


class Session:
    """The brain's session for one confirmation (freefall.server.session.Session)."""
    def __init__(self, key, owner=True):
        self.owner, self.pending, self.resolved = owner, {key: object()}, []

    def resolve(self, key, value):
        self.resolved.append((key, value))


class Hub:
    def __init__(self, *sessions):
        self.sessions = set(sessions)


class Frames:
    frames = {7: {"seq": 7, "region": REGION}}


@pytest.fixture
def emitted(monkeypatch):
    out = []
    monkeypatch.setattr(events, "report", lambda kind, text="", **attrs: out.append(dict(kind=kind, text=text, **attrs)))
    return out


def make_ctx(req=DESKTOP, owner=True):
    ctx = TaskContext(req, None)
    ctx.hub = Hub(Session("k1", owner))
    ctx.activity = Frames()
    return ctx


def confirm(cmd_id="c1"):
    return {"type": "confirm.request", "data": {"confirm_id": "k1", "cmd_id": cmd_id, "summary": "press #2 (button \"Send\")"}}


def table(seq=7, elements=None):
    data = {"table": "t1", "frame_seq": seq, "frame": [400, 200]}
    if elements is not None:
        data["elements"] = elements
    return {"type": "ax.elements", "data": data}


async def answer_when_asked(ctx, emitted, decide, fields=None):
    """Run the review hook; send a fresh table, then answer the challenge with `decide(id)`."""
    task = asyncio.ensure_future(review.review(ctx, confirm()))
    await asyncio.sleep(0)
    review.observe(ctx, table(elements=fields or []))
    for _ in range(100):
        asked = [e for e in emitted if e["kind"] == "review"]
        if asked:
            break
        await asyncio.sleep(0.01)
    decide(asked[0]["id"])
    return await task


def test_an_approved_step_is_bound_to_the_reviewed_screen(emitted):
    ctx = make_ctx()
    fields = [{"n": 1, "role": "field", "value": "recipient@example.test"},
              {"n": 2, "role": "field", "value": "hunter2", "secure": True}]

    async def go():
        result = await answer_when_asked(ctx, emitted, lambda token: review.reply({"id": token, "approve": True}), fields)
        assert result is hooks.DROP  # the client never sees the confirmation
        asked = next(e for e in emitted if e["kind"] == "review")
        assert asked["region"] == REGION
        assert "recipient@example.test" in asked["text"] and "hunter2" not in asked["text"]
        assert [e["kind"] for e in emitted][-1] == "dismiss"
        (session,) = ctx.hub.sessions
        assert session.resolved == [("k1", True)]
        # The approved command goes out alone, with the screen it was reviewed on, once.
        cmds = {"type": "computer.commands", "data": {"cmds": [{"cmd_id": "c1", "line": "press #2"}]}}
        bound = review.bind(ctx, cmds)
        assert bound["data"]["cmds"][0]["reviewed_seq"] == 7
        assert review.bind(ctx, {"type": "computer.commands", "data": {"cmds": [{"cmd_id": "c2", "line": "press #3"}]}}) is None
    asyncio.run(go())
    assert not ctx.stopping


@pytest.mark.parametrize("decision", ["decline", "wrong id", "not a bool", "repeat"])
def test_anything_but_one_yes_declines(emitted, decision, monkeypatch):
    monkeypatch.setattr(review, "ANSWER_S", 0.3)
    ctx = make_ctx()

    def decide(token):
        if decision == "decline":
            review.reply({"id": token, "approve": False})
            review.reply({"id": token, "approve": True})  # a repeated answer is ignored
        elif decision == "wrong id":
            review.reply({"id": "wrong", "approve": True})
        elif decision == "not a bool":
            review.reply({"id": token, "approve": "true"})
        else:
            review.reply({"id": token, "approve": False})
            review.answer(ctx, {"op": "review", "id": token, "approve": True})

    async def go():
        assert await answer_when_asked(ctx, emitted, decide) is hooks.DROP
    asyncio.run(go())
    (session,) = ctx.hub.sessions
    assert session.resolved == [("k1", False)]
    assert any(e["kind"] == "error" and "declined" in e["text"] for e in emitted)
    assert review._pending == {}


def test_no_fresh_screen_declines_without_asking(emitted, monkeypatch):
    monkeypatch.setattr(review, "FRESH_S", 0.05)
    ctx = make_ctx()
    assert asyncio.run(review.review(ctx, confirm())) is hooks.DROP
    (session,) = ctx.hub.sessions
    assert session.resolved == [("k1", False)]
    assert not any(e["kind"] == "review" for e in emitted)


def test_a_changed_batch_after_approval_stops_the_task(emitted):
    ctx = make_ctx()
    review._state(ctx)["reviewed"]["c1"] = 7
    batch = {"type": "computer.commands", "data": {"cmds": [{"cmd_id": "c1", "line": "press #2"},
                                                            {"cmd_id": "c2", "line": "press #3"}]}}
    assert review.bind(ctx, batch) is hooks.DROP
    assert ctx.stopping


def test_review_needs_the_desktop_in_background_and_an_owner_session(emitted):
    for req in (DESKTOP | {"desktop": False}, DESKTOP | {"mode": "guide"}):
        assert asyncio.run(review.review(make_ctx(req), confirm())) is None  # the client declines it
    ctx = make_ctx(owner=False)
    assert asyncio.run(review.review(ctx, confirm())) is hooks.DROP
    assert ctx.stopping


def test_takeover_pauses_and_escape_stops(emitted):
    ctx = make_ctx()
    pause.remember(ctx, {"type": "computer.commands", "data": {"cmds": [
        {"cmd_id": "a", "line": 'type #1 "hello"'}, {"cmd_id": "b", "line": "wait 100"},
        {"cmd_id": "c", "line": "press #2"}]}})
    pause.acknowledged(ctx, {"type": "computer.command.results", "data": {"results": [
        {"cmd_id": "a", "ok": True}, {"cmd_id": "b", "ok": True}, {"cmd_id": "c", "ok": False}]}})
    pause.taken_over(ctx, {"type": "computer.input.nack", "data": {"scope": "user-input", "cmd_ids": []}})
    pause.taken_over(ctx, {"type": "computer.input.nack", "data": {"scope": "escape", "cmd_ids": []}})
    assert [(e["kind"], e["text"]) for e in emitted] == [("completed", 'type #1 "hello"'), ("paused", ""), ("stopped", "")]


def test_in_drive_the_persons_input_takes_over_and_the_task_goes_on(emitted):
    ctx = make_ctx(dict(DESKTOP, mode="drive"))
    pause.taken_over(ctx, {"type": "computer.input.nack", "data": {"scope": "user-input", "cmd_ids": ["a"]}})
    assert emitted == [], "the app stops the worker on paused; in Drive the session goes on"
    pause.taken_over(ctx, {"type": "computer.input.nack", "data": {"scope": "escape", "cmd_ids": []}})
    assert [e["kind"] for e in emitted] == ["stopped"]


def test_no_summary_after_a_stale_step(emitted):
    class Ws:
        request = None

        async def close(self):
            pass

        async def send(self, msg):
            pass
    ctx = make_ctx()
    activity = Activity(Ws(), ctx)
    done = {"type": "task.updated", "data": {"task_id": 1, "state": "done", "notes": ["Sent"]}}
    activity.project(done)
    assert [e["kind"] for e in emitted] == ["summary"]
    activity.observe_client({"type": "computer.command.results", "data": {"results": [
        {"cmd_id": "c1", "ok": False, "error": "stale_target"}]}})
    activity.project(json.loads(json.dumps(done)))
    assert [e["kind"] for e in emitted] == ["summary"]


def test_a_summary_once_the_model_has_looked_again_past_a_stale_step(emitted):
    """Seen with a real model at desks: a press named a table the loading page had already
    replaced, was refused, and the model went on from the new picture to its answer. The
    answer is the summary; it was dropped. It is still dropped when done came in the same
    turn as the refused step: then nothing was looked at in between."""
    class Ws:
        request = None

        async def close(self):
            pass

        async def send(self, msg):
            pass

    def turn(frame, *lines):
        return {"type": "computer.commands", "data": {"cmds": [
            {"cmd_id": cmd_id, "line": line, "seq": frame, "frame_seq": frame} for cmd_id, line in lines]}}

    def stale(cmd_id):
        return {"type": "computer.command.results", "data": {"results": [{"cmd_id": cmd_id, "ok": False, "error": "stale_target"}]}}
    done = {"type": "task.updated", "data": {"task_id": 1, "state": "done", "notes": ["Capital: Tokyo"]}}

    def pictures(activity, *numbers):
        for n in numbers:
            activity.observe_client({"type": "media.frame.meta", "data": {"seq": n, "width": 1280, "height": 800, "scale": 1.0}})

    activity = Activity(Ws(), make_ctx())
    pictures(activity, 5, 6, 7)
    activity.project(turn(5, ("c1", "press #74")))
    activity.observe_client(stale("c1"))
    activity.project(turn(9, ("c2", 'type #3 "Tokyo"'), ("c3", "press #4")))
    activity.project(turn(14, ("c4", 'done "Capital: Tokyo"')))
    activity.project(json.loads(json.dumps(done)))
    assert [e["text"] for e in emitted if e["kind"] == "summary"] == ["Capital: Tokyo"]

    # Steps written from a picture taken before the refusal are not a new look.
    emitted.clear()
    activity = Activity(Ws(), make_ctx())
    pictures(activity, 5, 6, 7)
    activity.project(turn(5, ("c1", "press #74")))
    activity.observe_client(stale("c1"))
    activity.project(turn(7, ("c2", 'done "Sent"')))
    activity.project(json.loads(json.dumps(done)))
    assert [e for e in emitted if e["kind"] == "summary"] == []

    emitted.clear()
    activity = Activity(Ws(), make_ctx())
    activity.project(turn(5, ("c1", "click 10 10"), ("c2", 'done "Sent"')))
    activity.observe_client(stale("c1"))
    activity.project(json.loads(json.dumps(done)))
    assert [e for e in emitted if e["kind"] == "summary"] == [], "done in the turn of the refused step"

    # A step refused in the last turn, after an earlier one the model got past.
    emitted.clear()
    activity = Activity(Ws(), make_ctx())
    activity.project(turn(5, ("c1", "press #74")))
    activity.observe_client(stale("c1"))
    activity.project(turn(9, ("c2", "press #3"), ("c3", 'done "Sent"')))
    activity.observe_client(stale("c2"))
    activity.project(json.loads(json.dumps(done)))
    assert [e for e in emitted if e["kind"] == "summary"] == []


class Socket:
    request = close = None

    def __init__(self):
        self.sent = []

    async def send(self, msg):
        self.sent.append(msg)


@pytest.mark.parametrize("mode, shown", [("drive", True), ("background", False), ("dry-run", False)])
def test_drive_shows_the_cursor_just_before_each_pointer_step(emitted, mode, shown):
    """Drive moves the real pointer: the UI is told where, in physical pixels, before the client gets the step."""
    ws = Socket()
    activity = Activity(ws, make_ctx(DESKTOP | {"mode": mode}))
    activity.frames = {7: {"seq": 7, "width": 880, "height": 400, "region": REGION},
                       8: {"seq": 8, "width": 1920, "height": 1080, "scale": 1.0, "display": 1}}
    cmds = {"type": "computer.commands", "data": {"cmds": [
        {"cmd_id": "1", "line": "click 10 10", "frame_seq": 7, "target": {"x": 439, "y": 199}},
        {"cmd_id": "2", "line": 'type "x"', "frame_seq": 7},
        {"cmd_id": "3", "line": "drag 1 2 3 4", "frame_seq": 8, "target": {"x": 100, "y": 50}},
        {"cmd_id": "4", "line": "move 5 5", "frame_seq": 99, "target": {"x": 1, "y": 1}}]}}

    asyncio.run(activity.send(json.dumps(cmds)))
    cursors = [e for e in emitted if e["kind"] == "cursor"]
    if not shown:
        assert cursors == []
        return
    # Frame 7 is 880x400 px over a 440x200 region at (110, 120): pixel 439 maps to 110 + 439.5 / 2.
    assert [(c["x"], c["y"], c["state"]) for c in cursors] == [(330, 220, "click"), (100, 50, "drag")]
    assert len(ws.sent) == 1


@pytest.mark.parametrize("cleared", [True, False])
def test_toolbar_checks_all_targets_before_delivery(emitted, cleared):
    from freefall_pc.features.toolbar import ready

    async def run():
        ctx = make_ctx(DESKTOP | {"mode": "drive", "avoid_toolbar": True})
        ws = Socket()
        activity = Activity(ws, ctx)
        for seq in range(1, 181):
            activity.observe_client({"type": "media.frame.meta", "data": {
                "seq": seq, "width": 440, "height": 200, "region": [-500, 25, 440, 200]}})
        commands = [{"cmd_id": str(x), "line": "click 1 2", "frame_seq": 1,
                     "target": {"x": x, "y": 10}} for x in (20, 100)]
        commands[0]["line"] = "RightClick 20 10"
        commands[1]["line"] = "Drag 100 10 220 50"
        msg = json.dumps({"type": "computer.commands", "data": {"cmds": commands}})
        send = asyncio.create_task(activity.send(msg))
        await asyncio.sleep(0)
        ticket = next(e for e in emitted if e["kind"] == "toolbar_check")
        assert ticket["points"] == [(-480, 36), (-400, 36), (-280, 76)]
        ready(ctx, {"id": "old", "clear": True})
        assert not ws.sent
        ready(ctx, {"id": ticket["id"], "clear": cleared})
        await send
        # A bar that could not move does not end the task: the commands go.
        assert ws.sent == [msg]
        assert ctx.stopping is False
        assert not ctx.state["toolbar"]

    asyncio.run(run())


# ---- Every path through the review fails closed, and the review is shown even
# when it cannot sit beside the app (issue 1, the gaps after 0.4.0).

class FramesElsewhere:
    """The reviewed table's frame: on display 2, or with no region (minimized)."""
    def __init__(self, frame):
        self.frames = {7: frame}


@pytest.mark.parametrize("frame", [{"seq": 7, "display": 2, "region": REGION}, {"seq": 7}, None])
def test_a_review_that_cannot_sit_beside_the_app_is_still_shown(emitted, frame):
    ctx = make_ctx()
    ctx.activity = FramesElsewhere(frame) if frame is not None else FramesElsewhere(None)

    async def go():
        result = await answer_when_asked(ctx, emitted, lambda token: review.reply({"id": token, "approve": True}))
        assert result is hooks.DROP
    asyncio.run(go())
    asked = next(e for e in emitted if e["kind"] == "review")
    assert asked["region"] is None  # the UI shows it by its own window instead
    (session,) = ctx.hub.sessions
    assert session.resolved == [("k1", True)]
    # Same rules as beside the app: bound to the reviewed screen, used once.
    bound = review.bind(ctx, {"type": "computer.commands", "data": {"cmds": [{"cmd_id": "c1", "line": "press #2"}]}})
    assert bound["data"]["cmds"][0]["reviewed_seq"] == 7


def test_the_destination_is_its_own_line_and_secrets_stay_hidden(emitted):
    ctx = make_ctx()
    fields = [{"n": 1, "role": "field", "label": "Password", "value": "hunter2"},
              {"n": 2, "role": "field", "label": "PIN", "value": "4321"},
              {"n": 3, "role": "field", "label": "To", "value": "sam@example.test", "secure": True},
              {"n": 4, "role": "field", "label": "To", "value": "bob@example.test"},
              {"n": 5, "role": "field", "label": "Subject", "value": "Lunch"}]

    async def go():
        await answer_when_asked(ctx, emitted, lambda token: review.reply({"id": token, "approve": False}), fields)
    asyncio.run(go())
    asked = next(e for e in emitted if e["kind"] == "review")
    assert asked["destination"] == "To · bob@example.test"
    for secret in ("hunter2", "4321", "sam@example.test"):
        assert secret not in asked["text"] and secret not in asked["destination"]
    assert "Lunch" in asked["text"]


def test_destinations():
    assert review.destination([], 'open "mailto:sam@example.test"') == "Opens · mailto:sam@example.test"
    assert review.destination([{"role": "field", "placeholder": "File name", "value": "C:\\notes.txt"}]) == \
        "File name · C:\\notes.txt"
    assert review.destination([{"role": "field", "label": "Subject", "value": "x"}], "press #2") is None
    assert review.destination([{"role": "field", "label": "Recipient token", "value": "x"}]) is None


def test_stop_during_a_review_declines_at_once(emitted):
    ctx = make_ctx()
    review.start(ctx)

    async def go():
        task = asyncio.ensure_future(review.review(ctx, confirm()))
        await asyncio.sleep(0)
        review.observe(ctx, table(elements=[]))
        for _ in range(100):
            if any(e["kind"] == "review" for e in emitted):
                break
            await asyncio.sleep(0.01)
        ctx.stop()
        return await asyncio.wait_for(task, 1)  # not after the 45 s expiry
    assert asyncio.run(go()) is hooks.DROP
    (session,) = ctx.hub.sessions
    assert session.resolved == [("k1", False)]
    assert review._pending == {} and [e["kind"] for e in emitted][-1] in ("dismiss", "error")


def test_an_unreadable_app_declines_and_says_why(emitted, monkeypatch):
    monkeypatch.setattr(review, "FRESH_S", 0.05)
    ctx = make_ctx()
    assert asyncio.run(review.review(ctx, confirm())) is hooks.DROP
    assert [e["text"] for e in emitted if e["kind"] == "error"] == [
        "Jump Master could not read the app to show this step for review, so the step was declined."]


@pytest.mark.parametrize("change", ["no cmd_id", "too long"])
def test_a_review_that_cannot_be_bound_declines_without_asking(emitted, change):
    ctx = make_ctx()
    event = confirm(cmd_id=None if change == "no cmd_id" else "c1")
    if change == "too long":
        event["data"]["summary"] = "x" * 4001

    async def go():
        task = asyncio.ensure_future(review.review(ctx, event))
        await asyncio.sleep(0)
        review.observe(ctx, table(elements=[]))
        return await task
    assert asyncio.run(go()) is hooks.DROP
    (session,) = ctx.hub.sessions
    assert session.resolved == [("k1", False)]
    assert not any(e["kind"] == "review" for e in emitted)


def test_a_malformed_confirmation_stops_the_task(emitted):
    ctx = make_ctx()
    bad = {"type": "confirm.request", "data": {"cmd_id": "c1", "summary": "press #2"}}  # no confirm_id
    assert asyncio.run(review.review(ctx, bad)) is hooks.DROP
    assert ctx.stopping
    (session,) = ctx.hub.sessions
    assert session.resolved == []  # never approved; the brain's own wait declines it


def test_a_model_line_cannot_answer_a_review(emitted):
    # Only the UI's control op answers. A say line or a typed answer naming the
    # token is text, and a question's answer op is a different op.
    ctx = make_ctx()

    async def go():
        def decide(token):
            from freefall_pc.features import question
            question.answer(ctx, {"op": "answer", "id": token, "text": "approve"})
            review.observe(ctx, {"type": "ax.elements", "data": {"frame_seq": 7, "elements": [
                {"role": "field", "value": token}]}})
        return await answer_when_asked(ctx, emitted, decide)
    original = review.ANSWER_S
    review.ANSWER_S = 0.3
    try:
        assert asyncio.run(go()) is hooks.DROP
    finally:
        review.ANSWER_S = original
    (session,) = ctx.hub.sessions
    assert session.resolved == [("k1", False)]


# ---- Drive and Live: the review is shown instead of a silent decline, also on
# the whole desktop, where no table may come and the client cannot recheck.

WHOLE = {k: v for k, v in DESKTOP.items() if k not in ("app", "identity")} | {"whole": True}
LIVE = {"provider": "gemini-live"}


@pytest.mark.parametrize("req", [
    DESKTOP | {"mode": "drive"},
    DESKTOP | {"mode": "background", "live": LIVE, "task": ""},
    DESKTOP | {"mode": "drive", "live": LIVE, "task": ""},
    WHOLE | {"mode": "drive"},
    WHOLE | {"mode": "drive", "live": LIVE, "task": ""},
    WHOLE | {"mode": "background"},
], ids=["drive-app", "live-background", "live-drive", "drive-whole", "live-drive-whole", "background-whole"])
def test_every_acting_mode_asks_the_person(emitted, req):
    ctx = make_ctx(req)

    async def go():
        return await answer_when_asked(ctx, emitted, lambda token: review.reply({"id": token, "approve": True}))
    assert asyncio.run(go()) is hooks.DROP
    (session,) = ctx.hub.sessions
    assert session.resolved == [("k1", True)]
    assert any(e["kind"] == "review" for e in emitted)


@pytest.mark.parametrize("mode", ["dry-run", "guide"])
@pytest.mark.parametrize("base", [DESKTOP, WHOLE], ids=["app", "whole"])
def test_modes_that_do_not_act_leave_it_to_the_client(emitted, mode, base):
    assert asyncio.run(review.review(make_ctx(base | {"mode": mode}), confirm())) is None


def test_on_the_whole_desktop_with_no_table_the_review_is_still_asked(emitted, monkeypatch):
    monkeypatch.setattr(review, "FRESH_WHOLE_S", 0.05)
    ctx = make_ctx(WHOLE | {"mode": "drive"})
    # An older table's values are never shown: they may be of another screen.
    review.observe(ctx, table(elements=[{"n": 1, "role": "field", "label": "To", "value": "old@example.test"}]))

    async def go():
        task = asyncio.ensure_future(review.review(ctx, confirm()))
        for _ in range(200):
            asked = [e for e in emitted if e["kind"] == "review"]
            if asked:
                break
            await asyncio.sleep(0.01)
        review.reply({"id": asked[0]["id"], "approve": True})
        return await task
    assert asyncio.run(go()) is hooks.DROP
    asked = next(e for e in emitted if e["kind"] == "review")
    assert asked["region"] is None and asked["destination"] is None
    assert "old@example.test" not in asked["text"] and asked["text"].startswith("press #2")
    (session,) = ctx.hub.sessions
    assert session.resolved == [("k1", True)]
    assert not any(e["kind"] == "error" for e in emitted)
    # It comes back alone with the same id; with no app to re-read it goes
    # without reviewed_seq (the client refuses one without an app).
    bound = review.bind(ctx, {"type": "computer.commands", "data": {"cmds": [{"cmd_id": "c1", "line": "press return"}]}})
    assert bound is not None and "reviewed_seq" not in bound["data"]["cmds"][0]
    assert review.bind(ctx, {"type": "computer.commands", "data": {"cmds": [{"cmd_id": "c2", "line": "x"}]}}) is None


def test_on_the_whole_desktop_a_fresh_table_shows_its_fields(emitted):
    ctx = make_ctx(WHOLE | {"mode": "drive"})
    fields = [{"n": 1, "role": "field", "label": "To", "value": "bob@example.test"},
              {"n": 2, "role": "field", "label": "Password", "value": "hunter2", "secure": True}]

    async def go():
        return await answer_when_asked(ctx, emitted, lambda token: review.reply({"id": token, "approve": True}), fields)
    assert asyncio.run(go()) is hooks.DROP
    asked = next(e for e in emitted if e["kind"] == "review")
    assert "bob@example.test" in asked["text"] and "hunter2" not in asked["text"]
    assert asked["destination"] == "To · bob@example.test" and asked["region"] is None
    # Still the same rule: anything but the one approved command stops the task.
    batch = {"type": "computer.commands", "data": {"cmds": [{"cmd_id": "c1", "line": "press return"},
                                                            {"cmd_id": "c2", "line": "press return"}]}}
    assert review.bind(ctx, batch) is hooks.DROP and ctx.stopping


def test_on_the_whole_desktop_a_decline_is_still_a_decline(emitted, monkeypatch):
    monkeypatch.setattr(review, "FRESH_WHOLE_S", 0.05)
    monkeypatch.setattr(review, "ANSWER_S", 0.2)
    ctx = make_ctx(WHOLE | {"mode": "drive"})
    assert asyncio.run(review.review(ctx, confirm())) is hooks.DROP  # nobody answers
    (session,) = ctx.hub.sessions
    assert session.resolved == [("k1", False)]
    assert [e["text"] for e in emitted if e["kind"] == "error"] == ["Review cancelled or expired. The action was declined."]
    # A desk's row says "Nobody answered" in place of these words: it knows them by the text (Desks.cs, DeskEvent).
    rules = (Path(__file__).resolve().parents[1] / "features" / "DeskBrowser.cs").read_text(encoding="utf-8")
    assert 'const string NotRun="Review cancelled or expired. The action was declined.";' in rules


def test_drive_in_one_app_still_needs_a_fresh_table(emitted, monkeypatch):
    """With a shared app the client rechecks the reviewed screen, so the review needs its table."""
    monkeypatch.setattr(review, "FRESH_S", 0.05)
    ctx = make_ctx(DESKTOP | {"mode": "drive"})
    assert asyncio.run(review.review(ctx, confirm())) is hooks.DROP
    (session,) = ctx.hub.sessions
    assert session.resolved == [("k1", False)]
    assert not any(e["kind"] == "review" for e in emitted)


def test_in_live_a_decline_is_a_not_done_row_and_never_an_error(emitted, monkeypatch):
    monkeypatch.setattr(review, "FRESH_WHOLE_S", 0.05)
    monkeypatch.setattr(review, "ANSWER_S", 0.2)
    ctx = make_ctx(WHOLE | {"mode": "drive", "live": LIVE, "task": ""})
    assert asyncio.run(review.review(ctx, confirm())) is hooks.DROP  # nobody answers
    (session,) = ctx.hub.sessions
    assert session.resolved == [("k1", False)]
    assert not [e for e in emitted if e["kind"] == "error"]
    (row,) = [e["text"] for e in emitted if e["kind"] == "declined"]
    assert row.endswith("(declined, or the review ran out of time)") and not ctx.stopping


@pytest.mark.parametrize("route", ["send", "deliver"])
@pytest.mark.parametrize("mode", ["drive", "background", "guide", "dry-run"])
def test_queued_stop_wins_before_command_delivery(emitted, route, mode):
    async def run():
        ws = Socket()
        ctx = make_ctx(DESKTOP | {"mode": mode})
        activity = Activity(ws, ctx)
        asyncio.get_running_loop().call_soon(ctx.stop)
        step = {"type": "computer.commands", "data": {"cmds": [{"cmd_id": "late", "line": "click 4 5"}]}}
        await getattr(activity, route)(json.dumps(step))
        assert ws.sent == []
        assert not any(e["kind"] in ("step", "cursor") for e in emitted)
        # A stopped task must still be able to release the client.
        release = json.dumps({"type": "computer.label.updated", "data": {"label": "Listening"}})
        await activity.deliver(release)
        assert ws.sent == [release]

    asyncio.run(run())


def test_command_retired_while_waiting_for_toolbar_never_leaves_worker(emitted, monkeypatch):
    async def run():
        ws = Socket()
        ctx = make_ctx(DESKTOP | {"mode": "drive", "avoid_toolbar": True})
        activity = Activity(ws, ctx)

        async def retire(event):
            ctx.state["correction"] = {"frozen": False, "superseded_ids": {"old"}}
            return True

        monkeypatch.setattr(activity, "toolbar_ready", retire)
        await activity.deliver(json.dumps({"type": "computer.commands", "data": {
            "cmds": [{"cmd_id": "old", "line": "click 4 5"}]}}))
        assert ws.sent == []

    asyncio.run(run())


def test_stop_in_pipe_precedes_delivery_even_if_reader_has_not_run(emitted):
    import os

    from freefall_pc.control import ControlChannel, LineReader

    async def run():
        read_fd, write_fd = os.pipe()
        closed = asyncio.Event()
        loop = asyncio.get_running_loop()
        channel = ControlChannel(LineReader(read_fd), lambda: loop.call_soon_threadsafe(closed.set))
        ctx = make_ctx()
        channel.attach(ctx, loop)
        ws = Socket()
        try:
            os.write(write_fd, b'{"op":"stop"}\n')
            step = {"type": "computer.commands", "data": {"cmds": [{"cmd_id": "late", "line": "click 4 5"}]}}
            pending = asyncio.create_task(Activity(ws, ctx).send(json.dumps(step)))
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            channel.start()
            await pending
            assert ctx.stopping and not ws.sent
        finally:
            os.close(write_fd)
            await asyncio.wait_for(closed.wait(), 3)
            os.close(read_fd)

    asyncio.run(run())


def test_stop_does_not_put_an_unsent_step_in_the_correction_history(emitted):
    async def run():
        ctx = make_ctx()
        activity = Activity(Socket(), ctx)
        asyncio.get_running_loop().call_soon(ctx.stop)
        await activity.send(json.dumps({"type": "computer.commands", "data": {
            "cmds": [{"cmd_id": "never-sent", "line": "click 4 5"}]}}))
        assert not ctx.state.get("correction", {}).get("sent")

    asyncio.run(run())


@pytest.mark.parametrize("route", ["send", "deliver"])
def test_withdrawn_command_releases_the_correction_wait(route, emitted, monkeypatch):
    from freefall_pc.features import correction

    async def run():
        ctx = make_ctx()
        activity = Activity(Socket(), ctx)
        state = correction._state(ctx)
        event = {"type": "computer.commands", "data": {"cmds": [{"cmd_id": "old", "line": "click 7 8"}]}}
        if route == "deliver":
            # A held batch passed the hooks before being released.
            correction.lines(ctx, event)

        async def freeze(batch):
            state["acked"] = asyncio.Event()
            state["frozen"] = True
            state["superseded_ids"].add("old")
            return True

        monkeypatch.setattr(activity, "toolbar_ready", freeze)
        await getattr(activity, route)(json.dumps(event))
        assert not activity.ws.sent
        assert state["acked"].is_set() and not state["sent"]
        assert state["not_started"] == ["click 7 8"] and not state["uncertain"]

    asyncio.run(run())


def test_the_review_window_says_the_same_expiry_the_worker_keeps():
    """No answer is a decline after ANSWER_S; the window says so with the same number."""
    session = (Path(__file__).resolve().parents[1] / "Session.cs").read_text(encoding="utf-8")
    assert int(re.search(r"const int ReviewSeconds=(\d+);", session).group(1)) == review.ANSWER_S
    assert 'If you do nothing, this is declined in "+ReviewSeconds+" seconds."' in session
    assert "expires" not in session
