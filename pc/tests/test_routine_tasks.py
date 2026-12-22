"""Routines on the PC (#41): the worker side. Recording, the offer after a
finished Background task, and running a saved routine as a new task that the
brain replays through the same gate. Replay itself (one press per step, a stop
at a changed control, no routine after a password field) is tested against
the brain in tests/test_pc_routines.py."""
from pathlib import Path
import re
import sys

import pytest

from freefall_pc import hooks
from harness import script_client

hooks.load_features()  # into the real registry, before any test swaps it

from freefall_pc.features import routines  # noqa: E402

APP = dict(vendor="controls", model="controls", app="notepad", identity="4242-1")
PLAN = dict(request="export the weekly report", target="notepad",
            steps=[dict(action="press", role="button", label="Export"),
                   dict(action="press", role="button", label="Save")])
ROUTINE = dict(name="Weekly report", plan=PLAN)


posix = pytest.mark.skipif(sys.platform == "win32", reason="script clients are POSIX")


def fake_client(bridge, tmp_path):
    """The real native client with its fake backends, for a task with a model service.
    The worker shares the app by pid; freefall-windows tells the brain that app's
    name (winlist.rs session_app_name). The fake backends know no process, so
    this stand-in gives the name the same way."""
    return script_client(tmp_path, f"args = [{APP['app']!r} if a.startswith('pid:') else a for a in sys.argv[1:]]\n"
                                   f"os.execv({str(bridge.client)!r}, [{str(bridge.client)!r}] + args + ['--fake'])\n")


def run_fields(**over):
    fields = dict(APP, mode="background", task="run Weekly report", routine=ROUTINE)
    fields.update(over)
    return fields


@posix
def test_a_background_task_in_one_app_records_and_a_dry_run_does_not(bridge, tmp_path):
    client = fake_client(bridge, tmp_path)
    w = bridge.start(task="Click Export", mode="background", client=client, **APP)
    w.finish()
    created = w.trace("to_client", "session.created")
    assert created and created[0]["data"].get("routines") is True, (w.events, w.stderr)
    w = bridge.start(task="Click Export", mode="dry-run", client=client, **APP)
    w.finish()
    assert "routines" not in w.trace("to_client", "session.created")[0]["data"]


@posix
def test_running_a_routine_hands_the_brain_only_that_routine_and_stops_at_a_missing_control(bridge, tmp_path):
    w = bridge.start(client=fake_client(bridge, tmp_path), **run_fields())
    w.finish()
    # routines.set goes to the brain from the worker (not hooked, so not traced);
    # the brain took it: a routine_only request it did not know would be refused.
    asked = w.trace("to_brain", "input.text.append")
    assert asked and asked[0]["data"] == {"text": "run Weekly report", "routine_only": True}
    # The fake app has no Export button: the routine stops there, names it and says
    # what to do, once. No planner writes a line, not even a `say`.
    assert w.commands() == []
    [problem] = w.texts("error")
    assert 'step 1 of 2 no longer matches the app (button "Export"); nothing was done.' in problem, w.events
    assert problem.endswith("You can ask for it in your own words as an ordinary task.") and "dry run" not in problem
    assert "routine_offer" not in w.kinds()


def typing(request):
    """A routine that types word 3 of its task, with the task as the UI fills it."""
    step = dict(action="type", role="field", label="Search", word=3)
    return run_fields(routine=dict(ROUTINE, plan=dict(PLAN, request=request, steps=[step])))


def test_a_new_word_reaches_the_brain_in_the_saved_task():
    req = typing("search for Ben")
    routines.check_routine(req["routine"], req)
    ctx = Ctx(**req)
    routines.start(ctx)
    [(kind, data)] = ctx.sent
    assert kind == "routines.set" and data["routines"][0]["plan"]["request"] == "search for Ben"


@pytest.mark.parametrize("over,words", [
    (typing("search for password"), "cannot type that word"),
    (typing("search for payments"), "cannot type that word"),
    (typing("search for delete"), "cannot type that word"),
    (typing("search for Ben2"), "cannot type that word"),
    (dict(mode="guide"), "Background or as a dry run"),
    (dict(app="calc"), "saved for notepad"),
    (dict(task="run something else"), "could not be read"),
    (dict(task="Click Export"), "could not be read"),
    (dict(routine=dict(ROUTINE, plan=dict(PLAN, steps=[dict(action="plan")]))), "cannot repeat"),
    (dict(routine=dict(ROUTINE, plan=dict(PLAN, steps=[dict(action="press", role="button", label="Export", x=4)]))),
     "could not be read"),
    (dict(routine=dict(ROUTINE, extra=1)), "could not be read"),
    (dict(routine="run it"), "could not be read"),
    (dict(routine=dict(ROUTINE, name="")), "Name the routine"),
])
def test_a_routine_request_is_refused_before_anything_starts(bridge, over, words):
    w = bridge.start(**run_fields(**over))
    assert w.finish() == 1
    assert w.kinds() == ["error"] and words in w.texts("error")[0], w.events
    assert w.trace("to_brain") == []


class Ctx:
    def __init__(self, **req):
        self.request = dict(APP, mode="background", task="export the weekly report")
        self.request.update(req)
        self.state = {}
        self.stopping = False
        self.events = []
        self.sent = []

    def emit(self, kind, text="", **attrs):
        self.events.append(dict(kind=kind, text=text, **attrs))

    def send_to_brain(self, kind, data):
        self.sent.append((kind, data))


def updated(state="done", plan=PLAN):
    return {"type": "task.updated", "data": {"task_id": 1, "title": "export the weekly report", "state": state,
                                             "routine": plan}}


def test_the_offer_comes_only_after_a_finished_background_task():
    ctx = Ctx()
    routines.start(ctx)
    event = routines.take_candidate(ctx, updated())
    assert "routine" not in event["data"]  # the native client never gets the steps
    routines.offer(ctx, "done")
    [offer] = ctx.events
    assert offer["kind"] == "routine_offer" and offer["text"] == "export the weekly report"
    assert offer["plan"] == PLAN and offer["app"] == "notepad"
    assert offer["steps"] == ['Press button "Export"', 'Press button "Save"']
    for outcome in ("stopped", "error"):
        ctx = Ctx()
        routines.start(ctx)
        routines.take_candidate(ctx, updated())
        routines.offer(ctx, outcome)
        assert ctx.events == []


@pytest.mark.parametrize("ctx,plan", [
    (Ctx(mode="dry-run"), PLAN),
    (Ctx(mode="guide"), PLAN),
    (Ctx(), dict(PLAN, target="calc")),
    (Ctx(), dict(PLAN, steps=[dict(action="press", role="button", label="Export"), dict(action="plan")])),
    (Ctx(), dict(PLAN, steps=[dict(action="press", role="button", label="sk-" + "a" * 40)])),
    (Ctx(), dict(PLAN, request="sign in with password hunter2")),
    (Ctx(), {"request": "x"}),
])
def test_no_offer_for_other_modes_other_apps_or_unrepeatable_steps(ctx, plan):
    routines.start(ctx)
    event = routines.take_candidate(ctx, updated(plan=plan))
    assert "routine" not in event["data"]
    routines.offer(ctx, "done")
    assert ctx.events == []


def test_a_stopped_task_is_never_offered():
    ctx = Ctx()
    routines.start(ctx)
    routines.take_candidate(ctx, updated())
    ctx.stopping = True
    routines.offer(ctx, "done")
    assert ctx.events == []


def test_a_routine_run_sends_routines_set_and_marks_the_request():
    ctx = Ctx(task="run Weekly report", routine=ROUTINE)
    routines.start(ctx)
    assert ctx.sent == [("routines.set", {"routines": [{"name": "Weekly report", "plan": PLAN}]})]
    event = routines.only_the_routine(ctx, {"type": "input.text.append", "data": {"text": "run Weekly report"}})
    assert event["data"]["routine_only"] is True
    assert routines.client_flags(ctx) == ["--routines"]
    # Nothing is recorded during a replay.
    routines.take_candidate(ctx, updated())
    routines.offer(ctx, "done")
    assert ctx.events == []


def test_a_changed_control_stops_the_routine_instead_of_the_planner_taking_over():
    from freefall.config import Config
    cfg = Config()
    assert cfg.routine_handoff is True  # the brain's default for its other clients
    routines.handoff(cfg, {})
    assert cfg.routine_handoff is False


def test_after_a_stop_part_way_the_advice_names_what_ran_and_never_the_whole_task_again():
    stop = 'Task stopped: routine step 3 of 3 no longer matches the app (button "Open"); 2 of 3 steps ran'
    req = typing("search for Ben")
    steps = req["routine"]["plan"]["steps"]
    steps[:] = [PLAN["steps"][0], steps[0], dict(action="press", role="button", label="Open")]
    said = routines.say_what_next(Ctx(**req), {"data": {"message": stop}})["data"]["message"]
    assert said == stop + ('. Already done: Press button "Export"; Type "Ben" into field "Search". '
                           "Ask only for what is left.")


def test_the_window_wires_the_safe_button_and_the_empty_field_after_a_part_way_stop():
    """What the window does with the rules is tested on Windows (Check_Routines); here only that it is wired."""
    pc = Path(__file__).resolve().parents[1]
    question = (pc / "features" / "Routines.cs").read_text(encoding="utf-8")
    question = question[question.index("Window RoutineQuestion("):question.index("Window RoutineWindow(")]
    assert re.findall(r"(\w+)\.IsDefault=([^;]+);", question) == [("cancel", "true")]
    assert re.findall(r"(\S+)\.Focus\(\)", question) == ["dialog.Loaded+=delegate{cancel"]
    refills = [s for s in (pc / "App.cs").read_text(encoding="utf-8").splitlines() if "Prompt.Text=task" in s]
    assert len(refills) == 1 and "RoutineRules.Refill(RoutineRuns(plan),plan.Mode,completed,lastError)" in refills[0]


def test_a_step_that_may_have_run_sends_the_person_to_the_app_first():
    stop = ('Task stopped: routine step 1 of 2 was sent, but the app did not confirm it, '
            'so it may have run (button "Export")')
    ctx = Ctx(**run_fields())
    said = routines.say_what_next(ctx, {"data": {"message": stop}})["data"]["message"]
    assert said == stop + ". Look in the app before you ask for the rest."  # RoutineRules.Refill reads these words
    assert ctx.state["problem_said"] is True


def test_only_a_routine_says_what_to_do_after_a_missing_control():
    stop = "Task stopped: routine step 2 of 2 no longer matches the app; 1 of 2 steps ran"
    dry = Ctx(task="run Weekly report", routine=ROUTINE, mode="dry-run")
    said = routines.say_what_next(dry, {"data": {"message": stop}})["data"]["message"]
    assert "A dry run presses nothing" in said and "Already done" not in said
    assert routines.say_what_next(dry, {"data": {"message": "Task stopped"}}) is None
    assert routines.say_what_next(Ctx(), {"data": {"message": stop}}) is None
