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

Event (worker to UI): `routine_offer`, text = the task, `plan` (the portable
steps), `steps` (one readable line each), `app`.
"""
import re

from freefall.server.routines import catalog

from freefall_pc import hooks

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


@hooks.on_start
def start(ctx):
    ctx.state["routines"] = {"plan": None}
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
    if not running(ctx) or not isinstance(data, dict) or "no longer matches the app" not in str(data.get("message")):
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
