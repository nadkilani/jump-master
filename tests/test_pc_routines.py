"""Routines as Jump Master uses them (#41): Windows control roles, one press
per step, a stop (not a planner hand-off) when a control changed, no routine
from a task that typed into a password field, and replays that stop cleanly."""

import asyncio
import json

import pytest

from brain_host import as_brain_host
from freefall.providers.fake import FakeProvider
from freefall.tasks.routines import Recording, Routine
from test_routine_steps import command, table
from test_routines import App, app

NOTEPAD = "notepad"
EXPORT = dict(n=4, role="button", title="Export", x=90, y=60, w=30, h=16)
SAVE = dict(n=5, role="button", title="Save", x=90, y=80, w=30, h=16)
PASSWORD = dict(n=6, role="field", title="Password", x=4, y=30, w=80, h=16)


def two_steps():
    rec = Recording("export the weekly report", NOTEPAD)
    rec.acknowledge(command("press #4", EXPORT))
    rec.acknowledge(command("press #5", SAVE))
    return rec.candidate("done")


def test_windows_buttons_are_recorded_by_role_and_label_and_replay():
    plan = two_steps()
    assert plan.payload()["steps"] == [
        dict(action="press", role="button", label="Export"),
        dict(action="press", role="button", label="Save"),
    ]
    encoded = json.dumps(plan.payload())
    assert '"x"' not in encoded and "#" not in encoded
    restored = Routine.read(json.loads(encoded))
    live = table(dict(EXPORT, n=9, x=10), dict(SAVE, n=2), seq=3)
    assert [s.resolve(live, restored.request).raw for s in restored.steps] == ["press #9", "press #2"]


@pytest.mark.parametrize("line", ['type #6 "hunter2"', 'type "hunter2"'])
def test_typing_into_a_password_field_offers_no_routine(line):
    rec = Recording("sign in to the report site", NOTEPAD)
    rec.acknowledge(command("press #4", EXPORT, PASSWORD))
    rec.acknowledge(command(line, EXPORT, PASSWORD))
    rec.acknowledge(command("press #5", SAVE))
    assert rec.candidate("done") is None


SEARCH = dict(n=6, role="field", title="Search", id="SearchTextBox", x=4, y=30, w=80, h=16)
FIND = dict(n=7, role="button", title="Find", x=90, y=30, w=30, h=16)


def typed(**box):
    rec = Recording("search for Ana in customers", NOTEPAD)
    rec.acknowledge(command('type #6 "Ana"', dict(SEARCH, **box)))
    return rec.candidate("done")


@pytest.mark.parametrize(
    "box",
    [
        {},
        dict(role="combobox"),
        dict(title="Search box, Find a setting"),
        dict(title="Type here to search"),
        dict(title="Search messages", id="1001"),
    ],
)
def test_a_windows_search_box_is_a_blank(box):
    plan = typed(**box)
    el = dict(SEARCH, **box)
    assert plan.payload()["steps"] == [dict(action="type", role=el["role"], label=el["title"], word=3)]
    assert Routine.read(plan.payload()) == plan


@pytest.mark.parametrize(
    "box",
    [
        dict(title="Message"),
        dict(title="Send"),
        dict(title="Reply"),
        dict(title="Search", label="Send a message"),
        dict(title="Search", id="sendBox"),
        dict(title="Search", id="searchPinBox"),
        dict(title="Search or start a new chat"),
        dict(title="Search and send"),
        dict(title="Search or ask Copilot"),
        dict(title="Search contacts"),  # fast_name_ok
        dict(title="Search", label="Password"),
        dict(title="Search", role="securefield"),
        dict(title="Search", role="document"),
        dict(title="Search", multiline=True),
        dict(title="Search", dialog="Find in files"),
        dict(title="Search", value="Bob"),  # typing would add to it
        dict(title="Name"),  # only its id says search
        dict(title=None),
        dict(title="Address and search bar"),
        dict(title="Search or enter address"),
        dict(title="Search Google or type a URL"),
        dict(title="Search", id="urlbar-input"),
        dict(title="Address", id="41477"),
    ],
)
def test_a_box_that_is_more_than_a_search_offers_no_routine(box):
    # Read by the recorder itself: a table never lists some of these (a password field, for one).
    cmd = command('type #6 "Ana"', SEARCH)
    cmd.args["element"] = {k: v for k, v in dict(SEARCH, **box).items() if v is not None}
    rec = Recording("search for Ana in customers", NOTEPAD)
    rec.acknowledge(cmd)
    assert rec.candidate("done") is None


def test_enter_in_a_search_box_is_not_a_step_yet():
    rec = Recording("search for Ana in customers", NOTEPAD)
    rec.acknowledge(command('type #6 "Ana"', SEARCH))
    rec.acknowledge(command("press enter"))
    assert [s.action for s in rec.candidate("done").steps] == ["type", "plan"]  # features/routines.py offers none


class PcApp(App):
    def __init__(self, tmp_path):
        super().__init__(tmp_path)
        self.session.cfg.routine_handoff = False


async def _registered(client, plan):
    await client.receive("routines.set", routines=[dict(name="weekly report", plan=plan)])


def test_a_two_step_replay_presses_each_control_exactly_once(tmp_path, monkeypatch):
    async def run():
        monkeypatch.setattr("test_routines.App", PcApp)
        async with app(tmp_path, monkeypatch, mode="background") as client:
            await _registered(client, dict(two_steps().payload(), target="FixtureApp"))
            client.frame(EXPORT, SAVE)
            client.after = lambda c: c.frame(EXPORT, SAVE)
            done = await client.ask("run weekly report")
            assert done["state"] == "done"
            assert client.lines == ["press #4", "press #5"]

    asyncio.run(run())


def test_a_saved_windows_search_types_the_new_word(tmp_path, monkeypatch):
    as_brain_host(monkeypatch, "windows")

    async def run():
        monkeypatch.setattr("test_routines.App", PcApp)
        async with app(tmp_path, monkeypatch, mode="background") as first:
            planner = FakeProvider(script=['type #6 "Ana"\npress #7\ndone "found"\n'])
            monkeypatch.setattr("freefall.server.session.get_provider", lambda *_: planner)
            first.frame(SEARCH, FIND)
            plan = (await first.ask("search for Ana in customers"))["routine"]
        asked = len(planner.calls)
        # What the app sends for "search for Ben in customers" (pc/tests/test_follow_up_rules.py).
        plan = json.loads(json.dumps(dict(plan, request="search for Ben in customers")))
        async with app(tmp_path, monkeypatch, mode="background") as second:
            await _registered(second, plan)
            second.frame(dict(SEARCH, n=3), dict(FIND, n=2))
            second.after = lambda c: c.frame(dict(SEARCH, n=3, value="Ben"), dict(FIND, n=2))
            done = await second.ask("run weekly report")
            assert done["state"] == "done"
            assert second.lines == ['type #3 "Ben"', "press #2"]
        assert len(planner.calls) == asked  # no model
        # The last word is still in the box: it stops instead of typing after it.
        async with app(tmp_path, monkeypatch, mode="background") as third:
            await _registered(third, plan)
            third.frame(dict(SEARCH, value="Ben"), FIND)
            assert (await third.ask("run weekly report"))["state"] == "stopped"
            assert third.lines == []
            message = third.data("error")[-1]["message"]
            assert "or it already holds text" in message and "nothing was done" in message

    asyncio.run(run())


def test_a_renamed_control_stops_the_routine_with_a_clear_message(tmp_path, monkeypatch):
    async def run():
        monkeypatch.setattr("test_routines.App", PcApp)
        async with app(tmp_path, monkeypatch, mode="background") as client:
            await _registered(client, dict(two_steps().payload(), target="FixtureApp"))
            client.frame(EXPORT, SAVE)
            # After the first press the app renamed Save: no guess, no planner.
            client.after = lambda c: c.frame(EXPORT, dict(SAVE, title="Save as"))
            client.session.cfg.routine_handoff = False
            done = await client.ask("run weekly report")
            assert done["state"] == "stopped"
            assert client.lines == ["press #4"]
            message = client.data("error")[-1]["message"]
            assert "step 2 of 2" in message and "Save" in message and "1 of 2 steps ran" in message

    asyncio.run(run())


def test_a_changed_first_control_does_nothing(tmp_path, monkeypatch):
    async def run():
        monkeypatch.setattr("test_routines.App", PcApp)
        async with app(tmp_path, monkeypatch, mode="background") as client:
            await _registered(client, dict(two_steps().payload(), target="FixtureApp"))
            client.frame(dict(EXPORT, title="Export all"), SAVE)
            done = await client.ask("run weekly report")
            assert done["state"] == "stopped"
            assert client.lines == []
            assert "nothing was done" in client.data("error")[-1]["message"]

    asyncio.run(run())


def test_interrupt_while_waiting_for_the_next_frame_stops_without_planning(tmp_path, monkeypatch):
    async def run():
        async with app(tmp_path, monkeypatch, mode="background") as client:
            await client.register()
            client.after = lambda c: c.session.planning.interrupted.set()
            done = await client.ask()
            assert done["state"] == "stopped"
            assert client.lines == ['type #1 "Jev"']

    asyncio.run(run())


def test_a_step_stopped_before_it_was_sent_ends_the_replay(tmp_path, monkeypatch):
    from freefall.act.executor import ExecResult
    from freefall.server.dispatch import WireSink

    real = WireSink.execute
    stopped = []

    async def execute(self, cmd, frame):
        if not stopped:
            stopped.append(cmd)
            return ExecResult(cmd, error="stopped_before_send")
        return await real(self, cmd, frame)

    monkeypatch.setattr(WireSink, "execute", execute)

    async def run():
        async with app(tmp_path, monkeypatch) as client:
            await client.register()
            done = await client.ask()
            assert done["state"] == "stopped"
            assert client.lines == []

    asyncio.run(run())
