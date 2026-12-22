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
                await pc.receive("computer.input.nack", scope="escape", cmd_ids=[], released=[])
            if when == "step":
                await pc.receive(
                    "computer.command.results", results=[dict(cmd_id=pc.commands[0]["cmd_id"], ok=True, at=0.5)]
                )
            await asyncio.wait_for(asyncio.gather(*pc.agent.tasks, return_exceptions=True), 5)
            assert pc.lines == (["press #2"] if when == "step" else [])
            assert pc.data("confirm.request") == []  # nor is anyone asked about the next step
            assert ("dismiss", "", {"id": more["id"]}) in ctx.said and review._pending == {}
            assert ("1 of 2 steps ran" if when == "step" else "Nothing ran") in rows_said(ctx)[0]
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
