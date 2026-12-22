"""A spoken or typed correction to the last update while its editor is open.

The review needs Windows: Check_UpdateCorrectionWhileOpen (pc/features/UpdateCorrection.cs)
drives it in the --check self-test. This source check holds the way in from the task field,
where a second correction used to clear the words and change nothing."""
from pathlib import Path
import re

from test_hands_free import method, source

FEATURES = Path(__file__).resolve().parents[1] / "features"


def test_a_correction_with_the_editor_open_is_applied_or_kept():
    command = method(source(FEATURES / "UpdateCommand.cs"), "TryUpdateCommand")
    correct = command[command.index("if(intent==UpdateIntent.Correct){"):]
    opened = correct[: correct.index("OpenDesks()")]
    assert re.search(r"if\(!CorrectOpenUpdate\(text\) && !fromVoice\)Prompt\.Text=text;\s*return true;", opened)

    apply = method(source(FEATURES / "UpdateCorrection.cs"), "CorrectOpenUpdate")
    # Every way out without a change says why, unless the person cancelled or closed the editor.
    refusals = re.split(r"return false;", apply)[:-1]
    silent = [r for r in refusals if "editor.Say(" not in r.rsplit("if(", 1)[-1]]
    assert len(refusals) == 5 and len(silent) == 2, silent
    assert "ConfirmCorrection(" in silent[0] and "updateEditor!=editor" in silent[1]
    assert apply.index("ConfirmCorrection(") < apply.index("editor.Prefill(")
