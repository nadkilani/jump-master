"""The app announces its control table under one name, and the brain asks for that same name.

It asked for "elements" while every client says "ax.elements", so "click Save" always went to the model."""

import asyncio
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_elements import payload
from test_instant import NoNetwork, ack, as_brain_host, client, frame, send, until

ROOT = Path(__file__).parents[1]


def test_every_capability_the_brain_asks_for_is_one_a_client_can_have():
    known = set(json.loads((ROOT / "protocol/freefall-protocol.v1.json").read_text(encoding="utf-8"))["x-capabilities"])
    code = (ROOT / "src/freefall/server/session.py").read_text(encoding="utf-8")
    asked = set(re.findall(r'"([\w.]+)" (?:not )?in self\.capabilities', code))
    assert "ax.elements" in asked and asked <= known


TABLE = {
    1: dict(role="button", title="Save", x=1, y=1, w=9, h=9),
    2: dict(role="field", title="Subject", x=1, y=20, w=9, h=9),
    4: dict(role="row", title="Reports", x=1, y=60, w=9, h=9),
    5: dict(role="button", title="Reports", x=20, y=60, w=9, h=9),
    3: dict(role="field", title="Search", x=1, y=40, w=9, h=9),
}


@pytest.mark.parametrize("mode, text, kind", [
    ("background", "click Save", "click_element"),
    ("background", "press the Save button", "click_element"),
    # What to type, and in which box, is for the model: these are the request's words, not the text.
    ("background", "type my address in Subject", None),
    ("background", "type hello in Subject", None),
    ("background", "search for flights to Rome", None),
    ("background", "click Send", None),
    ("background", "click Reports", None),  # a row and a button: the model looks which one is meant
    ("background", "click the Reports button", "click_element"),
    ("guide", "click Save", None),
])
def test_a_named_control_needs_no_model(monkeypatch, mode, text, kind):
    as_brain_host(monkeypatch, "macos")
    net, planned, began = NoNetwork(monkeypatch), [], []

    def to_the_model(*args, **kwargs):
        planned.append(1)
        raise ValueError("test: reached the model")

    monkeypatch.setattr("freefall.server.session.get_provider", to_the_model)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    async def run():
        async with client("background") as (_ws, s):
            monkeypatch.setattr(type(s), "private_capture", True)
            monkeypatch.setattr(s, "validate_mode", lambda _mode: None)  # this client offers no Guide
            monkeypatch.setattr(s, "start_instant", lambda t, intent, *a, **k: began.append(intent.kind))
            s.capabilities = {"ax.query", "ax.elements"}
            s.elements = SimpleNamespace(latest=SimpleNamespace(elements=TABLE))
            try:
                await s.start(text, mode=mode)
            except ValueError as exc:
                assert "reached the model" in str(exc)
            s.elements = None

    asyncio.run(run())
    assert began == ([kind] if kind else []) and bool(planned) is (kind is None)
    assert net.calls == []


def test_local_commands_and_playbooks_find_the_control_themselves(monkeypatch):
    """They refuse a name that two controls have; the short cut would take the button."""
    began = []

    async def run():
        async with client("background", provider="fake:controls") as (_ws, s):
            monkeypatch.setattr(type(s), "private_capture", True)
            s.target_app = "Word"
            monkeypatch.setattr(s, "start_instant", lambda t, intent, *a, **k: began.append(intent.kind))
            monkeypatch.setattr(s, "brain", lambda *a, **k: (_ for _ in ()).throw(ValueError("test: planned")))
            s.capabilities = {"ax.query", "ax.elements"}
            s.elements = SimpleNamespace(latest=SimpleNamespace(elements=TABLE))
            with pytest.raises(ValueError, match="test: planned"):
                await s.start("click Save", mode="background")
            s.elements = None

    as_brain_host(monkeypatch, "macos")
    asyncio.run(run())
    assert began == []


@pytest.mark.parametrize("error, key, handed", [
    ("stale_target", True, True),  # the screen moved: nothing was sent, so the model looks and does it
    ("off_target_element: not here", True, True),
    ("post_failed: half sent", True, False),  # may have arrived: never twice
    ("stale_target", False, False),
    (None, True, False),
])
def test_a_shortcut_that_reached_nothing_is_done_by_the_model(monkeypatch, error, key, handed):
    as_brain_host(monkeypatch, "macos")
    if key:
        monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    else:
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    planned, errors = [], []

    async def run():
        async with client("background", decider="fake") as (ws, s):
            monkeypatch.setattr(type(s), "private_capture", True)
            s.capabilities = {"ax.query", "ax.elements"}

            async def plan(b, t, routine=None):
                planned.append((t.title, type(b.provider).__name__))
                s.tasks.done(t.id)

            monkeypatch.setattr(s, "plan", plan)
            await send(ws, "ax.elements", **payload(dict(n=1, role="button", title="Save", x=1, y=1, w=9, h=9), size=(128, 96)))
            await send(ws, "input.text.append", text="click Save")
            c = (await until(ws, "computer.commands"))["cmds"][0]
            assert c["line"].startswith("press #1")
            await ack(ws, c, ok=error is None, error=error)
            await ws.send(frame(18))  # the next picture of the app
            await send(ws, "media.frame.meta", seq=18, display=7)
            await asyncio.wait_for(s.job, 3)
            errors.extend(s.stopped)

    asyncio.run(run())
    assert [title for title, _ in planned] == (["click Save"] if handed else [])
    assert "NoModel" not in str(planned)
    assert bool(errors) is (error is not None and not handed)


def test_a_click_the_person_declines_is_not_done_and_not_given_to_the_model(monkeypatch):
    as_brain_host(monkeypatch, "macos")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    async def run():
        async with client("background", decider="fake") as (ws, s):
            monkeypatch.setattr(type(s), "private_capture", True)
            s.capabilities = {"ax.query", "ax.elements"}
            monkeypatch.setattr(s, "plan", None)
            button = dict(n=1, role="button", title="Send", x=1, y=1, w=9, h=9)
            await send(ws, "ax.elements", **payload(button, size=(128, 96)))
            await send(ws, "input.text.append", text="press Send")
            asked = await until(ws, "confirm.request")
            await send(ws, "confirm.reply", confirm_id=asked["confirm_id"], approved=False)
            assert "you did not allow it" in (await until(ws, "error"))["message"]
            await asyncio.wait_for(s.job, 3)
            assert s.sent_cmd_id is None and s.stopped

    asyncio.run(run())
