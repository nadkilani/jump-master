"""Leaving an open update table: Esc, Cancel and the close button (pc/features/UpdateEditor.cs).

The decisions are in UpdateLeaving.cs and run in test_interaction.py. The window needs Windows:
Check_UpdateLeaving drives it in the --check self-test. These source checks hold that the window
uses the decisions, and that what the app closes by itself is never a question."""
from pathlib import Path
import re

from test_hands_free import method, source

FEATURES = Path(__file__).resolve().parents[1] / "features"


def test_the_window_asks_and_a_cell_keeps_esc():
    editor = source(FEATURES / "UpdateEditor.cs")
    assert "Window.Closing+=(s,e)=>{if(HoldsClose(null))e.Cancel=true;};" in editor
    assert "UpdateLeaving.On(closed || leaving || owner.closing,saving,draft," in method(editor, "HoldsClose")
    keys = editor[editor.index("box.PreviewKeyDown+="):]
    assert "UpdateLeaving.EscEndsCell(" in keys[: keys.index("e.Handled=true;")]
    # The question opens after the close was refused, never inside it.
    assert "ShowDialog" not in method(editor, "HoldsClose") and "BeginInvoke" in method(editor, "HoldsClose")


def test_the_app_closes_and_locks_without_a_question():
    flow, live = source(FEATURES / "UpdateFlow.cs"), source(FEATURES / "LiveDraft.cs")
    # Exit asks first; once the app is closing, nothing does.
    assert "win.Closing+=(s,e)=>{if(updateEditor!=null && updateEditor.HoldsClose(win.Close))e.Cancel=true;};" in flow
    assert "closeWithApp=CloseNow;" in source(FEATURES / "UpdateEditor.cs")
    assert "updateEditor.CloseNow()" in method(flow, "ClearRecentUpdate")
    assert "liveDraftEditor.CloseNow()" in method(live, "CloseDraftEditor")
    assert not re.search(r"[eE]ditor\.Window\.Close\(\)", flow + live)
    # A lock runs InvalidateUpdateReview first: an open question ends and the draft stays.
    assert "updateEditor.KeepOpen()" in method(flow, "InvalidateUpdateReview")
    locked = live[live.index("SessionSwitchEventHandler switched"):]
    assert locked.index("InvalidateUpdateReview()") < locked.index("HideDraftEditor(true)")
