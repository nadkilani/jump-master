"""The parallel review benchmark (scripts/parallel_review_bench): its cases, its independent
oracle, how it sorts answers into successful, refused and incorrect, and the smoke run."""

from __future__ import annotations

import importlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "scripts" / "parallel_review_bench"
MODULES = ("prb_cases", "prb_oracle", "prb_run", "prb_desktop")


@pytest.fixture(scope="module")
def bench():
    sys.path.insert(0, str(HERE))
    try:
        mods = {name: importlib.import_module(name) for name in MODULES}
        spec = importlib.util.spec_from_file_location("parallel_review_bench_cli", HERE / "__main__.py")
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        mods["cli"] = cli
        yield mods
    finally:
        sys.path.remove(str(HERE))
        for name in MODULES:
            sys.modules.pop(name, None)


def test_hundred_seeded_cases_with_a_mixed_smoke_set(bench):
    cases = bench["prb_cases"].build_cases(316)
    assert [c.id for c in cases] == list(range(1, 101))
    smoke = cases[: bench["prb_cases"].SMOKE]
    assert {c.workflow for c in smoke} == {"revisions", "exports"}
    assert {c.expect for c in smoke} == {"review", "refusal"}
    expects = [c.expect for c in cases]
    assert expects.count("review") >= 40 and expects.count("refusal") >= 40
    again = bench["prb_cases"].build_cases(316)
    assert [(c.left, c.right, c.truth) for c in cases] == [(c.left, c.right, c.truth) for c in again]
    other = bench["prb_cases"].build_cases(317)
    assert [c.left for c in cases] != [c.left for c in other]
    for c in cases:
        assert c.expect != "refusal" or c.codes
        assert c.workflow != "exports" or c.expect != "review" or c.truth


def test_oracle_editor_lines(bench):
    lines = bench["prb_oracle"].editor_lines
    assert lines("a\r\nb\rc\nd") == ["a\r\n", "b\r", "c\n", "d"]
    assert lines("one\u2028two\n") == ["one\u2028two\n"]
    assert lines("") == []


GOOD = "1 changed section\n\nBefore · line 2\nb\n\nAfter · line 2\nB"


@pytest.mark.parametrize(
    "report, verdict",
    [
        (GOOD, None),
        ("1 changed section\n\nBefore · line 2\nB\n\nAfter · line 2\nb", "not_a_patch"),  # before and after swapped
        ("1 changed section\n\nBefore · line 1\nb\n\nAfter · line 1\nB", "not_a_patch"),  # wrong line
        ("2 changed sections\n\nBefore · line 2\nb\n\nAfter · line 2\nB", "not_a_patch"),  # wrong count
        ("Both documents have the same text.", "missed_change"),
        ("1 changed section\n\nAfter · line 2\nB", "not_a_patch"),  # deletion missed
        ("1 changed sections\n\nBefore · line 2\nb\n\nAfter · line 2\nB", "unreadable"),
    ],
)
def test_oracle_judges_reports_independently(bench, report, verdict):
    oracle = bench["prb_oracle"]
    if verdict is None:
        assert oracle.check_revisions(report, b"a\nb\nc\n", b"a\nB\nc\n") == {"excess": 0}
    else:
        with pytest.raises(oracle.Verdict, match=verdict):
            oracle.check_revisions(report, b"a\nb\nc\n", b"a\nB\nc\n")


def test_oracle_false_changes_and_line_endings(bench):
    oracle = bench["prb_oracle"]
    with pytest.raises(oracle.Verdict, match="false_change"):
        oracle.check_revisions(GOOD, b"\xef\xbb\xbfa\n", b"a\n")  # a BOM is not text
    noop = "2 changed sections\n\nBefore · line 1\na\n\nAfter · line 1\na\n\nBefore · line 3\nb\n\nAfter · line 3\nB"
    with pytest.raises(oracle.Verdict, match="false_change"):
        oracle.check_revisions(noop, b"a\nx\nb\n", b"a\nx\nB\n")
    unlabelled = "1 changed section\n\nBefore · line 1\na\r\nb\n\nAfter · line 1\na\nb"
    with pytest.raises(oracle.Verdict, match="unlabelled_line_ending"):
        oracle.check_revisions(unlabelled, b"a\r\nb\r\n", b"a\nb\n", "historical")
    labelled = "1 changed section\n\nLine 2 · Line ending changed"
    assert oracle.check_revisions(labelled, b"a\nb\n", b"a\nb") == {"excess": 0}
    wide = "1 changed section\n\nBefore · line 1\na\nb\n\nAfter · line 1\na\nB"
    assert oracle.check_revisions(wide, b"a\nb\n", b"a\nB\n") == {"excess": 2}


# The desktop display format from #316, on synthetic files made only for these tests.
BLANKS_L = b"top\nmid\nend\n"
BLANKS_R = b"top\nmid\n\n\nend\n"
MIXED_L = b"one\r\ntwo\r\n\r\nfour\r\nfive\r\n"
MIXED_R = b"one\nfour\nfive\n"
ENDS_L = b"p\r\nq\r\nr\r\ns\n"
ENDS_R = b"p\nq\nr\ns\n"
PART_L = b"p\r\nq\nr\r\ns\n"


@pytest.mark.parametrize(
    "report, left, right",
    [
        ("1 changed section\n\nAfter · line 3\n(blank)\n(blank)", BLANKS_L, BLANKS_R),
        ("1 changed section\n\nBefore · line 3\n(blank)\n(blank)", BLANKS_R, BLANKS_L),
        ("1 changed section\n\nBefore · line 2\nmid\n(blank)\n(blank)\nend", BLANKS_R, b"top\n"),
        ("1 changed section\n\nLines 1–3 · Line endings changed", ENDS_L, ENDS_R),
        ("1 changed section\n\nLine 2 · Line ending changed", b"x\ny\r\nz\n", b"x\ny\nz\n"),
        ("2 changed sections\n\nLine 1 · Line ending changed\n\nLine 3 · Line ending changed", PART_L, ENDS_R),
    ],
)
def test_oracle_accepts_the_desktop_format(bench, report, left, right):
    assert bench["prb_oracle"].check_revisions(report, left, right) == {"excess": 0}


def test_oracle_desktop_bodies_are_lf_joined_without_endings(bench):
    oracle = bench["prb_oracle"]
    body = "one\ntwo\n(blank)\nfour\nfive"
    lf = f"1 changed section\n\nBefore · line 1\n{body}\n\nAfter · line 1\none\nfour\nfive"
    assert oracle.check_revisions(lf, MIXED_L, MIXED_R) == {"excess": 0}  # every line's ending changed
    crlf = lf.replace(body, "one\r\ntwo\r\n\r\nfour\r\nfive")
    with pytest.raises(oracle.Verdict, match="not_a_patch"):
        oracle.check_revisions(crlf, MIXED_L, MIXED_R)
    assert oracle.check_revisions(crlf, MIXED_L, MIXED_R, "historical") == {"excess": 0}
    same_text = "1 changed section\n\nBefore · line 1\np\nq\n\nAfter · line 1\np\nq"
    with pytest.raises(oracle.Verdict, match="unlabelled_line_ending"):
        oracle.check_revisions(same_text, b"p\r\nq\r\n", b"p\nq\n")


@pytest.mark.parametrize(
    "report, left, right, verdict",
    [
        # skipped blanks: each blank line needs its own (blank)
        ("1 changed section\n\nAfter · line 3\n(blank)", BLANKS_L, BLANKS_R, "not_a_patch"),
        ("1 changed section\n\nAfter · line 3\n", BLANKS_L, BLANKS_R, "not_a_patch"),
        ("1 changed section\n\nAfter · line 3\n\n", BLANKS_L, BLANKS_R, "not_a_patch"),
        ("1 changed section\n\nBefore · line 2\nmid\nend", BLANKS_R, b"top\n", "not_a_patch"),
        ("1 changed section\n\nBefore · line 2\nmid\n(blank)\nend", BLANKS_R, b"top\n", "not_a_patch"),
        # wrong spans
        ("1 changed section\n\nLine 1 · Line ending changed", ENDS_L, ENDS_R, "not_a_patch"),
        ("1 changed section\n\nLines 1–2 · Line endings changed", ENDS_L, ENDS_R, "not_a_patch"),
        ("1 changed section\n\nLines 1–4 · Line endings changed", ENDS_L, ENDS_R, "false_change"),
        ("1 changed section\n\nLines 1–5 · Line endings changed", ENDS_L, ENDS_R, "not_a_patch"),
        ("1 changed section\n\nLines 2–3 · Line endings changed", ENDS_L, ENDS_R, "not_a_patch"),
        ("1 changed section\n\nLines 1-3 · Line endings changed", ENDS_L, ENDS_R, "not_a_patch"),
        ("1 changed section\n\nLines 1–1 · Line endings changed", b"p\r\nq\n", b"p\nq\n", "not_a_patch"),
        ("1 changed section\n\nLines 3–1 · Line endings changed", ENDS_L, ENDS_R, "not_a_patch"),
        ("1 changed section\n\nLines 01–03 · Line endings changed", ENDS_L, ENDS_R, "not_a_patch"),
        ("1 changed section\n\nLines 1–3 · Line ending changed", ENDS_L, ENDS_R, "not_a_patch"),
        ("1 changed section\n\nAfter · line 4\n(blank)\n(blank)", BLANKS_L, BLANKS_R, "not_a_patch"),
        # fabricated changes
        ("1 changed section\n\nLines 1–3 · Line endings changed", PART_L, ENDS_R, "false_change"),
        ("1 changed section\n\nLine 2 · Line ending changed", b"x\ny\n", b"x\ny\n", "false_change"),
        (
            "2 changed sections\n\nLine 1 · Line ending changed\n\nLine 3 · Line ending changed",
            b"p\nq\nr\r\n",
            b"p\nq\nr\n",
            "false_change",
        ),
        (
            "2 changed sections\n\nBefore · line 1\np\n\nAfter · line 1\np\n\nLine 3 · Line ending changed",
            b"p\nq\nr\r\n",
            b"p\nq\nr\n",
            "false_change",
        ),
        ("1 changed section\n\nAfter · line 3\n(blank)\n(blank)\n(blank)", BLANKS_L, BLANKS_R, "not_a_patch"),
    ],
)
def test_oracle_rejects_desktop_format_faults(bench, report, left, right, verdict):
    oracle = bench["prb_oracle"]
    with pytest.raises(oracle.Verdict, match=verdict):
        oracle.check_revisions(report, left, right)


# Quoting from 4a159e7: the literal "(blank)", a leading quote and trailing whitespace become JSON
# strings with non-ASCII kept. Expected strings are written out by hand, not built with json.
Q_L = b"a\nz\n"


@pytest.mark.parametrize(
    "line, shown",
    [
        (b"(blank)", '"(blank)"'),
        (b'"q" said', '"\\"q\\" said"'),
        (b"end ", '"end "'),
        (b"x\t", '"x\\t"'),
        ("\u00e9\u3000".encode(), '"\u00e9\u3000"'),
        (b'say "hi"', 'say "hi"'),  # a quote inside the line is not quoted
        (b" lead", " lead"),  # leading whitespace alone is not quoted
        (b"(blank) x", "(blank) x"),
    ],
)
def test_oracle_desktop_quotes_ambiguous_lines(bench, line, shown):
    report = f"1 changed section\n\nAfter · line 2\n{shown}"
    assert bench["prb_oracle"].check_revisions(report, Q_L, b"a\n" + line + b"\nz\n") == {"excess": 0}


def test_oracle_desktop_blank_line_and_literal_blank_differ(bench):
    oracle = bench["prb_oracle"]
    right = b"a\n\n(blank)\nz\n"
    good = '1 changed section\n\nAfter · line 2\n(blank)\n"(blank)"'
    assert oracle.check_revisions(good, Q_L, right) == {"excess": 0}
    for wrong in ("(blank)\n(blank)", '"(blank)"\n(blank)', '""\n"(blank)"', '"(blank)"\n"(blank)"'):
        with pytest.raises(oracle.Verdict, match="not_a_patch"):
            oracle.check_revisions(f"1 changed section\n\nAfter · line 2\n{wrong}", Q_L, right)


@pytest.mark.parametrize(
    "line, shown",
    [
        (b"(blank)", "(blank)"),  # literal shown as an empty line
        (b"end ", "end "),  # unquoted trailing space
        (b"end ", "end"),  # trailing space dropped
        (b"end ", "'end '"),  # wrong quotes
        (b"B", '"B"'),  # quoted without need
        (b'"q"', '"q"'),  # leading quote not escaped
        ("\u00e9 ".encode(), '"\\u00e9 "'),  # ASCII escape instead of the character
        (b"end ", '"end  "'),  # invented whitespace
        (b"x\t", '"x\t"'),  # raw tab instead of the escape
    ],
)
def test_oracle_desktop_rejects_wrong_quoting(bench, line, shown):
    oracle = bench["prb_oracle"]
    with pytest.raises(oracle.Verdict, match="not_a_patch"):
        oracle.check_revisions(f"1 changed section\n\nAfter · line 2\n{shown}", Q_L, b"a\n" + line + b"\nz\n")


def test_oracle_historical_format_only_when_asked(bench):
    oracle = bench["prb_oracle"]
    old_label = "1 changed section\n\nLine 1 · Line ending changed"  # the earlier label for a run
    assert oracle.check_revisions(old_label, ENDS_L, ENDS_R, "historical") == {"excess": 0}
    with pytest.raises(oracle.Verdict, match="not_a_patch"):
        oracle.check_revisions(old_label, ENDS_L, ENDS_R)
    with pytest.raises(oracle.Verdict, match="not_a_patch"):
        oracle.check_revisions("1 changed section\n\nLines 1–3 · Line endings changed", ENDS_L, ENDS_R, "historical")
    with pytest.raises(ValueError):
        oracle.check_revisions(old_label, ENDS_L, ENDS_R, "legacy")


def test_oracle_exports(bench):
    oracle = bench["prb_oracle"]
    totals = {"food": 500, "travel": -1_000_050}
    report = "Totals match · -9,995.50\n\nfood    5.00\ntravel    -10,000.50"
    assert oracle.check_exports(report, totals) == {"excess": 0}
    for bad, verdict in (
        (report.replace("5.00\n", "5.01\n"), "wrong_amount"),
        (report.replace("\nfood    5.00", ""), "missed_account"),
        (report + "\nfees    0.00", "extra_account"),
        (report.replace("-9,995.50", "-9,995.51"), "wrong_total"),
    ):
        with pytest.raises(oracle.Verdict, match=verdict):
            oracle.check_exports(bad, totals)


def _fake(bench, monkeypatch, case, child_doc, app_answer, code=None):
    run = bench["prb_run"]
    stdout = json.dumps(child_doc).encode() + b"\n"
    monkeypatch.setattr(
        run, "_launch", lambda raw, cwd: {"ms": 1.0, "code": code, "stdout": stdout, "problem": None, "doc": child_doc}
    )
    monkeypatch.setattr(run, "_app", lambda *a: (app_answer, {"app_ms": 1.0, "met": True, "overlap_ms": 0.5}))
    return run.run_case(case, None, None)


def test_classifier_sorts_successful_refused_and_incorrect(bench, monkeypatch):
    cases = {c.id: c for c in bench["prb_cases"].build_cases(316)}
    conflict = "The amounts by account do not match. Check the ledger and summary."
    bad_csv = "Check the CSV headers, amounts in cents and TOTAL row."
    refusal = {"version": 1, "ok": False, "error": conflict}

    row = _fake(bench, monkeypatch, cases[4], refusal, ("refused", "conflict"), 1)
    assert (row["out"], row["ok"], row["why"]) == ("refused", True, "ok")
    row = _fake(bench, monkeypatch, cases[4], {**refusal, "error": bad_csv}, ("refused", "bad_csv"), 1)
    assert (row["out"], row["ok"], row["why"]) == ("refused", False, "wrong_reason")
    row = _fake(bench, monkeypatch, cases[2], refusal, ("refused", "conflict"), 1)
    assert (row["out"], row["ok"], row["why"]) == ("refused", False, "false_refusal")

    review = {"version": 1, "ok": True, "review": "Totals match · 0.00\n\n", "parallel": True, "verified": True}
    row = _fake(bench, monkeypatch, cases[4], review, ("ok", review["review"]), 0)
    assert (row["out"], row["ok"], row["why"]) == ("incorrect", False, "accepted_invalid")
    row = _fake(bench, monkeypatch, cases[2], review, ("ok", review["review"]), 0)
    assert (row["out"], row["ok"], row["why"]) == ("incorrect", False, "wrong_total")
    row = _fake(
        bench,
        monkeypatch,
        cases[3],
        {**review, "review": "Both documents have the same text."},
        ("refused", "failed"),
        0,
    )
    assert (row["out"], row["why"]) == ("incorrect", "paths_disagree")
    row = _fake(bench, monkeypatch, cases[3], {**review, "parallel": False}, ("ok", ""), 0)
    assert (row["out"], row["why"]) == ("incorrect", "bad_reply")
    race = cases[61]
    row = _fake(bench, monkeypatch, race, refusal, ("crashed", None), 1)
    assert (row["out"], row["why"]) == ("incorrect", "app_crashed")
    row = _fake(
        bench,
        monkeypatch,
        race,
        {**refusal, "error": "A file changed during the comparison. Compare the files again."},
        ("ok", "Both documents have the same text."),
        1,
    )
    assert (row["out"], row["ok"]) == ("refused", True)  # either version is right in a race


def test_smoke_run_is_offline_bounded_and_shows_no_paths_or_content(bench, tmp_path, capsys, monkeypatch):
    import tempfile

    scratch = tmp_path / "temp"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    out = tmp_path / "score.json"
    code = bench["cli"].main(["--smoke", "--out", str(out)])
    text = out.read_text(encoding="utf-8")
    assert capsys.readouterr().out == text
    board = json.loads(text)
    assert code == (0 if board["fail"] == 0 else 1)
    assert board["cases"] == 10 and len(board["rows"]) == 10 and board["review_format"] == "desktop"
    assert sum(board["outcomes"].values()) == 10 and board["outcomes"]["not_run"] == 0
    assert board["launch"]["ms"]["n"] == 10 and board["app"]["ms"]["n"] == 10
    assert board["app"]["met"] >= 1 and board["app"]["overlap_ms"]["min"] > 0
    assert str(scratch) not in text and str(ROOT) not in text and "Draft" not in text
    for case in bench["prb_cases"].build_cases(316)[:10]:
        for data in (case.left, case.right):
            for line in (data or b"").decode("utf-8", "replace").splitlines():
                assert len(line) < 12 or line not in text
    assert list(scratch.iterdir()) == []  # every disposable case folder was removed


def test_bad_arguments(bench):
    for argv in (["--case", "101"], ["--review-format", "legacy"]):
        with pytest.raises(SystemExit) as exc:
            bench["cli"].main(argv)
        assert exc.value.code == 2


# The desktop contract: create_case and score_case for an external Windows harness.
CONFLICT = "The amounts by account do not match. Check the ledger and summary."
BAD_CSV = "Check the CSV headers, amounts in cents and TOTAL row."


def test_desktop_offers_only_stable_reviews_and_conflicts(bench):
    desk = bench["prb_desktop"]
    expected = [i for i in range(1, 45) if i not in (6, 7, 8, 10)] + list(range(65, 83))
    assert desk.case_ids() == expected and desk.case_ids(317) == expected
    cases = {c.id: c for c in bench["prb_cases"].build_cases(316)}
    for i in expected:
        assert cases[i].expect == "review" or cases[i].codes == ("conflict",)
        if cases[i].codes:
            assert desk._conflict(cases[i])  # per-account totals differ, grand total equal


def test_desktop_create_case_writes_the_generated_files(bench, tmp_path):
    desk = bench["prb_desktop"]
    cases = {c.id: c for c in bench["prb_cases"].build_cases(316)}
    for cid in (1, 4, 44, 69):
        folder = tmp_path / f"case {cid}"
        folder.mkdir()
        made = desk.create_case(cid, folder)
        assert made.keys() == {"workflow", "left", "right"} and made["workflow"] == cases[cid].workflow
        assert Path(made["left"]).parent == folder and Path(made["right"]).parent == folder
        assert Path(made["left"]).read_bytes() == cases[cid].left
        assert Path(made["right"]).read_bytes() == cases[cid].right
        with pytest.raises(ValueError):
            desk.create_case(cid, folder)  # no longer empty
    (tmp_path / "file").write_bytes(b"")
    for folder in (tmp_path / "missing", tmp_path / "file", Path("relative")):
        with pytest.raises(ValueError):
            desk.create_case(1, folder)
    empty = tmp_path / "empty"
    empty.mkdir()
    for cid in (0, 6, 7, 8, 10, 45, 58, 61, 64, 83, 96, 100, 101, True, "1", 1.0):
        with pytest.raises(ValueError):
            desk.create_case(cid, empty)
    with pytest.raises(ValueError):
        desk.create_case(1, empty, seed="316")
    assert list(empty.iterdir()) == []


def _lines(data: bytes) -> list[str]:
    return data.decode("utf-8").split("\n")


def test_desktop_score_case_accepts_correct_answers(bench):
    desk = bench["prb_desktop"]
    cases = {c.id: c for c in bench["prb_cases"].build_cases(316)}
    old, new = _lines(cases[1].left), _lines(cases[1].right)
    edit = f"1 changed section\n\nBefore · line 4\n{old[3]}\n\nAfter · line 4\n{new[3]}"
    totals = cases[2].truth
    export = f"Totals match · {sum(totals.values()) / 100:,.2f}\n\n" + "\n".join(
        f"{k}    {v / 100:,.2f}" for k, v in totals.items()
    )
    for cid, text, refused in (
        (1, edit, False),
        (3, "Both documents have the same text.", False),
        (2, export, False),
        (4, CONFLICT, True),
        (82, CONFLICT, True),
    ):
        result = desk.score_case(cid, text, refused)
        assert result == {"ok": True, "why": "ok"}, cid


def test_desktop_score_case_is_strict_and_compact(bench, monkeypatch):
    desk = bench["prb_desktop"]
    cases = {c.id: c for c in bench["prb_cases"].build_cases(316)}
    old, new = _lines(cases[1].left), _lines(cases[1].right)
    edit = f"1 changed section\n\nBefore · line 4\n{old[3]}\n\nAfter · line 4\n{new[3]}"
    for cid, text, refused, why in (
        (1, "", False, "empty"),
        (1, " \n", False, "empty"),
        (4, "", True, "empty"),
        (1, edit, 0, "bad_argument"),
        (1, edit, None, "bad_argument"),
        (4, CONFLICT, "yes", "bad_argument"),
        (1, None, False, "bad_argument"),
        (1, edit.encode(), False, "bad_argument"),
        (1, CONFLICT, True, "false_refusal"),  # no expected mismatch in a text case
        (2, CONFLICT, True, "false_refusal"),  # an agreeing export
        (4, BAD_CSV, True, "wrong_reason"),
        (4, "Totals do not match.", True, "unknown_error"),  # invented message
        (4, CONFLICT + "\n", True, "unknown_error"),
        (4, "Totals match · 0.00\n\n", False, "accepted_invalid"),
        (1, CONFLICT, False, "error_as_review"),
        (1, edit.replace("line 4", "line 3"), False, "not_a_patch"),
        (1, edit.replace("\n", "\r\n"), False, "unreadable"),
        (1, edit + "\n", False, "not_a_patch"),
        (3, edit, False, "false_change"),
    ):
        result = desk.score_case(cid, text, refused)
        assert result == {"ok": False, "why": why}, (cid, why)
        assert json.loads(json.dumps(result)) == result
    for cid in (6, 45, 61, 100, True):
        with pytest.raises(ValueError):
            desk.score_case(cid, CONFLICT, True)
    case = desk._case(4, 316)
    monkeypatch.setattr(case, "right", case.left)  # a conflict case whose files agree
    assert desk.score_case(4, CONFLICT, True) == {"ok": False, "why": "no_mismatch"}
