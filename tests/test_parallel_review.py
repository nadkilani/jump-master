"""Exercise actual local file reads in both supported workflows."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from freefall import parallel_review as review
from freefall.workflow_scheduler import WorkerFailed

LEDGER = "account,entry,amount_cents\r\ntravel,air,10400\r\ntravel,refund,-400\r\nfood,lunch,500\r\nTOTAL,,10500\r\n"
SUMMARY = "account,amount_cents\r\nfood,500\r\ntravel,10000\r\nTOTAL,10500\r\n"


def pair(tmp_path, a, b, ext="txt"):
    left, right = (tmp_path / f"Draft {name}.{ext}" for name in ("one", "two"))
    left.write_bytes(a.encode())
    right.write_bytes(b.encode())
    return left, right


def encode(left, right, workflow="revisions"):
    return json.dumps({"version": 1, "workflow": workflow, "left": str(left), "right": str(right)}).encode()


def run_worker(data):
    return subprocess.run(
        [sys.executable, "-B", "-m", "freefall.parallel_review"], input=data + b"\n", capture_output=True, timeout=12
    )


def test_real_files_are_read_in_parallel_and_unchanged(tmp_path, monkeypatch):
    left, right = pair(tmp_path, "Notes\r\n£41\r\n", "Notes\r\n£42\r\n")
    original = [p.read_bytes() for p in (left, right)]
    threads = set()
    read = review._read

    def record(ctx):
        threads.add(threading.get_ident())
        return read(ctx)

    monkeypatch.setattr(review, "_read", record)
    summary, run = review.compare("revisions", left, right)
    assert len(threads) == 2 and run.met(("left", "right"))
    assert run.overlap_ms(("left", "right")) > 0
    assert "£41" in summary and "£42" in summary and "line 2" in summary
    assert [p.read_bytes() for p in (left, right)] == original
    assert set(tmp_path.iterdir()) == {left, right}


def test_worker_roundtrip_with_spaces_and_utf8(tmp_path):
    left, right = pair(tmp_path, "Notes\nReview", "Notes\nDécision")
    proc = run_worker(encode(left, right))
    assert proc.returncode == 0 and not proc.stderr
    result = json.loads(proc.stdout)
    assert result["version"] == 1 and result["ok"] and result["parallel"] and result["verified"]
    assert "Décision" in result["review"]
    assert str(tmp_path) not in result["review"]


def test_changed_input_after_comparison_is_withheld(tmp_path, monkeypatch):
    left, right = pair(tmp_path, "Monday", "Friday")
    original = review._compare

    def change(ctx):
        result = original(ctx)
        right.write_bytes(b"Sunday")
        return result

    monkeypatch.setattr(review, "_compare", change)
    with pytest.raises(WorkerFailed, match="changed"):
        review.request(encode(left, right))


def test_verifier_catches_bad_patch(tmp_path, monkeypatch):
    left, right = pair(tmp_path, "a\nb\n", "a\nc\n")
    monkeypatch.setattr(review.difflib.SequenceMatcher, "get_opcodes", lambda self: [])
    with pytest.raises(WorkerFailed):
        review.request(encode(left, right))


@pytest.mark.parametrize("after", ["end\n", "second\nend\n", "start\nstart\nend\n", "start\nend", "start\r\nend\r\n"])
def test_insert_remove_repeated_lines_and_endings(tmp_path, after):
    left, right = pair(tmp_path, "start\nend\n", after)
    result = review.request(encode(left, right))
    assert "changed section" in result["review"] and result["verified"]


def test_review_omits_unchanged_repeated_tail(tmp_path):
    tail = "in review\n" * 250
    left, right = pair(tmp_path, "Monday\n" + tail, "Friday\n" + tail)
    result = review.request(encode(left, right))
    assert result["verified"] and "Monday" in result["review"] and "Friday" in result["review"]
    assert "in review" not in result["review"]


def test_review_preserves_blank_lines_and_explains_ending_changes(tmp_path):
    left, right = pair(tmp_path, "A\r\n", "A\n\n")
    assert "(blank)" in review.request(encode(left, right))["review"]
    left, right = pair(tmp_path, "A\nB\n", "A\r\nB\r\n")
    assert "Line endings changed" in review.request(encode(left, right))["review"]
    left, right = pair(tmp_path, "A\n", "A\n\n\n")
    assert review.request(encode(left, right))["review"].count("(blank)") == 2


def test_display_distinguishes_blank_markers_and_trailing_spaces(tmp_path):
    lines = ["", "(blank)", '"(blank)"', "Heading", "Heading  ", "Heading\t", '"Heading  "']
    displays = []
    for line in lines:
        left, right = pair(tmp_path, "old\n", line + "\n")
        report = review.request(encode(left, right))["review"]
        displays.append(report.split("After · line 1\n")[1])
    assert len(set(displays)) == len(lines)
    assert displays[0] == "(blank)"
    assert displays[3] == "Heading"
    for i in (1, 2, 4, 5, 6):
        assert json.loads(displays[i]) == lines[i]


@pytest.mark.parametrize("separator", ["\u2028", "\u2029", "\u0085"])
def test_review_uses_editor_line_numbers(tmp_path, separator):
    prefix = f"one{separator}two\r\nthree\r"
    left, right = pair(tmp_path, prefix + "four", prefix + "changed")
    result = review.request(encode(left, right))
    assert "Before · line 3\nfour" in result["review"]
    assert "After · line 3\nchanged" in result["review"]


def test_valid_rows_may_add_up_to_more_than_14_digits(tmp_path):
    amount = 99_999_999_999_999
    ledger = f"account,entry,amount_cents\nA,x,{amount}\nB,y,{amount}\nTOTAL,,{2 * amount}\n"
    summary = f"account,amount_cents\nA,{amount}\nB,{amount}\nTOTAL,{2 * amount}\n"
    left, right = pair(tmp_path, ledger, summary, "csv")
    assert "1,999,999,999,999.98" in review.request(encode(left, right, "exports"))["review"]
    for bad in (ledger.replace(str(2 * amount), "0"), ledger.replace(str(amount), "0" + str(amount))):
        left.write_bytes(bad.encode())
        with pytest.raises(WorkerFailed, match="CSV"):
            review.request(encode(left, right, "exports"))


def test_ledger_and_summary_are_independent(tmp_path):
    left, right = pair(tmp_path, LEDGER, SUMMARY, "csv")
    result = review.request(encode(left, right, "exports"))
    assert "105.00" in result["review"] and "travel    100.00" in result["review"]
    assert "food    5.00" in result["review"]
    assert left.read_bytes() == LEDGER.encode() and right.read_bytes() == SUMMARY.encode()


@pytest.mark.parametrize(
    "bad",
    [
        SUMMARY.replace("food,500", "food,600").replace("travel,10000", "travel,9900"),
        SUMMARY.replace("10500", "0"),
        SUMMARY.replace("food", "travel"),
        SUMMARY.replace("500", "5e2"),
        SUMMARY.replace("account", "category"),
        SUMMARY.replace("food", "TOTAL"),
    ],
)
def test_mismatched_accounts_and_invalid_totals_never_return_a_review(tmp_path, bad):
    left, right = pair(tmp_path, LEDGER, bad, "csv")
    with pytest.raises(WorkerFailed):
        review.request(encode(left, right, "exports"))


def test_error_does_not_show_sensitive_input(tmp_path):
    left, right = pair(tmp_path, "private data\x00", "Friday")
    proc = run_worker(encode(left, right))
    assert proc.returncode != 0 and not proc.stderr
    result = json.loads(proc.stdout)
    assert not result["ok"] and "review" not in result and "private" not in result["error"]
    assert str(left) not in result["error"]


@pytest.mark.parametrize("data", [b"[]", b'{"version":1,"version":1}', b"{" * 2000, b"0" * (review.REQUEST_LIMIT + 1)])
def test_invalid_requests(data):
    with pytest.raises((ValueError, RecursionError)):
        review.request(data)


def test_refuse_duplicate_file_and_wrong_extension(tmp_path):
    left, right = pair(tmp_path, "old", "new")
    for args in [(left, left), (left, "relative.txt"), (left, right, "exports"), (left, right, "unknown")]:
        with pytest.raises(WorkerFailed):
            review.request(encode(*args))
    link = tmp_path / "linked.txt"
    os.link(left, link)
    with pytest.raises(WorkerFailed):
        review.request(encode(left, link))


@pytest.mark.parametrize("data", ["a" * (review.INPUT_LIMIT + 1), "\n" * (review.MAX_LINES + 1), "\u202e", "\x00", ""])
def test_reject_oversize_or_invalid_text(tmp_path, data):
    left, right = pair(tmp_path, "old", data)
    with pytest.raises(WorkerFailed):
        review.request(encode(left, right))


def on_windows(monkeypatch, folder, attributes, tag):
    """Report Windows attributes for folder and everything in it. The tag goes with a reparse point."""
    lstat = review.Path.lstat

    def fake(path):
        info = lstat(path)
        fields = {n: getattr(info, n) for n in ("st_mode", "st_dev", "st_ino", "st_size", "st_mtime_ns")}
        inside = path == folder or folder in path.parents
        return SimpleNamespace(**fields, st_file_attributes=attributes if inside else 0)

    monkeypatch.setattr(review.Path, "lstat", fake)
    monkeypatch.setattr(review, "_reparse_tag", lambda path: tag, raising=False)


@pytest.mark.parametrize("tag", [0x9000001A, 0x9000601A, 0x9000F01A])
def test_files_in_a_onedrive_folder_are_compared(tmp_path, monkeypatch, tag):
    left, right = pair(tmp_path, "Monday", "Friday")
    on_windows(monkeypatch, tmp_path, 0x400, tag)
    assert "Friday" in review.request(encode(left, right))["review"]


@pytest.mark.parametrize("tag", [0xA000000C, 0xA0000003, 0], ids=["symlink", "junction", "unreadable"])
def test_links_and_unreadable_tags_are_refused(tmp_path, monkeypatch, tag):
    left, right = pair(tmp_path, "Monday", "Friday")
    on_windows(monkeypatch, tmp_path, 0x400, tag)
    with pytest.raises(WorkerFailed, match="two different local files"):
        review.request(encode(left, right))


def test_a_symlink_is_refused(tmp_path):
    left, right = pair(tmp_path, "Monday", "Friday")
    link = tmp_path / "link.txt"
    link.symlink_to(right)
    with pytest.raises(WorkerFailed, match="two different local files"):
        review.request(encode(left, link))


@pytest.mark.parametrize("attributes", [0x400000, 0x1000, 0x400400])
def test_online_only_files_are_never_opened(tmp_path, monkeypatch, attributes):
    left, right = pair(tmp_path, "Monday", "Friday")
    on_windows(monkeypatch, tmp_path, attributes, 0x9000601A)
    monkeypatch.setattr(review.Path, "open", lambda *a: pytest.fail("opened an online-only file"))
    with pytest.raises(WorkerFailed, match="Always keep on this device"):
        review.request(encode(left, right))


@pytest.mark.parametrize("attributes, handle, want", [(0x400, 7, 0x9000601A), (0x20, 7, 0), (0x400, None, 0)])
def test_reparse_tag_comes_from_the_folder_entry(monkeypatch, attributes, handle, want):
    import ctypes

    def find(path, found):
        found._obj.dwFileAttributes, found._obj.dwReserved0 = attributes, 0x9000601A
        return handle

    closed = []
    kernel32 = SimpleNamespace(FindFirstFileW=find, FindClose=lambda h: closed.append(h))
    monkeypatch.setattr(ctypes, "WinDLL", lambda name: kernel32, raising=False)
    assert review._reparse_tag(review.Path("notes.txt")) == want
    assert closed == ([handle] if handle else [])


WINDOW = Path(__file__).resolve().parents[1] / "pc/features/ParallelReview.cs"


def test_the_format_the_window_shows_is_the_one_accepted(tmp_path):
    source = WINDOW.read_text(encoding="utf-8")
    note = "".join(re.findall(r'"([^"]*)"', re.search(r"ExportsFormat =([^;]*);", source)[1]))
    ledger, summary = re.findall(r"First line of the \w+: (\S+)\.", note)
    ledger_total, summary_total = re.findall(r"TOTAL,\S*\d", note)
    left, right = pair(
        tmp_path, f"{ledger}\nrent,june,1250\n{ledger_total}\n", f"{summary}\nrent,1250\n{summary_total}\n", "csv"
    )
    assert "12.50" in review.request(encode(left, right, "exports"))["review"]


def test_only_a_real_mismatch_gets_the_mismatch_advice():
    source = WINDOW.read_text(encoding="utf-8")
    condition = re.search(r"if \(workflow == ParallelReviewRunner\.WorkflowExports &&([^{]*)\{", source)[1]
    words = re.findall(r'Contains\("([^"]+)"\)', condition)
    assert [m for m in review.MESSAGES if any(w in m.lower() for w in words)] == [review.CONFLICT]
