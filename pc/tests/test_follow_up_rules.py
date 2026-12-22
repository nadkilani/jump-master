"""The follow-up rules of issues 9, 11 and 41 in C# (pc/features/GuideActRules.cs,
HandoffRules.cs, RoutineRules.cs): built for .NET 8 with the scripted cases in
pc/check/followup/Program.cs and run here. The texts the UI builds and the
worker requires (the step's task text, the carried items) are compared with
the worker's own rendering, so the two sides cannot drift."""
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from freefall_pc import hooks

hooks.load_features()

from freefall_pc.features import guide_act, handoff, routines  # noqa: E402

PC = Path(__file__).resolve().parents[1]
ROOT = PC.parent


def dotnet():
    found = os.environ.get("DOTNET") or shutil.which("dotnet")
    if not found and Path("/opt/dotnet/dotnet").exists():
        found = "/opt/dotnet/dotnet"
    return found


@pytest.fixture(scope="module")
def rules_output():
    exe = dotnet()
    if not exe:
        pytest.skip("no dotnet")
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    out = ROOT / ".tools" / "followup"
    build = subprocess.run([exe, "build", str(PC / "check" / "followup" / "followup.csproj"), "-v", "q",
                            "--artifacts-path", str(out)], capture_output=True, text=True, env=env, timeout=300)
    assert build.returncode == 0, build.stdout + build.stderr
    run = subprocess.run([exe, str(out / "bin" / "followup" / "debug" / "FollowUpRules.dll")],
                         capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
    assert run.returncode == 0, run.stdout + run.stderr
    return run.stdout


def test_rules_run(rules_output):
    assert "follow-up rules:" in rules_output and "checks passed" in rules_output, rules_output


def test_the_ui_and_the_worker_render_the_same_texts(rules_output):
    texts = [line[len("text: "):].replace("\\n", "\n") for line in rules_output.splitlines() if line.startswith("text: ")]
    step = dict(name='Say "hi" \\ now', role="checkbox", want="off")
    items = [{"label": "Title", "value": "Team lunch"}, {"label": "Date", "value": "18 December, 12:30"}]
    # The C# program writes a newline as \n to keep each text on one line; the step's text has none.
    assert texts[0] == guide_act.act_text(step)
    assert texts[1] == handoff.compose("Prepare a calendar draft", "notepad", items)


@pytest.mark.parametrize("sent,over,names", [
    ("notepad", {"app": "notepad"}, ["Weekly report"]),
    ("whole", {"whole": True}, ["Weekly report", "Mail Ana"]),
    ("hidden", {"whole": True}, ["Weekly report"]),
])
def test_the_routines_the_ui_sends_to_live_are_ones_the_worker_offers(rules_output, sent, over, names):
    [line] = [text for text in rules_output.splitlines() if text.startswith(f"live {sent}: ")]
    req = dict(over, mode="drive", live={}, live_routines=json.loads(line.split(": ", 1)[1]))
    routines.check_live(req["live_routines"], req)
    assert [name for name, _ in routines.for_live(req).values()] == names


def test_every_task_a_routine_would_run_is_one_the_brain_reads(rules_output):
    """The brain fills the blank itself from the task the UI sends, and refuses what it would not type."""
    from freefall.tasks.routines import Routine
    filled = {line[len("routine: "):] for line in rules_output.splitlines() if line.startswith("routine: search for ")}
    assert {"search for Ben in customers", "search for ben in customers", "search for Zo\u00eb in customers"} <= filled
    for request in filled:
        # The role the recorder takes. It records no typing into a Windows "field" yet.
        step = dict(action="type", role="AXSearchField", label="Search", word=3)
        assert Routine.read(dict(request=request, target="notepad", steps=[step])).request == request
