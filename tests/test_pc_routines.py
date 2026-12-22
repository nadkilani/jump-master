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
from test_routines import App, app, stop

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
    monkeypatch.setattr("freefall.server.routines.STEP_WAIT_S", 0.3)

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
        monkeypatch.setattr("freefall.server.routines.STEP_WAIT_S", 0.3)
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
        monkeypatch.setattr("freefall.server.routines.STEP_WAIT_S", 0.3)
        monkeypatch.setattr("test_routines.App", PcApp)
        async with app(tmp_path, monkeypatch, mode="background") as client:
            await _registered(client, dict(two_steps().payload(), target="FixtureApp"))
            client.frame(dict(EXPORT, title="Export all"), SAVE)
            done = await client.ask("run weekly report")
            assert done["state"] == "stopped"
            assert client.lines == []
            assert "nothing was done" in client.data("error")[-1]["message"]

    asyncio.run(run())


async def _later(client, *frames, every=0.2):
    """Frames that come while the routine runs, as from a page that is still loading."""
    for elements in frames:
        await asyncio.sleep(every)
        client.frame(*elements)


def _background(tmp_path, monkeypatch):
    monkeypatch.setattr("test_routines.App", PcApp)
    return app(tmp_path, monkeypatch, mode="background")


def test_a_control_that_shows_up_late_is_waited_for_at_each_step(tmp_path, monkeypatch):
    async def run():
        async with _background(tmp_path, monkeypatch) as client:
            await _registered(client, dict(two_steps().payload(), target="FixtureApp"))
            client.frame(SAVE)
            pages = []

            def pressed(c):
                c.frame(EXPORT)  # the next page is there, its button is not
                pages.append(asyncio.ensure_future(_later(c, [EXPORT], [EXPORT, SAVE])))

            client.after = pressed
            pages.append(asyncio.ensure_future(_later(client, [SAVE], [dict(EXPORT, enabled=False)], [EXPORT])))
            assert (await client.ask("run weekly report"))["state"] == "done"
            assert client.lines == ["press #4", "press #5"]
            await asyncio.gather(*pages)

    asyncio.run(run())


def test_a_table_that_comes_long_after_its_frame_is_used_without_a_newer_frame(tmp_path, monkeypatch):
    async def run():
        async with _background(tmp_path, monkeypatch) as client:
            await _registered(
                client, dict(two_steps().payload(), target="FixtureApp", steps=two_steps().payload()["steps"][:1])
            )
            client.frame(SAVE)
            session = client.session
            late = table(EXPORT, seq=session.ring.seq)
            asyncio.get_running_loop().call_later(0.5, session.elements.put, late)
            assert (await client.ask("run weekly report"))["state"] == "done"
            assert client.lines == ["press #4"]

    asyncio.run(run())


def test_a_stale_refusal_posted_nothing_so_the_step_is_looked_up_again(tmp_path, monkeypatch):
    async def run():
        async with _background(tmp_path, monkeypatch) as client:
            await _registered(client, dict(two_steps().payload(), target="FixtureApp"))
            client.frame(EXPORT, SAVE)
            client.reply = {"ok": False, "error": "stale_target"}

            def moved(c):
                c.frame(dict(EXPORT, n=7, y=70), SAVE)
                return lambda c: c.frame(EXPORT, SAVE)

            client.after = moved
            assert (await client.ask("run weekly report"))["state"] == "done"
            assert client.lines == ["press #4", "press #7", "press #5"]

    asyncio.run(run())


def test_a_step_that_stays_stale_ends_and_says_so(tmp_path, monkeypatch):
    async def run():
        monkeypatch.setattr("freefall.server.routines.STEP_WAIT_S", 0.3)
        async with _background(tmp_path, monkeypatch) as client:
            await _registered(client, dict(two_steps().payload(), target="FixtureApp"))
            client.frame(EXPORT, SAVE)

            def moving(c):
                c.reply = {"ok": False, "error": "stale_target"}
                asyncio.get_running_loop().call_later(0.05, c.frame, EXPORT, SAVE)
                return moving

            client.after = moving
            assert (await client.ask("run weekly report"))["state"] == "stopped"
            assert set(client.lines) == {"press #4"} and len(client.lines) > 1
            assert "step 1 of 2" in client.data("error")[-1]["message"]

    asyncio.run(run())


@pytest.mark.parametrize("error", ["no acknowledgement", "act: failed"])
def test_a_step_that_may_have_been_posted_is_never_sent_again(tmp_path, monkeypatch, error):
    async def run():
        async with _background(tmp_path, monkeypatch) as client:
            await _registered(client, dict(two_steps().payload(), target="FixtureApp"))
            client.frame(EXPORT, SAVE)
            client.reply = {"ok": False, "error": error}
            client.after = lambda c: c.frame(EXPORT, SAVE)
            assert (await client.ask("run weekly report"))["state"] == "stopped"
            assert client.lines == ["press #4"]
            assert client.data("error")[-1]["message"] == (
                "Task stopped: routine step 1 of 2 was sent, but the app did not confirm it, "
                'so it may have run (button "Export")'
            )

    asyncio.run(run())


@pytest.mark.parametrize(
    "mode,error,posted",
    [
        ("background", "no_frame_mapping", False),
        ("drive", "off_target_app", False),
        ("drive", "element_disabled: Export", False),
        ("drive", "off_target_window: another window came to the front while typing", True),
        ("drive", "bad_command: interrupted by the user", True),
    ],
)
def test_a_refusal_that_posted_nothing_does_not_say_it_may_have_run(tmp_path, monkeypatch, mode, error, posted):
    async def run():
        async with _background(tmp_path, monkeypatch) as client:
            if mode == "drive":
                client.session.consent, client.session.modes, client.session.mode = True, {"drive"}, "drive"
                client.session.cfg.provider = "openrouter:test/planner"  # the demo model never drives
                monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")  # not a real key; no planner is built
            await _registered(client, dict(two_steps().payload(), target="FixtureApp"))
            client.frame(EXPORT, SAVE)
            client.reply = {"ok": False, "error": error}
            assert (await client.ask("run weekly report"))["state"] == "stopped"
            assert client.lines == ["press #4"]
            what = (
                "sent, but the app did not confirm it, so it may have run"
                if posted
                else "not sent: the app changed or the step was refused"
            )
            assert client.data("error")[-1]["message"] == (
                f'Task stopped: routine step 1 of 2 was {what} (button "Export")'
            )

    asyncio.run(run())


@pytest.mark.parametrize("how", ["killswitch", "interrupt", "escape"])
@pytest.mark.parametrize("step", [1, 2])
def test_a_stop_ends_the_wait_for_a_control_at_once(tmp_path, monkeypatch, how, step):
    async def run():
        async with _background(tmp_path, monkeypatch) as client:
            await _registered(client, dict(two_steps().payload(), target="FixtureApp"))
            # Step 2: the client sends no frame after the press, so that wait is stopped.
            client.frame(EXPORT if step == 2 else SAVE)
            await client.receive("input.text.append", text="run weekly report")
            await asyncio.sleep(0.6)
            assert not client.session.job.done()
            began = asyncio.get_running_loop().time()
            if how == "escape":
                await client.receive("computer.input.nack", scope="escape", cmd_ids=[], released=[])
            else:
                stop(client.session.planning, how)
                await asyncio.wait_for(client.session.job, timeout=4)
            assert asyncio.get_running_loop().time() - began < 0.5
            assert client.data("task.updated")[-1]["state"] == "stopped"
            assert client.lines == (["press #4"] if step == 2 else [])

    asyncio.run(run())


@pytest.mark.parametrize("step", [1, 2])
def test_a_client_that_sends_no_frame_while_the_screen_is_still_does_not_hang(tmp_path, monkeypatch, step):
    async def run():
        from freefall.server import routines

        assert 3 <= routines.STEP_WAIT_S <= 6
        monkeypatch.setattr(routines, "STEP_WAIT_S", 0.5)
        async with _background(tmp_path, monkeypatch) as client:
            await _registered(client, dict(two_steps().payload(), target="FixtureApp"))
            client.frame(EXPORT if step == 2 else SAVE)
            began = asyncio.get_running_loop().time()
            assert (await client.ask("run weekly report"))["state"] == "stopped"
            assert 0.4 < asyncio.get_running_loop().time() - began < 2
            assert f"step {step} of 2 no longer matches" in client.data("error")[-1]["message"]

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
