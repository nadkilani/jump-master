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


@pytest.mark.parametrize("pushed", [[OK], []])  # the app's table may come after the click
def test_live_asks_before_ok_in_a_dialog_that_deletes(monkeypatch, pushed):
    kind, said = live_click(monkeypatch, 'click @"OK"', [OK], pushed=pushed)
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
    for place in ("the message box above Send", "reply field"):
        assert live_agent._gate_target([Found(1, 2, place, "grounder:x", 1.0)]) is None
    assert live_agent._gate_target([]) is None and live_agent._gate_target([None]) is None


def typed_task(monkeypatch, lines, elements, later=None):
    """What the gate decided for each click of a typed task. `later`: the
    table that comes once the model has begun to write."""
    as_brain_host(monkeypatch, "windows")
    decided = []

    async def run():
        brain, _, _, _ = make(f'{lines}\ndone "x"\n', platform="windows", delay=0.02)
        store = brain.gate_elements = ElementStore()
        store.put(parse_table(table(*elements)))
        if later is not None:
            asyncio.get_running_loop().call_later(0.1, store.put, parse_table(table(*later, name="t2")))
        finalize = brain.gate.finalize

        async def watched(cmd, verdict):
            if cmd.verb in ("click", "double", "drag"):
                decided.append((verdict.action, verdict.reason))
            return await finalize(cmd, verdict)

        brain.gate.finalize = watched
        await brain.run("tidy up")
        assert brain.table is None  # the model is not shown the table

    asyncio.run(run())
    return decided


ASKS = [("confirm", 'target is button "Send"')]
FINE = [("allow", "")]


@pytest.mark.parametrize(
    "line, expected",
    [
        ("click 140 112", ASKS),
        ("double 140 112", ASKS),
        ("drag 340 112 140 112", ASKS),
        ("click 340 112", FINE),
        ("click 900 400", FINE),  # nothing listed there: judged as before
    ],
)
def test_a_typed_task_asks_too(monkeypatch, line, expected):
    assert typed_task(monkeypatch, line, [SEND, BOLD]) == expected


RESERVE = [el(4, "button", "Reserve", 100, 100), dict(el(5, "text", "Reserve", 120, 105), w=40, h=14)]


def test_the_words_inside_a_button_press_the_button(monkeypatch):
    assert typed_task(monkeypatch, "click 140 112", RESERVE) == [("confirm", 'target is button "Reserve"')]
    # The same words with no button around them are only words.
    assert typed_task(monkeypatch, "click 140 112", RESERVE[1:]) == FINE


def test_a_dialog_that_opened_since_the_turn_began_is_seen(monkeypatch):
    ((action, reason),) = typed_task(monkeypatch, "wait 0.3\nclick 540 112", [BOLD], later=[BOLD, OK])
    assert action == "confirm" and "Delete Report 12?" in reason


def test_an_open_menu_covers_the_smaller_things_under_it(monkeypatch):
    delete = dict(el(1, "menuitem", "Delete", 100, 100, 200, 30), layer="menu")
    under = el(2, "text", "report.pdf", 120, 105, 60, 14)
    ((action, reason),) = typed_task(monkeypatch, "click 140 112", [delete, under])
    assert (action, reason) == ("confirm", 'target is menuitem "Delete"')


def test_the_title_of_a_page_is_no_reason_to_ask_about_a_click_in_it(monkeypatch):
    page = el(1, "document", "How to delete a file", 0, 0, 1200, 700)
    assert typed_task(monkeypatch, "click 600 400", [page]) == FINE


def test_only_the_whole_desktop_reads_tables_for_the_gate_alone():
    s, _ = desktop_session()
    brain = s.brain()
    assert brain.elements is None and brain.gate_elements is s.elements
    s.target_app = "FixtureApp"
    assert s.brain().gate_elements is None
