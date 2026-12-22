"""Sending, deleting and paying ask on the whole desktop too. The planner gets
no element table there (test_desktop_elements.py), and a pixel click used to
reach the safety gate with nothing said about what was under it, so a click on
Send ran without a question."""

import asyncio

import pytest

from freefall.elements import ElementStore, parse_table
from freefall.live import agent as live_agent
from freefall.live.base import LiveEvent
from freefall.live.resolve import Found
from freefall.commands import parse_line
from brain_host import as_brain_host
from test_brain import make
from test_desktop_elements import desktop_session, el, push, table
from test_live_windows_defaults import drive_session

SEND = el(1, "button", "Send", 100, 100)  # centre 140 112
BOLD = el(2, "button", "Bold", 300, 100)  # centre 340 112
OK = dict(el(3, "button", "OK", 500, 100), dialog="Delete Report 12? This cannot be undone.")  # centre 540 112


def live_click(monkeypatch, line, listed, pushed=()):
    """One Live `act` line in Drive on the whole desktop. What the app is told:
    the question it must ask, or the line it must run."""

    async def run():
        s = drive_session(monkeypatch)
        s.capabilities = {"ax.query", "ax.elements"}
        told: asyncio.Queue = asyncio.Queue()

        async def emit(kind, **data):
            if kind == "ax.query":
                reply = dict(query_id=data["query_id"], elements=listed, frame=[1280, 831], windows=[])
                asyncio.get_running_loop().call_soon(s.resolve, data["query_id"], reply)
            elif kind in ("confirm.request", "computer.commands"):
                told.put_nowait((kind, data))

        s.emit = emit
        if pushed:
            await push(s, table(*pushed))
        await s.live_start()
        try:
            await s.live._on_event(LiveEvent("tool_call", call_id="a", name="act", args={"lines": [line]}))
            async with asyncio.timeout(5):
                kind, data = await told.get()
            return kind, data["summary"] if kind == "confirm.request" else data["cmds"][0]["line"]
        finally:
            await s.close()

    return asyncio.run(run())


@pytest.mark.parametrize("name", ["Send", "Pay now", "Delete", "Don't Save"])
def test_live_asks_before_it_clicks_a_button_that_sends_pays_or_deletes(monkeypatch, name):
    kind, said = live_click(monkeypatch, f'click @"{name}"', [el(1, "button", name, 100, 100)])
    assert (kind, said) == ("confirm.request", f'click 140 112 (button "{name}")')


def test_live_asks_before_ok_in_a_dialog_that_deletes(monkeypatch):
    kind, said = live_click(monkeypatch, 'click @"OK"', [OK], pushed=[OK])
    assert kind == "confirm.request" and "Delete Report 12?" in said


def test_live_does_not_ask_before_an_ordinary_button(monkeypatch):
    assert live_click(monkeypatch, 'click @"Bold"', [BOLD, SEND], pushed=[BOLD, SEND]) == (
        "computer.commands",
        "click 340 112",
    )


def test_what_only_a_picture_showed_is_judged_by_the_words_it_was_described_with():
    seen = Found(140, 112, "the Send button", "grounder:x", 1.0)
    assert live_agent._gate_target([seen]) == {"role": "control", "title": "the Send button"}
    assert (
        live_agent._gate_target([Found(1, 2, 'button "Bold"', "list", 1.0), seen])["title"] == "the Send button"
    )  # a drop
    assert live_agent._gate_target([]) is None and live_agent._gate_target([None]) is None


@pytest.mark.parametrize(
    "line, asks",
    [
        ("click 140 112", True),
        ("double 140 112", True),
        ("drag 340 112 140 112", True),
        ("click 340 112", False),
        ("click 900 400", False),  # nothing listed there: judged as before
    ],
)
def test_a_typed_task_asks_too_and_the_model_is_not_shown_the_table(monkeypatch, line, asks):
    as_brain_host(monkeypatch, "windows")

    async def run():
        brain, provider, backend, _ = make(f'{line}\ndone "x"\n', platform="windows")
        brain.gate_elements = ElementStore()
        brain.gate_elements.put(parse_table(table(SEND, BOLD)))
        verdicts = []
        finalize = brain.gate.finalize

        async def watched(cmd, verdict):
            verdicts.append((cmd.verb, verdict.action, verdict.reason))
            return await finalize(cmd, verdict)

        brain.gate.finalize = watched
        await brain.run("tidy up")
        assert brain.table is None
        return next(v for v in verdicts if v[0] == parse_line(line).verb)

    _, action, reason = asyncio.run(run())
    assert (action, reason) == (("confirm", 'target is button "Send"') if asks else ("allow", ""))


def test_only_the_whole_desktop_reads_tables_for_the_gate_alone():
    s, _ = desktop_session()
    brain = s.brain()
    assert brain.elements is None and brain.gate_elements is s.elements
    s.target_app = "FixtureApp"
    assert s.brain().gate_elements is None
