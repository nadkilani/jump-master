"""The 100 seeded cases. Every input is synthetic and every expected answer is known by construction.

A case never reads an existing file. `materialize` writes its inputs into a fresh directory the
runner owns and deletes afterwards. Content comes from `random.Random(f"{seed}:{case_id}")`, so a
seed and a case id rebuild the same bytes on any platform.
"""

from __future__ import annotations

import json
import os
import random
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

SMOKE = 10
WORDS = (
    "amber birch cedar delta ember fjord grove harbor iris juniper kestrel lumen meadow nectar opal prairie "
    "quartz river sable tundra"
).split()
ACCOUNTS = (
    "travel food rent payroll fees software hardware postage insurance training legal "
    "marketing utilities cleaning repairs"
).split()

# Codes for the worker's fixed messages. Copied from the worker's user-facing contract on purpose:
# a renamed message shows up here as an unknown code instead of passing silently.
CODES = {
    "Choose two different local files of the expected type.": "invalid",
    "A file changed during the comparison. Compare the files again.": "changed",
    "Choose smaller files. Each file can have up to 3,000 lines and 256 KB.": "too_big",
    "Choose plain UTF-8 files.": "bad_text",
    "Check the CSV headers, amounts in cents and TOTAL row.": "bad_csv",
    "The amounts by account do not match. Check the ledger and summary.": "conflict",
    "Could not verify this comparison. Check the files and try again.": "failed",
}


@dataclass
class Case:
    id: int
    workflow: str  # "revisions", "exports", or what the request names
    cat: str  # short category, never file content
    expect: str  # "review", "refusal" or "either" (a race: refusal, or a review of one consistent version)
    left: bytes | None = None
    right: bytes | None = None
    codes: tuple[str, ...] = ()  # refusal codes that count as correct
    truth: object = None  # revisions: None (the files are the truth); exports: {account: cents}
    left_kind: str = "file"
    right_kind: str = "file"
    left_ext: str | None = None
    right_ext: str | None = None
    request: Callable[[str, str], bytes] | None = None
    stale: bytes | None = None  # replaces the right file after selection, before the request
    race: tuple[bytes, bytes] | None = None  # right file is rewritten in place between these during the run
    note: str = ""
    extra: dict = field(default_factory=dict)


# ---- text helpers -------------------------------------------------------------------------------


def _line(rng: random.Random) -> str:
    return " ".join(rng.choice(WORDS) for _ in range(rng.randint(2, 6)))


def _doc(rng: random.Random, n: int) -> list[str]:
    return [_line(rng) for _ in range(n)]


def _text(lines: list[str], eol: str = "\n", final: bool = True) -> bytes:
    body = eol.join(lines) + (eol if final and lines else "")
    return body.encode("utf-8")


def _edit(rng: random.Random, line: str, tag: str) -> str:
    return f"{line} {tag}{rng.randint(10, 99)}"


# ---- CSV helpers --------------------------------------------------------------------------------


def _field(value: str) -> str:
    if any(c in value for c in ',"\r\n'):
        return '"' + value.replace('"', '""') + '"'
    return value


def _csv(rows: list[list[str]], eol: str = "\r\n") -> bytes:
    return (eol.join(",".join(_field(v) for v in row) for row in rows) + eol).encode("utf-8")


def _ledger_rows(rng: random.Random, names: list[str], zero: str | None = None) -> tuple[list[list[str]], dict]:
    rows, totals = [], {}
    for name in names:
        for k in range(rng.randint(1, 3)):
            amount = rng.randint(-50_000, 900_000)
            rows.append([name, f"entry {k + 1}", str(amount)])
            totals[name] = totals.get(name, 0) + amount
    if zero:
        rows += [[zero, "charge", "12500"], [zero, "refund", "-12500"]]
        totals[zero] = 0
    rng.shuffle(rows)
    return rows, totals


def _ledger(rows: list[list[str]], total: int, eol: str = "\r\n", total_entry: str = "") -> bytes:
    return _csv([["account", "entry", "amount_cents"], *rows, ["TOTAL", total_entry, str(total)]], eol)


def _summary(totals: dict, rng: random.Random, eol: str = "\r\n", grand: int | None = None) -> bytes:
    items = list(totals.items())
    rng.shuffle(items)
    rows = [[name, str(value)] for name, value in items]
    return _csv(
        [["account", "amount_cents"], *rows, ["TOTAL", str(sum(totals.values()) if grand is None else grand)]], eol
    )


def _export_pair(rng: random.Random, n: int = 4, names: list[str] | None = None, eol: str = "\r\n", zero=None):
    names = names or rng.sample(ACCOUNTS, n)
    rows, totals = _ledger_rows(rng, names, zero)
    return rows, totals, _ledger(rows, sum(totals.values()), eol)


# ---- request builders ---------------------------------------------------------------------------


def v1(workflow: str) -> Callable[[str, str], bytes]:
    def build(left: str, right: str) -> bytes:
        return json.dumps({"version": 1, "workflow": workflow, "left": left, "right": right}).encode("utf-8")

    return build


def _raw(template: str) -> Callable[[str, str], bytes]:
    def build(left: str, right: str) -> bytes:
        return template.replace("@L", json.dumps(left)).replace("@R", json.dumps(right)).encode("utf-8")

    return build


# ---- the cases ----------------------------------------------------------------------------------


def _rev(cid, cat, left, right, note, **kw) -> Case:
    return Case(cid, "revisions", cat, kw.pop("expect", "review"), left, right, note=note, **kw)


def _exp(cid, cat, left, right, note, **kw) -> Case:
    return Case(cid, "exports", cat, kw.pop("expect", "review"), left, right, note=note, **kw)


def _refuse(builder, cid, cat, left, right, codes, note, **kw) -> Case:
    return builder(cid, cat, left, right, note, expect="refusal", codes=codes, **kw)


def _same_total_mismatch(rng: random.Random, variant: str):
    names = rng.sample(ACCOUNTS, 4)
    rows, totals, ledger = _export_pair(rng, names=names)
    bad = dict(totals)
    a, b, c = names[:3]
    if variant == "swap":
        if bad[a] == bad[b]:
            bad[a] += 1
            bad[b] -= 1
        bad[a], bad[b] = bad[b], bad[a]
    elif variant == "one_cent":
        bad[a] += 1
        bad[b] -= 1
    elif variant == "rotate":
        bad[a], bad[b], bad[c] = bad[b] + 7, bad[c], bad[a] - 7
    elif variant == "case":
        bad[a.capitalize()] = bad.pop(a)
    elif variant == "merged":
        bad[b] += bad.pop(a)
    elif variant == "split":
        bad[a] -= 100_00
        bad["sundry"] = 100_00
    return ledger, _summary(bad, rng)


def build_cases(seed: int) -> list[Case]:
    """All 100 cases in id order. The first SMOKE are the smoke set."""
    cases: list[Case] = []

    def rng(cid: int) -> random.Random:
        return random.Random(f"{seed}:{cid}")

    def add(case: Case) -> None:
        assert case.id == len(cases) + 1, case.id
        cases.append(case)

    # 1-10: smoke. Both workflows, valid and invalid.
    r = rng(1)
    d = _doc(r, 8)
    e = d.copy()
    e[3] = _edit(r, e[3], "rev")
    add(_rev(1, "edit_one_line", _text(d), _text(e), "one line edited in the middle"))
    r = rng(2)
    rows, totals, ledger = _export_pair(r)
    add(_exp(2, "valid_export", ledger, _summary(totals, r), "ledger and summary agree", truth=totals))
    r = rng(3)
    d = _doc(r, 6)
    add(_rev(3, "identical", _text(d), _text(d), "identical text in two files"))
    r = rng(4)
    add(
        _refuse(
            _exp,
            4,
            "same_total_swap",
            *_same_total_mismatch(r, "swap"),
            ("conflict",),
            "two account totals swapped, grand total unchanged",
        )
    )
    r = rng(5)
    d = _doc(r, 5)
    add(_rev(5, "final_eol_removed", _text(d), _text(d, final=False), "final newline removed"))
    r = rng(6)
    d = _doc(r, 4)
    add(
        _refuse(
            _rev, 6, "invalid_utf8", _text(d), _text(d)[:-3] + b"\xff\xfe\n", ("bad_text",), "right file is not UTF-8"
        )
    )
    r = rng(7)
    d = _doc(r, 4)
    add(
        _refuse(
            _rev,
            7,
            "missing_right",
            _text(d),
            None,
            ("failed", "invalid"),
            "right file does not exist",
            right_kind="missing",
        )
    )
    r = rng(8)
    rows, totals, ledger = _export_pair(r)
    add(
        _refuse(
            _exp,
            8,
            "roles_swapped",
            _summary(totals, r),
            ledger,
            ("bad_csv",),
            "summary given as the ledger and the ledger as the summary",
        )
    )
    r = rng(9)
    d = ["Résumé café naïve", "東京 の 会議", "Ünïcödé ✓ 42 €"]
    e = d.copy()
    e[1] = "東京 の 会議 変更"
    add(_rev(9, "unicode_edit", _text(d), _text(e), "accented, CJK and symbol lines, CJK line edited"))
    r = rng(10)
    d = _doc(r, 3)
    add(
        _refuse(
            _rev,
            10,
            "request_version_2",
            _text(d),
            _text(d[:2]),
            ("failed",),
            "request version 2",
            request=_raw('{"version":2,"workflow":"revisions","left":@L,"right":@R}'),
        )
    )

    # 11-20: edits.
    r = rng(11)
    d = _doc(r, 12)
    e = d.copy()
    for i in (1, 6, 10):
        e[i] = _edit(r, e[i], "fix")
    add(_rev(11, "three_sections", _text(d), _text(e), "three separate lines edited"))
    r = rng(12)
    d = _doc(r, 6)
    add(_rev(12, "insert_first", _text(d), _text([_line(r) + " new", *d]), "line inserted at the start"))
    r = rng(13)
    d = _doc(r, 6)
    add(_rev(13, "insert_last", _text(d), _text([*d, _line(r) + " new"]), "line appended at the end"))
    r = rng(14)
    d = _doc(r, 9)
    add(_rev(14, "delete_middle", _text(d), _text(d[:3] + d[6:]), "three lines deleted from the middle"))
    r = rng(15)
    d = _doc(r, 7)
    add(_rev(15, "delete_most", _text(d), _text(d[2:3]), "all but one line deleted"))
    r = rng(16)
    d = _doc(r, 10)
    e = d[:4] + [_line(r) + " block" for _ in range(3)] + d[6:]
    add(_rev(16, "replace_block", _text(d), _text(e), "two lines replaced by three new lines"))
    r = rng(17)
    d = _doc(r, 5)
    add(_rev(17, "final_eol_added", _text(d, final=False), _text(d), "final newline added"))
    r = rng(18)
    d = _doc(r, 20)
    e = d.copy()
    for i in (0, 4, 9, 14, 19):
        e[i] = _edit(r, e[i], "v")
    add(_rev(18, "five_sections", _text(d), _text(e), "five lines edited including first and last"))
    r = rng(19)
    d = _doc(r, 3)
    add(_rev(19, "rewrite_all", _text(d), _text([_line(r) + " other" for _ in range(4)]), "every line replaced"))
    r = rng(20)
    d = _doc(r, 200)
    e = d.copy()
    e[150] = _edit(r, e[150], "late")
    del e[40]
    add(_rev(20, "long_file", _text(d), _text(e), "200 lines, one deleted and one edited"))

    # 21-28: repeated lines.
    r = rng(21)
    a = _line(r)
    d = [_line(r), a, a, a, _line(r)]
    add(_rev(21, "repeat_insert", _text(d), _text(d[:2] + [a] + d[2:]), "fourth copy of a repeated line inserted"))
    r = rng(22)
    a = _line(r)
    d = [a, _line(r), a, _line(r), a]
    add(_rev(22, "repeat_delete", _text(d), _text(d[:2] + d[3:]), "middle copy of a repeated line deleted"))
    r = rng(23)
    blk = _doc(r, 2)
    d = blk + [_line(r)] + blk + [_line(r)] + blk
    e = d.copy()
    e[4] = _edit(r, e[4], "dup")
    add(_rev(23, "repeat_block_edit", _text(d), _text(e), "second of three repeated blocks edited"))
    r = rng(24)
    d = ["same line"] * 12
    e = d.copy()
    e[7] = "same line changed"
    add(_rev(24, "all_same_one_edit", _text(d), _text(e), "twelve identical lines, eighth edited"))
    r = rng(25)
    d = _doc(r, 5)
    add(_rev(25, "blank_insert", _text(d), _text(d[:2] + ["", ""] + d[2:]), "two blank lines inserted"))
    r = rng(26)
    d = _doc(r, 3)
    d = d[:1] + ["", "", ""] + d[1:]
    add(_rev(26, "blank_delete", _text(d), _text(d[:1] + d[3:]), "two of three blank lines deleted"))
    r = rng(27)
    a, b = _line(r), _line(r)
    d = [a, b, a, b, a, b]
    add(_rev(27, "repeat_move", _text(d), _text([b, a, b, a, b, a]), "alternating lines shifted by one"))
    r = rng(28)
    d = ["x"] * 4 + ["y"] * 4
    add(_rev(28, "repeat_runs", _text(d), _text(["x"] * 3 + ["y"] * 5), "run boundary moved by one line"))

    # 29-36: Unicode.
    add(
        _rev(
            29,
            "accents",
            _text(["Crème brûlée", "Ångström façade"]),
            _text(["Crème brûlée", "Ångstrom façade"]),
            "one accent removed",
        )
    )
    add(
        _rev(
            30,
            "cjk",
            _text(["第一行", "第二行", "第三行"]),
            _text(["第一行", "第二行 改", "第三行"]),
            "CJK line edited",
        )
    )
    fam = "\U0001f468\u200d\U0001f469\u200d\U0001f467"
    add(
        _rev(
            31,
            "emoji_zwj",
            _text(["family " + fam, "end"]),
            _text(["family " + fam + "\U0001f44d", "end"]),
            "emoji added after a joined emoji sequence",
        )
    )
    add(
        _rev(
            32,
            "combining",
            _text(["cafe\u0301 one", "two"]),
            _text(["cafe\u0301 one", "two\u0301"]),
            "combining accent added",
        )
    )
    add(
        _rev(
            33,
            "nfc_nfd",
            _text(["caf\u00e9"]),
            _text(["cafe\u0301"]),
            "same visible word, precomposed then decomposed, which are different text",
        )
    )
    add(
        _rev(
            34,
            "arabic_letters",
            _text(["مرحبا بالعالم", "line two"]),
            _text(["مرحبا يا عالم", "line two"]),
            "right-to-left letters edited, no direction controls",
        )
    )
    add(
        _rev(
            35,
            "line_separator",
            _text(["one\u2028two", "three"]),
            _text(["one\u2028two", "THREE"]),
            "U+2028 inside a line, the line after it edited; an editor shows the edit on line 2",
        )
    )
    add(
        _rev(
            36,
            "next_line_char",
            _text(["one\u0085two", "three", "four"]),
            _text(["one\u0085two", "three", "4"]),
            "U+0085 inside a line, the third line edited",
        )
    )

    # 37-44: byte order mark and line endings.
    r = rng(37)
    d = _doc(r, 4)
    add(_rev(37, "bom_left_only", b"\xef\xbb\xbf" + _text(d), _text(d), "same text, byte order mark on the left only"))
    r = rng(38)
    d = _doc(r, 4)
    e = d.copy()
    e[2] = _edit(r, e[2], "bom")
    add(_rev(38, "bom_right_edit", _text(d), b"\xef\xbb\xbf" + _text(e), "byte order mark on the right, one edit"))
    r = rng(39)
    d = _doc(r, 6)
    e = d.copy()
    e[1] = _edit(r, e[1], "crlf")
    add(_rev(39, "crlf_both_edit", _text(d, "\r\n"), _text(e, "\r\n"), "CRLF on both sides, one edit"))
    r = rng(40)
    d = _doc(r, 3)
    add(_rev(40, "crlf_to_lf_all", _text(d, "\r\n"), _text(d), "every line ending changed from CRLF to LF"))
    r = rng(41)
    d = _doc(r, 4)
    e = _text(d[:2]) + (d[2] + "\r\n").encode() + _text(d[3:])
    add(_rev(41, "lf_to_crlf_one", _text(d), e, "one line ending changed from LF to CRLF"))
    r = rng(42)
    d = _doc(r, 4)
    mixed = (d[0] + "\r\n" + d[1] + "\n" + d[2] + "\r" + d[3] + "\n").encode()
    mixed2 = (d[0] + "\r\n" + d[1] + "\n" + _edit(r, d[2], "mix") + "\r" + d[3] + "\n").encode()
    add(_rev(42, "mixed_endings_edit", mixed, mixed2, "CRLF, LF and CR in one file, third line edited"))
    r = rng(43)
    d = _doc(r, 4)
    e = d.copy()
    e[3] = _edit(r, e[3], "cr")
    add(_rev(43, "cr_only_edit", _text(d, "\r"), _text(e, "\r"), "CR line endings only, last line edited"))
    r = rng(44)
    d = _doc(r, 4)
    add(
        _rev(
            44,
            "bom_crlf_vs_lf",
            b"\xef\xbb\xbf" + _text(d, "\r\n"),
            _text(d[:1] + d[2:]),
            "byte order mark and CRLF on the left, LF on the right, one line deleted",
        )
    )

    # 45-60: text inputs that must be refused, and a stale selection.
    r = rng(45)
    d = _doc(r, 3)
    add(_refuse(_rev, 45, "nul_byte", _text(d), _text(d)[:4] + b"\x00" + _text(d)[4:], ("bad_text",), "NUL byte"))
    add(
        _refuse(
            _rev,
            46,
            "bidi_override",
            _text(["total 100"]),
            _text(["total \u202e001"]),
            ("bad_text",),
            "right-to-left override character",
        )
    )
    add(_refuse(_rev, 47, "empty_right", _text(["one"]), b"", ("bad_text",), "right file is empty"))
    add(_refuse(_rev, 48, "over_256kb", _text(["one"]), b"a" * (256 * 1024 + 1), ("too_big",), "right file 256 KB + 1"))
    add(_refuse(_rev, 49, "over_3000_lines", _text(["one"]), b"x\n" * 3001, ("too_big",), "right file 3,001 lines"))
    r = rng(50)
    d = _doc(r, 4)
    add(
        _refuse(
            _rev,
            50,
            "lone_surrogate",
            _text(d),
            _text(d[:2]) + b"\xed\xa0\x80\n",
            ("bad_text",),
            "encoded lone surrogate",
        )
    )
    add(_refuse(_rev, 51, "utf16", _text(["one"]), "one\r\n".encode("utf-16"), ("bad_text",), "UTF-16 with BOM"))
    add(
        _refuse(
            _rev,
            52,
            "wrong_extension",
            _text(["one"]),
            _text(["two"]),
            ("invalid",),
            "right file is .md",
            right_ext=".md",
        )
    )
    add(_refuse(_rev, 53, "same_path", _text(["one"]), None, ("invalid",), "the same path twice", right_kind="same"))
    add(
        _refuse(
            _rev,
            54,
            "hardlink",
            _text(["one"]),
            None,
            ("invalid",),
            "right is a hard link to left",
            right_kind="hardlink",
        )
    )
    add(
        _refuse(
            _rev,
            55,
            "relative_path",
            _text(["one"]),
            _text(["two"]),
            ("invalid",),
            "right path is relative",
            right_kind="relative",
        )
    )
    add(
        _refuse(
            _rev, 56, "directory", _text(["one"]), None, ("invalid",), "right is a folder named .txt", right_kind="dir"
        )
    )
    add(
        _refuse(
            _rev,
            57,
            "missing_left",
            None,
            _text(["two"]),
            ("failed", "invalid"),
            "left file does not exist",
            left_kind="missing",
        )
    )
    r = rng(58)
    d = _doc(r, 5)
    e = d.copy()
    e[0] = _edit(r, e[0], "new")
    add(
        _rev(
            58,
            "stale_selection",
            _text(d),
            _text(d),
            "right file replaced after selection; review the new bytes",
            stale=_text(e),
        )
    )
    add(
        _refuse(
            _rev,
            59,
            "unknown_workflow",
            _text(["one"]),
            _text(["two"]),
            ("invalid",),
            "workflow name unknown",
            request=v1("merge"),
        )
    )
    add(
        _refuse(
            _rev,
            60,
            "text_as_export",
            _text(["one"]),
            _text(["two"]),
            ("invalid",),
            "exports workflow given .txt files",
            request=v1("exports"),
        )
    )

    # 61-64: the right file is rewritten in place while the comparison runs.
    for cid in range(61, 65):
        r = rng(cid)
        d = _doc(r, 40 * (cid - 60))
        a = _text(d)
        b = a.replace(b"a", b"A", 1) if b"a" in a else a[:-1] + b"!"
        add(
            Case(
                cid,
                "revisions",
                "race_in_place",
                "either",
                _text(d),
                a,
                race=(a, b),
                note="right file rewritten in place, same size, while the request runs",
            )
        )

    # 65-76: exports that agree.
    for cid, cat, note, kw in (
        (65, "export_basic", "four accounts", {}),
        (66, "export_many", "fifteen accounts", {"names": list(ACCOUNTS)}),
        (67, "export_lf", "LF line endings", {"eol": "\n"}),
        (68, "export_zero_account", "one account nets to zero", {"zero": "deposits"}),
        (
            69,
            "export_unicode_names",
            "accented, CJK and emoji account names",
            {"names": ["Café", "東京 office", "Reise ✈", "naïve"]},
        ),
        (
            70,
            "export_quoted_names",
            "names with commas and quotes",
            {"names": ["Travel, air", 'The "big" one', "plain"]},
        ),
        (71, "export_single", "one account", {"n": 1}),
    ):
        r = rng(cid)
        rows, totals, ledger = _export_pair(r, **kw)
        add(_exp(cid, cat, ledger, _summary(totals, r, kw.get("eol", "\r\n")), note, truth=totals))
    r = rng(72)
    rows, totals, ledger = _export_pair(r)
    add(
        _exp(
            72,
            "export_bom",
            b"\xef\xbb\xbf" + ledger,
            b"\xef\xbb\xbf" + _summary(totals, r),
            "byte order mark on both",
            truth=totals,
        )
    )
    r = rng(73)
    names = r.sample(ACCOUNTS, 3)
    rows = [[n, "big", "99999999999999"] for n in names]
    totals = {n: 99999999999999 for n in names}
    add(
        _exp(
            73,
            "export_14_digits",
            _ledger(rows, sum(totals.values())),
            _summary(totals, r),
            "largest amounts allowed, grand total above 14 digits",
            truth=totals,
        )
    )
    r = rng(74)
    names = r.sample(ACCOUNTS, 3)
    rows = [[n, "credit", str(-r.randint(1, 99999))] for n in names]
    totals = {n: int(row[2]) for n, row in zip(names, rows)}
    add(
        _exp(
            74,
            "export_negative",
            _ledger(rows, sum(totals.values())),
            _summary(totals, r),
            "every account negative",
            truth=totals,
        )
    )
    r = rng(75)
    rows, totals, ledger = _export_pair(r)
    add(_exp(75, "export_mixed_eol", ledger, _summary(totals, r, "\n"), "CRLF ledger, LF summary", truth=totals))
    r = rng(76)
    rows = [["a", "x", "1"], ["b", "x", "2"], ["a", "y", "-1"]]
    add(
        _exp(
            76,
            "export_cents",
            _ledger(rows, 2),
            _summary({"a": 0, "b": 2}, r),
            "tiny amounts in cents",
            truth={"a": 0, "b": 2},
        )
    )

    # 77-82: same grand total, different accounts.
    for cid, variant, note in (
        (77, "swap", "two account totals swapped"),
        (78, "one_cent", "one cent moved between accounts"),
        (79, "rotate", "three account totals rotated"),
        (80, "case", "account name capitalised in the summary"),
        (81, "merged", "two accounts merged into one"),
        (82, "split", "an amount moved to a new account"),
    ):
        add(_refuse(_exp, cid, "same_total_" + variant, *_same_total_mismatch(rng(cid), variant), ("conflict",), note))

    # 83-96: malformed CSV.
    def bad(cid: int, cat: str, note: str, fix) -> None:
        r = rng(cid)
        rows, totals, ledger = _export_pair(r)
        summary = _summary(totals, r)
        left, right = fix(ledger, summary, rows, totals)
        add(_refuse(_exp, cid, cat, left, right, ("bad_csv",), note))

    bad(83, "csv_header", "summary header renamed", lambda lg, sm, *_: (lg, sm.replace(b"account,", b"category,", 1)))
    bad(
        84,
        "csv_decimal",
        "amount written with a decimal point",
        lambda lg, sm, rows, t: (
            lg,
            _csv(
                [
                    ["account", "amount_cents"],
                    *[[k, f"{v / 100:.2f}"] for k, v in t.items()],
                    ["TOTAL", str(sum(t.values()))],
                ]
            ),
        ),
    )
    bad(
        85,
        "csv_exponent",
        "amount written as 5e2",
        lambda lg, sm, rows, t: (_ledger([*rows, ["misc", "e", "5e2"]], sum(t.values()) + 500), sm),
    )
    bad(
        86,
        "csv_total_wrong",
        "summary TOTAL off by one cent",
        lambda lg, sm, rows, t: (lg, _summary(t, random.Random(0), grand=sum(t.values()) + 1)),
    )
    bad(
        87,
        "csv_dup_summary",
        "summary lists one account twice",
        lambda lg, sm, rows, t: (
            lg,
            _csv(
                [
                    ["account", "amount_cents"],
                    *[[k, str(v)] for k, v in t.items()],
                    [next(iter(t)), "0"],
                    ["TOTAL", str(sum(t.values()))],
                ]
            ),
        ),
    )
    bad(
        88,
        "csv_dup_entry",
        "ledger repeats an account and entry",
        lambda lg, sm, rows, t: (_ledger([*rows, [rows[0][0], rows[0][1], "0"]], sum(t.values())), sm),
    )
    bad(
        89,
        "csv_no_total",
        "summary has no TOTAL row",
        lambda lg, sm, rows, t: (lg, _csv([["account", "amount_cents"], *[[k, str(v)] for k, v in t.items()]])),
    )
    bad(
        90,
        "csv_blank_account",
        "ledger row with a blank account",
        lambda lg, sm, rows, t: (_ledger([*rows, ["", "e", "0"]], sum(t.values())), sm),
    )
    bad(
        91,
        "csv_padded_account",
        "account name with a trailing space",
        lambda lg, sm, rows, t: (
            _ledger([[r_[0] + " ", *r_[1:]] if i == 0 else r_ for i, r_ in enumerate(rows)], sum(t.values())),
            sm,
        ),
    )
    bad(
        92,
        "csv_total_middle",
        "TOTAL row in the middle of the summary",
        lambda lg, sm, rows, t: (
            lg,
            _csv(
                [
                    ["account", "amount_cents"],
                    ["TOTAL", "0"],
                    *[[k, str(v)] for k, v in t.items()],
                    ["TOTAL", str(sum(t.values()))],
                ]
            ),
        ),
    )
    bad(
        93,
        "csv_total_entry",
        "ledger TOTAL row has an entry",
        lambda lg, sm, rows, t: (_ledger(rows, sum(t.values()), total_entry="all"), sm),
    )
    bad(
        94,
        "csv_open_quote",
        "unterminated quote",
        lambda lg, sm, rows, t: (lg, sm.replace(b"\r\nTOTAL", b'\r\n"open,1\r\nTOTAL', 1)),
    )
    bad(
        95,
        "csv_15_digits",
        "amount with 15 digits",
        lambda lg, sm, rows, t: (
            _ledger([*rows, ["misc", "e", "100000000000000"]], sum(t.values()) + 10**14),
            _summary({**t, "misc": 10**14}, random.Random(0)),
        ),
    )
    bad(
        96,
        "csv_header_only",
        "summary has a header and TOTAL only",
        lambda lg, sm, rows, t: (lg, _csv([["account", "amount_cents"], ["TOTAL", "0"]])),
    )

    # 97-100: requests that must be refused before any file is read.
    for cid, cat, template, note in (
        (
            97,
            "request_dup_key",
            '{"version":1,"version":1,"workflow":"revisions","left":@L,"right":@R}',
            "duplicate key",
        ),
        (98, "request_extra_key", '{"version":1,"workflow":"revisions","left":@L,"right":@R,"save":true}', "extra key"),
        (99, "request_version_text", '{"version":"1","workflow":"revisions","left":@L,"right":@R}', "version as text"),
        (
            100,
            "request_oversize",
            '{"version":1,"workflow":"revisions","left":@L,"right":@R,"pad":"' + "p" * 33000 + '"}',
            "request over 32 KB",
        ),
    ):
        r = rng(cid)
        d = _doc(r, 3)
        add(_refuse(_rev, cid, cat, _text(d), _text(d[1:]), ("failed",), note, request=_raw(template)))
    return cases


# ---- writing a case to disk ---------------------------------------------------------------------


def materialize(case: Case, folder: Path) -> tuple[Path, Path, bytes]:
    """Write the case into `folder` (which must be new and empty) and return the paths and request bytes."""
    ext = ".csv" if case.workflow == "exports" else ".txt"
    left = folder / ("Draft one" + (case.left_ext or ext))
    right = folder / ("Draft two" + (case.right_ext or ext))
    if case.left_kind == "file":
        left.write_bytes(case.left)
    if case.right_kind == "file":
        right.write_bytes(case.right)
    elif case.right_kind == "same":
        right = left
    elif case.right_kind == "hardlink":
        os.link(left, right)
    elif case.right_kind == "dir":
        right.mkdir()
    right_text = right.name if case.right_kind == "relative" else str(right)
    if case.right_kind == "relative":
        right.write_bytes(case.right)
    build = case.request or v1(case.workflow)
    return left, right, build(str(left), right_text)
