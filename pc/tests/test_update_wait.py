"""A button for an update that cannot start now says why (pc/features/UpdateWait.cs).

The words run in test_interaction.py and Check_UpdateWait presses the buttons in the --check
self-test on Windows. This holds that no button returns on a busy app without them."""
from pathlib import Path

import pytest

from test_hands_free import method, source

FEATURES = Path(__file__).resolve().parents[1] / "features"


@pytest.mark.parametrize("name, handler", [
    ("UpdateFlow.cs", "ShowUpdateSources"), ("UpdateFlow.cs", "PickUpdateFile"), ("UpdateFlow.cs", "CreateDeskUpdate"),
    ("UpdateFlow.cs", "ReviseLastUpdate"), ("UpdateCombine.cs", "CombineWithDesks"), ("UpdatePaste.cs", "OpenUpdatePaste"),
    ("UpdateEditor.cs", "PickUpdateToEdit"),
])
def test_a_blocked_button_says_why(name, handler):
    body = method(source(FEATURES / name), handler)
    first = body[: body.index("UpdateMustWait()")]
    assert "savingUpdate" not in first and "UpdateReviewAllowed" not in first and "reviewing" not in first


def test_save_and_notes_say_why():
    save = method(source(FEATURES / "UpdateEditor.cs"), "SaveAsync")
    assert "if(wait!=null){status.Text=wait;return null;}" in save[: save.index("saving=true;")]
    notes = method(source(FEATURES / "UpdateNotes.cs"), "OpenNotesDraft")
    assert "string wait=NotesDraftWait();\n        if(wait!=null){DeskSay(wait);return;}" in notes
    assert "Finish the current task" not in source(FEATURES / "UpdateNotes.cs")
