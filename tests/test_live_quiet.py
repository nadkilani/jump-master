"""Silence stays on the PC while a service that bills it listens (live/quiet.py).

The voices are the recordings in tests/fixtures/voice, played softly over the
hiss of a room. The scripted fake backend, no network."""

import array
import asyncio
import random
import wave
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from freefall.live import quiet
from freefall.live.fake import FakeLiveBackend
from freefall.live.gemini import GeminiLiveBackend
from freefall.live.quiet import RATE, QuietGate

from test_live import local_session

VOICES = Path(__file__).parent / "fixtures" / "voice"
CHUNK = 960  # samples in 40 ms
rng = random.Random(7)


@pytest.fixture(autouse=True)
def the_same_room():
    rng.seed(7)  # about once in ten minutes the hiss itself passes for a voice: not here


def pcm(samples):
    return array.array("h", [round(x) for x in samples]).tobytes()


def hiss(seconds, level=40):
    return [rng.gauss(0, level) for _ in range(round(seconds * RATE))]


def voice(name, peak):
    """A recording at 24 kHz with this peak."""
    with wave.open(str(VOICES / f"{name}.wav")) as w:
        a = array.array("h", w.readframes(w.getnframes()))
        step = w.getframerate() / RATE
    top = max(abs(x) for x in a)
    return [a[int(i * step)] * peak / top for i in range(int(len(a) / step))]


def hear(gate, samples):
    """The chunks as they arrive: how many went out at each."""
    data = pcm(samples)
    return [len(gate.hear(data[i : i + CHUNK * 2])) for i in range(0, len(data) - CHUNK * 2 + 1, CHUNK * 2)]


def test_an_empty_room_is_not_sent_after_ten_seconds():
    gate = QuietGate()
    went = hear(gate, hiss(30))
    assert all(went[: round(quiet.HOLD_S * 25) - 1])  # a pause to think is still heard
    assert not any(went[round(quiet.HOLD_S * 25) + 5 :])


@pytest.mark.parametrize("name", ["en_stop", "en_fast", "en_open_type", "fr_stop", "ar_open_type"])
def test_a_soft_voice_after_the_quiet_goes_out_whole(name):
    gate = QuietGate()
    hear(gate, hiss(15))
    assert not gate.open
    said = voice(name, 500)  # 1.5 percent of full scale
    went = hear(gate, [a + b for a, b in zip(said, hiss(len(said) / RATE))])
    first = next(i for i, n in enumerate(went) if n)
    assert went[first] >= first + 1 + 10  # all of the voice so far, and what came before it
    assert all(n == 1 for n in went[first + 1 :])  # then every chunk as it comes


def test_one_key_press_does_not_open_it():
    gate = QuietGate()
    hear(gate, hiss(15))
    assert not any(hear(gate, voice("en_stop", 9000)[:CHUNK] + hiss(1)))


async def quiet_agent(monkeypatch):
    monkeypatch.setattr(FakeLiveBackend, "bills_silence", True, raising=False)
    s, _ = local_session()
    await s.live_start()
    backend = s.live.backend
    calls = []

    async def send_audio(data, rate):
        calls.append(data)

    async def audio_pause():
        calls.append("pause")

    backend.send_audio, backend.audio_pause, backend.idle_s = send_audio, audio_pause, 0.0
    return s, calls


async def feed(agent, samples):
    data = pcm(samples)
    for i in range(0, len(data) - CHUNK * 2 + 1, CHUNK * 2):
        agent.feed_audio(data[i : i + CHUNK * 2])
        if agent.audio_q.qsize() > 100:
            await asyncio.sleep(0.01)
    async with asyncio.timeout(5):
        while agent.audio_q.qsize():
            await asyncio.sleep(0.01)


def test_live_tells_the_service_of_the_pause_and_counts_only_what_it_sent(monkeypatch):
    async def run():
        s, calls = await quiet_agent(monkeypatch)
        try:
            await feed(s.live, hiss(20))
            assert calls[-1] == "pause" and calls.count("pause") == 1
            assert s.live.metrics.audio_s == pytest.approx(quiet.HOLD_S, abs=0.2)
            # A minute with nothing sent: one silent chunk made here, never the room.
            s.live.backend.idle_s = 61.0
            await feed(s.live, hiss(0.04))
            assert calls[-2:] == [bytes(CHUNK * 2), "pause"]
            s.live.backend.idle_s = 0.0
            sent = len(calls)
            await feed(s.live, voice("en_open_type", 3000))
            assert len(calls) - sent > 50 and "pause" not in calls[sent:]
        finally:
            await s.live_stop()

    asyncio.run(run())


def test_what_was_kept_before_mute_never_goes_out(monkeypatch):
    async def run():
        s, calls = await quiet_agent(monkeypatch)
        try:
            await feed(s.live, hiss(15))
            aside = hiss(0.52)  # what the room holds just before Mute
            before = len(calls)
            await feed(s.live, aside)
            assert len(calls) == before
            private = {pcm(aside[i : i + CHUNK]) for i in range(0, len(aside) - CHUNK + 1, CHUNK)}
            s.live.mic_muted()
            await feed(s.live, voice("en_stop", 3000))
            assert len(calls) > before and not private & set(calls)
        finally:
            await s.live_stop()

    asyncio.run(run())


def test_a_send_that_fails_as_it_opens_costs_one_chunk(monkeypatch):
    async def run():
        s, calls = await quiet_agent(monkeypatch)
        try:
            await feed(s.live, hiss(15))
            sent, failures = s.live.backend.send_audio, [1]
            heard = len(calls)

            async def flaky(data, rate):
                if failures:
                    failures.pop()
                    raise ConnectionError("socket replaced")
                await sent(data, rate)

            s.live.backend.send_audio = flaky
            said = voice("en_open_type", 3000)
            await feed(s.live, said)
            await asyncio.sleep(0.05)
            spoken = [pcm(said[i : i + CHUNK]) for i in range(0, len(said) - CHUNK + 1, CHUNK)]
            assert calls[heard + 20 :][-len(spoken) :] == spoken  # in order, none missing
            assert s.live.metrics.send_errors == 1
        finally:
            await s.live_stop()

    asyncio.run(run())


def test_gemini_keeps_silence_here_and_says_when_the_microphone_pauses():
    backend = GeminiLiveBackend(api_key="test-key")
    assert backend.bills_silence is True
    backend.session = AsyncMock()
    asyncio.run(backend.audio_pause())
    backend.session.send_audio_end.assert_awaited_once()
