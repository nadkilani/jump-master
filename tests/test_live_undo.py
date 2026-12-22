"""Tests for verified LiveAgent.undo() and platform-aware undo shortcuts."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager

from freefall.capture.ring import FrameRing
from freefall.clock import SessionClock
from freefall.config import Config
from freefall.live.agent import LiveAgent
from freefall.live.base import LiveEvent
from freefall.live.fake import FakeLiveBackend


class _StubSession:
    def __init__(self, platform: str = "windows", mode: str = "background", fail_next: str | None = None):
        self.platform = platform
        self.mode = mode
        self.fail_next = fail_next
        self.clock = SessionClock()
        self.ring = FrameRing()
        self.frames_held: str | None = None
        self.act_calls: list[list[str]] = []
        self.emitted: list[tuple[str, dict]] = []

    @contextmanager
    def live_turn(self):
        yield True

    async def emit(self, kind: str, **data):
        self.emitted.append((kind, data))

    async def live_act(self, lines: list[str]) -> list[str]:
        self.act_calls.append(list(lines))
        if self.fail_next is not None:
            err, self.fail_next = self.fail_next, None
            return [f"{lines[0]} (error: {err})"]
        return [f"{line} (ok)" for line in lines]


def _agent(platform: str = "windows", mode: str = "background", fail_next: str | None = None):
    sess = _StubSession(platform=platform, mode=mode, fail_next=fail_next)
    return LiveAgent(sess, FakeLiveBackend(), None, Config(), speak=False), sess


def test_undo_refuses_when_nothing_acted_or_read_only_or_held():
    async def go():
        a, sess = _agent()
        res = await a.undo()
        assert res == {"ok": False, "error": "Nothing to undo.", "remaining": 0}
        assert sess.act_calls == []

        for mode in ("dry-run", "guide"):
            ro, _ = _agent(mode=mode)
            ro.acted_count = 1
            r = await ro.undo()
            assert r["ok"] is False and mode in r["error"]

        held, _ = _agent()
        held.acted_count = 1
        held.s.frames_held = "password field"
        r = await held.undo()
        assert r["ok"] is False and "held" in r["error"].lower()

    asyncio.run(go())


def test_undo_sends_platform_shortcut_and_decrements_acted_count():
    async def go():
        win, wsess = _agent(platform="windows")
        act_res = await win.tool_act(lines=['type "hello"'])
        assert act_res["ok"] is True and win.acted_count == 1

        u1 = await win.undo()
        assert u1 == {"ok": True, "line": "press ctrl+z", "status": "press ctrl+z (ok)", "remaining": 0}
        assert wsess.act_calls[-1] == ["press ctrl+z"]

        u2 = await win.undo()
        assert u2 == {"ok": False, "error": "Nothing to undo.", "remaining": 0}

        mac, msess = _agent(platform="macos")
        await mac.tool_act(lines=['type "hello"'])
        um = await mac.undo()
        assert um == {"ok": True, "line": "press cmd+z", "status": "press cmd+z (ok)", "remaining": 0}
        assert msess.act_calls[-1] == ["press cmd+z"]

    asyncio.run(go())


def test_undo_preserves_count_when_client_refuses():
    async def go():
        a, _ = _agent(platform="windows")
        await a.tool_act(lines=['type "hello"'])
        assert a.acted_count == 1
        a.s.fail_next = "off_target_window"
        u = await a.undo()
        assert u["ok"] is False and "off_target_window" in u["error"]
        assert a.acted_count == 1

    asyncio.run(go())


def test_only_acts_that_changed_something_are_counted():
    async def go():
        a, _ = _agent()
        await a.tool_act(lines=["scroll down"])
        await a.tool_act(lines=["press down"])
        assert a.acted_count == 0
        await a.tool_act(lines=['type "hi"'])
        assert a.acted_count == 1
        dry, _ = _agent(mode="dry-run")
        await dry.tool_act(lines=['type "hi"'])
        assert dry.acted_count == 0

    asyncio.run(go())


def test_a_partly_run_batch_counts_once():
    class _FailSecond(_StubSession):
        async def live_act(self, lines):
            self.act_calls.append(list(lines))
            return [f"{lines[0]} (ok)" if len(self.act_calls) == 1 else f"{lines[0]} (error: off_target_window)"]

    async def go():
        sess = _FailSecond()
        a = LiveAgent(sess, FakeLiveBackend(), None, Config(), speak=False)
        res = await a.tool_act(lines=['type "hello"', "press enter"])
        assert res["ok"] is False and a.acted_count == 1

    asyncio.run(go())


def test_an_act_that_ends_at_a_missing_control_counts_what_it_did():
    async def count(*lines):
        a, _ = _agent()
        res = await a.tool_act(list(lines))
        assert res["ok"] is False, res
        return a.acted_count

    assert asyncio.run(count('type "hello"', 'click @"No such button"')) == 1
    assert asyncio.run(count('click @"No such button"', 'type "hello"')) == 0


def test_an_act_the_user_talks_over_counts_what_it_did():
    """Lines that ran, and one already sent to the app, may need undoing; a
    line that never went out does not."""

    class _Slow(_StubSession):
        sent_cmd_id = None

        async def live_act(self, lines):
            self.act_calls.append(list(lines))
            if len(self.act_calls) == self.slow:
                if self.posts:
                    self.sent_cmd_id = f"c_{self.slow}"
                await asyncio.Event().wait()
            return [f"{lines[0]} (ok)"]

    async def count(slow, posts):
        sess = _Slow()
        sess.slow, sess.posts = slow, posts
        a = LiveAgent(sess, FakeLiveBackend(), None, Config(), speak=False)
        lines = ['type "hello"', 'type "world"']
        await a._on_event(LiveEvent("tool_call", call_id="c1", name="act", args={"lines": lines}))
        await asyncio.sleep(0.02)
        assert len(sess.act_calls) == slow
        await a._on_event(LiveEvent("activity", active=True))
        await asyncio.gather(*a.tasks, return_exceptions=True)
        return a.acted_count

    assert asyncio.run(count(slow=2, posts=False)) == 1  # the first line ran
    assert asyncio.run(count(slow=2, posts=True)) == 1  # one act, one step
    assert asyncio.run(count(slow=1, posts=True)) == 1  # sent, not answered yet
    assert asyncio.run(count(slow=1, posts=False)) == 0  # still at the gate


def test_undo_clears_the_repeat_check_so_the_step_can_run_again():
    async def go():
        a, sess = _agent()
        await a.tool_act(lines=['type "hello"'])
        assert (await a.undo())["ok"] is True
        again = await a.tool_act(lines=['type "hello"'])
        assert again["ok"] is True and not again.get("repeated")
        assert sess.act_calls[-1] == ['type "hello"'] and a.acted_count == 1

    asyncio.run(go())


def test_acted_count_is_optional_on_agents_built_without_init():
    async def go():
        a = object.__new__(LiveAgent)
        a.s = _StubSession()
        a._count_undoable(['type "x"'])
        assert a.acted_count == 1
        b = object.__new__(LiveAgent)
        b.s = _StubSession()
        b.closed = False
        b.s.frames_held = None
        assert (await b.undo()) == {"ok": False, "error": "Nothing to undo.", "remaining": 0}

    asyncio.run(go())


def test_worker_op_reports_what_happened():
    from types import SimpleNamespace

    from freefall_pc.features import live

    async def go(result, raises=False):
        emitted = []

        async def undo():
            if raises:
                raise RuntimeError("boom")
            return result

        ctx = SimpleNamespace(request={"live": {"provider": "fake"}}, state={}, stopping=False,
                              emit=lambda kind, text, **kw: emitted.append((kind, text, kw)))
        s = live._state(ctx)
        await live.undo(ctx, {})
        assert emitted[-1] == ("live_undo", "Live is not running.", {"ok": False, "remaining": 0})
        s["on"], s["agent"] = True, SimpleNamespace(undo=undo)
        await live.undo(ctx, {})
        return emitted[-1]

    ok = asyncio.run(go({"ok": True, "line": "press ctrl+z", "remaining": 2}))
    assert ok == ("live_undo", "Pressed ctrl+z in the app.", {"ok": True, "remaining": 2})
    refused = asyncio.run(go({"ok": False, "error": "press ctrl+z (denied: risk)", "remaining": 1}))
    assert refused == ("live_undo", "press ctrl+z (denied: risk)", {"ok": False, "remaining": 1})
    failed = asyncio.run(go(None, raises=True))
    assert failed == ("live_undo", "Undo did not run.", {"ok": False, "remaining": 0})


def test_worker_syncs_undo_count_when_acted_count_changes():
    from types import SimpleNamespace

    from freefall_pc.features import live

    emitted = []
    ctx = SimpleNamespace(
        request={"live": {"provider": "fake"}},
        state={},
        stopping=False,
        emit=lambda kind, text, **kw: emitted.append((kind, text, kw)),
    )
    agent_stub = SimpleNamespace(acted_count=0)
    live._state(ctx)["agent"] = agent_stub
    live._sync_undo(ctx)
    assert emitted == []
    agent_stub.acted_count = 2
    live._sync_undo(ctx)
    live._sync_undo(ctx)  # unchanged count emits nothing
    assert emitted == [("live_undo", "", {"remaining": 2})]



