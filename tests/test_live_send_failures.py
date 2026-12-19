"""A failed audio or frame send no longer ends that Live loop for good.

LiveAgent._audio and _frames had no error handling: one send that raised (the
provider's socket being replaced mid-session) ended the loop while the app
still showed the microphone on. Now the chunk or frame is dropped and counted
(metrics.send_errors), the next one goes, and only sends that keep failing for
SEND_FAIL_S end Live through the provider-disconnect path (live.state off,
with an error). The scripted fake backend, no network."""

import asyncio
from io import BytesIO

from PIL import Image

from freefall.live import resolve
from freefall.live.agent import LiveAgent
from freefall.types import Frame

from test_live import local_session


def jpeg(color):
    b = BytesIO()
    Image.new("RGB", (1280, 831), color).save(b, "JPEG")
    return b.getvalue()


def loud(ms=40):
    return b"\x00\x40" * (24 * ms)  # PCM16 at a quarter of full scale: voiced


async def started(monkeypatch, fail_s=5.0):
    monkeypatch.setattr(LiveAgent, "SEND_FAIL_S", fail_s)
    # These tests are about the frame send path: every frame goes to the
    # model, also while a screen list could stand in for it.
    monkeypatch.setattr(resolve, "LIVE_FRAMES_WITH_LIST", True)
    s, _ = local_session()
    states = []

    async def emit(kind, **data):
        if kind == "live.state":
            states.append(data)

    s.emit = emit
    await s.live_start()
    return s, states


def test_a_failed_audio_chunk_is_dropped_and_the_microphone_goes_on(monkeypatch):
    async def run():
        s, states = await started(monkeypatch)
        agent = s.live
        sent, calls = [], [0]
        real = agent.backend.send_audio

        async def flaky(pcm, rate):
            calls[0] += 1
            if calls[0] <= 2:
                raise ConnectionError("socket replaced")
            sent.append(len(pcm))
            await real(pcm, rate)

        agent.backend.send_audio = flaky
        try:
            for _ in range(5):
                agent.feed_audio(loud())
            async with asyncio.timeout(2):
                while len(sent) < 3:
                    await asyncio.sleep(0.01)
            assert not agent.loops[2].done()  # the audio loop is still running
            assert agent.metrics.send_errors == 2
            assert any("audio send: ConnectionError" in e for e in agent.metrics.errors)
            assert agent.summary()["send_errors"] == 2
            assert s.live is agent and [st["on"] for st in states] == [True]
        finally:
            await s.live_stop()

    asyncio.run(run())


def test_a_failed_frame_is_dropped_and_the_next_one_goes(monkeypatch):
    async def run():
        s, states = await started(monkeypatch)
        agent = s.live
        calls, sent = [0], []

        async def flaky(frame, note=""):
            calls[0] += 1
            if calls[0] == 1:
                raise ConnectionError("socket replaced")
            sent.append(frame.seq)
            return True

        agent.backend.send_frame = flaky
        try:
            async with asyncio.timeout(4):
                for i, color in enumerate(("red", "blue", "green"), 2):
                    s.ring.push(Frame(jpeg(color), 1280, 831, s.clock.now() + i, seq=i))
                    await asyncio.sleep(1.1)  # the fake's 1 fps pacing
                    if sent:
                        break
            assert sent, "a frame went out after the failed one"
            assert not agent.loops[1].done()
            assert agent.metrics.send_errors == 1 and s.live is agent
        finally:
            await s.live_stop()

    asyncio.run(run())


def test_audio_sends_that_keep_failing_end_live_with_an_error(monkeypatch):
    async def run():
        s, states = await started(monkeypatch, fail_s=0.2)
        agent = s.live

        async def down(pcm, rate):
            raise ConnectionError("no socket")

        agent.backend.send_audio = down
        async with asyncio.timeout(3):
            while s.live is not None:
                agent.feed_audio(loud())
                await asyncio.sleep(0.02)
        assert states[-1]["on"] is False and states[-1]["error"]
        assert any("audio sends failed" in e for e in agent.metrics.errors)
        assert agent.closed

    asyncio.run(run())


def test_frame_sends_that_keep_failing_end_live_with_an_error(monkeypatch):
    async def run():
        s, states = await started(monkeypatch, fail_s=0.0)
        agent = s.live

        async def down(frame, note=""):
            raise ConnectionError("no socket")

        agent.backend.send_frame = down
        s.ring.push(Frame(jpeg("red"), 1280, 831, s.clock.now() + 1, seq=2))
        async with asyncio.timeout(4):
            while s.live is not None:
                await asyncio.sleep(0.02)
        assert states[-1]["on"] is False and states[-1]["error"]
        assert any("frame sends failed" in e for e in agent.metrics.errors)

    asyncio.run(run())
