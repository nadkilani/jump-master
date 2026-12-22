"""A saved routine run from Live (PC worker feature + LiveAgent + Session): a real
session and gate, a synthetic app, the scripted voice. No network, no input."""

import asyncio
import json
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

from brain_host import as_brain_host
from freefall.config import Config
from freefall.decide.fake import FakeDecider
from freefall.live.agent import LiveAgent
from freefall.live.base import LiveEvent
from freefall.live.fake import FakeLiveBackend
from freefall.providers.fake import FakeProvider
from freefall.server.dispatch import WireGate
from test_routines import App

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
try:
    from freefall_pc.context import TaskContext
    from freefall_pc.features import live, review, routines
finally:
    sys.path.pop(0)

FIELD = dict(n=1, role="AXSearchField", id="SearchBox", title="Search", x=4, y=10, w=60, h=16)
EXPORT = dict(n=2, role="button", title="Export", x=70, y=10, w=30, h=16)
SAVE = dict(n=3, role="button", title="Keep copy", x=4, y=40, w=30, h=16)
SEND = dict(n=4, role="button", title="Send", x=70, y=40, w=30, h=16)
ALL = (FIELD, EXPORT, SAVE, SEND)


def press(label):
    return dict(action="press", role="button", label=label)


def saved(name="weekly report", app="notepad", steps=None, request="export the Zebra report"):
    return dict(name=name, plan=dict(request=request, target=app, steps=steps or [press("Export"), press("Keep copy")]))


class Voice(FakeLiveBackend):
    """The scripted model, keeping everything it is sent. Not named `fake:`, so that
    it may act on the whole desktop here."""

    def __init__(self):
        super().__init__()
        self.name, self.specs = "test:voice", []

    async def connect(self, system, tools):
        await super().connect(system, tools)
        self.specs = list(tools)

    def heard(self):
        specs = [[t.name, t.description, t.parameters] for t in self.specs]
        return json.dumps([self.system, specs, self.contexts, self.results])


class Pc(App):
    """The native client's side: a fresh table and a client.state after each command."""

    front = "notepad"
    screen = ALL

    async def receive(self, kind, **data):
        await super().receive(kind, **data)
        if kind == "computer.command.results":
            self.show()

    def show(self, *elements):
        self.screen = elements or self.screen
        self.frame(*self.screen)
        self.session.state["frontmost_bundle"] = self.front
        self.session.state_t = time.monotonic() + 0.01


@asynccontextmanager
async def talking(tmp_path, monkeypatch, rows, *, app="notepad", mode="background", **req):
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *_: FakeProvider(script=[]))
    monkeypatch.setattr("freefall.server.session.get_decider", lambda *_: FakeDecider({"step_done": 1.0}))
    monkeypatch.setattr("freefall.server.routines.STEP_WAIT_S", 0.3)
    request = dict(
        mode=mode, live={"provider": "fake"}, live_routines=rows, **(dict(app=app) if app else dict(whole=True))
    )
    ctx = TaskContext({**request, **req}, Config())
    ctx.said = []
    ctx.emit = lambda kind, text="", **more: ctx.said.append((kind, text, more))
    live.start(ctx)
    routines.start(ctx)
    as_brain_host(monkeypatch, "windows")
    pc = Pc(tmp_path)
    pc.session.owner = True
    pc.session.cfg.routine_handoff = False
    if app:
        await pc.session.create(dict(mode=mode, modes=[mode], target_app=app, platform="windows"))
    else:
        await pc.session.create(dict(mode=mode, modes=[mode], platform="windows", drive_consent=mode == "drive"))
    pc.show()
    pc.session.host_live_tools = ctx.state["live_tools"]
    pc.voice = Voice()
    pc.agent = pc.session.live = LiveAgent(pc.session, pc.voice, None, None)
    ctx.state["live"].update(on=True, agent=pc.agent)
    await pc.agent.start()
    try:
        await pc.agent.request_text("run my weekly report")
        yield pc, ctx
    finally:
        pc.session.live = None
        await pc.agent.close()
        await pc.session.close()


async def call(pc, name="weekly report", cid="c1"):
    await pc.agent._on_event(LiveEvent("tool_call", name="run_routine", args={"name": name}, call_id=cid))


async def done(pc):
    await asyncio.wait_for(asyncio.gather(*pc.agent.tasks, return_exceptions=True), 5)
    return pc.voice.results[-1][1]


async def card(ctx):
    async with asyncio.timeout(3):
        while not (asked := [(text, more) for kind, text, more in ctx.said if kind == "review"]):
            await asyncio.sleep(0.01)
    return asked[-1]


async def answer(ctx, approve=True):
    text, more = await card(ctx)
    review.reply(dict(id=more["id"], approve=approve))
    return text


def rows_said(ctx):
    return [text for kind, text, _ in ctx.said if kind == "declined"]


def run(coro):
    asyncio.run(asyncio.wait_for(coro, 20))


@pytest.mark.parametrize(
    "req,names",
    [
        (dict(app="notepad"), ["weekly report"]),
        (dict(app=None, mode="drive"), ["weekly report", "Mail Ana"]),
        (dict(app=None, mode="drive", exclude_apps=["Mail"]), ["weekly report"]),
        (dict(app="calc"), None),
        (dict(app="notepad", mode="guide"), None),
        (dict(app="notepad", mode="dry-run"), None),
    ],
)
def test_only_fitting_routines_are_offered_and_nothing_else_leaves(tmp_path, monkeypatch, req, names):
    rows = [saved(), saved("Mail Ana", "mail", [press("Compose")]), dict(name="broken", plan={"steps": 1})]

    async def go():
        async with talking(tmp_path, monkeypatch, rows, **req) as (pc, ctx):
            offered = [t for t in pc.voice.specs if t.name == "run_routine"]
            heard = pc.voice.heard()
            assert not any(word in heard for word in ("Zebra", "Export", "Compose", "broken"))
            if names is None:
                assert offered == [] and "weekly report" not in heard and "Mail Ana" not in heard
            else:
                assert offered[0].parameters["properties"]["name"]["enum"] == names
                assert ("Mail Ana" in heard) == ("Mail Ana" in names)

    run(go())


def test_without_a_fitting_routine_the_service_gets_the_same_request(tmp_path, monkeypatch):
    async def request(rows):
        async with talking(tmp_path, monkeypatch, rows) as (pc, ctx):
            return pc.voice.heard()

    async def go():
        assert await request([]) == await request([saved(app="calc")])

    run(go())


@pytest.mark.parametrize("whole", [False, True])
def test_the_person_approves_the_steps_then_they_run_as_one_act(tmp_path, monkeypatch, whole):
    # Typing is recorded for `AX` roles only, so none on Windows, and the whole desktop takes none.
    first = press("Send") if whole else dict(action="type", role="AXSearchField", label="Search", word=3)
    rows = [saved(steps=[first, press("Export"), press("Keep copy")])]
    where = dict(app=None, mode="drive") if whole else {}

    async def go():
        async with talking(tmp_path, monkeypatch, rows, **where) as (pc, ctx):
            await call(pc)
            text, _ = await card(ctx)
            assert text.split("\n") == [
                "Run the routine weekly report",
                "",
                "In notepad",
                '1. Press button "Send"' if whole else '1. Type "Zebra" into AXSearchField "Search"',
                '2. Press button "Export"',
                '3. Press button "Keep copy"',
            ]
            await asyncio.sleep(0.2)
            assert pc.lines == []  # only the button starts it
            await answer(ctx)
            result = await done(pc)
            assert result["ok"] and "All 3 steps ran" in result["note"], (result, ctx.said)
            if whole:
                assert pc.lines == ["click 85 48", "click 85 18", "click 19 48"]
            else:
                assert pc.lines == ['type #1 "Zebra"', "press #2", "press #3"]
            assert pc.agent.acted_count == 1 and rows_said(ctx) == []
            assert not any(word in pc.voice.heard() for word in ("Zebra", "Export", "Keep copy"))

    run(go())


def test_a_declined_card_runs_nothing(tmp_path, monkeypatch):
    async def go():
        async with talking(tmp_path, monkeypatch, [saved()]) as (pc, ctx):
            await call(pc)
            await answer(ctx, approve=False)
            result = await done(pc)
            assert not result["ok"] and "did not approve" in result["error"]
            assert pc.lines == [] and pc.agent.acted_count == 0 and "Nothing ran" in rows_said(ctx)[0]

    run(go())


def test_an_unknown_name_and_a_wrong_app_are_refused_without_a_card(tmp_path, monkeypatch):
    async def go():
        async with talking(tmp_path, monkeypatch, [saved()], app=None, mode="drive") as (pc, ctx):
            await call(pc, "monthly report")
            assert "No routine here has that name" in (await done(pc))["error"]
            for front in ("calc", None):
                pc.front = front
                pc.show()
                await call(pc, cid=f"c{front}")
                assert "Open notepad in front first" in (await done(pc))["error"]
                await pc.agent._on_event(LiveEvent("turn_complete"))  # it asks again in a turn of its own
            assert pc.lines == [] and "review" not in [kind for kind, *_ in ctx.said]

    run(go())


@pytest.mark.parametrize("whole", [False, True])
def test_a_missing_step_stops_the_routine_and_only_the_person_reads_its_name(tmp_path, monkeypatch, whole):
    where = dict(app=None, mode="drive") if whole else {}

    async def go():
        async with talking(tmp_path, monkeypatch, [saved()], **where) as (pc, ctx):
            pc.after = lambda app: setattr(app, "screen", (FIELD, EXPORT, SEND))
            await call(pc)
            await answer(ctx)
            result = await done(pc)
            assert len(pc.lines) == 1 and pc.agent.acted_count == 1
            assert not result["ok"] and "1 of 2 steps ran" in result["error"] and "Keep copy" not in pc.voice.heard()
            assert 'at step 2 of 2 (Press button "Keep copy")' in rows_said(ctx)[0]

    run(go())


def test_another_app_coming_to_the_front_stops_it(tmp_path, monkeypatch):
    async def go():
        async with talking(tmp_path, monkeypatch, [saved()], app=None, mode="drive") as (pc, ctx):
            pc.after = lambda app: setattr(app, "front", "calc")  # with the same buttons
            await call(pc)
            await answer(ctx)
            assert "Open notepad" in (await done(pc))["error"]
            assert pc.lines == ["click 85 18"]

    run(go())


@pytest.mark.parametrize("how", ["typed", "spoken", "stop"])
@pytest.mark.parametrize("when", ["card", "step"])
def test_a_new_request_or_a_stop_ends_it(tmp_path, monkeypatch, how, when):
    async def go():
        rows = [saved(steps=[press("Export"), press("Send")])]
        async with talking(tmp_path, monkeypatch, rows) as (pc, ctx):
            if when == "step":
                pc.reply = None  # the first step is sent and not answered yet
            await call(pc)
            _, more = await card(ctx)
            if when == "step":
                await answer(ctx)
                await asyncio.wait_for(pc.blocked.wait(), 3)
            if how == "typed":
                await pc.agent.request_text("no, open the other file")
            elif how == "spoken":
                await pc.agent._on_event(LiveEvent("activity", active=True))
            else:
                dropped = [c["cmd_id"] for c in pc.commands]
                await pc.receive("computer.input.nack", scope="escape", cmd_ids=dropped, released=[])
            if when == "step":
                await pc.receive(
                    "computer.command.results", results=[dict(cmd_id=pc.commands[0]["cmd_id"], ok=True, at=0.5)]
                )
            await asyncio.wait_for(asyncio.gather(*pc.agent.tasks, return_exceptions=True), 5)
            assert pc.lines == (["press #2"] if when == "step" else [])
            assert pc.data("confirm.request") == []  # nor is anyone asked about the next step
            assert ("dismiss", "", {"id": more["id"]}) in ctx.said and review._pending == {}
            [row] = rows_said(ctx)
            if when == "card":
                assert row.endswith("Nothing ran.")
            elif how == "typed":  # its answer was waited for
                assert row.endswith("1 of 2 steps ran.")
            else:
                assert "at step 1 of 2" in row and row.endswith("so it may have run. No step ran before it.")
            assert pc.agent.acted_count == (when == "step")
            review.reply(dict(id=more["id"], approve=True))  # a late press of the button
            await asyncio.sleep(0.05)
            assert len(pc.lines) == (when == "step")

    run(go())


@pytest.mark.parametrize("whole", [False, True])
@pytest.mark.parametrize("approve", [True, False])
def test_a_risky_step_still_asks_on_its_own(tmp_path, monkeypatch, whole, approve):
    async def go():
        where = dict(app=None, mode="drive") if whole else {}
        rows = [saved(steps=[press("Export"), press("Send")])]
        async with talking(tmp_path, monkeypatch, rows, **where) as (pc, ctx):
            pc.approve = approve
            pc.show(*ALL, dict(n=5, role="text", title="Now", x=80, y=45, w=10, h=6))  # what a click there hits first
            await call(pc)
            await answer(ctx)
            result = await done(pc)
            [asked] = pc.data("confirm.request")
            assert "Send" in asked["summary"]
            assert result["ok"] is approve and len(pc.lines) == (2 if approve else 1)

    run(go())


# ---- what the person and the model read when it ends


@pytest.mark.parametrize("reply", ["timeout", "failed: boom", None])
@pytest.mark.parametrize("step", [1, 2])
def test_a_sent_step_nobody_confirmed_may_have_run(tmp_path, monkeypatch, reply, step):
    async def go():
        async with talking(tmp_path, monkeypatch, [saved()]) as (pc, ctx):

            def refuse(app):
                app.reply = None if reply is None else {"ok": False, "error": reply}

            if step == 1:
                refuse(pc)
            else:
                pc.after = lambda app: refuse  # runs before the second press is answered
            await call(pc)
            await answer(ctx)
            if reply is None:  # no answer at all: what the 30 s end in
                await asyncio.wait_for(pc.blocked.wait(), 5)
                pc.session.resolve(pc.commands[-1]["cmd_id"], None)
            error, [row] = (await done(pc))["error"], rows_said(ctx)
            assert len(pc.lines) == step
            for text in (error, row):
                assert "may have run" in text and "Nothing ran" not in text and "not allowed" not in text
                assert ("No step ran before it" if step == 1 else "1 of 2 steps ran before it") in text
            assert f"at step {step} of 2" in row and "Export" not in error and "Keep copy" not in error

    run(go())


def test_a_newer_request_does_not_hide_that_a_step_may_have_run(tmp_path, monkeypatch):
    async def go():
        async with talking(tmp_path, monkeypatch, [saved()]) as (pc, ctx):
            pc.reply = None
            await call(pc)
            await answer(ctx)
            await asyncio.wait_for(pc.blocked.wait(), 5)
            await pc.agent.request_text("no, open the other file")
            pc.session.resolve(pc.commands[-1]["cmd_id"], None)
            assert "may have run" in (await done(pc))["error"] and "may have run" in rows_said(ctx)[0]

    run(go())


@pytest.mark.parametrize("when", ["card", "step"])
def test_the_request_that_interrupts_a_routine_runs(tmp_path, monkeypatch, when):
    async def go():
        async with talking(tmp_path, monkeypatch, [saved()]) as (pc, ctx):
            if when == "step":
                pc.reply = None
            await call(pc)
            await card(ctx)
            if when == "step":
                await answer(ctx)
                await asyncio.wait_for(pc.blocked.wait(), 5)
            await pc.agent._on_event(LiveEvent("turn_complete"))
            await pc.agent.request_text("no, scroll down")
            await pc.agent._on_event(LiveEvent("tool_call", name="act", args={"lines": ["scroll down"]}, call_id="n1"))
            await asyncio.sleep(0.05)
            if when == "step":
                pc.reply = {"ok": True}
                await pc.receive(
                    "computer.command.results", results=[dict(cmd_id=pc.commands[0]["cmd_id"], ok=True, at=0.5)]
                )
            await done(pc)
            [result] = [result for name, result in pc.voice.results if name == "act"]
            assert result["ok"], result
            assert rows_said(ctx)[0].endswith(
                "you asked for something else. " + ("1 of 2 steps ran." if when == "step" else "Nothing ran.")
            )

    run(go())


@pytest.mark.parametrize("why", ["it types", "wrong app"])
def test_what_the_model_queued_behind_a_routine_refused_before_its_card_does_not_run(tmp_path, monkeypatch, why):
    async def go():
        rows = [saved(steps=[press("Export"), TYPING] if why == "it types" else None)]
        async with talking(tmp_path, monkeypatch, rows, app=None, mode="drive") as (pc, ctx):
            if why == "wrong app":
                pc.front = "calc"
                pc.show()

            async def act(cid):
                await pc.agent._on_event(LiveEvent("tool_call", name="act", args={"lines": ["press tab"]}, call_id=cid))

            await call(pc)
            await act("n1")
            await done(pc)
            assert pc.lines == [] and "review" not in [kind for kind, *_ in ctx.said]
            await pc.agent._on_event(LiveEvent("turn_complete"))  # the next turn is free again
            await act("n2")
            await done(pc)
            [queued, later] = [result for name, result in pc.voice.results if name == "act"]
            assert not queued["ok"] and later["ok"] and pc.lines == ["press tab"]

    run(go())


BOX = dict(n=1, role="field", id="SearchBox", title="Search", x=4, y=10, w=60, h=16)
TYPING = dict(action="type", role="field", label="Search", word=3)


@pytest.mark.parametrize(
    "step,why",
    [
        (TYPING, "types into a search box"),
        (dict(action="focus", role="combobox", label="Font"), "goes to a combobox without pressing it"),
    ],
)
def test_a_step_no_click_can_do_is_refused_on_the_whole_desktop_before_the_card(tmp_path, monkeypatch, step, why):
    async def go():
        rows = [saved(steps=[press("Export"), step])]
        async with talking(tmp_path, monkeypatch, rows, app=None, mode="drive") as (pc, ctx):
            await call(pc)
            error, [row] = (await done(pc))["error"], rows_said(ctx)
            for text in (error, row):
                assert f"this routine {why}, which works only when one app is shared" in text
                assert "Choose notepad from the app list and start Live again. Nothing ran." in text
            assert pc.lines == [] and "review" not in [kind for kind, *_ in ctx.said]

    run(go())


@pytest.mark.parametrize("value", ["", "old words"])
def test_a_search_box_that_holds_text_says_so_in_a_shared_app(tmp_path, monkeypatch, value):
    async def go():
        async with talking(tmp_path, monkeypatch, [saved(steps=[press("Export"), TYPING])]) as (pc, ctx):
            pc.show(dict(BOX, value=value), EXPORT)
            await call(pc)
            await answer(ctx)
            result = await done(pc)
            assert result["ok"] is (value == "")
            assert pc.lines == (["press #2"] if value else ["press #2", 'type #1 "Zebra"'])
            assert not value or ("or it already holds text. 1 of 2 steps ran" in rows_said(ctx)[0])

    run(go())


@pytest.mark.parametrize("asks", [True, False])
def test_a_step_is_not_sent_once_another_app_is_in_front(tmp_path, monkeypatch, asks):
    """The person switches while the step's own question is open, or while the gate still thinks."""
    monkeypatch.setattr("freefall.server.dispatch.FRONT_WAIT_S", 0.2)

    async def go():
        rows = [saved(steps=[press("Send" if asks else "Export")])]
        async with talking(tmp_path, monkeypatch, rows, app=None, mode="drive") as (pc, ctx):

            def switch():
                pc.front = "calc"
                pc.show(dict(n=9, role="button", title="Delete all", x=70, y=10, w=30, h=46))

            if asks:
                pc.approve = None
            else:
                assess = WireGate.assess

                async def slow(gate, *args, **kwargs):
                    switch()
                    return await assess(gate, *args, **kwargs)

                monkeypatch.setattr(WireGate, "assess", slow)
            await call(pc)
            await answer(ctx)
            if asks:
                await asyncio.wait_for(pc.blocked.wait(), 5)
                switch()
                [asked] = pc.data("confirm.request")
                await pc.receive("confirm.reply", confirm_id=asked["confirm_id"], approved=True)
            error = (await done(pc))["error"]
            assert pc.lines == [] and "Open notepad in front first. Nothing ran" in error
            assert "Nothing ran" in rows_said(ctx)[0]

    run(go())


def test_a_routine_without_its_own_check_keeps_the_one_for_every_line(tmp_path, monkeypatch):
    """From the home screen nothing says which app a routine is for: the app asked in decides."""
    from freefall.server import routines as server
    from freefall.tasks.routines import Routine

    monkeypatch.setattr("freefall.server.dispatch.FRONT_WAIT_S", 0.2)

    async def go():
        async with talking(tmp_path, monkeypatch, [], app=None, mode="drive") as (pc, _ctx):
            pc.approve = None
            routine = Routine.read(saved(steps=[press("Send")])["plan"], where="test")
            run_it = pc.session.live_act(["routine"], run=lambda brain: server.replay(brain, routine))
            running = asyncio.ensure_future(run_it)
            await asyncio.wait_for(pc.blocked.wait(), 5)
            pc.front = "calc"
            pc.show(dict(n=9, role="button", title="Delete all", x=70, y=10, w=30, h=46))
            [asked] = pc.data("confirm.request")
            await pc.receive("confirm.reply", confirm_id=asked["confirm_id"], approved=True)
            result = await asyncio.wait_for(running, 5)
            assert pc.lines == [] and "was not sent: another app came to the front" in result.summary

    run(go())


def test_every_reason_reads_as_a_sentence_to_the_person():
    from freefall.live import agent

    reasons = [getattr(agent, name) for name in ("BARGED_IN", "HEARD_STOP", "SPOKE_AGAIN", "QUEUED_AFTER_DENY")]
    reasons += [agent.NOT_APPROVED, agent.STOPPED, "busy: another action is running (task stop to cancel it)"]
    assert [routines.told(why) for why in reasons] == [
        "you asked for something else",
        "you said stop",
        "you were still talking",
        "a step before it was not allowed",
        "you did not allow it",
        "you stopped it",
        "Jump Master is busy with something else",
    ]
