"""Short changes visible to the client between provider pictures. No network or desktop."""

import asyncio
from io import BytesIO

from PIL import Image

from freefall.live import agent as live
from freefall.live.base import LiveEvent
from freefall.live.changes import ChangeMemory
from freefall.types import Frame
from test_live import local_session


def capture(t, flash=False, display=1, generation=0):
    image = Image.new("RGB", (180, 120), "white")
    if flash:
        image.paste("red", (10, 10, 30, 25))
    out = BytesIO()
    image.save(out, "JPEG")
    return Frame(out.getvalue(), *image.size, t, meta={"display": display, "hold_generation": generation})


def test_expiry_and_limits():
    history = ChangeMemory()
    frame = capture(0)
    for n in range(160):
        frame.t = n / 10
        history.observe(frame, object(), (0, 0, 180, 120))
    assert len(history.events) == 120
    recent = history.recent(16)
    assert len(recent) == 12
    assert recent[-1] == {"age_ms": 100, "region": "wide area"}
    assert len(history.recent(45.5)) == 4
    assert history.recent(46) == []
    assert history.thumb is None


async def until(predicate):
    async with asyncio.timeout(3):
        while not predicate():
            await asyncio.sleep(0.01)


def test_opt_in_catches_a_flash_and_its_reversal_without_forwarding_extra_pictures():
    async def run():
        s, _ = local_session()
        s.cfg.live_visual_changes = True
        await s.live_start()
        a = s.live
        try:
            assert "recent_changes" in a.backend.tools
            # A long picture interval makes this independent of scheduler timing.
            a.backend.max_fps = 0.1
            await until(lambda: a.frames_out == 1)
            for flash in (False, True, False):
                s.ring.push(capture(s.clock.now(), flash))
            await until(lambda: len(a.changes.events) == 2)
            ev = LiveEvent("tool_call", name="recent_changes", call_id="recent")
            await a._on_event(ev)
            await until(lambda: a.backend.results)
            result = a.backend.results[-1][1]
            assert [e["region"] for e in result["changes"]] == ["top left", "top left"]
            assert all(set(e) == {"region", "age_ms"} for e in result["changes"])
            assert a.frames_out == 1
            assert "top left" not in str(a.trace) and "top left" not in str(a._answered)
            s.note_frames_held("sensitive field")
            assert a.changes.thumb is None and not a.changes.events
            assert not (await a.tool_recent_changes())["ok"]
            await a._on_event(ev)
            assert not a.backend.results[-1][1]["ok"]
            s.note_frames_held(None)
            assert not (await a.tool_recent_changes())["ok"]
            s.ring.push(capture(s.clock.now(), True, generation=1))
            await until(lambda: a.changes.thumb is not None)
            assert (await a.tool_recent_changes())["changes"] == []
            s.ring.push(capture(s.clock.now(), generation=1))
            await until(lambda: a.changes.events)
            s.ring.push(capture(s.clock.now(), True, display=2, generation=1))
            assert not (await a.tool_recent_changes())["ok"]
            await until(lambda: a.changes.scope is not None and a.changes.scope[0] == 2)
            assert (await a.tool_recent_changes())["changes"] == []
        finally:
            await s.live_stop()
        assert a.changes.thumb is None and not a.changes.events
        assert not (await a.tool_recent_changes())["ok"]

    asyncio.run(run())


def test_default_session_has_no_history_or_query():
    async def run():
        s, _ = local_session()
        await s.live_start()
        try:
            assert "recent_changes" not in s.live.backend.tools
            assert s.live.changes is None
            assert not (await s.live.tool_recent_changes())["ok"]
        finally:
            await s.live_stop()

    asyncio.run(run())


def test_first_flash_uses_the_buffered_opening_picture_without_replaying_earlier_history():
    async def run():
        s, _ = local_session()
        s.cfg.live_visual_changes = True
        s.ring.push(capture(s.clock.now(), True))
        s.ring.push(capture(s.clock.now()))
        await s.live_start()
        try:
            a = s.live
            s.ring.push(capture(s.clock.now(), True))
            s.ring.push(capture(s.clock.now()))
            await until(lambda: len(a.changes.events) >= 2)
            assert [area for _, area in a.changes.events] == ["top left", "top left"]
        finally:
            await s.live_stop()

    asyncio.run(run())


def test_delayed_monitor_metadata_preserves_history_but_a_moving_crop_resets_it():
    async def run():
        s, _ = local_session()
        s.cfg.live_visual_changes = True
        await s.live_start()
        a = s.live

        async def push(flash, x):
            f = capture(s.clock.now(), flash, display=1)
            f.meta["client_ts"] = 1
            s.ring.push(f)
            await asyncio.sleep(0.005)
            assert not (await a.tool_recent_changes())["ok"]
            f.meta.update(display=2, region=[x, 0, 180, 120], meta_received=True)
            s.ring.notify()
            await until(lambda: a.changes.last == f.t)

        try:
            await push(False, 200)
            await push(True, 200)
            await push(False, 200)
            assert len((await a.tool_recent_changes())["changes"]) == 2
            await push(True, 220)
            assert (await a.tool_recent_changes())["changes"] == []
        finally:
            await s.live_stop()

    asyncio.run(run())


def test_hold_during_comparison_invalidates_the_inflight_result(monkeypatch):
    async def run():
        s, _ = local_session()
        s.cfg.live_visual_changes = True
        await s.live_start()
        a = s.live
        try:
            s.ring.push(capture(s.clock.now()))
            await until(lambda: a.changes.thumb is not None)
            original = live.to_thread
            started = asyncio.Event()
            release = asyncio.Event()

            async def delayed(fn, *args, **kwargs):
                if fn == a._examine and args[1] is a.changes.thumb and args[1] is not None:
                    started.set()
                    await release.wait()
                return await original(fn, *args, **kwargs)

            monkeypatch.setattr(live, "to_thread", delayed)
            s.ring.push(capture(s.clock.now(), True))
            await asyncio.wait_for(started.wait(), 3)
            s.note_frames_held("sensitive field")
            s.note_frames_held(None)
            s.ring.push(capture(s.clock.now(), generation=1))
            release.set()
            await until(lambda: a.changes.scope is not None and a.changes.scope[-1] == 1)
            assert (await a.tool_recent_changes())["changes"] == []
        finally:
            await s.live_stop()

    asyncio.run(run())


def test_identical_frame_after_metadata_timeout_recovers_only_same_view_changes(monkeypatch):
    async def run():
        s, _ = local_session()
        s.cfg.live_visual_changes = True
        timed_out = asyncio.Event()
        wait_for = s.ring.wait_for

        async def watch_timeout(predicate, timeout, poll=None):
            result = await wait_for(predicate, timeout, poll)
            if timeout == live.META_GRACE_S and result is None:
                timed_out.set()
            return result

        monkeypatch.setattr(s.ring, "wait_for", watch_timeout)
        await s.live_start()
        a = s.live

        async def missed_then_repeated(flash, display):
            timed_out.clear()
            late = capture(s.clock.now(), flash)
            late.meta["client_ts"] = 1
            s.ring.push(late)
            await asyncio.wait_for(timed_out.wait(), 3)
            assert not (await a.tool_recent_changes())["ok"]
            late.meta.update(display=display, meta_received=True)
            s.ring.notify()
            repeat = capture(s.clock.now(), flash, display)
            repeat.meta.update(client_ts=2, meta_received=True)
            repeat.changed = repeat.jpeg != late.jpeg
            assert not repeat.changed
            s.ring.push(repeat)
            await until(lambda: a.changes.last == repeat.t)

        try:
            s.ring.push(capture(s.clock.now()))
            await until(lambda: a.changes.thumb is not None)
            await missed_then_repeated(True, 1)
            assert [e["region"] for e in (await a.tool_recent_changes())["changes"]] == ["top left"]
            await missed_then_repeated(False, 2)
            assert (await a.tool_recent_changes())["changes"] == []
        finally:
            await s.live_stop()

    asyncio.run(run())
