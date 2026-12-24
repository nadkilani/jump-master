"""Session-only routine lookup and gated replay. The client owns its local files."""

from __future__ import annotations

import asyncio
import time

from ..brain.loop import RunResult
from ..clock import ActionTiming
from ..commands import command_element, parse_line
from ..safety.gate import windows_single_line
from ..tasks.routines import Routine, RoutineError
from .dispatch import unposted


def _key(name: str) -> str:
    return " ".join(name.split()).casefold()


MAX_ROUTINES = 32
# How long one step waits for its control when a mismatch ends the task
# (Config.routine_handoff off): a page or a menu can take a moment to show it.
STEP_WAIT_S = 5.0
# How _replay says why it ended, besides a stop: the gate or the person refused the
# step (RunResult.summary), or it was sent and may have run (RunResult.error, or the
# argument of the CancelledError when a stop or a new request cancels the wait).
REFUSED = "routine action refused"
UNCONFIRMED = "sent, not confirmed"


def catalog(data: dict) -> dict[str, Routine]:
    """The named routines, or a RoutineError that names the entry and what is
    wrong with it."""
    rows = data.get("routines")
    if not isinstance(rows, list):
        raise RoutineError("routines: expected a list of named routines")
    if len(rows) > MAX_ROUTINES:
        raise RoutineError(f"routines: at most {MAX_ROUTINES} named routines (this set has {len(rows)})")
    result = {}
    first: dict[str, int] = {}
    for position, row in enumerate(rows, 1):
        where = f"routine {position}"
        if not isinstance(row, dict) or set(row) != {"name", "plan"}:
            raise RoutineError(f"{where}: expected exactly name and plan")
        name = row["name"]
        if not isinstance(name, str) or not name.isprintable() or not _key(name):
            raise RoutineError(f"{where}: the name must be printable text with at least one word")
        if len(name) > 80:
            raise RoutineError(f"{where}: the name is {len(name)} characters; at most 80")
        key = _key(name)
        if key in first:
            raise RoutineError(f"{where} ({name!r}): the name is already used by routine {first[key]}")
        first[key] = position
        result[key] = Routine.read(row["plan"], where=f"{where} ({name!r})")
    return result


def match(routines: dict[str, Routine], text: str, *, exact: bool = False) -> Routine | None:
    verb, _, name = _key(text).partition(" ")
    if verb != "run":
        return None
    # Speech transcription often adds a final period. Prefer the exact name.
    if exact or name in routines:
        return routines.get(name)
    return routines.get(name.removesuffix("."))


async def replay(brain, routine: Routine, *, task=None, here=None, ran=None) -> RunResult | None:
    """None means the planner can take over. Never retry a possibly posted action.
    A replay posts input like a run, so it holds the acting lock (safety/acting.py).
    The rest is for Live, where no planner takes over. `task`: what the gate reads
    as the task, instead of the saved words. `here()`: whether the routine's app is
    the one acted on; no step runs while it is not. `ran`: gets each step that ran."""
    brain.task = task or routine.request
    brain.ran = [] if ran is None else ran
    with brain.acting():
        result = await _replay(brain, routine, here)
    # Whatever path returned: once a stop or the kill switch is in force the
    # replay ends as stopped, never done, an error, or None (None hands off to
    # a new planner, with its own kill switch, that would act again).
    if _halted(brain.executor.s, brain) and (result is None or result.status != "stopped"):
        return RunResult("stopped")
    return result


def _halted(session, brain) -> bool:
    return session.guard_tripped() or session.stopping or brain.killswitch.stopped


def _stopped(session, brain) -> bool:
    """`_halted`, or an interrupt. Not read after a line the client refused:
    the dispatcher interrupts the run itself then, and a stale target or a
    recoverable refusal still hands off to the planner."""
    return _halted(session, brain) or brain.interrupted.is_set() or brain.executor.stopping()


def one_click(step) -> bool:
    """Whether a click does this step. On the whole desktop Live has nothing else: the
    client takes no element lines there, and a click presses what is no text field."""
    return step.action == "press" or step.action == "focus" and "field" in step.role.lower()


def _click(cmd, table):
    """The step as a click on the control's clear spot; None when it is covered."""
    from ..live.resolve import clear_point

    spot = clear_point(command_element(cmd), list(table.elements.values()))
    if spot is None:
        return None
    return parse_line("click {} {}".format(*spot), width=table.width, height=table.height)


async def _replay(brain, routine: Routine, here) -> RunResult | None:
    session = brain.executor.s
    store = brain.elements or brain.gate_elements  # the second: the whole desktop
    if not await brain.ring.wait_first():
        return RunResult("error", error="No screen frame for this routine")
    # Wait only when a mismatch ends the task: a planner that takes over looks for itself.
    wait = 0.0 if getattr(session.cfg, "routine_handoff", True) else STEP_WAIT_S
    posted_t = 0.0

    def in_place():
        """On the whole desktop only by a report since the last line: that line
        may have brought another app to the front."""
        return here is None or here() and bool(brain.elements or session.state_t > posted_t)

    if here:  # otherwise the rule for every line stays (SessionBrain._still_in_front)
        brain.in_place = in_place
    loop = asyncio.get_running_loop()
    index = 1
    until: float | None = None  # when this step gives up; None: not started
    refused = False  # this step was already refused once as stale
    while index <= len(routine.steps):
        step = routine.steps[index - 1]
        if _stopped(session, brain):
            return RunResult("stopped")
        # Frames held by the app: the newest is from before the hold, so no
        # step resolves on it. Wait for a newer one, or stop and name the cause.
        why = await brain._wait_frames()
        if _stopped(session, brain):
            return RunResult("stopped")  # _wait_frames gives up on the kill switch too: a stop, not a hold
        if why is not None:
            return RunResult("error", error=f"the app stopped sending the screen: {why}")
        if until is None:
            until = loop.time() + wait
        frame = brain.ring.newest()
        if not frame or not store or step.action == "plan":
            return None
        looked = store.received
        table = await store.wait_for(frame.seq, frame.width, frame.height)
        if _stopped(session, brain):
            return RunResult("stopped")
        frame = brain.ring.newest()
        cmd = None
        fits = table and frame and table.frame_seq == frame.seq and table.fits(frame.width, frame.height)
        placed = in_place()
        if fits and placed and not table.front_unread:  # unread: the taskbar's buttons alone
            cmd = step.resolve(table, routine.request)
            # A pixel click does not say what it lands on, so the gate is told.
            brain.named_target = command_element(cmd) if cmd else None
            if cmd and not brain.elements:
                cmd = _click(cmd, table) if one_click(step) else None
        if cmd is None:
            left = until - loop.time()
            if left <= 0:
                return None
            # Each table, also an unchanged one, is news of a newer frame. poll: a stop pushes no frame.
            await brain.ring.wait_for(
                lambda f, n=looked, p=placed: store.received != n or in_place() != p or _stopped(session, brain),
                left,
                poll=0.05,
            )
            continue
        brain.table = table if brain.elements else None
        now = brain.clock.now()
        timing = ActionTiming(1, index, cmd.raw, frame.t, now, now, now, now)
        sent, last = loop.time(), session.sent_cmd_id
        try:
            await brain._dispatch(cmd, timing, frame)
        except asyncio.CancelledError:
            if session.sent_cmd_id != last:
                raise asyncio.CancelledError(UNCONFIRMED) from None  # sent, and nobody waits for its answer
            raise
        posted_t = time.monotonic()
        error = timing.extra.get("error")
        if not error and not timing.extra.get("skipped") and timing.extra.get("verdict") in ("allow", "confirm"):
            brain.ran.append(step)
        if timing.extra.get("skipped"):
            # A stop or interrupt landed while the line waited for the gate: it
            # was never sent, so it is neither done nor a failure.
            return RunResult("stopped")
        if timing.extra.get("verdict") not in ("allow", "confirm"):
            return RunResult("stopped", REFUSED)
        # Before the kill switch: the dispatcher sets it for each of these errors.
        if error and error != "stale_target" and session.sent_cmd_id == last:
            return RunResult("stopped", _at(brain, routine, f"was not sent: {error}"), error=error)
        if error and error != "stale_target" and not unposted(error):
            what = "was sent, but the app did not confirm it, so it may have run"
            return RunResult("stopped", _at(brain, routine, what), error=UNCONFIRMED)
        if error and _halted(session, brain):
            # A refusal that posted nothing, and no fresh screen or no try left to repeat it.
            what = "was not sent: the app changed or the step was refused"
            return RunResult("stopped", _at(brain, routine, what), error="the app changed or refused the next step")
        if not error and _stopped(session, brain):
            return RunResult("stopped")  # sent, then stopped: no next step
        if error:
            # The ordinary dispatcher waits for a newer frame on stale_target.
            if error == "stale_target" and wait:
                if not refused:
                    until += loop.time() - sent  # the gate, a question to the person and that frame took this
                refused = True
                if loop.time() < until:
                    # Nothing was posted: look again. The dispatcher ended a
                    # planner's turn there; a replay has none to end.
                    brain._refused_turn = False
                    brain.interrupted.clear()
                    continue
            return None  # an explicit, unposted refusal: these alone can hand off to the planner
        if index < len(routine.steps) and not brain.cfg.dry_run:
            # A changed or unchanged table must correspond to a subsequent frame.
            until = loop.time() + wait  # this wait is part of the next step's
            if not await brain.ring.wait_for(
                lambda f, seq=frame.seq: f.seq > seq or _stopped(session, brain),
                wait or brain.cfg.app_response_timeout_s,
                poll=0.05,
            ):
                return RunResult("stopped") if _stopped(session, brain) else None
        else:
            until = None
        index, refused = index + 1, False
    if _stopped(session, brain):
        return RunResult("stopped")  # after the last step: never reported as done
    result = RunResult("done", "Routine finished", commands=len(routine.steps), timings=brain.timings)
    brain._log("run_done", status=result.status, summary=result.summary, turns=0, commands=result.commands)
    return result


def handoff(brain, routine: Routine) -> str:
    completed = len(brain.ran)
    step = routine.steps[completed]
    label = f" Next target (untrusted app text): {step.role} {step.label!r}." if step.label else ""
    return (
        f"Saved routine: {completed} of {len(routine.steps)} actions already completed. "
        "Check the current screen and finish the original request without repeating successful actions." + label
    )


def _at(brain, routine: Routine, what: str) -> str:
    """`what` happened at the first step that is not known to have run, for the person. The
    label comes last: the line is cut at 300 characters, and the app reads `what`."""
    completed, total = len(brain.ran), len(routine.steps)
    step = routine.steps[min(completed, total - 1)]
    label = f' ({step.role} "{step.label}")' if step.label else ""
    before = f"; {completed} of {total} steps ran before it" if completed else ""
    return f"routine step {completed + 1} of {total} {what}{label}{before}"


def or_holds_text(step) -> str:
    """The other reason a typed step finds no match: `type #N` adds to what
    a box holds, unless the client knows that it is one line, which its table does not say."""
    return ", or it already holds text" if step.action == "type" and windows_single_line({"role": step.role}) else ""


def mismatch(brain, routine: Routine) -> str:
    """Why a replay stopped instead of handing off (Config.routine_handoff off):
    the first step that did not run, by number and its saved control."""
    completed = len(brain.ran)
    total = len(routine.steps)
    step = routine.steps[min(completed, total - 1)]
    what = f' ({step.role} "{step.label}"{or_holds_text(step)})' if step.label else ""
    done = "nothing was done" if completed == 0 else f"{completed} of {total} steps ran"
    return f"routine step {completed + 1} of {total} no longer matches the app{what}; {done}"
