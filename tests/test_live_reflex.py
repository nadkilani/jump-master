"""App events can wake a Live wait. Only a fresh scoped read can satisfy it."""

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from test_live_wait_for import NAME, OK, _jpeg, agent, sent

from freefall.elements import ElementStore, ElementTable
from freefall.live import agent as live_agent
from freefall.types import Frame

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
try:
    from freefall_pc import win_wake
    from freefall_pc.features import live
finally:
    sys.path.pop(0)


def watch(monkeypatch, a, *, app="Fixture", owner=True):
    a.s.owner = owner
    ctx = SimpleNamespace(state={}, request={"app": app, "identity": "23-456"})
    s = live._state(ctx)
    s["agent"] = a
    start = Mock()
    monkeypatch.setattr(win_wake, "start", start)
    monkeypatch.setattr(live_agent, "WAIT_FOR_POLL_S", 5.0)
    live._watch_app(ctx, s)
    return s, start


@pytest.mark.parametrize("change", [False, True])
def test_burst_wakes_wait_before_poll_without_a_frame(monkeypatch, change):
    elements = [NAME]
    a, calls, act = agent(elements)
    s, start = watch(monkeypatch, a)
    identity, notify = start.call_args.args
    assert identity == "23-456"

    async def run():
        if change:
            await a.refresh_list(force=True)
        ready = asyncio.Event()
        a.s.emit.side_effect = lambda *args, **kwargs: ready.set()
        lines = ["wait change 10"] if change else ['wait @"OK" 10', 'click @"OK"']
        task = asyncio.create_task(a.tool_act(lines))
        await asyncio.wait_for(ready.wait(), 1)
        assert calls and not act.called
        elements.append(OK)
        for _ in range(10):
            notify()
        out = await asyncio.wait_for(task, 1)
        assert out["ok"], out
        if change:
            assert "OK" in out["screen_changes"]
        assert sent(act) == ([] if change else ["click 640 412"])
        live._close_input(s)
        live._close_input(s)
        start.return_value.assert_called_once_with()

    asyncio.run(run())


def test_wake_alone_and_stop_cannot_click_a_cached_target(monkeypatch):
    a, _, act = agent([NAME])
    s, start = watch(monkeypatch, a)
    a.resolver.known = lambda **kw: [OK]

    async def run():
        def waiting(*args, **kwargs):
            start.call_args.args[1]()
            asyncio.get_running_loop().call_soon(live._close_input, s)

        a.s.emit.side_effect = waiting
        out = await asyncio.wait_for(a.tool_act(['wait @"OK" 10', 'click @"OK"']), 1)
        assert not out["ok"] and "watch" in out["error"]
        act.assert_not_called()

    asyncio.run(run())


@pytest.mark.parametrize("replacement", [[], [dict(OK, x=40)], [OK, dict(OK, y=60)], [dict(OK, enabled=False)]])
def test_change_during_resolution_aborts_prepared_click(monkeypatch, replacement):
    elements = [OK]
    a, _, act = agent(elements)
    watch(monkeypatch, a)
    resolve = a._resolve_line

    async def replace(*args, **kwargs):
        result = await resolve(*args, **kwargs)
        elements[:] = replacement
        return result

    a._resolve_line = replace
    out = asyncio.run(a.tool_act(['wait @"OK" 10', 'click @"OK"']))
    assert not out["ok"] and "watched target" in out["error"]
    act.assert_not_called()


@pytest.mark.parametrize("app,owner", [("", True), ("Fixture", False), ("Fixture", 1)])
def test_only_owner_app_sessions_listen(monkeypatch, app, owner):
    a, _, _ = agent([NAME])
    _, start = watch(monkeypatch, a, app=app, owner=owner)
    start.assert_not_called()
    assert a.resolver.wait_signal is None


def test_literal_stop_word_and_similar_name(monkeypatch):
    elements = [dict(OK, title="Screen settings")]
    a, _, act = agent(elements)
    _, start = watch(monkeypatch, a)

    def waiting(*args, **kwargs):
        elements.append(dict(OK, title="Screen", x=10))
        start.call_args.args[1]()

    a.s.emit.side_effect = waiting
    out = asyncio.run(a.tool_act(['wait @"Screen" 2', 'click @"Screen"']))
    assert out["ok"], out
    assert sent(act) == ["click 50 412"]


@pytest.mark.parametrize("interrupted", [False, True])
def test_same_frame_table_verifies_click_and_new_input_cancels(monkeypatch, interrupted):
    a, _, act = agent([])
    watch(monkeypatch, a)
    store = a.resolver.elements = ElementStore()
    reads = []

    async def fresh():
        reads.append(True)
        a.s.ring.push(Frame(_jpeg(), 1280, 831, a.s.clock.now(), changed=True))
        seq = a.s.ring.newest().seq
        store.put(ElementTable("visible", seq, 1280, 831, {1: OK}))
        if interrupted:
            a.user_inputs += 1
        return [OK]

    a.resolver.ax_query = fresh
    out = asyncio.run(a.tool_act(['wait @"OK" 5', 'click @"OK"']))
    assert out["ok"] is not interrupted
    assert sent(act) == ([] if interrupted else ["click 640 412"])
    assert len(reads) == 1


def test_bad_process_id_cannot_open_a_desktop_hook():
    for identity in (None, "", "0-12", "4294967296-12", "23-0", "23-1junk"):
        assert win_wake.start(identity, lambda: None) is None
