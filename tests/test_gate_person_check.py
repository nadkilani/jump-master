"""A site's "are you a person" check is the person's to pass: the gate refuses the press, whatever the score or the mode."""

import asyncio
from pathlib import Path

import pytest

from brain_host import as_brain_host
from freefall.commands import parse_line
from freefall.decide.fake import FakeDecider
from freefall.providers import fake
from freefall.safety.gate import PERSON_CHECK_REASON, SafetyGate
from freefall.server import dispatch
from test_background_recovery import planner
from test_elements import payload
from test_server import ack, client, send, until


def el(name, role="checkbox", **kw):
    return dict(n=4, role=role, title=name, x=10, y=10, w=20, h=20, **kw)


def judge(line, target, confirmations=True, **kw):
    cmd = parse_line(line, elements={4: target})
    if cmd.verb.startswith("el_"):
        cmd.args["element"] = target
    else:
        kw = {"targets": [target], **kw}
    return asyncio.run(SafetyGate(FakeDecider([0.0] * 9), confirmations=confirmations, platform="macos").assess(cmd, **kw))


@pytest.mark.parametrize("name, role", [
    ("I'm not a robot", "checkbox"), ("I’m not a robot", "AXCheckBox"), ("Verify you are human", "checkbox"),
    ("Press & Hold", "button"), ("Press and hold", "button"), ("Confirm you're a real person", "button"),
    ("Recaptcha requires verification. I'm not a robot", "checkbox"), ("I am human", "checkbox"),
    ("Verify I'm human", "button"), ("Verify you are human by ticking the box", "checkbox"),
    ("Ich bin ein Mensch", "checkbox"), ("Je suis humain", "checkbox"), ("Soy humano", "checkbox"), ("Human Verification", "button"), ("Slide to verify", "button"),
    ("Vérifiez que vous êtes humain", "checkbox"), ("Bestätigen Sie, dass Sie ein Mensch sind", "checkbox"),
    ("Verifica di essere umano", "checkbox"), ("Verifique que es humano", "checkbox"), ("Ich bin kein Roboter", "checkbox"),
    ("Je ne suis pas un robot", "checkbox"),
])
@pytest.mark.parametrize("line", ["press #4", "click 15 15", "hold mouse", "press space", "press return"])
def test_no_line_passes_the_check(line, name, role):
    for confirmations in (True, False):
        v = judge(line, el(name, role), confirmations)
        assert (v.action, v.reason) == ("deny", PERSON_CHECK_REASON)


@pytest.mark.parametrize("name, role", [
    ("I'm not a robot: how bots changed the web", "link"), ("Verify you are human - Newsletter", "row"),
    ("Verify email", "button"), ("Robot vacuum", "checkbox"), ("Confirm your address", "button"),
    ("Press", "button"), ("Holding", "checkbox"), ("Human resources", "button"),
    ("Press and hold to record", "button"), ("Enable reCAPTCHA", "checkbox"), ("About reCAPTCHA", "button"),
    ("I confirm that you are the authorised person", "checkbox"),
    ("I am a person with a disability", "checkbox"), ("Tell us if you are a person living alone", "checkbox"),
    ("I am a human resources manager", "radio"), ("Confirm you are a person with a pass", "checkbox"),
    ("El error es humano", "checkbox"), ("Human verification settings", "button"), ("Verify slides", "button"),
])
def test_what_only_sounds_like_one_is_judged_as_before(name, role):
    assert judge("press #4", el(name, role)).action != "deny"


def test_looking_at_it_is_fine():
    assert judge("move 15 15", el("I'm not a robot")).action == "allow"


def test_a_press_known_to_land_there_without_a_table_is_refused_too():
    cmd = parse_line("click 15 15")
    v = asyncio.run(SafetyGate(FakeDecider([0.0]), platform="macos").assess(cmd, seen=[el("I'm not a robot")]))
    assert v.action == "deny"


def test_the_task_goes_on_and_asks_the_person_to_pass_it(monkeypatch):
    """A refusal used to end the task: the person could not tick the box and carry on."""
    as_brain_host(monkeypatch, "macos")
    seen = []
    planner(monkeypatch, [["press #4"], ['say "Please tick the box, then tell me."', 'done "Waiting for you"']], seen)

    async def run():
        async with client("background", target_app="Browser", platform="macos") as (ws, s):
            s.cfg.provider = "openrouter:test/planner"
            await send(ws, "ax.elements", **payload(el("I'm not a robot"), size=(128, 96)))
            await send(ws, "input.text.append", text="sign me up")
            lines = []
            for _ in range(2):
                cmd = (await until(ws, "computer.commands"))["cmds"][0]
                lines.append(cmd["line"])
                await ack(ws, cmd)
            await until(ws, "task.updated", state="done")
            assert not s.stopped
            return lines

    lines = asyncio.run(run())
    assert lines == ['say "Please tick the box, then tell me."', 'done "Waiting for you"']
    assert f"press #4 did not run (refused): {dispatch.PERSON_CHECK_HINT}" in seen[1][1]


def test_the_words_the_model_is_told_are_the_ones_the_app_calls_the_person_for():
    said = (Path(__file__).parents[1] / "pc/features/DeskPerson.cs").read_text(encoding="utf-8")
    words = "asks for a check that you are a person"
    assert words in dispatch.PERSON_CHECK_HINT and words in said


def test_a_script_does_not_go_on_as_if_it_was_pressed(monkeypatch):
    """Local commands: the next line of a script says "completed"."""
    as_brain_host(monkeypatch, "macos")

    async def run():
        async with client("background", target_app="Browser", platform="macos") as (ws, s):
            s.cfg.provider = "fake:click"
            monkeypatch.setitem(fake.SCRIPTS, "click", ["press #4", 'done "Completed"'])
            await send(ws, "ax.elements", **payload(el("I'm not a robot"), size=(128, 96)))
            await send(ws, "input.text.append", text="tick the box for me")
            assert PERSON_CHECK_REASON in (await until(ws, "error"))["message"]
            assert s.stopped

    asyncio.run(run())
