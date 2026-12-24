"""A time limit per task that the person sets and can extend (issue 28).

Before, the worker started the native client with a fixed 125 s and ended it
at 140 s, and the brain's own limit was 120 s. Now:

- The request field `time_limit` (seconds, any whole number; 120 when
  absent, as the original's default; 0 for no limit) is the task's
  allowance. The worker tells the UI the time left (`time_left`), warns
  WARN_S before the end, and at the end holds the next step for up to
  GRACE_S (inside the brain's 30 s wait for a step) for Continue. Continue
  (control op `time_continue`) adds the allowance again, as often as the
  person likes. No answer: the held step is dropped and the task stops
  cleanly, between steps, so no text is half typed; the client lets go of
  held input as it ends. The UI is told what ran.
- The brain agrees: this worker is the task's clock (the brain's own is
  out of the way). Its turn budget only stops a model that spins: a
  task that acts, typed or handed on by Live, gets 20 turns per minute of allowance (one every 3 s), so the
  time the person chose is what ends it, and no limit gets as many as 30
  minutes do. A desk, a step from Guide, Guide and Dry run keep 3 per minute.
  Continue raises the budget by the same amount.
- The native client gets no limit of its own (`--seconds` NO_LIMIT_S).
- A Live session (features/live.py) has no time limit, as in the original (the app ends a quiet one, features/LiveRest.cs):
  this feature leaves it alone. A task Live hands to the planner keeps the
  allowance as the brain's own per-task limit.

While a step waits for the person's OK (`waiting`, features/review.py) the time stands still: reading a review takes
nothing from the task.

Everything else that ends a task ends it at once as before: Stop, Esc twice,
a closed UI, a lost approval, a takeover. The UI also stops the task when
the PC locks or the app closes (pc/features/TimeLimit.cs).

worker to UI  `time_left`  `seconds` left (while holding: left to choose Continue),
                           `state` running, warning, holding or ended, `can_continue`, `limit` (the allowance);
                           when ended, `text` says what ran and `steps` lists it, without typed text
UI to worker  `time_continue`
"""
import asyncio
import contextlib
import math
import time

from freefall_pc import events, hooks
from freefall_pc.features.task_report import safe_step
from freefall_pc.request import ACTING

DEFAULT_S = 120
NO_LIMIT_S = 10 * 365 * 24 * 3600  # "no limit" for clocks that need a number
WARN_S = 30          # the warning comes this long before the end
GRACE_S = 20         # at the end, the next step waits this long for Continue
TURNS_PER_MINUTE = 3
ACTING_TURNS_PER_MINUTE = 20
NO_LIMIT_TURNS_S = 1800  # no limit: the turns of the longest time Settings offers
MAX_STEPS = 20       # step lines listed when the time runs out


def check(value, req):
    if type(value) is not int or not 0 <= value <= NO_LIMIT_S:
        raise ValueError("Choose a time limit in Settings.")


hooks.request_field("time_limit", validate=check)


def allowance(req):
    return req.get("time_limit", DEFAULT_S)


def turns(seconds, req):
    acts = req.get("mode") in ACTING and "desk" not in req and "guide_act" not in req
    if acts:
        return max(1, math.ceil((seconds or NO_LIMIT_TURNS_S) / 60 * ACTING_TURNS_PER_MINUTE))
    return math.ceil(seconds / 60 * TURNS_PER_MINUTE)


def live(req):
    return isinstance(req.get("live"), dict)


@hooks.on_config
def limits(cfg, req):
    seconds = allowance(req)
    if live(req):
        # Tasks Live hands to the planner: the brain's own per-task limit.
        cfg.max_seconds = float(seconds or NO_LIMIT_S)
    else:
        cfg.max_seconds = float(NO_LIMIT_S)  # the worker ends the task
    cfg.max_turns = max(cfg.turns_for(req.get("mode", "")), turns(seconds, req))


def _state(ctx):
    return ctx.state.setdefault("time_limit", {})


def now():
    return time.perf_counter()


def can_continue(s):
    return True


@contextlib.contextmanager
def waiting(ctx):
    """The person is asked: the task's time stands still until they answered."""
    s = _state(ctx)
    if s.get("watch") is None:
        yield
        return
    began = s["waiting"] = now()
    try:
        yield
    finally:
        s["waiting"] = None
        s["deadline"] += now() - began
        s["waited"] += now() - began
        if not ctx.stopping and not s["ended"]:
            _report(ctx, "holding" if s["holding"] else "warning" if s["warned"] else "running")


def _report(ctx, state, **extra):
    s = _state(ctx)
    # While holding, the seconds left are those of the grace for Continue.
    left = max(0, round(s["deadline"] - (s["waiting"] or now()) + (GRACE_S if state == "holding" else 0)))
    ctx.emit("time_left", extra.pop("text", ""), seconds=left, state=state, can_continue=can_continue(s),
             limit=s["allowance"], **extra)


@hooks.on_start
def start(ctx):
    if live(ctx.request):
        return  # features/live.py: no session limit
    s = _state(ctx)
    s.update(allowance=allowance(ctx.request), warned=False, holding=False, held=[],
             actions={}, ran=[], ended=False, watch=None, waiting=None, waited=0.0)
    ctx.client_seconds = NO_LIMIT_S
    ctx.worker_seconds = None  # this feature's clock stops the task
    ctx.on_stop(lambda: s["watch"] is not None and s["watch"].cancel())


@hooks.on_client_message
def connected(ctx, event):
    """The clock starts with the client's first message: from then on the app is shared."""
    s = _state(ctx)
    if s.get("watch") is None and s.get("allowance") and not ctx.stopping:
        s["start"] = now()
        s["deadline"] = s["start"] + s["allowance"]
        _report(ctx, "running")
        s["watch"] = asyncio.ensure_future(_watch(ctx))
    return None


async def _watch(ctx):
    s = _state(ctx)
    while not ctx.stopping:
        if s["waiting"]:
            await asyncio.sleep(0.1)
            continue
        left = s["deadline"] - now()
        if not s["warned"] and left <= WARN_S:
            s["warned"] = True
            _report(ctx, "warning")
        if left <= 0 and not s["holding"]:
            s["holding"] = True
            _report(ctx, "holding")
        if left <= -GRACE_S:
            _time_up(ctx)
            return
        # Wake at the next boundary, and at least every second (Continue moves them).
        boundary = left - WARN_S if not s["warned"] else left if not s["holding"] else left + GRACE_S
        await asyncio.sleep(max(0.05, min(1.0, boundary)))


def _time_up(ctx):
    s = _state(ctx)
    s["ended"] = True
    dropped = len(s["held"])
    s["held"].clear()
    ran = s["ran"]
    minutes = round((now() - s["start"] - s["waited"]) / 60)
    text = "Time limit reached after " + str(minutes) + (" minute" if minutes == 1 else " minutes") + ". "
    if ran:
        text += (str(len(ran)) + (" step ran" if len(ran) == 1 else " steps ran") + ": " + "; ".join(ran[-MAX_STEPS:]) +
                 ". The rest of the task did not run.")
    else:
        text += "No step ran."
    if dropped:
        events.log("time limit: dropped " + str(dropped) + " held step(s)")
    _report(ctx, "ended", text=text[:1500], steps=ran[-MAX_STEPS:])
    ctx.stop()


@hooks.on_op("time_continue")
async def extend(ctx, msg):
    s = _state(ctx)
    if s.get("ended") or ctx.stopping or s.get("watch") is None:
        return
    s["deadline"] += s["allowance"]
    s["warned"] = s["holding"] = False
    _more_turns(ctx, turns(s["allowance"], ctx.request))
    _report(ctx, "running")
    held, s["held"] = s["held"], []
    for event in held:
        pending = ctx.send_to_client(event["type"], event["data"])
        if pending is not None:
            await pending


def _more_turns(ctx, n):
    """Continue raises the brain's turn budget with the time: for this run and the next ones."""
    try:
        ctx.config.max_turns += n
        for session in (ctx.hub.sessions if ctx.hub is not None else ()):
            brain = getattr(session, "planning", None)
            if brain is not None:
                brain.cfg.max_turns += n
    except Exception as exc:  # noqa: BLE001 - more time with the old turn budget is still safe
        events.log("time limit: turn budget unchanged: " + repr(exc)[:200])


@hooks.on_brain_message("computer.commands")
def hold(ctx, event):
    if live(ctx.request):
        return None
    s = _state(ctx)
    for cmd in event["data"].get("cmds") or []:
        line = cmd.get("line", "")
        if line.split(" ", 1)[0] not in ("say", "done", "wait", "note", "task", "release"):
            s.setdefault("actions", {})[cmd.get("cmd_id")] = line
    if s.get("ended"):
        return hooks.DROP
    if s.get("holding"):
        # Past the limit: nothing more runs unless the person chooses Continue.
        s["held"].append(event)
        return hooks.DROP
    return None


@hooks.on_client_message("computer.command.results")
def ran(ctx, event):
    if live(ctx.request):
        return None
    s = _state(ctx)
    for result in event["data"].get("results") or []:
        line = s.get("actions", {}).pop(result.get("cmd_id"), None)
        if line and result.get("ok"):
            # Without what was typed: these words go on to a desk's table, its files and the test log.
            s["ran"].append(safe_step(line)[:160])
            del s["ran"][:-200]
