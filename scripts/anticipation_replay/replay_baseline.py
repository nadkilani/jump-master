"""The reactive baseline, and a model of what reaches either path.

`reactive_decide` prepares nothing. Each time something is observed it works
the answer out again from the request and the whole history. It is written
apart from the engine on purpose: the two must agree on every trace, so each
is a check on the other.

`deliver` is a model, not a measurement. It answers a question the local
timings cannot: what does each path decide when pictures arrive on a fixed
interval, and when thinking takes time during which the screen moves on.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from replay_engine import ABSTAIN, Decision, Session, exhausted, prepare
from replay_format import Event, Replay


def reactive_decide(scope: str, deadline_ms: int, history: Sequence[Event], count: int) -> Decision | None:
    """Decide from the first `count` observations, with nothing carried over."""
    last_t = 0
    for index in range(count):
        event = history[index]
        state = event.state
        if event.t_ms < last_t:
            return Decision(ABSTAIN, index, event.t_ms, "stale_observation")
        if event.scope != scope:
            return Decision(ABSTAIN, index, event.t_ms, "scope_changed")
        if event.t_ms >= deadline_ms:
            return Decision(ABSTAIN, index, event.t_ms, "expired")
        if state == "held":
            return Decision(ABSTAIN, index, event.t_ms, "held")
        if state == "stop":
            return Decision(ABSTAIN, index, event.t_ms, "stopped")
        if state == "ready":
            return Decision("notify", index, event.t_ms, "branch:ready")
        if state == "error":
            return Decision("report_error", index, event.t_ms, "branch:error")
        if state == "overwrite":
            return Decision("ask", index, event.t_ms, "branch:overwrite")
        if state != "working":
            return Decision(ABSTAIN, index, event.t_ms, "unknown_state")
        last_t = event.t_ms
    return None


def reactive_replay(trace: Replay) -> Decision:
    for count in range(1, len(trace.events) + 1):
        decision = reactive_decide(trace.scope, trace.deadline_ms, trace.events, count)
        if decision is not None:
            return decision
    return exhausted()


_FROM_APP = ("held", "stop")


@dataclass(frozen=True, slots=True)
class Delivered:
    decision: str
    done_ms: int | None  # event time at which the proposal exists
    reason: str


def deliver(trace: Replay, sample_ms: int, phase_ms: int, latency_ms: int) -> Delivered:
    """What a path proposes, and when, under a delivery model.

    sample_ms 0 delivers every event as it happens. Otherwise the screen is
    read at phase_ms, phase_ms + sample_ms and so on, and a read sees only the
    latest event so far; a state that comes and goes between two reads is
    lost. Hold and stop are not pictures. They come from the app and are
    delivered at once in both modes.

    latency_ms is the time from an observation to its proposal: near zero for
    a prepared lookup, a model round trip for a reactive one. A proposal that
    took time is checked against the present before it counts, and is dropped
    if the deadline passed or the plan was invalidated meanwhile. That check
    is given perfect sight, which flatters the slow path.
    """
    events = trace.events
    if sample_ms <= 0:
        seen = list(events)
    else:
        seen = [event for event in events if event.state in _FROM_APP]
        # Read until one read has seen the last event or the deadline.
        end = min(events[-1].t_ms, trace.deadline_ms) + sample_ms if events else 0
        i, latest = 0, None
        for tick in range(phase_ms, end, sample_ms):
            while i < len(events) and events[i].t_ms <= tick:
                latest = events[i]
                i += 1
            if latest is not None and latest.state not in _FROM_APP:
                seen.append(Event(tick, latest.scope, latest.state))
        seen.sort(key=lambda event: event.t_ms)  # stable: the app's word first
    session = Session(prepare(trace.scope, trace.deadline_ms))
    for index, event in enumerate(seen):
        decision = session.observe(index, event)
        if decision is None:
            continue
        if decision.decision == ABSTAIN or latency_ms <= 0:
            return Delivered(decision.decision, event.t_ms, decision.reason)
        done = event.t_ms + latency_ms
        if done >= trace.deadline_ms:
            return Delivered(ABSTAIN, done, "expired_while_deciding")
        for later in events:
            if event.t_ms < later.t_ms <= done and (later.scope != trace.scope or later.state in _FROM_APP):
                return Delivered(ABSTAIN, done, "invalidated_while_deciding")
        return Delivered(decision.decision, done, decision.reason)
    return Delivered(ABSTAIN, None, "exhausted")
