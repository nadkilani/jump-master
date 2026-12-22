"""Typing a page into Word on Windows.

The words of a document are not an action: "please submit the report by Friday"
sends nothing, and a line break there starts a line. Both asked, for every
paragraph. They still ask wherever the gate cannot tell that the text lands in
the page of a Word document, and on the whole desktop a line break inside a
text still does: another window can come to the front before it goes out."""

import asyncio

import pytest

from freefall.commands import parse_line
from freefall.decide.local import LocalDecider
from freefall.safety.gate import SafetyGate

from brain_host import as_brain_host
from test_gate_windows_session import COMPOSER, NOTEPAD, WORD, drive

LINE = 'type "Please submit the report by Friday."'
LINES = 'type "Please submit the report.\\nThen send me the deck."'
OUTLOOK = {"role": "document", "title": "Message body", "multiline": True}
GMAIL = {"role": "field", "title": "Message Body", "multiline": True}
ESSAY = {"role": "document", "title": "Rich Text Area", "multiline": True}
SECURE = {"role": "securefield", "title": "Password"}


class OneApp(SafetyGate):
    one_app = True


def assess(monkeypatch, line, app, *targets, gate=OneApp, decider=None, platform="windows", held=()):
    as_brain_host(monkeypatch, platform)
    g = gate(decider, platform=platform)

    async def run():
        v = await g.assess(parse_line(line), None, "Task: Reply to Sam", targets=targets, app=app, held=held)
        return g.ordered_verdict(parse_line(line), v)

    return asyncio.run(run())


@pytest.mark.parametrize("decider", [None, LocalDecider()], ids=["none", "local"])
@pytest.mark.parametrize("line", [LINE, LINES])
def test_a_page_typed_into_word_does_not_ask(monkeypatch, line, decider):
    assert assess(monkeypatch, line, "WINWORD.EXE", WORD, decider=decider).action == "allow"


@pytest.mark.parametrize("line", [LINE, LINES])
@pytest.mark.parametrize(
    "app,targets",
    [
        ("outlook", [OUTLOOK]),
        ("olk", [OUTLOOK]),
        ("ms-teams", [COMPOSER]),
        ("chrome", [GMAIL]),
        ("msedge", [ESSAY]),
        ("msedge", [{"role": "document", "title": "Essay - Google Docs", "multiline": True}]),
        ("windowsterminal", [WORD]),
        ("code", [WORD]),
        (None, [WORD]),  # the app is not known
        ("winword", []),  # the focus is not known
        ("winword", [WORD, COMPOSER]),  # two answers for the focus, one of them not a document
        ("winword", [dict(WORD, title="Reply to comment")]),
        ("winword", [dict(WORD, dialog="Email this document")]),
        ("winword", [{"role": "field", "title": "Ask Copilot"}]),
        ("winword", [SECURE]),
        ("winword", [{"role": "field", "title": "Subject line:", "multiline": True}]),
        ("winword", [{"role": "document", "title": "Subject line:", "multiline": True}]),
        ("winword", [{"role": "document", "title": "Find what:", "multiline": True}]),
        ("winword", [{"role": "document", "multiline": True}]),  # no name
        ("notepad", [NOTEPAD]),  # perhaps a script: the client does not send the window's title
        ("notepad", [{"role": "field", "title": "File name:", "multiline": True}]),
        ("excel", [{"role": "field", "title": "Formula Bar", "multiline": True}]),
    ],
)
def test_everywhere_else_it_asks_as_before(monkeypatch, line, app, targets):
    assert assess(monkeypatch, line, app, *targets).action == "confirm"


def test_a_line_break_inside_a_text_still_asks_on_the_whole_desktop(monkeypatch):
    assert assess(monkeypatch, LINES, "winword", WORD, gate=SafetyGate).action == "confirm"
    assert assess(monkeypatch, LINE, "winword", WORD, gate=SafetyGate).action == "allow"


def test_the_other_rules_hold_in_a_document(monkeypatch):
    def action(line, *targets, **k):
        return assess(monkeypatch, line, "winword", *(targets or [WORD]), **k).action

    assert action('type "rm -rf ~\\ndone"') == "deny"
    assert action('type "Set-MpPreference -DisableRealtimeMonitoring $true\\nx"') == "deny"
    assert action('type "one\\ttwo three"') == "confirm"  # Tab may leave the document
    assert action("press ctrl+enter") == "confirm"
    assert action("press delete") == "confirm"
    assert action(LINES, held=["control"]) == "confirm"
    assert action(LINES, dict(WORD, title="Delete these pages")) == "confirm"
    assert assess(monkeypatch, LINES, "com.microsoft.word", WORD, platform="macos").action == "confirm"


def test_a_key_held_after_the_check_withdraws_it(monkeypatch):
    as_brain_host(monkeypatch, "windows")
    gate, cmd = OneApp(platform="windows"), parse_line(LINE)
    v = asyncio.run(gate.assess(cmd, targets=[WORD], app="winword"))
    assert v.action == "allow"
    gate.held.add("control")
    assert gate.ordered_verdict(cmd, v).action == "confirm"


SCRIPT = [f'{LINES}\n{LINE}\ndone "typed"\n']
TASK = "The report needs its closing lines"


def test_a_shared_word_takes_paragraphs_without_asking(monkeypatch):
    ran, asked = asyncio.run(drive(monkeypatch, SCRIPT, lambda line: WORD, first=WORD, shared="WINWORD", task=TASK))
    assert asked == [] and ran == [LINES, LINE]


def test_a_shared_mail_and_the_whole_desktop_ask(monkeypatch):
    ran, asked = asyncio.run(
        drive(monkeypatch, SCRIPT, lambda line: OUTLOOK, first=OUTLOOK, shared="OUTLOOK", task=TASK)
    )
    assert ran == [] and asked
    ran, asked = asyncio.run(drive(monkeypatch, SCRIPT, lambda line: WORD, first=WORD, app_after="winword", task=TASK))
    assert ran == [] and asked
