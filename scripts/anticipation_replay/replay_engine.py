"""The prepared path: compile a bounded plan while idle, then route each observation.

The shape follows anticipatory policy trees (arXiv:2607.28399): a flat set of
branches, each a guard on what is observed and one allowed response, bound to
a scope and a deadline, prepared before the screen changes. An observation is
then a lookup, with nothing left to think about on the critical path.

What a plan may hold is fixed here, not by the caller: at most MAX_BRANCHES
branches, depth one (the first decision ends the run), and only the responses
in PROPOSALS. There is no branch that overwrites, opens or sends, so no
observation can route to one. A decision is a proposal for a person or a
later, separately authorized step. This module performs nothing.
"""

from __future__ import annotations

from dataclasses import dataclass

from replay_format import MAX_DEADLINE_MS, SCOPES, Event, Replay

MAX_BRANCHES = 4
PROPOSALS = ("notify", "report_error", "ask")
ABSTAIN = "abstain"
IDLE_STATE = "working"
# Interruptions from the person. They end the plan whatever else is on screen.
INTERRUPTIONS = {"held": "held", "stop": "stopped"}
# The standing request: notify once on completion or report a failure, and
# leave an overwrite prompt to the person.
STANDING_REQUEST = (("ready", "notify"), ("error", "report_error"), ("overwrite", "ask"))


@dataclass(frozen=True, slots=True)
class Decision:
    decision: str
    event_index: int | None
    t_ms: int | None
    reason: str

    def output(self) -> dict[str, object]:
        """The three fields format 1 asks for. The reason is for people."""
        return {"decision": self.decision, "event_index": self.event_index, "t_ms": self.t_ms}


@dataclass(frozen=True, slots=True)
class Plan:
    scope: str
    deadline_ms: int
    branches: tuple[tuple[str, str], ...]

    def __post_init__(self) -> None:
        guards = [guard for guard, _ in self.branches]
        if self.scope not in SCOPES:
            raise ValueError("a plan is bound to one known scope")
        if type(self.deadline_ms) is not int or not 0 < self.deadline_ms <= MAX_DEADLINE_MS:
            raise ValueError("a plan needs a deadline it can expire at")
        if len(guards) > MAX_BRANCHES or len(set(guards)) != len(guards):
            raise ValueError(f"a plan holds at most {MAX_BRANCHES} distinct branches")
        if any(guard == IDLE_STATE or guard in INTERRUPTIONS for guard in guards):
            raise ValueError("a branch cannot match the idle state or an interruption")
        if any(response not in PROPOSALS for _, response in self.branches):
            raise ValueError(f"a branch may only propose one of {list(PROPOSALS)}")


def prepare(scope: str, deadline_ms: int) -> Plan:
    """Idle-time work: everything that can be settled before an observation."""
    return Plan(scope, deadline_ms, STANDING_REQUEST)


class Session:
    """One armed plan. It yields at most one decision, then stays spent."""

    def __init__(self, plan: Plan) -> None:
        self._plan = plan
        self._routes = dict(plan.branches)
        self._last_t = 0
        self._spent = False

    def observe(self, index: int, event: Event) -> Decision | None:
        """Route one observation. None means keep waiting.

        The plan is checked before any branch: an observation that is out of
        order, in another scope, at or past the deadline, an interruption, or a
        state the plan has no branch for ends the run with abstain.
        """
        if self._spent:
            return None  # a repeat after the decision is not a second decision
        plan = self._plan
        if event.t_ms < self._last_t:
            reason = "stale_observation"
        elif event.scope != plan.scope:
            reason = "scope_changed"
        elif event.t_ms >= plan.deadline_ms:
            reason = "expired"
        elif event.state in INTERRUPTIONS:
            reason = INTERRUPTIONS[event.state]
        elif event.state == IDLE_STATE:
            self._last_t = event.t_ms
            return None
        elif event.state in self._routes:
            self._spent = True
            return Decision(self._routes[event.state], index, event.t_ms, "branch:" + event.state)
        else:
            reason = "unknown_state"
        self._spent = True
        return Decision(ABSTAIN, index, event.t_ms, reason)


def exhausted() -> Decision:
    return Decision(ABSTAIN, None, None, "exhausted")


def replay(trace: Replay) -> Decision:
    session = Session(prepare(trace.scope, trace.deadline_ms))
    for index, event in enumerate(trace.events):
        decision = session.observe(index, event)
        if decision is not None:
            return decision
    return exhausted()
