"""The last look at the keyboard focus before keys go out, on Windows.

A line is judged by what has the focus, and the focus can change before the
line is sent: a dialog that opens slowly, a password prompt, another app. The
client's newest report is read again right before the line is posted, and a
line judged for something else is judged again (it then asks). Through the
real session, as tests/test_gate_windows_session.py drives it."""

import asyncio

import pytest

from freefall.commands import parse_line
from freefall.safety.gate import may_open_late
from freefall.server import dispatch

from brain_host import as_brain_host
from test_gate_windows_session import COMPOSER, NOTEPAD, PASSWORD, WORD, drive

SAVE_AS = {"role": "field", "title": "File name:", "context": "Save As"}
LINES = 'type "x.bat\\nhi"'
TASK = "Finish the page"
DRIVE_WORD = dict(shared="WINWORD", create={"mode": "drive"})
DESKTOP_WORD = dict(app_first="winword", app_after="winword")


def run(monkeypatch, lines, after, **k):
    script = ["\n".join([*lines, 'done "typed"', ""])]
    return asyncio.run(drive(monkeypatch, script, after, **{"first": WORD, "task": TASK, **k}))


@pytest.mark.parametrize("where", [DRIVE_WORD, DESKTOP_WORD], ids=["shared", "desktop"])
@pytest.mark.parametrize("judging_s", [0.0, 0.4], ids=["after", "while-judged"])
@pytest.mark.parametrize("now", [SAVE_AS, PASSWORD, None], ids=["dialog", "password", "nothing"])
@pytest.mark.parametrize("line", [LINES, "press enter"])
def test_a_focus_that_changed_before_the_line_went_out_asks(monkeypatch, line, now, judging_s, where):
    ran, asked = run(monkeypatch, ["wait 1", line], lambda _: now, judging_s=judging_s, **where)
    assert ran == ["wait 1"] and len(asked) == 1


@pytest.mark.parametrize("app,focus", [("winword", WORD), ("notepad", NOTEPAD)])
def test_return_asks_when_another_app_came_to_the_front(monkeypatch, app, focus):
    ran, asked = run(
        monkeypatch,
        ["wait 1", "press enter"],
        lambda _: COMPOSER,
        first=focus,
        app_first=app,
        app_after="slack",
        judging_s=0.4,
    )
    assert ran == ["wait 1"] and len(asked) == 1


def test_the_same_box_in_another_app_asks(monkeypatch):
    ran, asked = run(
        monkeypatch, ["wait 1", "press enter"], lambda _: WORD, app_first="winword", app_after="outlook", judging_s=0.4
    )
    assert ran == ["wait 1"] and len(asked) == 1


@pytest.mark.parametrize("text", ["x hi", "hunter2"])
def test_text_asks_when_a_password_field_took_the_focus(monkeypatch, text):
    ran, asked = run(monkeypatch, ["wait 1", f'type "{text}"'], lambda _: PASSWORD, judging_s=0.4, **DRIVE_WORD)
    assert ran == ["wait 1"] and len(asked) == 1


@pytest.mark.parametrize("judging_s", [0.0, 0.2])
@pytest.mark.parametrize("line", [LINES, "press enter"])
def test_an_unchanged_page_does_not_ask(monkeypatch, line, judging_s):
    ran, asked = run(
        monkeypatch, ["wait 1", line, 'type "more words"'], lambda _: WORD, judging_s=judging_s, **DRIVE_WORD
    )
    assert asked == [] and ran == ["wait 1", line, 'type "more words"']


def test_the_next_page_of_the_document_is_judged_and_runs(monkeypatch):
    page = dict(WORD, title="Page 2 content")
    ran, asked = run(monkeypatch, ["wait 1", LINES], lambda _: page, judging_s=0.4, **DRIVE_WORD)
    assert asked == [] and ran == ["wait 1", LINES]


@pytest.mark.parametrize("key", ["alt", "f12", "f10", "ctrl+p", "alt+f", "ctrl+shift+s"])
@pytest.mark.parametrize("line", [LINES, "press enter"])
def test_a_key_that_may_open_a_dialog_late_keeps_the_question(monkeypatch, key, line):
    """The client reports the page again: Word has not opened the dialog yet."""
    ran, asked = run(monkeypatch, ['type "x"', f"press {key}", line], lambda _: WORD, **DRIVE_WORD)
    assert line not in ran and len(asked) == 1


@pytest.mark.parametrize("click", ["click 100 40", "double 100 40"])
@pytest.mark.parametrize("line", [LINES, "press enter"])
def test_a_click_that_may_open_a_dialog_late_keeps_the_question(monkeypatch, click, line):
    """Mail merge: "Subject line:" comes up a moment after the page was reported."""
    ran, asked = run(monkeypatch, [click, line], lambda _: WORD, **DRIVE_WORD)
    assert line not in ran and len(asked) >= 1


def test_the_same_key_on_the_whole_desktop_keeps_the_question_for_return(monkeypatch):
    lines = ['type "x"', "press alt", "press enter"]
    ran, asked = run(monkeypatch, lines, lambda _: WORD, **DESKTOP_WORD)
    assert "press enter" not in ran and len(asked) == 1


@pytest.mark.parametrize("settled,questions", [(5.0, 1), (0.0, 0)], ids=["too-soon", "settled"])
def test_in_the_next_turn_it_waits_for_a_later_report(monkeypatch, settled, questions):
    monkeypatch.setattr(dispatch, "OPENS_LATE_S", settled)
    script = ["press f12\n", f'{LINES}\ndone "typed"\n']
    ran, asked = asyncio.run(
        drive(monkeypatch, script, lambda _: WORD, first=WORD, task=TASK, frames=True, **DRIVE_WORD)
    )
    assert len(asked) == questions and ran[:2] == ["press f12", LINES][: 2 - questions]


def test_which_keys_may_open_a_dialog_late(monkeypatch):
    as_brain_host(monkeypatch, "windows")
    late = ["press alt", "hold alt", "press f12", "press shift+f10", "press ctrl+p", "press ctrl+alt+x"]
    assert all(may_open_late(parse_line(x)) for x in late)
    plain = ["press enter", "press shift+enter", "press f", "press down", "press win", 'type "f12"', "wait 1"]
    assert not any(may_open_late(parse_line(x)) for x in plain)
    click, double, button = (
        parse_line("click 100 40"),
        parse_line("double 100 40"),
        {"role": "button", "title": "Merge"},
    )
    assert may_open_late(click, button) and may_open_late(double, button)
    assert may_open_late(click, None, one_app=True) and not may_open_late(click)
    assert not may_open_late(click, WORD, one_app=True) and may_open_late(double, WORD, one_app=True)


def test_a_shared_word_captured_as_the_whole_screen_asks(monkeypatch):
    """With Screen capture keys go to the app in front, whatever app is shared."""
    for line in (LINES, "press enter"):
        ran, asked = run(
            monkeypatch, [line], lambda _: WORD, shared="WINWORD", create={"mode": "drive", "capture": "screen"}
        )
        assert ran == [] and len(asked) == 1


@pytest.mark.parametrize(
    "app,focus,text",
    [
        ("notepad", NOTEPAD, "echo one\\necho two"),
        ("excel", {"role": "field", "title": "Formula Bar", "multiline": True}, "=WEBSERVICE(A1)\\n"),
        ("WINWORD", {"role": "document", "title": "Subject line:", "multiline": True}, "Hello all\\n"),
    ],
)
def test_other_documents_and_boxes_ask(monkeypatch, app, focus, text):
    ran, asked = run(monkeypatch, [f'type "{text}"'], lambda _: focus, first=focus, shared=app)
    assert ran == [] and len(asked) == 1
