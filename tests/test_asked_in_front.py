"""On the whole desktop a line lands in the app in front. One the person was asked
about goes only to the app that was in front when they were asked."""

import asyncio
import time

import pytest

from freefall.server import dispatch
from test_background_recovery import planner
from test_server import ack, client, send, until
from test_unacknowledged_command import session


def reports(s, app):
    """The client's next client.state: which app is in front (None: it cannot name it)."""
    s.state.pop("frontmost_bundle", None)
    s.state.update({"frontmost_bundle": app} if app else {})
    s.state_t = time.monotonic()


def press_enter(monkeypatch, first, *, during="same", then="same", before=None, target=None):
    """`press enter` (it asks: nothing says what is focused) with `first` in front, `during`
    while the question is open and `then` 0.2 s after the yes. Returns the app in front when
    it was asked, the apps it was sent to, and its status."""
    monkeypatch.setattr(dispatch, "FRONT_WAIT_S", 0.5)

    async def run():
        async with session() as s:
            asked, sent = [], []

            async def request(key, kind, timeout, **data):
                if kind != "confirm.request":
                    sent.append(s.state.get("frontmost_bundle"))
                    return {"ok": True}
                asked.append(s.state.get("frontmost_bundle"))
                if during != "same":
                    reports(s, during)
                if then != "same":
                    asyncio.get_running_loop().call_later(0.2, reports, s, then)
                return True

            s.request, s.target_app = request, target
            reports(s, first)
            if before:
                before(s)
            [status] = await s.call("act", lines=["press enter"])
            return asked, sent, status

    return asyncio.run(run())


def test_it_is_not_sent_to_an_app_the_person_switched_to(monkeypatch):
    asked, sent, status = press_enter(monkeypatch, "notepad", during="calc")
    assert asked == ["notepad"] and sent == []
    assert status == "press enter (error: another app came to the front, so it was not sent)"


@pytest.mark.parametrize("between", [None, "calc"])
def test_it_waits_a_moment_for_the_app_to_come_back(monkeypatch, between):
    # None: Jump Master's own window, which the client does not name.
    _, sent, status = press_enter(monkeypatch, "notepad", during=between, then="notepad")
    assert sent == ["notepad"] and status == "press enter (ok)"


def test_an_app_nobody_could_name_or_a_shared_app_is_not_checked(monkeypatch):
    assert press_enter(monkeypatch, None, during="calc")[1] == ["calc"]
    assert press_enter(monkeypatch, "notepad", during=None, target="notepad")[1] == [None]


def test_the_app_is_read_after_the_last_line_that_may_have_changed_it(monkeypatch):
    def a_click_opened_calc(s):
        s.focus_moved_t = time.monotonic()  # the report still names the app before it
        asyncio.get_running_loop().call_later(0.3, reports, s, "calc")

    asked, sent, _ = press_enter(monkeypatch, "notepad", before=a_click_opened_calc)
    assert asked == ["calc"] and sent == ["calc"]


def test_a_task_looks_again_and_asks_again_after_another_app_came_up(monkeypatch):
    """A click opens Excel, the question still names Explorer, and Excel appears before the yes."""
    monkeypatch.setattr(dispatch, "FRONT_WAIT_S", 0.3)
    seen = []
    planner(monkeypatch, [["press enter"], ["press enter"], ['done "saved"']], seen)

    async def run():
        async with client("drive", drive_consent=True) as (ws, s):
            s.cfg.provider = "openrouter:test/planner"
            reports(s, "explorer")
            await send(ws, "input.text.append", text="open the budget and press enter")
            for front in ("explorer", "excel"):
                asked = await until(ws, "confirm.request")
                assert s.state["frontmost_bundle"] == front
                reports(s, "excel")
                await send(ws, "confirm.reply", confirm_id=asked["confirm_id"], approved=True)
            sent = (await until(ws, "computer.commands"))["cmds"][0]
            assert sent["line"] == "press enter" and sent["cmd_id"] == asked["cmd_id"]  # the second yes
            await ack(ws, sent)
            await ack(ws, (await until(ws, "computer.commands"))["cmds"][0])
            await until(ws, "task.updated", state="done")
            assert not s.stopped

    asyncio.run(run())
    assert f"press enter did not run ({dispatch.FRONT_CHANGED}): {dispatch.FRONT_HINT}" in seen[1][1]


def test_a_task_does_not_ask_for_ever(monkeypatch):
    monkeypatch.setattr(dispatch, "FRONT_WAIT_S", 0.3)
    seen = []
    # Not the same line each time: that has a limit of its own.
    planner(monkeypatch, [["press enter"], ["press space"], ["press enter"], ["press space"]], seen)

    async def run():
        async with client("drive", drive_consent=True) as (ws, s):
            s.cfg.provider = "openrouter:test/planner"
            reports(s, "app0")
            await send(ws, "input.text.append", text="open the budget and press enter")
            for n in range(1, dispatch.MAX_RECOVERIES + 2):
                asked = await until(ws, "confirm.request")
                reports(s, f"app{n}")
                await send(ws, "confirm.reply", confirm_id=asked["confirm_id"], approved=True)
            assert dispatch.FRONT_CHANGED in (await until(ws, "error"))["message"]
            assert s.sent_cmd_id is None

    asyncio.run(run())
    assert len(seen) == dispatch.MAX_RECOVERIES + 1


def test_a_return_that_was_not_sent_leaves_the_typed_text_counted(monkeypatch):
    """The gate judges the next line with the text still in the field."""
    sessions = []

    def typed(s):
        s.typed_line.text = "make clean"
        sessions.append(s)

    assert press_enter(monkeypatch, "terminal", during="calc", before=typed)[1] == []
    assert press_enter(monkeypatch, "terminal", before=typed)[1] == ["terminal"]
    assert [s.typed_line.text for s in sessions] == ["make clean", ""]
