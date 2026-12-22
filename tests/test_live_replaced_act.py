"""A newer request replaces a running act: its next line does not run, and a
line still waiting (for a frame, the gate, the user's yes) is not sent. A typed
request always does. Words the service heard do only when they are plainly a
later request: a transcript may also come after the call it caused."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from freefall.live.agent import BARGED_IN
from freefall.live.base import LiveEvent
from freefall.live.gemini import GeminiLiveBackend, ProviderError
from freefall.safety.gate import SafetyGate, Verdict
from freefall.types import Frame
from test_live import jpeg, live_confirm_session, next_of
from test_live_spoke_again import QUIET, VOICE, agent, mic

LINES = ['click @"Blue"', 'click @"Save"']


def heard(text):
    return {"serverContent": {"inputTranscription": {"text": text}}}


DONE = {"serverContent": {"turnComplete": True}}
CALL = {"toolCall": {"functionCalls": [{"id": "c1", "name": "act", "args": {"lines": LINES}}]}}


async def gemini(a, *messages):
    """Gemini Live's own messages, through its adapter, to the agent."""
    left = list(messages)

    async def recv_message():
        if not left:
            raise ProviderError("no more")
        return left.pop(0)

    backend = GeminiLiveBackend(api_key="test")
    backend.session = SimpleNamespace(recv_message=recv_message)
    async for ev in backend.events():
        if ev.kind == "error":
            return
        await a._on_event(ev)


def act_with(before, after, voice=True):
    """An act whose first line is under way while `after` arrives, following
    0.4 s of voice (or none) that began after the call. `before`: what came
    before the call. The lines that ran, and the result the model got."""
    a, _ = agent()
    ran, started, release = [], asyncio.Event(), asyncio.Event()

    async def live_act(lines):
        started.set()
        await release.wait()
        ran.append(lines[0])
        return [f"{lines[0]} (ok)"]

    a.s.live_act = live_act

    async def run():
        async with asyncio.timeout(10):
            await mic(a, (VOICE, 0.4), (QUIET, 0.4))
            await gemini(a, *before, CALL)
            await started.wait()
            await mic(a, (VOICE if voice else QUIET, 0.4))
            await gemini(a, *after)
            release.set()
            await asyncio.gather(*a.tasks)

    asyncio.run(run())
    return ran, a.backend.results[-1][1]


@pytest.mark.parametrize("pieces", [["No, click Red"], ["No,", " click", " Red"]])
def test_a_correction_known_only_by_its_words_stops_the_act_before_its_next_line(pieces):
    ran, result = act_with([heard("Click Blue and save")], [DONE, *map(heard, pieces)])
    assert ran == LINES[:1]
    assert result == {"ok": False, "done": [f"{LINES[0]} (ok)"], "error": BARGED_IN}


@pytest.mark.parametrize(
    "before, after, voice",
    [
        # The words of the request itself come after its call, with a cough.
        ([], [DONE, heard("Click Blue and save")], True),
        # Late words with nobody talking since the call.
        ([heard("Click Blue")], [DONE, heard(" and save")], False),
        # More of the same utterance.
        ([heard("Click Blue")], [heard(" and save")], True),
    ],
)
def test_words_that_may_be_the_same_request_leave_the_act_alone(before, after, voice):
    ran, result = act_with(before, after, voice)
    assert ran == LINES and result["ok"] is True


def test_the_end_of_the_same_request_leaves_the_act_alone_when_only_its_start_had_come():
    """ "Click Blue" comes while the user still says "and save"; the rest comes
    after the call, following a cough."""
    a, _ = agent()
    ran, started, release = [], asyncio.Event(), asyncio.Event()

    async def live_act(lines):
        started.set()
        await release.wait()
        ran.append(lines[0])
        return [f"{lines[0]} (ok)"]

    a.s.live_act = live_act

    async def run():
        async with asyncio.timeout(10):
            await mic(a, (VOICE, 0.6))
            await gemini(a, heard("Click Blue"))
            await mic(a, (VOICE, 0.4), (QUIET, 0.4))
            await gemini(a, CALL)
            await started.wait()
            await mic(a, (VOICE, 0.2))
            await gemini(a, DONE, heard(" and save"))
            release.set()
            await asyncio.gather(*a.tasks)

    asyncio.run(run())
    assert ran == LINES


@pytest.mark.parametrize("waiting_for", ["frame", "yes"])
def test_a_typed_request_stops_a_line_that_is_waiting_to_be_sent(monkeypatch, waiting_for):
    async def run():
        s, sent = live_confirm_session(monkeypatch)
        await s.live_start()
        try:
            async with asyncio.timeout(5):
                if waiting_for == "frame":
                    s.fresh_after = s.clock.now()
                await s.live._on_event(
                    LiveEvent("tool_call", call_id="a1", name="act", args={"lines": ['type "pay now"']})
                )
                if waiting_for == "yes":
                    ask = await next_of(sent, "confirm.request")
                else:
                    while not s.acting:
                        await asyncio.sleep(0.01)
                await s.live.request_text("no, do not pay")
                if waiting_for == "yes":
                    reply = dict(confirm_id=ask["confirm_id"], approved=True)
                    await s.receive(json.dumps(dict(type="confirm.reply", data=reply)))
                else:
                    s.ring.push(Frame(jpeg(), 1280, 831, s.clock.now() + 0.1))
                await asyncio.gather(*s.live.tasks)
            assert s.live.backend.results[-1] == ("act", {"ok": False, "done": [], "error": BARGED_IN})
            kinds = [k for k, _ in list(sent._queue)]
            assert "computer.commands" not in kinds and "confirm.request" not in kinds
        finally:
            await s.close()

    asyncio.run(run())


def test_a_line_already_sent_when_the_request_is_typed_is_finished_and_reported(monkeypatch):
    async def run():
        s, sent = live_confirm_session(monkeypatch)
        allow = AsyncMock(return_value=Verdict("allow", "", 0.0, 1.0, "test"))
        monkeypatch.setattr(SafetyGate, "assess", allow)
        await s.live_start()
        try:
            async with asyncio.timeout(5):
                await s.live._on_event(
                    LiveEvent("tool_call", call_id="a1", name="act", args={"lines": ["press tab", "press return"]})
                )
                while (item := await sent.get())[0] != "computer.commands":
                    pass
                await s.live.request_text("stop there")
                ack = dict(cmd_id=item[1]["cmds"][0]["cmd_id"], at=1, ok=True)
                await s.receive(json.dumps(dict(type="computer.command.results", data=dict(results=[ack]))))
                await asyncio.gather(*s.live.tasks)
            assert s.live.backend.results[-1][1] == {"ok": False, "done": ["press tab (ok)"], "error": BARGED_IN}
        finally:
            await s.close()

    asyncio.run(run())
