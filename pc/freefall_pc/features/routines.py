"""Routines (#41): save a finished Background task as named steps and run it again.

Recording. A Background task in one app starts the native client with
`--routines`, so the brain records each acknowledged step by control role and
label (freefall.tasks.routines.Recording: never coordinates, field values or
typed text, and no routine at all after typing into anything but a search
field). When the task is done the brain adds the steps to `task.updated`; this
hook takes them out of the message and, once the task ended `done`, tells the
UI with `routine_offer`. The UI offers Save as routine; nothing is saved unless
the person saves it, and only the UI stores it (on this PC).

Running. The request field `routine` ({"name", "plan"}) runs one saved
routine as a new task: the task text must be "run <name>", also when the person
asked in the saved words and chose Run it (then `plan.request` holds the
new word and the brain reads it from there); the app must be the app it was recorded in, and the mode Background or Dry run (Guide never
replays input). The request is approved like any task. The worker hands the
brain only that routine (`routines.set`) and marks the request `routine_only`,
so the brain never plans it as a prompt. Each step goes through the same
safety gate, confirmations and Stop as a model's line, and the brain checks
the control again on a fresh screen before acting and waits a few seconds for
one that is slow to appear. At the first step whose control still does not match
the routine stops and says which one; no model takes over (`routine_handoff`
off), because the approval says it stops there.

In Live. The request field `live_routines` ([{"name", "plan"}]) brings the
saved routines to this worker. The Live model gets one tool, `run_routine`, with
the names that fit what is shared (`for_live`), and no tool when none fits. When
it is called, the person reads the routine's steps in the review window
(review.py) and presses its button; then the brain runs them as one Live act
(LiveAgent.run_routine). The steps, the saved words and the app of a routine
nobody asked for never go to the Live service: the reason a routine stopped at a
step goes to the UI (`declined`), the model is told how many steps ran.

Event (worker to UI): `routine_offer`, text = the task, `plan` (the portable
steps), `steps` (one readable line each), `app`.
"""
import asyncio
import re

from freefall.redact import redact
from freefall.server.routines import MAX_ROUTINES, UNCONFIRMED, _key, catalog, one_click
from freefall.types import ToolSpec

from freefall_pc import hooks
from freefall_pc.features import review
from freefall_pc.features.frame_mask import app_key

MAX_NAME = 80


def _name(value):
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_NAME or not value.isprintable():
        raise ValueError("Name the routine in up to 80 characters.")
    return " ".join(value.split())


def check_routine(value, req):
    if not isinstance(value, dict) or set(value) != {"name", "plan"}:
        raise ValueError("This routine could not be read. Save it again.")
    name = _name(value["name"])
    try:
        routine = next(iter(catalog({"routines": [{"name": name, "plan": value["plan"]}]}).values()))
    except (ValueError, TypeError, KeyError) as exc:
        # A new word the brain never types: the saved ones passed these when it was saved (RoutineRules.cs).
        if "not a plain search term" in str(exc) or "reads like it holds a secret" in str(exc):
            raise ValueError("A routine cannot type that word. It types one plain word that is not private or risky.") from exc
        raise ValueError("This routine could not be read. Save it again.") from exc
    if any(step.action == "plan" for step in routine.steps):
        raise ValueError("This routine has a step Jump Master cannot repeat. Save it again.")
    if req.get("mode") not in ("background", "dry-run"):
        raise ValueError("Run a routine in Background or as a dry run.")
    if req.get("vendor") == "fake" or not req.get("app"):
        raise ValueError("Choose the routine's app first.")
    if routine.target != req.get("app"):
        raise ValueError("This routine was saved for " + routine.target[:60] + ". Share that app to run it.")
    if " ".join(str(req.get("task", "")).split()).casefold() != ("run " + name).casefold():
        raise ValueError("This routine could not be read. Save it again.")


hooks.request_field("routine", validate=check_routine)


def running(ctx):
    return isinstance(ctx.request.get("routine"), dict)


def recording(ctx):
    req = ctx.request
    return not running(ctx) and req.get("mode") == "background" and bool(req.get("app")) and req.get("vendor") != "fake"


@hooks.on_config
def handoff(cfg, req):
    # The brain's default hands the rest to the planner. The approval and the
    # guide promise a stop at the first control that changed, so stop there.
    cfg.routine_handoff = False


def check_live(value, req):
    if not isinstance(value, list) or not isinstance(req.get("live"), dict):
        raise ValueError("Your routines could not be read. Start Live again.")


hooks.request_field("live_routines", validate=check_live)


def for_live(req):
    """key -> (name, routine) of those Live may run and its service may read the
    names of: in a mode that acts, saved for the shared app or, on the whole desktop,
    for any app that is not hidden. One that cannot be read is left out."""
    app, whole = req.get("app"), req.get("whole") is True
    if req.get("mode") not in review.ACTING or not (app or whole):
        return {}
    hidden = {app_key(name) for name in req.get("exclude_apps") or []}
    found = {}
    for row in req.get("live_routines") or []:
        try:
            name = _name(row["name"])
            [routine] = catalog({"routines": [{"name": name, "plan": row["plan"]}]}).values()
        except (ValueError, TypeError, KeyError):
            continue
        fits = routine.target == app if app else app_key(routine.target) not in hidden
        if fits and redact(name) == name and all(step.action != "plan" for step in routine.steps):
            found[_key(name)] = (name, routine)
    return dict(list(found.items())[-MAX_ROUTINES:])


def told(why):
    """What the person reads for a reason written for the model; the others are plain for both."""
    from freefall.live import agent as live  # imported by a Live session only: it is slow to load

    if why.startswith("busy"):
        return "Jump Master is busy with something else"
    return {
        live.BARGED_IN: "you asked for something else",
        live.HEARD_STOP: "you said stop",
        live.SPOKE_AGAIN: "you were still talking",
        live.NOT_APPROVED: "you did not allow it",
        live.QUEUED_AFTER_DENY: "a step before it was not allowed",
        live.STOPPED: "you stopped it",
    }.get(why, why)


def not_here(session, routine):
    """Why this routine cannot run on the whole desktop, where each step is a click; "" when it can."""
    step = next((s for s in routine.steps if not one_click(s)), None)
    if session.target_app or step is None:
        return ""
    what = "types into a search box" if step.action == "type" else f"goes to a {step.role} without pressing it"
    return (f"this routine {what}, which works only when one app is shared. "
            f"Choose {routine.target} from the app list and start Live again")


def live_tool(ctx, saved):
    """The Live tool `run_routine` for these routines (LiveAgent host tools)."""
    spec = ToolSpec(
        "run_routine",
        "Run one of the user's saved routines, when they ask for it by name. The user reads its steps on a "
        "card and presses a button before anything runs: a spoken yes does not count, and talking closes the "
        "card. Never do the steps of a routine yourself.",
        {"type": "object", "required": ["name"],
         "properties": {"name": {"type": "string", "enum": [name for name, _ in saved.values()]}}},
    )

    async def call(agent, args):
        s = ctx.state.get("live") or {}
        if ctx.stopping or not s.get("on") or s.get("input_closed") or agent is not s.get("agent") or not agent.user_inputs:
            return {"ok": False, "error": "A routine needs a request in an active Live session."}
        asked = args.get("name") if isinstance(args, dict) else None
        if not isinstance(asked, str) or _key(asked) not in saved:
            return {"ok": False, "error": "No routine here has that name. Nothing ran."}
        name, routine = saved[_key(asked)]
        total, ran, shown = len(routine.steps), [], False
        lines = [readable(step.payload(), routine.request) for step in routine.steps]

        def elsewhere():
            if why := not_here(agent.s, routine):
                return why
            front = agent.s.target_app or agent.s.state.get("frontmost_bundle")
            there = isinstance(front, str) and app_key(front) == app_key(routine.target)
            return "" if there else f"this routine runs in {routine.target}. Open {routine.target} in front first"

        async def approve():
            nonlocal shown
            card = "\n".join([f"Run the routine {name}", "", "In " + routine.target]
                             + [f"{n}. {line}" for n, line in enumerate(lines, 1)])
            if len(card) > 4000:  # what one event carries: never a card with steps left out
                raise ValueError("its steps are too long to show at once")
            frames = ctx.activity.frames if ctx.activity is not None else {}
            region = review._region(frames[max(frames)]) if frames and review._bound(ctx) else None
            shown = await review.ask(ctx, card, region)
            return shown

        def tell(why):
            """The person's own line, which may name the step. Returns the count, for the model."""
            before = " before it" if why.endswith("so it may have run") else ""
            at = f" at step {len(ran) + 1} of {total} ({lines[len(ran)]})" if shown and len(ran) < total else ""
            count = f"{len(ran)} of {total} steps ran" if ran else "No step ran" if before else "Nothing ran"
            ctx.emit("declined", f"Routine {name} stopped{at}: {told(why)}. {count}{before}.")
            return count + before

        seen = None
        try:
            why = await agent.run_routine(routine, approve, elsewhere, ran)
        except asyncio.CancelledError as exc:
            sent = ", and the app had not confirmed this step, so it may have run" if UNCONFIRMED in exc.args else ""
            tell("you stopped it or said something else" + sent)
            raise
        except Exception as exc:  # noqa: BLE001 - the person who approved it sees why it did not run
            why, seen = "it could not run", str(exc)[:200]
        if why:
            return {"ok": False, "error": f"{why}. {tell(seen or why)}. Do not do its steps another way unless the user asks."}
        return {"ok": True, "note": f"All {total} steps ran. Do not run it again unless the user asks again."}

    return spec, call


@hooks.on_start
def start(ctx):
    ctx.state["routines"] = {"plan": None}
    if saved := for_live(ctx.request):
        ctx.state["live_tools"] = ctx.state.get("live_tools", ()) + (live_tool(ctx, saved),)
    if running(ctx):
        r = ctx.request["routine"]
        ctx.send_to_brain("routines.set", {"routines": [{"name": _name(r["name"]), "plan": r["plan"]}]})


@hooks.client_args
def client_flags(ctx):
    return ["--routines"] if running(ctx) or recording(ctx) else []


@hooks.on_client_message("input.text.append")
def only_the_routine(ctx, event):
    # The brain refuses the request unless the text names exactly this routine.
    if running(ctx) and isinstance(event.get("data"), dict):
        event["data"]["routine_only"] = True
        return event
    return None


@hooks.on_brain_message("error")
def say_what_next(ctx, event):
    # The brain names the step and the control (freefall.server.routines.mismatch).
    data = event.get("data")
    if not running(ctx) or not isinstance(data, dict):
        return None
    if str(data.get("message")).startswith("Task stopped: routine step") and "so it may have run" in data["message"]:
        data["message"] += ". Look in the app before you ask for the rest."
        ctx.state["problem_said"] = True
        return event
    if "no longer matches the app" not in str(data.get("message")):
        return None
    ran = re.search(r"; (\d+) of \d+ steps ran$", data["message"])
    data["message"] += "."
    if ctx.request.get("mode") == "dry-run":
        ran = None
        data["message"] += " A dry run presses nothing, so a control that appears after an earlier step is not there."
    if ran:
        # The whole request again would repeat these.
        plan = ctx.request["routine"]["plan"]
        done = [readable(s, plan["request"]) for s in plan["steps"][: int(ran[1])]]
        data["message"] += " Already done: " + "; ".join(done) + ". Ask only for what is left."
    else:
        data["message"] += " You can ask for it in your own words as an ordinary task."
    ctx.state["problem_said"] = True  # the client's own "task stopped" would cover this line in the companion
    return event


def readable(step, request=None):
    """The step as one line. With `request`, the word it types instead of the word's position."""
    label = '"' + step["label"] + '"' if step.get("label") else ""
    role = step.get("role", "")
    if step["action"] == "press":
        return " ".join(filter(None, ["Press", role, label]))
    if step["action"] == "focus":
        return " ".join(filter(None, ["Go to", role, label]))
    if step["action"] == "type":
        word = f"word {step.get('word')} of the task" if request is None else f'"{request.split()[step["word"] - 1]}"'
        return " ".join(filter(None, ["Type", word, "into", role, label]))
    return "A step Jump Master cannot repeat"


@hooks.on_brain_message("task.updated")
def take_candidate(ctx, event):
    data = event.get("data")
    if not isinstance(data, dict) or "routine" not in data:
        return None
    plan = data.pop("routine")
    state = ctx.state.setdefault("routines", {"plan": None})
    if recording(ctx) and data.get("state") == "done":
        try:
            parsed = next(iter(catalog({"routines": [{"name": "candidate", "plan": plan}]}).values()))
        except (ValueError, TypeError, KeyError):
            parsed = None
        # Every step must name a control; a step the model planned freely is never offered.
        if parsed is not None and parsed.target == ctx.request.get("app") and all(s.action != "plan" for s in parsed.steps):
            state["plan"] = parsed.payload()
    return event


@hooks.on_end
def offer(ctx, outcome):
    state = ctx.state.get("routines") or {}
    plan = state.get("plan")
    if outcome != "done" or not plan or ctx.stopping:
        return
    ctx.emit("routine_offer", plan["request"], plan=plan, app=plan["target"],
             steps=[readable(s) for s in plan["steps"]])
