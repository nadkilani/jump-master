"""A spoken "stop", and talking over a running act, work on every Live model,
not only the full-duplex one. Measured with real Gemini Live (gemini-live-1):
after "stop" a five-line act ran on for about four seconds and pressed Save in
5 of 5 runs, because only the duplex backend listened for it."""

import asyncio
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

from freefall.capture.ring import FrameRing
from freefall.clock import SessionClock
from freefall.live.agent import BARGED_IN, LiveAgent
from freefall.live.base import LiveEvent
from freefall.live.resolve import Resolver
from freefall.live.fake import FakeLiveBackend
from freefall.types import Frame


def agent(line_s=0.05):
    ran = []

    async def act(lines):
        await asyncio.sleep(line_s)
        ran.append(lines[0])
        return [f"{lines[0]} (ok)"]

    @contextmanager
    def live_turn():
        yield True

    ring = FrameRing()
    clock = SessionClock()
    ring.push(Frame(b"jpeg", 100, 100, clock.now()))
    stop = AsyncMock()
    session = SimpleNamespace(ring=ring, clock=clock, live_act=act, live_turn=live_turn, emit=AsyncMock(), stop=stop)
    a = LiveAgent(session, FakeLiveBackend(), None, None)
    assert a.duplex is False
    a._resolve_line = AsyncMock(side_effect=lambda line: (line, None))
    a._reply = AsyncMock()
    return a, ran, stop


LINES = ['click @"Name"', 'type "Ann"', 'click @"Email"', 'type "ann@example.com"', 'click @"Save"']


async def start_act(a):
    await a._on_event(LiveEvent("tool_call", call_id="c1", name="act", args={"lines": LINES}))
    await asyncio.sleep(0.07)  # the first line has run, the second is under way


def test_talking_over_a_running_act_stops_it_before_the_next_line():
    a, ran, _ = agent()

    async def run():
        await start_act(a)
        await a._on_event(LiveEvent("activity", active=True))
        await asyncio.sleep(0.4)

    asyncio.run(run())
    assert 'click @"Save"' not in ran and len(ran) <= 2, ran
    result = a._reply.await_args.args[1]
    assert result == {"ok": False, "error": BARGED_IN}


def test_a_spoken_stop_in_pieces_stops_after_a_moment_and_refuses_what_comes_late():
    a, _, stop = agent()
    a.STOP_SETTLE_S = 0.05

    async def run():
        await a._on_event(LiveEvent("transcript_in", text=" Stop", final=False))
        assert stop.await_count == 0, "waits for the rest of the sentence"
        await a._on_event(LiveEvent("transcript_in", text=".", final=False))
        await asyncio.sleep(0.12)
        assert stop.await_count == 1 and a.heard_stop
        await a._on_event(LiveEvent("tool_call", call_id="c2", name="act", args={"lines": ['click @"Save"']}))
        await asyncio.sleep(0.05)

    asyncio.run(run())
    assert "the user said stop" in a._reply.await_args.args[1]["error"]


def test_stop_the_music_is_a_request_not_a_stop():
    a, _, stop = agent()
    a.STOP_SETTLE_S = 0.05

    async def run():
        await a._on_event(LiveEvent("transcript_in", text="Stop", final=False))
        await a._on_event(LiveEvent("transcript_in", text=" the music", final=False))
        await asyncio.sleep(0.12)

    asyncio.run(run())
    assert stop.await_count == 0 and not a.heard_stop


def test_a_finished_stop_stops_at_once_and_the_next_words_lift_it():
    a, _, stop = agent()

    async def run():
        await a._on_event(LiveEvent("transcript_in", text="stop", final=True))
        assert stop.await_count == 1 and a.heard_stop
        await a._on_event(LiveEvent("activity", active=True))
        assert not a.heard_stop

    asyncio.run(run())


def test_tool_act_refuses_superseded_request_epoch_after_resolution():
    a, ran, _ = agent()
    a.user_inputs = 1

    async def slow_resolve(line):
        # A new user correction arrives while target resolution is in flight.
        await a.request_text("Actually click Red")
        return line, None

    a._resolve_line = slow_resolve

    result = asyncio.run(a.tool_act(['click @"Blue"']))
    assert result == {"ok": False, "done": [], "error": BARGED_IN}
    assert ran == []


def test_tool_act_refuses_action_if_heard_stop_sets_during_resolution():
    a, ran, _ = agent()

    async def slow_resolve(line):
        a.heard_stop = True
        return line, None

    a._resolve_line = slow_resolve

    result = asyncio.run(a.tool_act(['click @"Save"']))
    assert result["ok"] is False and "the user said stop" in result["error"]
    assert ran == []


def test_late_transcript_of_the_same_words_does_not_refuse_the_act():
    # OpenAI sends the transcript after the call: it can open a new utterance.
    a, ran, _ = agent()

    async def slow_resolve(line):
        await a._on_event(LiveEvent("transcript_in", text="Click save", final=True))
        return line, None

    a._resolve_line = slow_resolve
    assert asyncio.run(a.tool_act(['click @"Save"']))["ok"] is True
    assert ran == ['click @"Save"']


def test_the_server_ending_its_own_voice_leaves_a_running_act_alone():
    a, ran, _ = agent()

    async def run():
        await a._on_event(LiveEvent("activity", active=True))  # this service reports speech itself
        await start_act(a)
        await a._on_event(LiveEvent("interrupted"))
        await asyncio.sleep(0.4)

    asyncio.run(run())
    assert 'click @"Save"' in ran
    assert a._reply.await_args.args[1]["ok"] is True


def test_interrupted_stops_the_act_when_the_service_never_reports_speech():
    a, ran, _ = agent()

    async def run():
        await start_act(a)
        await a._on_event(LiveEvent("interrupted"))
        await asyncio.sleep(0.4)

    asyncio.run(run())
    assert 'click @"Save"' not in ran and len(ran) <= 2, ran
    assert a._reply.await_args.args[1] == {"ok": False, "error": BARGED_IN}


def test_a_control_named_by_role_is_refused_when_a_dialog_covers_it():
    a, _, _ = agent()
    save = {"role": "button", "title": "Save", "x": 100, "y": 95, "w": 100, "h": 30}
    over = {"role": "button", "title": "Delete all", "x": 90, "y": 90, "w": 120, "h": 40, "layer": "dialog"}

    async def query():
        return [over, save]

    async def run():
        a.resolver = Resolver(query, None, lambda: None)
        return await a._described("button 'Save'")

    found, error = asyncio.run(run())
    assert found is None and "covered" in error
