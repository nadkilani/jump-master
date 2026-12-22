"""Updates and Watch a report read files kept in OneDrive (pc/features/UpdateInput.cs, workspace/FileHistory.cs).

Everything OneDrive syncs is a reparse point, so refusing those refuses the folder. The rules that
tell a link and an online-only file from it are in ParallelReviewWatcher.cs and run in
test_interaction.py. Both readers need Windows paths: Check_ParallelReviewRuntime tries them there
with a junction and an online-only file. This holds that both use the rules and none of their own."""
from pathlib import Path

import pytest

from test_hands_free import source

FEATURES = Path(__file__).resolve().parents[1] / "features"


@pytest.mark.parametrize("name", ["UpdateInput.cs", "workspace/FileHistory.cs"])
def test_a_reader_refuses_links_and_not_every_reparse_point(name):
    text = source(FEATURES / name)
    assert "FileAttributes.ReparsePoint" not in text and "FileAttributes.Offline" not in text
    assert "ParallelReviewFileStamp.IsLink(" in text and "ParallelReviewFileStamp.IsOnlineOnly(path)" in text


def test_an_online_only_file_is_never_opened_and_says_what_to_do():
    text = source(FEATURES / "UpdateInput.cs")
    assert text.index("IsOnlineOnly(path)") < text.index("new FileStream(")
    assert "catch(OnlineOnlyException e){\n            candidate=null;return e.Message;" in source(FEATURES / "ReportWatch.cs")


def test_a_file_whose_space_was_just_freed_is_refused_before_a_byte_is_read():
    text = source(FEATURES / "workspace/FileHistory.cs")
    opened = text[text.index("public static string Identity("):]
    assert "IsOnlineOnly(info.Attributes)" in opened[: opened.index("return String.Format(")]
