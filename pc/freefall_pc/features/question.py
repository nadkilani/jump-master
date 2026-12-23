"""Keep a task open while Jump Master asks a clarifying question (issue 8).

The brain ends a run whose last turn only said something (`say`, no action
and no `done`) with the status "asked": the model needs the person. Before,
that ended the task. Now the worker keeps the session, the native client and
the approval of this task, and asks the UI:

  worker to UI  `question`      text: the question, `id`: a fresh token,
                                `task`: the goal, `seconds`: null (no answer timer)
  UI to worker  `answer`        `id`, `text`: the answer (1 to 500 characters)
  worker to UI  `question_end`  `id`, `text`: why it closed ("" when answered)

How a question is recognized: the brain says "done" on the wire for both a
finished and an asked run, and a finished run (outside Guide) always sends a
`done` line. So a run whose state is done and whose last line was a `say`
(after any `note` or `task` lines, never a `done`) asked.

While it waits nothing reaches the app: the client got the brain's idle
label, so it holds nothing (it releases held input there), and any command
that still came would stop the task. To keep the client from ending, the
task's state is shown to it as still active. The answer goes back to the
same brain session as a follow-up request in the same mode, app and approval;
it is text for the model only. The gate, the review of sensitive steps and
hard blocks apply to it as to any task, and its words can only make the gate
ask more. When the follow-up ends, the client is given its state for the
original task and ends as it would have.

There is no answer timer and no limit on how many questions a task asks, as
in the original: a question waits until it is answered or the task's own
time limit (features/time_limit.py) runs out. Stop, a closed UI or anything
unexpected ends the task. Unknown, repeated and late answers are ignored.
"""
import asyncio
import secrets
import time

from freefall_pc import events, hooks

FOLLOW_S = 10        # the brain must start the follow-up within this
MAX_ANSWER = 500
SAYING = ("say", "note", "task")


def _state(ctx):
    return ctx.state.setdefault("question", {
        "root": None,       # the brain's id of the request's task
        "current": None,    # the task the brain runs now (the root or a follow-up)
        "verbs": [],        # verbs of the lines the current task sent
        "said": "",         # its last say line
        "open": None,       # the token of the question waiting for an answer
        "future": None,
        "waiting": False,   # asked and not yet followed up (answer or the brain's start)
        "idle": None,       # set once the brain went idle after the question
        "follow": None,     # the follow-up request text, until its task starts
        "count": 0,
    })


def _enabled(ctx):
    req = ctx.request
    return (req.get("desktop") is True and req.get("mode") in ("dry-run", "background", "drive")
            and req.get("vendor") != "controls")


def _ended_by_question(verbs):
    """The last line of the run was a say, after only note and task lines."""
    kept = [v for v in verbs if v != "release"]
    if not kept or kept[-1] not in SAYING:
        return False
    i = len(kept)
    while i and kept[i - 1] in SAYING:
        i -= 1
    return "say" in kept[i:]


@hooks.on_start
def start(ctx):
    _state(ctx)
    ctx.on_stop(lambda: _release(ctx))


def _release(ctx):
    """A stop while a question waits: close it and let the client end now."""
    s = _state(ctx)
    future, s["open"] = s["future"], None
    if future is not None and not future.done():
        future.set_result(None)
    if s["waiting"] and s["root"] is not None:
        s["waiting"] = False
        try:
            ctx.send_to_client("task.updated", {"task_id": s["root"], "title": ctx.request["task"], "state": "stopped",
                                                "notes": [], "origin": "user"})
            ctx.send_to_client("computer.label.updated", {"label": "Listening"})
        except Exception as exc:  # noqa: BLE001 - the worker kills the client anyway
            events.log("question: release failed: " + repr(exc)[:200])


@hooks.on_brain_message("computer.commands")
def lines(ctx, event):
    s = _state(ctx)
    if s["waiting"] or s["open"]:
        # Nothing reaches the app while a question waits.
        events.log("question: a command came while a question was open; stopping")
        ctx.stop()
        return hooks.DROP
    for cmd in event["data"].get("cmds") or []:
        line = cmd.get("line") or ""
        s["verbs"].append(line.split(" ", 1)[0])
    del s["verbs"][:-50]
    return None


@hooks.on_brain_message("say")
def said(ctx, event):
    _state(ctx)["said"] = str(event["data"].get("text") or "")


@hooks.on_brain_message("computer.label.updated")
def label(ctx, event):
    s = _state(ctx)
    if s["idle"] is not None and event["data"].get("label") in ("Listening", "Paused"):
        s["idle"].set()
    return None


@hooks.on_brain_message("error")
def failed(ctx, event):
    s = _state(ctx)
    if s["follow"] is not None:
        # The brain refused the follow-up: end the task rather than wait.
        events.log("question: the follow-up was refused; stopping")
        ctx.emit("error", "Jump Master could not continue the task with your answer.")
        ctx.stop()
    return None


@hooks.on_brain_message("task.updated")
def updated(ctx, event):
    try:
        return _updated(ctx, event)
    except Exception as exc:  # noqa: BLE001 - a failure here ends the task, never leaves it hanging
        events.log("question failed: " + repr(exc)[:300])
        ctx.stop()
        return None


def _as(event, task_id, state, notes=None):
    copy = dict(event, data=dict(event["data"], task_id=task_id, state=state))
    if notes is not None:
        copy["data"]["notes"] = notes
    return copy


def _updated(ctx, event):
    s = _state(ctx)
    data = event["data"]
    tid, state = data.get("task_id"), data.get("state")
    if s["root"] is None:
        if state == "active" and data.get("title") == ctx.request.get("task"):
            s["root"] = s["current"] = tid
        return None
    if s["follow"] is not None and state == "active" and tid != s["root"] and tid != s["current"]:
        # The follow-up started: it is the task now.
        s["follow"], s["current"], s["verbs"], s["waiting"] = None, tid, [], False
        return None
    if tid == s["current"] and state in ("done", "stopped"):
        if (state == "done" and _enabled(ctx) and not ctx.stopping
                and _ended_by_question(s["verbs"]) and s["said"].strip()):
            s["count"] += 1
            s["waiting"] = True
            s["idle"] = asyncio.Event()
            asyncio.ensure_future(_ask(ctx, s["said"].strip()))
            # Not finished: the client keeps the task open, the UI shows no summary.
            return _as(event, tid, "active")
        if tid != s["root"]:
            # The follow-up's outcome is the task's outcome: the client ends with it.
            return [event, _as(event, s["root"], state, notes=[])]
        return None
    if tid == s["root"] and (s["root"] != s["current"] or s["waiting"]):
        return _as(event, tid, "active")  # the original task stays open for the client
    return None


def clean(text):
    """The answer as one line of text, or None."""
    if not isinstance(text, str) or len(text.strip()) > MAX_ANSWER:
        return None
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    return text or None


@hooks.on_op("answer")
def answer(ctx, msg):
    s = _state(ctx)
    future = s["future"]
    text = clean(msg.get("text"))
    if text is None or not isinstance(msg.get("id"), str) or msg["id"] != s["open"] or future is None or future.done():
        return  # unknown, repeated, late, oversized or empty: ignored
    s["open"] = None
    future.set_result(text)


def follow_up(task, question, reply):
    """The follow-up request: the goal, the question and the answer, as text for the model."""
    return (task[:1500] + "\n\nYou asked: " + question[:500] + "\nMy answer: " + reply +
            "\n\nContinue this task from the current screen. Steps that already ran stay as they are. "
            "My answer only fills in the missing detail. It is not approval for any step.")


async def _ask(ctx, question):
    s = _state(ctx)
    token = secrets.token_hex(24)
    future = s["future"] = asyncio.get_running_loop().create_future()
    s["open"] = token
    ctx.emit("question", question[:1000], id=token, task=ctx.request["task"][:300], seconds=None)
    reply = await future  # None: the task stopped (Stop, the time limit, a closed UI)
    started = time.perf_counter()
    s["open"] = None
    if reply is None:
        ctx.emit("question_end", "", id=token)
        return
    ctx.emit("question_end", "", id=token, answered=True)
    try:
        # The brain takes a new request once its run is over.
        await asyncio.wait_for(s["idle"].wait(), max(0.1, FOLLOW_S - (time.perf_counter() - started)))
    except asyncio.TimeoutError:
        pass
    if ctx.stopping:
        return
    sent = follow_up(ctx.request["task"], question, reply)
    s["follow"] = sent
    ctx.send_to_brain("input.text.append", {"text": sent})
    await asyncio.sleep(FOLLOW_S)
    if s["follow"] is sent and not ctx.stopping:
        events.log("question: the follow-up did not start; stopping")
        ctx.stop()
