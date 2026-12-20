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
    a.s.mode = "drive"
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


CONDITIONAL = 'wait @"OK" unless @"Export failed" 10'
FAILURE = dict(NAME, role="text", title="Export failed")


@pytest.mark.parametrize("where", ["button", "other", "late", "replacement", "notification"])
def test_prepared_response_cannot_transfer_to_a_different_dialog(monkeypatch, where):
    elements = [NAME]
    a, _, act = agent(elements)
    _, start = watch(monkeypatch, a)
    resolve = a._resolve_line
    alerts = []

    def waiting(*args, **kwargs):
        if len(elements) != 1:
            alerts.append(kwargs["text"])
            return
        elements.append(dict(OK))
        if where in {"button", "notification"}:
            elements[-1].update(layer="dialog", dialog="Unexpected question")
        elif where == "other":
            elements.append(dict(NAME, title="Another question", layer="sheet"))
        elif where == "replacement":
            elements[-1].update(layer="dialog", dialog="First question")
        start.call_args.args[1]()

    async def late(*args, **kwargs):
        result = await resolve(*args, **kwargs)
        if where in {"late", "replacement"}:
            elements[-1].update(layer="dialog", dialog="Different question")
        return result

    a._resolve_line = late
    a.s.emit.side_effect = waiting
    lines = ['wait @"OK" 10' if where == "replacement" else CONDITIONAL]
    if where != "notification":
        lines.append('click @"OK"')
    result = asyncio.run(asyncio.wait_for(a.tool_act(lines), 1))
    act.assert_not_called()
    assert not result["ok"]
    if where != "replacement":
        assert asyncio.run(a.tool_act(['click @"OK"']))["error"] == live_agent.ALERT_ONLY
        act.assert_not_called()
    if where == "notification":
        assert alerts == [live_agent.WATCH_OBSCURED]


@pytest.mark.parametrize("appears", [[FAILURE], [FAILURE, OK], [OK], [OK, dict(FAILURE, side="below")]])
def test_conditional_wait_stops_on_failure_even_with_a_success_button(monkeypatch, appears):
    elements = [NAME]
    a, _, act = agent(elements)
    _, start = watch(monkeypatch, a)

    def waiting(*args, **kwargs):
        elements.extend(appears)
        start.call_args.args[1]()

    a.s.emit.side_effect = waiting
    out = asyncio.run(asyncio.wait_for(a.tool_act([CONDITIONAL, 'click @"OK"']), 1))
    if FAILURE in appears:
        assert not out["ok"] and "Export failed" in out["error"]
        act.assert_not_called()
    else:
        assert out["ok"], out
        assert sent(act) == ["click 640 412"]


def test_failure_during_resolution_stops_the_click(monkeypatch):
    elements = [NAME]
    a, _, act = agent(elements)
    _, start = watch(monkeypatch, a)
    resolve = a._resolve_line

    def waiting(*args, **kwargs):
        elements.append(OK)
        start.call_args.args[1]()

    async def late_error(*args, **kwargs):
        result = await resolve(*args, **kwargs)
        elements.append(FAILURE)
        return result

    a._resolve_line = late_error
    a.s.emit.side_effect = waiting
    out = asyncio.run(a.tool_act([CONDITIONAL, 'click @"OK"']))
    assert not out["ok"] and "Export failed" in out["error"]
    act.assert_not_called()


def test_typed_correction_ends_old_watch_and_notification_only_never_clicks(monkeypatch):
    elements = [NAME]
    a, _, act = agent(elements)
    _, start = watch(monkeypatch, a)

    async def run():
        armed = asyncio.Event()
        a.s.emit.side_effect = lambda *args, **kwargs: armed.set()
        first = asyncio.create_task(a.tool_act([CONDITIONAL, 'click @"OK"']))
        await asyncio.wait_for(armed.wait(), 1)
        await a.request_text("Just tell me when it finishes.")
        assert not (await asyncio.wait_for(first, 1))["ok"]
        armed.clear()
        second = asyncio.create_task(a.tool_act([CONDITIONAL]))
        await asyncio.wait_for(armed.wait(), 1)
        elements.append(OK)
        start.call_args.args[1]()
        assert (await asyncio.wait_for(second, 1))["ok"]
        act.assert_not_called()

    asyncio.run(run())


@pytest.mark.parametrize("initial", [[], [OK], [FAILURE]])
def test_conditional_wait_needs_a_visible_baseline_and_a_new_result(monkeypatch, initial):
    a, _, act = agent(initial)
    watch(monkeypatch, a)
    result = asyncio.run(a.tool_act([CONDITIONAL, 'click @"OK"']))
    assert not result["ok"]
    act.assert_not_called()


@pytest.mark.parametrize("line", [CONDITIONAL, 'wait @"OK" unless @"ok"', 'wait @"OK" unless #4', 'wait #4 unless @"X"'])
def test_no_conditional_action_without_an_app_watch(line):
    a, _, act = agent([OK])
    a.s.mode = "drive"
    out = asyncio.run(a.tool_act([line, 'click @"OK"']))
    assert not out["ok"]
    act.assert_not_called()


@pytest.mark.parametrize("outcome", [OK, FAILURE])
def test_sharing_paused_during_read_discards_both_outcomes(monkeypatch, outcome):
    a, _, act = agent([NAME])
    watch(monkeypatch, a)

    async def suspend():
        a.s.frames_held = "paused"
        return [outcome]

    a.resolver.ax_query = suspend
    out = asyncio.run(a.tool_act([CONDITIONAL]))
    assert not out["ok"] and "lost sight" in out["error"]
    a.s.emit.assert_not_called()
    act.assert_not_called()


@pytest.mark.parametrize("outcome", [OK, FAILURE])
def test_background_notification_blocks_click_or_delegate_until_next_request(monkeypatch, outcome):
    elements = [NAME]
    a, _, act = agent(elements)
    _, start = watch(monkeypatch, a)
    a.s.mode = "background"
    a.resolver.ax_out_of_view = Mock(side_effect=AssertionError("alert should only read visible controls"))
    alerts = []

    def waiting(*args, **kwargs):
        if len(elements) == 1:
            elements.append(outcome)
            start.call_args.args[1]()
        else:
            alerts.append(kwargs["text"])

    async def run():
        assert not (await a.tool_act([CONDITIONAL, 'click @"OK"']))["ok"]
        out = await a.tool_act([CONDITIONAL])
        assert out["ok"] == (outcome == OK)
        if out["ok"]:
            assert live_agent.ALERT_ONLY in out["note"]
        assert alerts == [f'The app showed "{outcome["title"]}".']
        assert (await a.tool_act(['click @"OK"']))["error"] == live_agent.ALERT_ONLY
        assert (await a.tool_task("delegate", "click OK"))["error"] == live_agent.ALERT_ONLY
        act.assert_not_called()
        a.resolver.ax_out_of_view = None
        await a.request_text("Now press Escape.")
        assert (await a.tool_act(["press escape"]))["ok"]
        assert sent(act) == ["press escape"]

    a.s.emit.side_effect = waiting
    asyncio.run(run())
