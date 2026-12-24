"""Parts of the app that need Windows, held by their source: each test is one fault that was found there."""
from pathlib import Path

from test_hands_free import source

FEATURES = Path(__file__).resolve().parents[1] / "features"


def test_a_drop_takes_the_cover_off_the_window():
    """The timer that hides "Drop it here" is stopped by the drop, so the drop hides it."""
    drop = source(FEATURES / "FileDrop.cs").partition("win.PreviewDrop+=")[2].partition("string[] files")[0]
    assert "dropGone.Stop();" in drop and "dropVeil.Visibility=Visibility.Collapsed;" in drop
