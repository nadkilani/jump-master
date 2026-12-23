"""Change a running task without starting over (issue 7).

While a task runs, the person can type or say a correction ("keep the chart,
but put the legend on the right"). It changes only the remaining work:

  UI to worker  `correct`     `id` (the UI's token, echoed back), `text`
  worker to UI  `correction`  `id`, `state`: held (input frozen), applied (the
                              changed task started; `done`, `uncertain`,
                              `not_started`: step lines) or refused (`text` says why)

At once, on the event loop, before anything else runs:
- every step of the running plan that has not reached the client is dropped
  (it is recorded as not started), and the client is told the plan is idle,
  so it drops what it queued and lets go of held keys and buttons;
- the brain is asked to stop that plan's task (`task.dismiss`), which cancels
  its model request, so a late reply of the old plan never becomes a step.

Then the worker waits (at most ACK_WAIT_S) for the client to acknowledge the
step that was in flight, and sends the brain one request: the original goal
and every correction together, the steps the client acknowledged (done: keep
them), the steps sent but never acknowledged (uncertain: check the screen
before repeating one, or ask) and the steps the old plan never ran. The brain
plans it on a fresh frame (its stop marks every older frame stale). An exact
repeat of an uncertain step asks the person first (Session.expect_recheck and
WireGate in the brain); in Background that is the usual review window.

Results that arrive late for steps of a superseded plan are recorded and
dropped by command id: the brain never sees them. The superseded task's own
end is never shown to the client, which keeps waiting for the original task;
the changed task's end becomes the original task's end (as for a clarifying
question, question.py, whose follow-up mechanics this shares).

A task takes any number of corrections, in every mode, Guide included.
A correction is text for the same task, model, mode and app. It cannot change
the app, the mode or what is shared (the client is bound to the approved
instance and the request is fixed), and it approves nothing: sensitive steps
still get their own review. Anything else needs a new task and its approval.
"""
import asyncio
import re

from freefall_pc import events, hooks

# This module is loaded before question.py, review.py and pause.py (sorted
# names, hooks.load_features), so its message hooks run first: a superseded
# plan's steps, results and end are gone before those features see them.
# They are imported where used, never at the top, which would register their
# hooks before these.

ACK_WAIT_S = 1.5     # wait for the acknowledgement of the step in flight
START_S = 10         # the changed task must start within this
MAX_TEXT = 500       # characters per correction
MAX_LINES = 20       # lines kept per list (newest)
QUIET = ("say", "done", "wait", "note", "task", "answer", "release")
# A step the client refused before posting anything had no effect.
REFUSED = re.compile(r"^(stale_target|bad_command|off_target_app|no_target_app|mode_unavailable|guide_mode)")
FIELDS = {"op", "id", "text"}


def _state(ctx):
    return ctx.state.setdefault("correction", {
        "root": None,          # the brain's id of the request's task
        "current": None,       # the task whose steps run now
        "ended": False,        # the request's task ended for the client
        "sent": {},            # cmd_id -> line: sent to the client, not acknowledged
        "done": [],            # lines the client acknowledged
        "uncertain": [],       # lines sent and never acknowledged
        "not_started": [],     # lines that never reached the client, or that it refused
        "superseded_ids": set(),
        "superseded_tasks": set(),
        "frozen": False,       # steps of a superseded plan are dropped
        "texts": [],           # every correction, in order
        "pending": [],         # ids of corrections waiting for the changed task
        "follow": None,        # the request sent to the brain, until its task starts
        "acked": None,         # set when no superseded step waits for its acknowledgement
    })


def _enabled(ctx):
    req = ctx.request
    # A step from Guide, a routine and a video search plan their own lines: there is no plan to change.
    # Every mode: in Guide a change goes on the same way, with no stop and no new approval.
    return (req.get("desktop") is True and req.get("mode") in ("dry-run", "guide", "background", "drive")
            and req.get("vendor") != "controls"
            and not {"guide_act", "routine", "video_search"} & set(req))


def _keep(items, line):
    items.append(line[:300])
    del items[:-MAX_LINES]


def clean(text):
    """The correction as one line of text, or None."""
    if not isinstance(text, str):
        return None
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    return text if 0 < len(text) <= MAX_TEXT else None


def _lines(title, items):
    return [title] + ["- " + x for x in items] if items else []


def follow_up(goal, corrections, done, uncertain, not_started):
    """The changed task: the goal and every correction together, and what already ran, as text for the model."""
    said = corrections[-1] if len(corrections) == 1 else "\n".join(
        f"{n}. {c}" for n, c in enumerate(corrections, 1))
    parts = [goal[:1500], "",
             ("My change while you were working: " if len(corrections) == 1 else
              "My changes while you were working, in order (the last one counts most):\n") + said,
             "Keep the goal above, changed only as I said. Do only the work that is still needed."]
    parts += _lines("Steps that ran (the app acknowledged them). Keep what they did and do not repeat them:", done)
    parts += _lines("Steps that went out but were not acknowledged, so they may or may not have taken effect. "
                    "Look at the current screen to check each one before you repeat it. If the screen does not "
                    "show whether it took effect, ask me with a say line instead of repeating it:", uncertain)
    parts += _lines("Steps the earlier plan had not run yet. Drop or change them as I said:", not_started)
    parts.append("Continue from the current screen. My change cannot switch the app, the mode or what is shared, "
                 "and it is not approval for any step.")
    return "\n".join(parts)


def _refuse(ctx, token, why):
    ctx.emit("correction", why, id=token, state="refused")


def _owner_session(ctx):
    hub = ctx.hub
    return next((s for s in (hub.sessions if hub else ()) if getattr(s, "owner", False)), None)


@hooks.on_start
def start(ctx):
    _state(ctx)
    ctx.on_stop(lambda: _release(ctx))


def _release(ctx):
    """A stop while a change is under way: the client still waits for the original
    task, so tell it that task stopped and let it end now."""
    s = _state(ctx)
    if s["root"] is None or s["ended"] or not (s["frozen"] or s["follow"] is not None):
        return
    s["ended"] = True
    try:
        ctx.send_to_client("task.updated", {"task_id": s["root"], "title": ctx.request["task"], "state": "stopped",
                                            "notes": [], "origin": "user"})
        ctx.send_to_client("computer.label.updated", {"label": "Listening"})
    except Exception as exc:  # noqa: BLE001 - the worker kills the client anyway
        events.log("correction: release failed: " + repr(exc)[:200])


@hooks.on_brain_message("computer.commands")
def lines(ctx, event):
    s = _state(ctx)
    cmds = event["data"].get("cmds") or []
    if s["frozen"]:
        # The superseded plan: nothing of it reaches the app.
        for cmd in cmds:
            line = cmd.get("line") or ""
            if line.split(" ", 1)[0] not in QUIET:
                _keep(s["not_started"], line)
        events.log("correction: dropped a step of the superseded plan")
        return hooks.DROP
    for cmd in cmds:
        line = cmd.get("line") or ""
        if line.split(" ", 1)[0] not in QUIET and isinstance(cmd.get("cmd_id"), str):
            s["sent"][cmd["cmd_id"]] = line
    return None


def _settle(s, result):
    """One acknowledgement: done, not started (refused before posting) or
    uncertain. Returns the line when it is done."""
    line = s["sent"].pop(result.get("cmd_id"), None)
    if line is None:
        return None
    if result.get("ok") is True:
        _keep(s["done"], line)
        return line
    if REFUSED.match(str(result.get("error") or "")):
        _keep(s["not_started"], line)
    else:
        _keep(s["uncertain"], line)
    return None


def _check_acked(s):
    if s["acked"] is not None and not (s["superseded_ids"] & set(s["sent"])):
        s["acked"].set()


def withdrawn(ctx, event):
    """Command delivery was cancelled before the batch reached the socket."""
    s = ctx.state.get("correction")
    if not s or not s.get("sent"):
        return
    for cmd in (event.get("data") or {}).get("cmds", ()):
        if isinstance(cmd, dict) and isinstance(cmd.get("cmd_id"), str):
            line = s["sent"].pop(cmd["cmd_id"], None)
            if line is not None:
                _keep(s["not_started"], line)
    _check_acked(s)


@hooks.on_client_message("computer.command.results")
def results(ctx, event):
    s = _state(ctx)
    items = event["data"].get("results") or []
    kept = []
    for result in items:
        if not isinstance(result, dict):
            kept.append(result)
            continue
        done = _settle(s, result)
        if result.get("cmd_id") in s["superseded_ids"]:
            # Late, of a superseded plan: recorded, never shown to the brain. It
            # ran, so a Resume after a pause still counts it (pause.py never sees it).
            if done:
                ctx.emit("completed", done)
            continue
        kept.append(result)
    _check_acked(s)
    if len(kept) == len(items):
        return None
    if not kept:
        return hooks.DROP
    return dict(event, data=dict(event["data"], results=kept))


@hooks.on_client_message("computer.input.nack")
def interrupted(ctx, event):
    s = _state(ctx)
    for cmd_id in event["data"].get("cmd_ids") or []:
        line = s["sent"].pop(cmd_id, None)
        if line is not None:
            _keep(s["not_started"], line)
    _check_acked(s)
    return None


@hooks.on_brain_message("task.updated")
def updated(ctx, event):
    try:
        return _updated(ctx, event)
    except Exception as exc:  # noqa: BLE001 - a failure here ends the task, never leaves it hanging
        events.log("correction failed: " + repr(exc)[:300])
        ctx.stop()
        return None


def _updated(ctx, event):
    s = _state(ctx)
    data = event["data"]
    tid, state = data.get("task_id"), data.get("state")
    if s["root"] is None:
        if state == "active" and data.get("title") == ctx.request.get("task"):
            s["root"] = s["current"] = tid
        return None
    if tid in s["superseded_tasks"]:
        # The old plan's own end (stopped by the change, or done just before it):
        # never shown. The client keeps waiting for the original task.
        return hooks.DROP
    if s["follow"] is not None and state == "active" and tid != s["root"] and tid != s["current"]:
        _started(ctx, tid)
        return None
    if tid in (s["root"], s["current"]) and state in ("done", "stopped"):
        s["ended"] = True
    return None


def _started(ctx, tid):
    """The changed task started: its steps may reach the client again."""
    s = _state(ctx)
    s["follow"], s["current"], s["frozen"] = None, tid, False
    # A question asked by the changed plan keeps the task open, as for the original.
    from freefall_pc.features import question
    q = question._state(ctx)
    q["current"], q["verbs"] = tid, []
    for token in s["pending"]:
        ctx.emit("correction", "", id=token, state="applied", done=list(s["done"]),
                 uncertain=list(s["uncertain"]), not_started=list(s["not_started"]))
    s["pending"] = []


@hooks.on_brain_message("error")
def failed(ctx, event):
    s = _state(ctx)
    if s["follow"] is not None and not ctx.stopping:
        events.log("correction: the brain refused the changed task; stopping")
        for token in s["pending"]:
            _refuse(ctx, token, "Jump Master could not continue with your change, so the task stopped.")
        s["pending"] = []
        ctx.stop()
    return None


@hooks.on_op("correct")
def correct(ctx, msg):
    token = msg.get("id")
    if not isinstance(token, str) or not 1 <= len(token) <= 64:
        events.log("correction: no id; ignored")
        return
    if set(msg) - FIELDS:
        # Only text: a change of app, mode or sharing is a new task with its own approval.
        _refuse(ctx, token, "A change can only be text. Start a new task to change the app or the mode.")
        return
    from freefall_pc.features import question, review
    s = _state(ctx)
    text = clean(msg.get("text"))
    q = question._state(ctx)
    if ctx.stopping:
        return
    if isinstance(msg.get("text"), str) and len(msg["text"].strip()) > MAX_TEXT:
        # Older clients can bypass desktop validation. Never apply a prefix:
        # refuse it whole, like any other change that cannot be taken.
        _refuse(ctx, token, "No change sent. Shorten your change to 500 characters or fewer.")
    elif text is None:
        _refuse(ctx, token, "Type the change first.")
    elif not _enabled(ctx):
        _refuse(ctx, token, "This task cannot be changed while it runs. Stop it and start a new task.")
    elif s["root"] is None:
        _refuse(ctx, token, "The task has not started yet. Try again in a moment.")
    elif s["ended"]:
        _refuse(ctx, token, "The task already ended. Send your change as a new task.")
    elif s["follow"] is not None:
        _refuse(ctx, token, "Jump Master is still applying your last change. Try again in a moment.")
    elif q["waiting"] or q["open"]:
        _refuse(ctx, token, "Jump Master is waiting for your answer. Send it as the answer.")
    elif review._pending:
        _refuse(ctx, token, "Jump Master is about to ask you about a step. Answer that first."
                if review._unseen else "Answer the review first.")
    else:
        _freeze(ctx, token, text)


def _freeze(ctx, token, text):
    s = _state(ctx)
    s["texts"].append(text)
    s["pending"].append(token)
    if s["frozen"]:
        # Another change before the request went out: both go into it.
        ctx.emit("correction", text, id=token, state="held")
        return
    s["frozen"] = True
    old = s["current"]
    s["superseded_tasks"].add(old)
    s["superseded_ids"] |= set(s["sent"])
    s["acked"] = asyncio.Event()
    _check_acked(s)
    # The client drops what it queued and lets go of anything held, now.
    ctx.send_to_client("computer.label.updated", {"label": "Paused"})
    ctx.emit("correction", text, id=token, state="held")
    # The brain cancels the old plan, its model request included.
    ctx.send_to_brain("task.dismiss", {"task_id": old})
    asyncio.ensure_future(_continue(ctx))


async def _continue(ctx):
    s = _state(ctx)
    try:
        await asyncio.wait_for(s["acked"].wait(), ACK_WAIT_S)
    except asyncio.TimeoutError:
        pass
    if ctx.stopping:
        return
    for cmd_id in sorted(s["superseded_ids"] & set(s["sent"])):
        _keep(s["uncertain"], s["sent"].pop(cmd_id))
    if s["uncertain"]:
        session = _owner_session(ctx)
        try:
            if session is None:
                raise ValueError("no brain session")
            session.expect_recheck(list(s["uncertain"]))
        except ValueError as exc:
            # The brain could not be told to ask before a repeat: never continue without that.
            events.log("correction: recheck refused: " + str(exc)[:100])
            for token in s["pending"]:
                _refuse(ctx, token, "Jump Master could not continue with your change, so the task stopped.")
            s["pending"] = []
            ctx.stop()
            return
    s["follow"] = follow_up(ctx.request["task"], s["texts"], s["done"], s["uncertain"], s["not_started"])
    ctx.send_to_brain("input.text.append", {"text": s["follow"]})
    await asyncio.sleep(START_S)
    if s["follow"] is not None and not ctx.stopping:
        events.log("correction: the changed task did not start; stopping")
        for token in s["pending"]:
            _refuse(ctx, token, "Jump Master could not continue with your change, so the task stopped.")
        s["pending"] = []
        ctx.stop()
