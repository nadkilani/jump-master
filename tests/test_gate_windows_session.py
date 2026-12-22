"""Opening an app from the Start menu on Windows, through the server as a
desktop client drives it: `press win`, `type "notepad"`, `press enter`.

Each line moves keyboard focus, so the brain cannot name the focus the next
Space, Return or spaced text lands on when it plans the batch. Such a line
waits for the client's next focus report (client.state `ax_focus`, read after
the last line ran) and is checked with it: in the Start menu's search box or a
Notepad document it runs; in a chat composer or a password field, or with no
report, it asks. Offline: the fake planner and decider, no model or OS input.
"""

import asyncio
import json

import pytest

from freefall.config import Config
from freefall.decide.fake import FakeDecider
from freefall.providers.fake import FakeProvider
from freefall.server import Hub
from freefall.server import dispatch

from brain_host import as_brain_host
from test_server import frame, send, until
from ws_test_server import socket_dir, ws_connection

START = {"role": "field", "title": "Search box", "id": "SearchTextBox"}
COMPOSER = {"role": "field", "title": "Type a message"}
PASSWORD = {"role": "securefield", "title": "Password"}
NOTEPAD = {"role": "document", "title": "Text Editor"}


def state(focus=None, app=None, after=None):
    s = {"held": [], "pointer": {"x": 10, "y": 10}}
    if focus is not None:
        s["ax_focus"] = dict(focus, after_cmd=after) if after else dict(focus)
    if app is not None:
        s["frontmost_bundle"] = app
    return s


async def drive(
    monkeypatch,
    script,
    focus_after,
    *,
    first=None,
    app_after=None,
    task="Open Notepad and type hello",
    delay=None,
    shared=None,
    app_first=None,
    create=None,
    judging_s=0.0,
    frames=False,
):
    """Run `script` in whole-desktop Drive on a Windows client, or in
    Background in the one app `shared` names; `create` changes the
    session.create data. The decider takes `judging_s` per line;
    with `frames` each command changes the screen, for a script of several turns. After each
    command, `focus_after(line)` (a focus dict or None) is reported as read
    after that command ran, `delay(line)` seconds later (0.1 by default).
    Returns (lines run, confirmations asked)."""
    as_brain_host(monkeypatch, "windows")
    monkeypatch.setattr(dispatch, "FOCUS_REPORT_LAG_S", 0.0)
    monkeypatch.setattr(dispatch, "FOCUS_WAIT_S", 2.0)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-used")  # the planner is the fake below
    monkeypatch.setenv("FREEFALL_FAKE_ANSWERS", json.dumps({"risk": 0.0, "step_done": 0.0 if frames else 1.0}))
    if judging_s:
        decide = FakeDecider.decide

        async def slow(self, *args, **kwargs):
            await asyncio.sleep(judging_s)
            return await decide(self, *args, **kwargs)

        monkeypatch.setattr(FakeDecider, "decide", slow)
    planner = FakeProvider(script=script)
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *_: planner)
    hub = Hub(Config(provider="openai:planner", decider="fake", stt="fake:search", drive_allowed=True))
    ran, asked = [], []
    reports = []
    with socket_dir() as tmp:
        async with ws_connection(hub.websocket, tmp + "/ws") as ws:
            await send(
                ws,
                "session.create",
                modes=["dry-run", "background", "drive"],
                platform="windows",
                drive_consent=True,
                **{**({"target_app": shared, "mode": "background"} if shared else {"mode": "drive"}), **(create or {})},
            )
            await until(ws, "session.created")
            await ws.send(frame())
            await send(ws, "media.frame.meta", seq=17, display=1)
            s = next(iter(hub.sessions))
            await s.ring.wait_first()
            await send(ws, "client.state", **state(first or {"role": "pane", "title": "Desktop"}, app_first))
            await asyncio.sleep(0.05)
            await send(ws, "input.text.append", text=task)

            async def report(line, cmd_id):
                await asyncio.sleep(delay(line) if delay else 0.1)  # a moment after the line ran
                if frames:  # the screen changed: the next turn has something to look at
                    await ws.send(frame(seq=17 + len(ran), color="red" if len(ran) % 2 else "blue"))
                focus = focus_after(line)
                await send(ws, "client.state", **state(focus, app_after, after=cmd_id))

            async with asyncio.timeout(15):
                while True:
                    event = json.loads(await ws.recv())
                    kind, data = event["type"], event["data"]
                    if kind == "computer.commands":
                        for c in data["cmds"]:
                            if not c["line"].startswith("done"):
                                ran.append(c["line"])
                            await send(
                                ws, "computer.command.results", results=[dict(cmd_id=c["cmd_id"], at=1, ok=True)]
                            )
                            reports.append(asyncio.ensure_future(report(c["line"], c["cmd_id"])))
                    elif kind == "confirm.request":
                        asked.append((len(ran), data["summary"]))
                        await send(ws, "confirm.reply", confirm_id=data["confirm_id"], approved=False)
                    elif kind == "task.updated" and data.get("state") in ("done", "failed", "stopped", "cancelled"):
                        break
            for r in reports:
                r.cancel()
    return ran, asked


START_NOTEPAD = ['press win\ntype "notepad"\npress enter\ndone "opened"\n']


def test_the_start_menu_opens_notepad_without_asking(monkeypatch):
    ran, asked = asyncio.run(drive(monkeypatch, START_NOTEPAD, lambda line: START))
    assert asked == []
    assert ran == ["press win", 'type "notepad"', "press enter"]


def test_an_app_name_with_spaces_goes_into_start_search_without_asking(monkeypatch):
    script = ['press win\ntype "visual studio code"\npress enter\ndone "opened"\n']
    ran, asked = asyncio.run(drive(monkeypatch, script, lambda line: START, task="I need the code editor running"))
    assert asked == [] and ran == ["press win", 'type "visual studio code"', "press enter"]


def test_return_in_notepad_runs_when_the_client_names_notepad(monkeypatch):
    script = ['click 20 40\ntype "hello"\npress enter\ntype "world"\ndone "typed"\n']
    ran, asked = asyncio.run(
        drive(
            monkeypatch, script, lambda line: NOTEPAD, app_after="Notepad.exe", task="Type hello and world on two lines"
        )
    )
    assert asked == []
    assert ran == ["click 20 40", 'type "hello"', "press enter", 'type "world"']


def test_a_late_report_for_an_earlier_line_does_not_end_the_wait(monkeypatch):
    """The report read after the click arrives once `type` already moved
    focus again: Return keeps waiting for the report read after `type`."""
    script = ['click 20 40\ntype "hello"\npress enter\ndone "typed"\n']
    ran, asked = asyncio.run(
        drive(
            monkeypatch,
            script,
            lambda line: NOTEPAD,
            app_after="Notepad.exe",
            task="Type hello and a new line",
            delay=lambda line: 0.2 if line.startswith("click") else 0.5,
        )
    )
    assert asked == []
    assert ran == ["click 20 40", 'type "hello"', "press enter"]


@pytest.mark.parametrize("focus", [COMPOSER, PASSWORD], ids=["composer", "password"])
def test_return_in_a_composer_or_a_password_field_still_asks(monkeypatch, focus):
    ran, asked = asyncio.run(drive(monkeypatch, START_NOTEPAD, lambda line: focus))
    assert "press enter" not in ran
    assert asked and asked[0][0] <= 2


def test_with_no_focus_report_it_still_asks(monkeypatch):
    """A client that reports focus, then cannot read it after `press win`: the question comes after the wait."""
    ran, asked = asyncio.run(drive(monkeypatch, START_NOTEPAD, lambda line: None))
    assert "press enter" not in ran
    assert asked and asked[0][1].endswith("(the focused element is unknown)")


def test_a_report_from_before_the_line_is_never_used(monkeypatch):
    """A report naming the search box but read before `press win` ran (no after_cmd) is not trusted."""
    ran, asked = asyncio.run(drive(monkeypatch, START_NOTEPAD, lambda line: None, first=START))
    assert "press enter" not in ran and asked


WORD = {"role": "document", "title": "Page 1 content", "multiline": True}


def test_return_in_a_shared_word_runs(monkeypatch):
    """The client bound to one app names no app in front: it is that app."""
    script = ['type "first line"\npress enter\ntype "second line"\ndone "typed"\n']
    ran, asked = asyncio.run(
        drive(monkeypatch, script, lambda line: WORD, first=WORD, shared="WINWORD", task="The note needs two lines")
    )
    assert asked == []
    assert ran == ['type "first line"', "press enter", 'type "second line"']


@pytest.mark.parametrize(
    "app,focus",
    [
        ("OUTLOOK", {"role": "document", "title": "Page 1 content", "multiline": True}),
        ("ms-teams", COMPOSER),
        ("chrome", {"role": "field", "title": "Message Body", "multiline": True}),
        ("WINWORD", {"role": "document", "title": "Reply to comment", "multiline": True}),
        ("WINWORD", {"role": "field", "title": "File name:"}),
        ("WINWORD", {"role": "field", "title": "Subject line:", "multiline": True}),
        ("WINWORD", {"role": "document", "title": "Find what:", "multiline": True}),
        ("notepad", NOTEPAD),  # the file may be a script: its window's title is not sent
        ("EXCEL", {"role": "field", "title": "Formula Bar", "multiline": True}),
        ("WindowsTerminal", WORD),
    ],
)
def test_return_in_any_other_shared_app_still_asks(monkeypatch, app, focus):
    script = ['type "first line"\npress enter\ndone "typed"\n']
    ran, asked = asyncio.run(
        drive(monkeypatch, script, lambda line: focus, first=focus, shared=app, task="The note needs two lines")
    )
    assert "press enter" not in ran and asked
