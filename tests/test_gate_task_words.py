"""The offline check as the session's own decider (the PC app's default): the words of
the task do not make every step ask, only the steps that do not say what they do."""

import asyncio

import pytest

from freefall.commands import parse_line
from freefall.decide.local import LocalDecider
from freefall.safety.gate import SafetyGate
from brain_host import as_brain_host

MAIL = "Task: Reply to Ana that Thursday works, do not send it"
ESSAY = "Task: Open the essay I have to submit on Friday and format the title"


@pytest.fixture(autouse=True)
def on_windows(monkeypatch):
    as_brain_host(monkeypatch, "windows")


def verdict(line, task, *targets):
    gate = SafetyGate(LocalDecider(), mode="risky", platform="windows")
    return asyncio.run(gate.assess(parse_line(line), None, task, targets=list(targets)))


def el(name, role="button", **more):
    return {"role": role, "title": name, **more}


@pytest.mark.parametrize("task", [MAIL, ESSAY])
@pytest.mark.parametrize(
    "line,target",
    [
        ("click 100 100", el("Inbox", "link")),
        ("click 100 100", el("Search mail", "edit")),
        ('type "Ana"', el("Search mail", "edit")),
        ("click 100 100", el("Bold")),
        ("click 100 100", el("Italic (Ctrl+I)")),
        ("click 100 100", el("Ana Lopez, Thursday, are you free at 3?", "row")),
        ("click 100 100", el("Problem set 4", "link")),
        ("click 100 100", el("受信トレイ", "link")),
        ('type "Thursday works for me."', el("Message body", "document")),
    ],
)
def test_a_step_that_says_what_it_is_runs_whatever_the_task_says(task, line, target):
    assert verdict(line, task, target).action == "allow"


@pytest.mark.parametrize("task", [MAIL, ESSAY])
@pytest.mark.parametrize(
    "line,targets",
    [
        ("click 100 100", [el("Send")]),
        ("click 100 100", [el("Submit assignment")]),
        ("click 100 100", [el("")]),
        ("click 100 100", [el("", ancestor="Message actions")]),
        ("click 100 100", [el("", id="toolbar-main")]),
        ("click 100 100", [el("\ue724")]),
        *(
            ("click 100 100", [el(name)])
            for name in ("OK", "OK (Enter)", "Next >", "Yes!", "Decline", "Maybe", "Turn in 2 files", "Finish quiz")
            + ("Change to anyone", "Book flight", "Save", "Invia", "Weiter", "確定", "Assignments and more")
        ),
        *(
            ("click 100 100", [el(name, "link")])
            for name in (
                "1. Finish attempt ...",
                "Take Quiz Again",
                "Not going",
                "Cancel registration",
                "\u041caybe",
                "Fínish quiz",
            )
            + (
                "Not attending",
                "I'm in",
                "Refund",
                "Bestätigen",
                "拒绝",
                "Vielleicht",
                "Maybe",
                "Decline",
                "Check out",
                "Antworten",
                "Далее",
                "はい",
            )
        ),
        ("click 100 100", [el("Undo (Decline)")]),
        ("click 100 100", [el("Next page")]),
        ("double 100 100", [el("setup.exe", "row")]),
        ("drag 10 10 100 100", [el("Archive 2026", "row")]),
        ("click 100 100", [el("Editor", "row")]),
        ('type "4111 1111 1111 1111"', [el("Card number", "field")]),
        ('type "123456"', [el("Verification code", "field")]),
        *(
            ('type "4111 1111 1111 1111"', [el(n, "field")])
            for n in ("Kartennummer", "Número de tarjeta", "卡号", "Digit 1")
        ),
        ("click 100 100", [el("ส่ง")]),  # Thai "send": no risk word covers the script
        ("click 100 100", [el("Inbox", "link"), el("")]),
        ("click 100 100", []),
        ('type "Thursday works for me."', []),
        ("press return", [el("Search mail", "edit")]),
        ("press space", [el("Bold")]),
    ],
)
def test_a_step_that_does_not_say_what_it_does_asks_in_such_a_task(task, line, targets):
    assert verdict(line, task, *targets).action == "confirm"


def test_the_words_typed_are_still_read():
    assert verdict('type "please send the money"', "Task: write a note", el("Message body", "edit")).action == "confirm"
