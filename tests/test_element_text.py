"""Text normalization on changed accessibility tables."""

import re
import unicodedata
from itertools import groupby
from pathlib import Path
from types import SimpleNamespace

import pytest

from freefall import elements


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (None, None),
        (42, None),
        ("", None),
        ("    ", None),
        ("  Café   検索  ✅  ", "Café 検索 ✅"),
        ("Se\u200b\u200dnd\u00ad", "Send"),
        ("\u2066A\u2069\tB\r\nC\x00D\u00a0E\u2028F", "A B C D E F"),
        ("  " * 200 + "x" * 199 + "   next", "x" * 199 + " "),
        ("\u200b" * 200 + "y" * 201, "y" * 200),
    ],
)
def test_clean_text_normalizes_before_capping(text, expected):
    assert elements._clean_text(text) == expected


def test_category_lookups_only_for_nonprintable_characters(monkeypatch):
    category = elements.unicodedata.category
    checked = []

    def record(ch):
        checked.append(ch)
        return category(ch)

    monkeypatch.setattr(elements, "unicodedata", SimpleNamespace(category=record))
    control = dict(n=7, role="AXButton", title="  Résumé   画面 ", x=10, y=12, w=20, h=8)
    mixed = dict(control, n=9, title="Se\u200bnd\nnow")
    table = elements.parse_table(dict(table="t1", frame_seq=2, frame=[80, 60], elements=[control, mixed]))
    assert table.lines() == ['#7 button "Résumé 画面" @20,16', '#9 button "Send now" @20,16']
    assert len(checked) <= 2
    assert all(not ch.isprintable() for ch in checked)


def test_roles_use_the_clients_printable_set_without_changing_labels():
    # Unicode 16 made Cyrillic Tje (both cases) and Egyptian hieroglyphs
    # printable. Rust's accessibility parser uses Unicode 15.1.
    label = "a\u1c89\u1c8a\U00013460b"
    control = dict(n=1, role="AX" + label, title=label, x=0, y=0, w=8, h=8)
    table = elements.parse_table(dict(table="t1", frame_seq=1, frame=[10, 10], elements=[control]))
    hidden = elements.out_of_view_element(dict(control, side="above"))
    for item in (table.get(1), hidden):
        assert item["role"] == "AXa b"
        assert item["title"] == (label if label.isprintable() else "a b")
    assert elements._clean_role("AXΣΑΣ") == "AXΣΑΣ"


@pytest.mark.parametrize("role", ["AXTextField\u1c89", "\u1c89field", "\u1c89", " AXSearchField\u1c89\u200b "])
def test_unknown_role_cannot_turn_into_a_trusted_token(role):
    control = dict(n=1, role=role, title="Search", x=0, y=0, w=8, h=8)
    with pytest.raises(ValueError, match="invalid element"):
        elements.parse_table(dict(table="t1", frame_seq=1, frame=[10, 10], elements=[control]))
    assert elements.out_of_view_element(dict(control, side="above")) is None


def _printable_sets() -> tuple[set[int], set[int]]:
    # Derive the expected delta independently from the client's versioned table.
    # Python 3.15 (Unicode 17) sees the full set. Earlier interpreters check
    # the part they know, and a new Unicode release can expose missing ranges.
    path = Path(__file__).resolve().parents[1] / "clients/brain/pycompat/src/pyclass.rs"
    rust = path.read_text(encoding="utf-8")
    table = rust.split("pub const PRINTABLE_RANGES:", 1)[1].split(";", 1)[0]
    ranges = re.findall(r"\(0x([0-9A-F]+), 0x([0-9A-F]+)\)", table)
    reference = {cp for a, b in ranges for cp in range(int(a, 16), int(b, 16) + 1)}
    printable = {cp for cp in range(0x110000) if chr(cp).isprintable()}
    return printable, reference


def test_new_role_ranges_cover_exactly_the_extra_printable_characters():
    printable, reference = _printable_sets()
    actual = {cp for cp in range(0x110000) if elements._NEW_ROLE_CHARS.fullmatch(chr(cp))}
    assert actual & printable == printable - reference
    assert all(unicodedata.category(chr(cp)) == "Cn" for cp in actual - printable)


def _escape(cp: int) -> str:
    return f"\\u{cp:04x}" if cp <= 0xFFFF else f"\\U{cp:08x}"


if __name__ == "__main__":
    # Regenerate the string literals inside the bracket expression in elements.py.
    if unicodedata.unidata_version != "17.0.0":
        raise SystemExit("Use CPython 3.15 with Unicode 17.0.0 to generate the full table")
    printable, reference = _printable_sets()
    line = ""
    for _, group in groupby(enumerate(sorted(printable - reference)), key=lambda pair: pair[1] - pair[0]):
        points = [cp for _, cp in group]
        part = _escape(points[0])
        if len(points) > 1:
            part += "-" + _escape(points[-1])
        if len(line) + len(part) > 92:
            print(f'    "{line}"')
            line = ""
        line += part
    print(f'    "{line}"')
