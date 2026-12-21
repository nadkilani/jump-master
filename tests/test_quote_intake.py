"""Supplier file to quote report in one step (freefall.quote_intake).

Offline. The quotes engine (#299, ``freefall.quotes``) is not merged yet. Tests
marked ``real_engine`` run against it when it is importable (for example with
pull request #299's files laid over a checkout, uncommitted) and are skipped,
with that reason, when it is not. Everything else runs either way: a test of the
missing-engine message, and tests that hand the translation a small stand-in
engine so its checks run without #299.
"""

from __future__ import annotations

import ast
import importlib
import importlib.util
import io
import json
import subprocess
import sys
import types
import zipfile
from pathlib import Path

import pytest

from freefall.quote_import import QuoteImportError, convert, parse_profile, read_csv_bytes
from freefall.quote_intake import QuoteIntakeError, check_out, load_engine, make_report, render, translate
from freefall.quote_intake.cli import main
from freefall.quote_intake.intake import Engine

intake_module = importlib.import_module("freefall.quote_intake.intake")

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "freefall" / "quote_intake"
EXAMPLES = PACKAGE / "examples"
PROFILE = EXAMPLES / "profile.json"
HAS_ENGINE = importlib.util.find_spec("freefall.quotes") is not None
real_engine = pytest.mark.skipif(not HAS_ENGINE, reason="needs the quotes engine, freefall.quotes (#299)")

KEYBOARD = (
    "Vendor,Part,Count,Each,Currency,Freight,Tax\nA,Keyboard,2,10.00,USD,15.00,0.00\nB,Keyboard,2,12.50,USD,3.00,1.00\n"
)
# A note in an unmapped column runs over two lines, so B's record starts on line 4.
MULTILINE = (
    "Vendor,Notes,Part,Count,Each,Currency,Freight,Tax\r\n"
    'A,"Ships Monday,\r\nmaybe Tuesday",Keyboard,2,10.00,USD,15.00,0.00\r\n'
    "B,,Keyboard,2,12.50,USD,3.00,1.00\r\n"
)


def offer(id_, supplier, unit_price, shipping, tax, total, source, row, currency="USD"):
    return {
        "id": id_,
        "supplier": supplier,
        "item": "Keyboard",
        "quantity": 2,
        "unit_price": unit_price,
        "currency": currency,
        "shipping": shipping,
        "tax": tax,
        "total": total,
        "source": source,
        "row": row,
    }


def expected_report(source: str, row_a: int, row_b: int) -> dict:
    a, b = f"1:{row_a}", f"1:{row_b}"
    return {
        "version": 1,
        "offers": [
            offer(a, "A", "10.00", "15.00", "0.00", "35.00", source, row_a),
            offer(b, "B", "12.50", "3.00", "1.00", "29.00", source, row_b),
        ],
        "groups": [{"item": "Keyboard", "ids": [a, b], "winner": b, "reason": "lowest"}],
        "issues": [],
    }


# A deterministic .xlsx, built from its XML parts (no spreadsheet library).

_NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
_RNS = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def make_xlsx(sheets: dict[str, dict[int, list[object]]], *, formula_at: str | None = None) -> bytes:
    """Rows are {row number: cells}; a str is an inline string, an int a number, None no cell."""
    sheet_xml = []
    for rows in sheets.values():
        xml_rows = []
        for number, cells in sorted(rows.items()):
            xml_cells = []
            for col, cell in enumerate(cells):
                ref = f"{chr(65 + col)}{number}"
                if ref == formula_at:
                    xml_cells.append(f'<c r="{ref}"><f>1+1</f><v>2</v></c>')
                elif isinstance(cell, str):
                    xml_cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{_esc(cell)}</t></is></c>')
                elif isinstance(cell, int):
                    xml_cells.append(f'<c r="{ref}"><v>{cell}</v></c>')
            xml_rows.append(f'<row r="{number}">{"".join(xml_cells)}</row>')
        sheet_xml.append(
            f'<?xml version="1.0" encoding="UTF-8"?><worksheet {_NS}><sheetData>{"".join(xml_rows)}</sheetData></worksheet>'
        )
    names = list(sheets)
    parts = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/'
            'content-types"><Default Extension="xml" ContentType="application/xml"/>'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.'
            'spreadsheetml.sheet.main+xml"/>'
            + "".join(
                f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-'
                'officedocument.spreadsheetml.worksheet+xml"/>'
                for i in range(1, len(names) + 1)
            )
            + "</Types>"
        ),
        "_rels/.rels": (
            f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{_PKG}"><Relationship Id="rId1" '
            f'Type="{_REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>'
        ),
        "xl/workbook.xml": (
            f'<?xml version="1.0" encoding="UTF-8"?><workbook {_NS} {_RNS}><sheets>'
            + "".join(f'<sheet name="{_esc(n)}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(names, 1))
            + "</sheets></workbook>"
        ),
        "xl/_rels/workbook.xml.rels": (
            f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{_PKG}">'
            + "".join(
                f'<Relationship Id="rId{i}" Type="{_REL}/worksheet" Target="worksheets/sheet{i}.xml"/>'
                for i in range(1, len(names) + 1)
            )
            + "</Relationships>"
        ),
    }
    for i, xml in enumerate(sheet_xml, start=1):
        parts[f"xl/worksheets/sheet{i}.xml"] = xml
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, text in parts.items():
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 3  # Match the checked-in ZIP host (Unix) even when generated on Windows.
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, text)
    return buf.getvalue()


def keyboard_workbook(**kwargs: object) -> bytes:
    """The example workbook: a notes sheet first, then the quotes in reordered columns, amounts typed as text."""
    return make_xlsx(
        {
            "Read me": {1: ["Synthetic example for Jump Master supplier intake."]},
            "Supplier quotes": {
                1: ["Part", "Vendor", "Count", "Each", "Currency", "Freight", "Tax", "Comment"],
                2: ["Keyboard", "A", 2, "10.00", "USD", "15.00", "0.00", "slow freight"],
                3: ["Keyboard", "B", 2, "12.50", "USD", "3.00", "1.00"],
            },
        },
        **kwargs,  # type: ignore[arg-type]
    )


# A stand-in engine with the #299 interface: one offer per canonical line, one group, no winner.
# It exists only to drive the translation checks without #299; it decides nothing.


class FakeSource:
    def __init__(self, name: str, data: bytes | None = None, error: str | None = None):
        self.name, self.data, self.error = name, data, error


def stand_in_report(sources: list[FakeSource]) -> dict:
    offers = []
    for ordinal, src in enumerate(sources, start=1):
        offers.extend(stand_in_offers(ordinal, src))
    ids = [o["id"] for o in offers]
    # Issues on the first input's last canonical line (3 for two rows) and on no line.
    first = sources[0]
    issues = [
        {"source": first.name, "row": first.data.decode().count("\n"), "message": "stand-in issue"},
        {"source": first.name, "row": None, "message": "x"},
    ]
    return {
        "version": 1,
        "offers": offers,
        "groups": [{"item": "Keyboard", "ids": ids, "winner": None, "reason": "tie"}],
        "issues": issues,
    }


def stand_in_offers(ordinal: int, src: FakeSource) -> list[dict]:
    lines = src.data.decode().splitlines()
    offers = []
    for line_no, line in enumerate(lines[1:], start=2):
        s, item, q, p, c, sh, t = line.split(",")
        offers.append(
            {
                "id": f"{ordinal}:{line_no}",
                "supplier": s,
                "item": item,
                "quantity": int(q),
                "unit_price": p,
                "currency": c,
                "shipping": sh,
                "tax": t,
                "total": "0",
                "source": src.name,
                "row": line_no,
            }
        )
    return offers


def stand_in(edit=None) -> Engine:
    def compare(sources):
        report = stand_in_report(sources)
        if edit:
            edit(report)  # edits in place
        return report

    return Engine(FakeSource, compare)


@pytest.fixture
def fake_quotes(monkeypatch):
    """Install the stand-in as freefall.quotes, so the command line runs without #299."""
    module = types.ModuleType("freefall.quotes")
    module.VERSION = 1
    module.Source = FakeSource
    module.compare_sources = lambda sources: stand_in_report(sources)
    monkeypatch.setitem(sys.modules, "freefall.quotes", module)
    return module


def conversion_of(text: str, name: str = "supplier.csv"):
    return convert(read_csv_bytes(text.encode(), name), parse_profile(PROFILE.read_bytes()))


def run(
    tmp_path, *extra: str, answer: str = "", name: str = "supplier.csv", content: str | bytes = KEYBOARD, stdin=None
):
    src = tmp_path / name
    if not src.exists():
        src.write_bytes(content.encode() if isinstance(content, str) else content)
    err = io.StringIO()
    args = ["--profile", str(PROFILE), "--input", str(src), "--out", str(tmp_path / "report.json"), *extra]
    code = main(args, stdin=stdin or io.StringIO(answer), stderr=err)
    return code, err.getvalue()


def listing(path: Path) -> list[str]:
    return sorted(p.name for p in path.iterdir())


# The real engine (#299)


@real_engine
@pytest.mark.parametrize(
    ("name", "sheet", "rows"),
    [
        ("keyboard_quotes.csv", None, (2, 3)),
        ("multiline_notes.csv", None, (2, 4)),
        ("keyboard_quotes.xlsx", "Supplier quotes", (2, 3)),
    ],
)
def test_examples_through_the_real_engine_point_at_original_rows(name, sheet, rows):
    intake = make_report(PROFILE, EXAMPLES / name, sheet)
    assert intake.report == expected_report(name, *rows)
    # B wins at 29.00 against A's 35.00 after shipping; the evidence is the supplier's file and row.
    winner = intake.report["groups"][0]["winner"]
    (b,) = [o for o in intake.report["offers"] if o["id"] == winner]
    assert (b["supplier"], b["total"], b["source"], b["row"]) == ("B", "29.00", name, rows[1])
    from freefall.quotes.cli import render as engine_render

    assert intake.data == engine_render(intake.report) == render(intake.report)


@real_engine
def test_issue_rows_from_the_real_engine_are_original_rows(tmp_path):
    # Different currencies: the engine refuses to compare and files an issue on each offer's line.
    text = MULTILINE.replace("12.50,USD", "12.50,EUR")
    intake = make_report(PROFILE, _write(tmp_path / "eur.csv", text))
    assert intake.report["groups"] == [
        {"item": "Keyboard", "ids": ["1:2", "1:4"], "winner": None, "reason": "mismatch"}
    ]
    assert [i["row"] for i in intake.report["issues"]] == [2, 4]
    assert all("currencies differ" in i["message"] and i["source"] == "eur.csv" for i in intake.report["issues"])


@real_engine
def test_same_input_gives_the_same_bytes_and_only_the_base_name(tmp_path):
    deep = tmp_path / "Private folder" / "Supplier"
    deep.mkdir(parents=True)
    a = make_report(PROFILE, _write(deep / "keyboard.csv", KEYBOARD))
    b = make_report(PROFILE, _write(tmp_path / "keyboard.csv", KEYBOARD))
    assert a.data == b.data and a.sha256 == b.sha256
    assert b"Private" not in a.data and str(tmp_path).encode() not in a.data


@real_engine
def test_cli_with_the_real_engine_writes_one_new_report(tmp_path):
    code, err = run(tmp_path, answer="yes\n")
    assert code == 0, err
    assert listing(tmp_path) == ["report.json", "supplier.csv"]
    data = (tmp_path / "report.json").read_bytes()
    assert json.loads(data) == expected_report("supplier.csv", 2, 3)
    assert "Keyboard: B is lowest at 29.00 USD (supplier.csv line 3, offer 1:3)" in err
    import hashlib

    assert f"sha256 {hashlib.sha256(data).hexdigest()}" in err


def test_python_dash_m_runs_with_or_without_the_engine(tmp_path):
    out = tmp_path / "report.json"
    args = ["--profile", str(PROFILE), "--input", str(EXAMPLES / "keyboard_quotes.csv"), "--out", str(out), "--yes"]
    proc = subprocess.run(
        [sys.executable, "-m", "freefall.quote_intake", *args], capture_output=True, text=True, timeout=60, cwd=tmp_path
    )
    if HAS_ENGINE:
        assert proc.returncode == 0, proc.stderr
        assert json.loads(out.read_bytes()) == expected_report("keyboard_quotes.csv", 2, 3)
    else:
        assert proc.returncode == 1 and "(freefall.quotes, pull request #299) is not installed" in proc.stderr
        assert not out.exists()


# The engine is missing or the wrong version


def test_without_the_engine_the_error_is_clear_and_nothing_is_written(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "freefall.quotes", None)  # import fails as if not installed
    with pytest.raises(QuoteIntakeError, match=r"#299\) is not installed"):
        load_engine()
    code, err = run(tmp_path, "--yes")
    assert code == 1 and "No report was written" in err and "pull request #299" in err
    assert listing(tmp_path) == ["supplier.csv"]


def test_an_engine_with_another_report_version_is_refused(fake_quotes):
    fake_quotes.VERSION = 2
    with pytest.raises(QuoteIntakeError, match="report version 2; this needs version 1"):
        load_engine()


# Translation (stand-in engine, runs without #299)


def test_every_engine_line_is_translated_to_the_source_row():
    report = translate([conversion_of(MULTILINE, "m.csv")], stand_in())
    assert [(o["id"], o["row"]) for o in report["offers"]] == [("1:2", 2), ("1:4", 4)]
    assert report["groups"][0]["ids"] == ["1:2", "1:4"]
    assert [i["row"] for i in report["issues"]] == [4, None]  # engine line 3 is source line 4
    assert list(report) == ["version", "offers", "groups", "issues"]


def test_the_winner_is_translated_too():
    def win(report):
        report["groups"][0].update(winner="1:3", reason="lowest")

    report = translate([conversion_of(MULTILINE)], stand_in(win))
    assert report["groups"][0]["winner"] == "1:4"


def _drop_last_offer(r):
    r["offers"].pop()
    r["groups"][0]["ids"].pop()


@pytest.mark.parametrize(
    ("edit", "expected"),
    [
        (lambda r: r.update(version=2), "not quote report version 1"),
        (lambda r: r.update(extra=[]), "not quote report version 1"),
        (lambda r: r.update(offers={}), "not quote report version 1"),
        (lambda r: r["offers"][0].update(note="x"), "unexpected fields or names a file that is not an input"),
        (lambda r: r["offers"][0].update(source="other.csv"), "names a file that is not an input"),
        (lambda r: r["offers"][0].update(row=9, id="1:9"), "names a line that is not one of its quote rows"),
        (lambda r: r["offers"][0].update(row=1, id="1:1"), "names a line that is not one of its quote rows"),
        (lambda r: r["offers"][0].update(row="2"), "names a line that is not one of its quote rows"),
        (lambda r: r["offers"][0].update(id="2:2"), "names a line that is not one of its quote rows"),
        (lambda r: r["offers"][1].update(supplier="A"), "does not hold that row's values"),
        (lambda r: r["offers"].append(dict(r["offers"][0])), "line 2 has two offers"),
        (_drop_last_offer, "2 rows were imported but 1 offers came back"),
        (lambda r: r["groups"][0].update(colour="x"), "a group has unexpected fields"),
        (lambda r: r["groups"][0]["ids"].append("1:7"), "names an offer that is not in the report"),
        (lambda r: r["groups"][0].update(ids=["1:2"], winner="1:3"), "winner is not one of its offers"),
        (lambda r: r["groups"][0]["ids"].pop(), "in no group or in more than one"),
        (lambda r: r["groups"].append(dict(r["groups"][0])), "in no group or in more than one"),
        (
            lambda r: r["issues"][0].update(source="x.csv"),
            "issue has unexpected fields or names a file that is not an input",
        ),
        (lambda r: r["issues"][0].update(row=12), "names a line that is not one of its rows"),
        (lambda r: r["issues"][0].update(row=True), "names a line that is not one of its rows"),
    ],
)
def test_evidence_that_cannot_be_placed_on_one_source_row_is_refused(edit, expected):
    with pytest.raises(QuoteIntakeError, match=expected):
        translate([conversion_of(KEYBOARD)], stand_in(edit))


def test_rows_out_of_order_or_spanning_lines_are_refused():
    conv = conversion_of(KEYBOARD)
    swapped = type(conv)(conv.source, conv.sheet, conv.sha256, conv.profile, conv.rows[::-1])
    with pytest.raises(QuoteIntakeError, match="not in order"):
        translate([swapped], stand_in())
    broken = type(conv.rows[0])(("A\nB", *conv.rows[0].values[1:]), conv.rows[0].source_row)
    spanning = type(conv)(conv.source, conv.sheet, conv.sha256, conv.profile, (broken, conv.rows[1]))
    with pytest.raises(QuoteIntakeError, match="spans more than one line"):
        translate([spanning], stand_in())


def test_the_canonical_csv_goes_to_the_engine_in_memory_only(tmp_path, monkeypatch):
    seen = []

    def compare(sources):
        seen.extend(sources)
        return stand_in_report(sources)

    src = _write(tmp_path / "s.csv", MULTILINE)
    intake = make_report(PROFILE, src, engine=Engine(FakeSource, compare))
    (only,) = seen
    assert only.name == "s.csv" and only.data == intake.parts[0].conversion.csv_text().encode()
    assert listing(tmp_path) == ["s.csv"]


# The command line and publishing (stand-in engine, runs without #299)


def test_cli_asks_and_writes_only_after_a_typed_yes(tmp_path, fake_quotes):
    code, err = run(tmp_path, answer="yes\n")
    assert code == 0, err
    assert "Type yes to write this new report" in err
    assert listing(tmp_path) == ["report.json", "supplier.csv"]
    assert "Keyboard: no winner (tie)" in err and "2 issue(s)" in err


@pytest.mark.parametrize("answer", ["", "\n", "no\n", "y\n", "maybe\n"])
def test_cli_never_assumes_consent(tmp_path, fake_quotes, answer):
    code, err = run(tmp_path, answer=answer)
    assert code == 1 and "Not confirmed. No report was written." in err
    assert listing(tmp_path) == ["supplier.csv"]


def test_cancel_at_the_prompt_writes_nothing(tmp_path, fake_quotes):
    class Interrupt(io.StringIO):
        def readline(self, *a):
            raise KeyboardInterrupt

    code, err = run(tmp_path, stdin=Interrupt())
    assert code == 1 and "Cancelled. No report was written." in err
    assert listing(tmp_path) == ["supplier.csv"]


def test_cancel_while_publishing_leaves_no_file(tmp_path, fake_quotes, monkeypatch):
    def interrupted(temp, out):
        raise KeyboardInterrupt

    monkeypatch.setattr(intake_module, "_place", interrupted)
    code, err = run(tmp_path, "--yes")
    assert code == 1 and "Cancelled" in err
    assert listing(tmp_path) == ["supplier.csv"]


def test_an_existing_report_is_never_replaced(tmp_path, fake_quotes):
    (tmp_path / "report.json").write_text("keep me")
    code, err = run(tmp_path, "--yes")
    assert code == 1 and "report.json already exists" in err
    assert (tmp_path / "report.json").read_text() == "keep me"


def test_a_file_that_appears_before_publishing_is_left_alone(tmp_path, fake_quotes, monkeypatch):
    real = intake_module._unchanged

    def and_then_someone_writes(*args):
        real(*args)
        (tmp_path / "report.json").write_text("someone else's")

    monkeypatch.setattr(intake_module, "_unchanged", and_then_someone_writes)
    code, err = run(tmp_path, "--yes")
    assert code == 1 and "appeared before the report was saved" in err
    assert (tmp_path / "report.json").read_text() == "someone else's"
    assert listing(tmp_path) == ["report.json", "supplier.csv"]


def test_a_report_replaced_right_after_saving_is_reported_and_kept(tmp_path, fake_quotes, monkeypatch):
    def replaced(temp, out):
        Path(out).write_text("other program")

    monkeypatch.setattr(intake_module, "_place", replaced)
    code, err = run(tmp_path, "--yes")
    assert code == 1 and "changed by another program right after saving" in err
    assert "No report was written" not in err
    assert (tmp_path / "report.json").read_text() == "other program"


@pytest.mark.parametrize("which", ["input", "profile"])
def test_inputs_that_change_before_publishing_block_the_report(tmp_path, fake_quotes, which):
    profile = tmp_path / "profile.json"
    profile.write_bytes(PROFILE.read_bytes())
    src = _write(tmp_path / "supplier.csv", KEYBOARD)

    class EditsThenConfirms(io.StringIO):
        def readline(self, *a):
            target = src if which == "input" else profile
            target.write_bytes(target.read_bytes() + b"\n")
            return "yes\n"

    args = ["--profile", str(profile), "--input", str(src), "--out", str(tmp_path / "report.json")]
    err = io.StringIO()
    assert main(args, stdin=EditsThenConfirms(), stderr=err) == 1
    assert "changed after it was checked" in err.getvalue() and "No report was written" in err.getvalue()
    assert listing(tmp_path) == ["profile.json", "supplier.csv"]


def test_a_profile_that_changes_during_the_import_is_refused(tmp_path, fake_quotes, monkeypatch):
    profile = tmp_path / "profile.json"
    profile.write_bytes(PROFILE.read_bytes())
    real = intake_module.import_quotes

    def swapped(path, *a):
        # The mapping changes after this layer hashed it and before the import layer reads it.
        profile.write_text(profile.read_text().replace('"Tax"', '"VAT"'))
        return real(path, *a)

    monkeypatch.setattr(intake_module, "import_quotes", swapped)
    with pytest.raises(QuoteIntakeError, match="changed while it was being read"):
        make_report(profile, _write(tmp_path / "s.csv", KEYBOARD.replace("Tax", "VAT")))


def test_a_failed_write_leaves_nothing_behind(tmp_path, fake_quotes, monkeypatch):
    def full_disk(fd):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(intake_module.os, "fsync", full_disk)
    code, err = run(tmp_path, "--yes")
    assert code == 1 and "No space left on device" in err
    assert listing(tmp_path) == ["supplier.csv"]


def test_only_the_temporary_report_is_ever_opened_for_writing(tmp_path, fake_quotes, monkeypatch):
    import builtins

    real_open = builtins.open
    written = []

    def watch(path, mode="r", *a, **k):
        if any(m in mode for m in "wxa+"):
            written.append(Path(path).name)
        return real_open(path, mode, *a, **k)

    monkeypatch.setattr(builtins, "open", watch)
    code, err = run(tmp_path, "--yes")
    monkeypatch.undo()
    assert code == 0, err
    assert len(written) == 1 and written[0].startswith(".report.json.") and written[0].endswith(".partial")
    assert listing(tmp_path) == ["report.json", "supplier.csv"]


@pytest.mark.parametrize(
    ("out", "expected"),
    [
        ("report.txt", "must be a new .json file"),
        ("missing/report.json", "folder for report.json does not exist"),
        ("profile.json", "already exists"),
    ],
)
def test_bad_output_paths(tmp_path, out, expected):
    (tmp_path / "profile.json").write_text("{}")
    with pytest.raises(QuoteIntakeError, match=expected):
        check_out(tmp_path / out, tmp_path / "profile.json")


def test_output_may_not_be_an_input_even_before_it_exists(tmp_path):
    with pytest.raises(QuoteIntakeError, match="is one of the inputs"):
        check_out(tmp_path / "x.json", tmp_path / "x.json")


@pytest.mark.parametrize(
    ("name", "content", "extra", "expected"),
    [
        ("supplier.xlsm", b"PK", ("--sheet", "Q"), ".xlsm files are not read"),
        ("supplier.xls", b"\xd0\xcf", ("--sheet", "Q"), ".xls files are not read"),
        ("supplier.xlsx", b"not a zip", ("--sheet", "Q"), "is not a valid .xlsx workbook"),
        ("supplier.xlsx", keyboard_workbook(formula_at="D3"), ("--sheet", "Supplier quotes"), "has formulas"),
        ("supplier.xlsx", keyboard_workbook(), ("--sheet", "supplier quotes"), 'Did you mean "Supplier quotes"'),
        ("supplier.xlsx", keyboard_workbook(), (), "give the sheet to read with --sheet"),
        ("supplier.csv", KEYBOARD.replace("Freight", "Ship"), (), 'Column "Freight" (mapped to shipping)'),
        ("supplier.csv", KEYBOARD + "C,Keyboard,2,-1,USD,0,0\n", (), "Row 4: unit_price"),
    ],
)
def test_unsupported_or_invalid_inputs_write_nothing_and_leave_the_source_alone(
    tmp_path, fake_quotes, name, content, extra, expected
):
    src = tmp_path / name
    src.write_bytes(content.encode() if isinstance(content, str) else content)
    before = (src.read_bytes(), src.stat().st_mtime_ns)
    code, err = run(tmp_path, "--yes", *extra, name=name)
    assert code == 1 and expected in err and "No report was written" in err
    assert listing(tmp_path) == [name]
    assert (src.read_bytes(), src.stat().st_mtime_ns) == before


@pytest.mark.parametrize(
    "profile",
    [b"not json", b'{"version":1,"kind":"quote_column_mapping","columns":{}}', b"[]"],
)
def test_invalid_profiles_write_nothing(tmp_path, fake_quotes, profile):
    (tmp_path / "bad.json").write_bytes(profile)
    src = _write(tmp_path / "supplier.csv", KEYBOARD)
    err = io.StringIO()
    args = ["--profile", str(tmp_path / "bad.json"), "--input", str(src), "--out", str(tmp_path / "r.json"), "--yes"]
    assert main(args, stderr=err) == 1 and "No report was written" in err.getvalue()
    assert listing(tmp_path) == ["bad.json", "supplier.csv"]


def test_usage_errors_exit_2():
    assert main(["--input", "x.csv"], stderr=io.StringIO()) == 2


# Examples and package hygiene


def test_example_files_are_the_synthetic_ones_these_tests_describe():
    assert (EXAMPLES / "keyboard_quotes.csv").read_bytes() == KEYBOARD.encode()
    assert (EXAMPLES / "multiline_notes.csv").read_bytes() == MULTILINE.encode()
    assert (EXAMPLES / "keyboard_quotes.xlsx").read_bytes() == keyboard_workbook()
    assert json.loads(PROFILE.read_bytes())["kind"] == "quote_column_mapping"


def test_the_package_imports_nothing_that_reaches_the_network_or_runs_programs():
    banned = {"socket", "urllib", "http", "ssl", "requests", "httpx", "subprocess", "ftplib", "smtplib", "shutil"}
    for path in PACKAGE.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module or ""]
            for name in names:
                assert name.split(".")[0] not in banned, f"{path.name} imports {name}"
            assert not (isinstance(node, ast.Name) and node.id in {"eval", "exec"}), path.name


def _write(path: Path, text: str) -> Path:
    path.write_bytes(text.encode())
    return path


def test_errors_from_the_import_layer_keep_their_type(tmp_path, fake_quotes):
    with pytest.raises(QuoteImportError):
        make_report(PROFILE, _write(tmp_path / "s.csv", "Vendor\nA\n"))
    assert issubclass(QuoteIntakeError, QuoteImportError)  # one summary() for both


# Several suppliers, each with its own template and mapping, in one report

A_MAP = EXAMPLES / "supplier_a_mapping.json"
B_MAP = EXAMPLES / "supplier_b_mapping.json"
A_CSV = EXAMPLES / "supplier_a.csv"
B_XLSX = EXAMPLES / "supplier_b.xlsx"
TWO_REPORT = EXAMPLES / "two_suppliers_report.json"
SUPPLIER_A = "Vendor name,Item,Qty,Unit cost,Cur,Delivery,VAT\nA,Keyboard,2,10.00,USD,15.00,0.00\n"


def supplier_b_workbook(*rows: list[object], header: list[object] | None = None) -> bytes:
    """Supplier B's own template: a cover sheet first, then "Quotes" with other headers in another order."""
    header = header or [
        "Product",
        "Supplier",
        "Quantity",
        "Price",
        "Currency code",
        "Shipping",
        "Sales tax",
        "Lead time",
    ]
    rows = rows or (["Keyboard", "B", 2, "12.50", "USD", "3.00", "1.00", "5 days"],)
    return make_xlsx(
        {
            "Cover": {1: ["Synthetic supplier B quote for Jump Master supplier intake."]},
            "Quotes": {1: header, **{n: r for n, r in enumerate(rows, start=2)}},
        }
    )


def two_blocks(tmp_path: Path, *, a: str = SUPPLIER_A, b: bytes | None = None, sheet: str = "Quotes") -> list[str]:
    """Copies of the two example suppliers in tmp_path, as command line blocks (A first)."""
    for src in (A_MAP, B_MAP):
        (tmp_path / src.name).write_bytes(src.read_bytes())
    _write(tmp_path / "supplier_a.csv", a)
    (tmp_path / "supplier_b.xlsx").write_bytes(supplier_b_workbook() if b is None else b)
    return [
        *("--profile", str(tmp_path / A_MAP.name), "--input", str(tmp_path / "supplier_a.csv")),
        *("--profile", str(tmp_path / B_MAP.name), "--input", str(tmp_path / "supplier_b.xlsx"), "--sheet", sheet),
    ]


def run_blocks(tmp_path: Path, blocks: list[str], *extra: str, answer: str = "", stdin=None):
    err = io.StringIO()
    code = main(
        [*blocks, "--out", str(tmp_path / "report.json"), *extra], stdin=stdin or io.StringIO(answer), stderr=err
    )
    return code, err.getvalue()


TWO_INPUTS = ["supplier_a.csv", "supplier_a_mapping.json", "supplier_b.xlsx", "supplier_b_mapping.json"]


def example_blocks():
    from freefall.quote_intake import Block

    return [Block(A_MAP, A_CSV), Block(B_MAP, B_XLSX, "Quotes")]


@real_engine
def test_two_suppliers_with_their_own_templates_compare_once_and_b_wins_as_2_2(monkeypatch):
    from freefall.quote_intake import make_reports

    engine = load_engine()
    calls = []

    def once(sources):
        calls.append([s.name for s in sources])
        return engine.compare_sources(sources)

    intake = make_reports(example_blocks(), Engine(engine.source, once))
    assert calls == [["supplier_a.csv", "supplier_b.xlsx"]]  # one engine run, inputs in the order given
    report = intake.report
    assert report["groups"] == [{"item": "Keyboard", "ids": ["1:2", "2:2"], "winner": "2:2", "reason": "lowest"}]
    a, b = report["offers"]
    assert (a["id"], a["supplier"], a["total"], a["source"], a["row"]) == ("1:2", "A", "35.00", "supplier_a.csv", 2)
    assert (b["id"], b["supplier"], b["total"], b["source"], b["row"]) == ("2:2", "B", "29.00", "supplier_b.xlsx", 2)
    assert report["issues"] == []
    assert intake.data == TWO_REPORT.read_bytes()  # the committed example is what the engine makes


@real_engine
def test_python_dash_m_two_suppliers_writes_the_example_report(tmp_path):
    out = tmp_path / "report.json"
    args = [
        *("--profile", str(A_MAP), "--input", str(A_CSV)),
        *("--profile", str(B_MAP), "--input", str(B_XLSX), "--sheet", "Quotes"),
        *("--out", str(out), "--yes"),
    ]
    proc = subprocess.run(
        [sys.executable, "-m", "freefall.quote_intake", *args], capture_output=True, text=True, timeout=60, cwd=tmp_path
    )
    assert proc.returncode == 0, proc.stderr
    assert out.read_bytes() == TWO_REPORT.read_bytes()
    assert "1. supplier_a.csv: 1 quote rows" in proc.stderr
    assert '2. sheet "Quotes" of supplier_b.xlsx: 1 quote rows' in proc.stderr
    assert "Keyboard: B is lowest at 29.00 USD (supplier_b.xlsx sheet row 2, offer 2:2)" in proc.stderr
    assert listing(tmp_path) == ["report.json"]


def test_the_committed_two_supplier_report_is_the_shape_the_review_expects():
    # Runs without #299, so Windows review (#303) and order workbook (#305) fixtures can rely on it.
    report = json.loads(TWO_REPORT.read_bytes())
    assert TWO_REPORT.read_bytes() == render(report)
    assert report["groups"] == [{"item": "Keyboard", "ids": ["1:2", "2:2"], "winner": "2:2", "reason": "lowest"}]
    assert [(o["source"], o["row"], o["total"]) for o in report["offers"]] == [
        ("supplier_a.csv", 2, "35.00"),
        ("supplier_b.xlsx", 2, "29.00"),
    ]
    assert b"/" not in TWO_REPORT.read_bytes() and b"\\\\" not in TWO_REPORT.read_bytes()


@real_engine
def test_ordinals_follow_the_command_order(tmp_path):
    blocks = two_blocks(tmp_path)
    b_first = blocks[4:] + blocks[:4]
    code, err = run_blocks(tmp_path, b_first, "--yes")
    assert code == 0, err
    report = json.loads((tmp_path / "report.json").read_bytes())
    assert report["groups"][0] == {"item": "Keyboard", "ids": ["1:2", "2:2"], "winner": "1:2", "reason": "lowest"}
    assert [(o["id"], o["supplier"], o["source"]) for o in report["offers"]] == [
        ("1:2", "B", "supplier_b.xlsx"),
        ("2:2", "A", "supplier_a.csv"),
    ]


@real_engine
def test_the_winner_of_a_second_input_keeps_its_own_original_row(tmp_path):
    # Input 2 is a CSV whose first record spans two lines, so its B starts on line 4: offer 2:4.
    other = tmp_path / "multiline_notes.csv"
    other.write_bytes(MULTILINE.replace("A,", "C,", 1).encode())
    blocks = two_blocks(tmp_path)[:4] + ["--profile", str(PROFILE), "--input", str(other)]
    code, err = run_blocks(tmp_path, blocks, "--yes")
    assert code == 0, err
    report = json.loads((tmp_path / "report.json").read_bytes())
    assert report["groups"][0] == {
        "item": "Keyboard",
        "ids": ["1:2", "2:2", "2:4"],
        "winner": "2:4",
        "reason": "lowest",
    }
    assert [(o["supplier"], o["source"], o["row"]) for o in report["offers"]][2] == ("B", "multiline_notes.csv", 4)
    assert "(multiline_notes.csv line 4, offer 2:4)" in err


@real_engine
def test_a_tie_across_suppliers_names_no_winner(tmp_path):
    tie = supplier_b_workbook(["Keyboard", "B", 2, "15.50", "USD", "3.00", "1.00"])  # 2 x 15.50 + 4.00 = 35.00
    code, err = run_blocks(tmp_path, two_blocks(tmp_path, b=tie), "--yes")
    assert code == 0, err
    report = json.loads((tmp_path / "report.json").read_bytes())
    assert report["groups"] == [{"item": "Keyboard", "ids": ["1:2", "2:2"], "winner": None, "reason": "tie"}]
    assert [o["total"] for o in report["offers"]] == ["35.00", "35.00"]
    assert "Keyboard: no winner (tie)" in err


@real_engine
def test_currencies_that_differ_across_suppliers_are_not_compared(tmp_path):
    eur = supplier_b_workbook(["Keyboard", "B", 2, "12.50", "EUR", "3.00", "1.00"])
    code, err = run_blocks(tmp_path, two_blocks(tmp_path, b=eur), "--yes")
    assert code == 0, err
    report = json.loads((tmp_path / "report.json").read_bytes())
    assert report["groups"] == [{"item": "Keyboard", "ids": ["1:2", "2:2"], "winner": None, "reason": "mismatch"}]
    assert [(i["source"], i["row"]) for i in report["issues"]] == [("supplier_a.csv", 2), ("supplier_b.xlsx", 2)]
    assert all("currencies differ (EUR, USD)" in i["message"] for i in report["issues"])


@real_engine
def test_an_issue_spanning_two_suppliers_points_at_each_original_row(tmp_path):
    # Supplier B's workbook also carries an offer from A, on sheet row 3: A now has two offers.
    both = supplier_b_workbook(
        ["Keyboard", "B", 2, "12.50", "USD", "3.00", "1.00"], ["Keyboard", "A", 2, "9.00", "USD", "0.00", "0.00"]
    )
    code, err = run_blocks(tmp_path, two_blocks(tmp_path, b=both), "--yes")
    assert code == 0, err
    report = json.loads((tmp_path / "report.json").read_bytes())
    assert report["groups"][0]["ids"] == ["1:2", "2:2", "2:3"] and report["groups"][0]["winner"] is None
    assert [(i["source"], i["row"]) for i in report["issues"]] == [
        ("supplier_a.csv", 2),
        ("supplier_b.xlsx", 2),
        ("supplier_b.xlsx", 3),
    ]
    assert all("more than one offer from A" in i["message"] for i in report["issues"])
    assert "3 issue(s)" in err


@pytest.mark.parametrize("which", ["supplier_a.csv", "supplier_b.xlsx", "supplier_b_mapping.json"])
def test_any_input_that_changes_before_publishing_blocks_the_report(tmp_path, fake_quotes, which):
    blocks = two_blocks(tmp_path)

    class EditsThenConfirms(io.StringIO):
        def readline(self, *a):
            target = tmp_path / which
            target.write_bytes(target.read_bytes() + b"\n")
            return "yes\n"

    code, err = run_blocks(tmp_path, blocks, stdin=EditsThenConfirms())
    assert code == 1 and "changed after it was checked" in err and "No report was written" in err
    ordinal = 1 if which == "supplier_a.csv" else 2
    assert f"Input {ordinal} (" in err
    assert listing(tmp_path) == TWO_INPUTS


@pytest.mark.parametrize(
    ("b", "sheet", "expected"),
    [
        (b"not a zip", "Quotes", "Input 2 (supplier_b.xlsx): supplier_b.xlsx is not a valid .xlsx workbook"),
        (None, "quotes", "Input 2 (supplier_b.xlsx): "),
        (
            supplier_b_workbook(["Keyboard", "B", 2, "12,50", "USD", "3.00", "1.00"]),
            "Quotes",
            "Input 2 (supplier_b.xlsx): Row 2: unit_price",
        ),
        (
            supplier_b_workbook(header=["Product", "Supplier", "Quantity", "Price", "Currency code", "Freight", "Tax"]),
            "Quotes",
            'Input 2 (supplier_b.xlsx): Column "Shipping" (mapped to shipping)',
        ),
    ],
)
def test_a_malformed_second_supplier_writes_nothing(tmp_path, fake_quotes, b, sheet, expected):
    code, err = run_blocks(tmp_path, two_blocks(tmp_path, b=b, sheet=sheet), "--yes")
    assert code == 1, err
    assert "Cannot make a report from supplier_a.csv, supplier_b.xlsx. No report was written." in err
    assert expected in err and "Input 1" not in err
    assert listing(tmp_path) == TWO_INPUTS


def test_problems_in_every_input_are_listed_together(tmp_path, fake_quotes):
    blocks = two_blocks(tmp_path, a=SUPPLIER_A.replace("10.00", "ten"), b=b"not a zip")
    code, err = run_blocks(tmp_path, blocks, "--yes")
    assert code == 1
    assert "Input 1 (supplier_a.csv): Row 2: unit_price" in err and "Input 2 (supplier_b.xlsx): " in err


def test_each_sheet_belongs_to_its_own_input(tmp_path, fake_quotes):
    blocks = two_blocks(tmp_path)
    # The sheet given after A's CSV is A's, not B's: A refuses it and B has none.
    moved = blocks[:4] + ["--sheet", "Quotes"] + blocks[4:8]
    code, err = run_blocks(tmp_path, moved, "--yes")
    assert code == 1
    assert "Input 1 (supplier_a.csv): supplier_a.csv: --sheet is only for .xlsx files." in err
    assert "Input 2 (supplier_b.xlsx): " in err and "--sheet" in err
    assert listing(tmp_path) == TWO_INPUTS


def test_two_inputs_with_one_file_name_are_refused_before_reading(tmp_path, fake_quotes, monkeypatch):
    for folder in ("one", "two"):
        (tmp_path / folder).mkdir()
    _write(tmp_path / "one" / "quotes.csv", KEYBOARD)
    _write(tmp_path / "two" / "Quotes.CSV", KEYBOARD)

    def never(*a):
        raise AssertionError("read a file before the names were checked")

    monkeypatch.setattr(intake_module, "import_quotes", never)
    blocks = ["--profile", str(PROFILE), "--input", str(tmp_path / "one" / "quotes.csv")]
    blocks += ["--profile", str(PROFILE), "--input", str(tmp_path / "two" / "Quotes.CSV")]
    code, err = run_blocks(tmp_path, blocks, "--yes")
    assert code == 1 and "Inputs 1 and 2 have the same file name" in err
    assert str(tmp_path) not in err
    assert listing(tmp_path) == ["one", "two"]


@pytest.mark.parametrize(
    ("limit", "value", "expected"),
    [
        ("MAX_INPUTS", 1, "2 supplier files were given; at most 1"),
        ("MAX_TOTAL_ROWS", 1, "hold 2 quote rows; at most 1"),
        ("MAX_TOTAL_BYTES", 100, "add up to more than 0 MB"),
    ],
)
def test_the_run_as_a_whole_is_bounded(tmp_path, fake_quotes, monkeypatch, limit, value, expected):
    monkeypatch.setattr(intake_module, limit, value)
    code, err = run_blocks(tmp_path, two_blocks(tmp_path), "--yes")
    assert code == 1 and expected in err
    assert listing(tmp_path) == TWO_INPUTS


def test_the_report_may_not_be_written_over_any_input(tmp_path, fake_quotes):
    blocks = two_blocks(tmp_path)
    before = (tmp_path / "supplier_b_mapping.json").read_bytes()
    err = io.StringIO()
    code = main([*blocks, "--out", str(tmp_path / "supplier_b_mapping.json"), "--yes"], stderr=err)
    assert code == 1 and "already exists" in err.getvalue()
    assert (tmp_path / "supplier_b_mapping.json").read_bytes() == before


def test_two_suppliers_with_the_stand_in_engine_write_one_report(tmp_path, fake_quotes):
    calls = []
    real = fake_quotes.compare_sources
    fake_quotes.compare_sources = lambda sources: calls.append(len(sources)) or real(sources)
    code, err = run_blocks(tmp_path, two_blocks(tmp_path), answer="yes\n")
    assert code == 0, err
    assert calls == [2]
    report = json.loads((tmp_path / "report.json").read_bytes())
    assert [(o["id"], o["source"], o["row"]) for o in report["offers"]] == [
        ("1:2", "supplier_a.csv", 2),
        ("2:2", "supplier_b.xlsx", 2),
    ]
    assert listing(tmp_path) == ["report.json", *TWO_INPUTS]


def test_a_single_file_keeps_its_options_in_any_order(tmp_path, fake_quotes):
    src = _write(tmp_path / "supplier.csv", KEYBOARD)
    err = io.StringIO()
    args = ["--out", str(tmp_path / "report.json"), "--input", str(src), "--yes", "--profile", str(PROFILE)]
    assert main(args, stderr=err) == 0, err.getvalue()
    assert "Checked supplier.csv: 2 quote rows, compared by the quotes engine." in err.getvalue()


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (
            ["--profile", "a.json", "--profile", "b.json", "--input", "A.csv"],
            "must be followed directly by its --input",
        ),
        (["--profile", "a.json", "--input", "A.csv", "--input", "B.csv"], "must come directly after its own --profile"),
        (["--input", "A.csv", "--profile", "a.json", "--profile", "b.json", "--input", "B.csv"], "its own --profile"),
        (
            ["--profile", "a.json", "--input", "A.csv", "--out", "r.json", "--profile", "b.json"],
            "file 2 has no --input",
        ),
        (
            ["--profile", "a.json", "--out", "r.json", "--input", "A.csv", "--profile", "b.json", "--input", "B.csv"],
            "must be followed directly by its --input",
        ),
        (
            [
                "--profile",
                "a.json",
                "--input",
                "A.csv",
                "--profile",
                "b.json",
                "--input",
                "B.xlsx",
                "--yes",
                "--sheet",
                "Q",
            ],
            "--sheet must come directly after the --input",
        ),
        (
            ["--sheet", "Q", "--profile", "a.json", "--input", "A.csv", "--profile", "b.json", "--input", "B.xlsx"],
            "--sheet must come directly after the --input",
        ),
        (["--profile", "a.json", "--input", "A.csv", "--sheet", "Q", "--sheet", "R"], "--sheet must come directly"),
        (["--profile", "a.json", "--input", "A.csv", "--out", "r.json", "--out", "s.json"], "give --out exactly once"),
        (["--profile", "a.json", "--input", "A.csv", "--yes", "--yes"], "--yes is given more than once"),
        (["--profile", "a.json", "--input", "--yes"], "--input needs a value"),
        (["--profile", "a.json", "--input", "A.csv", "--shell", "x"], "unrecognized argument: --shell"),
    ],
)
def test_ambiguous_or_incomplete_blocks_are_usage_errors(tmp_path, args, expected):
    err = io.StringIO()
    out = [] if "--out" in args else ["--out", str(tmp_path / "r.json")]
    assert main([*args, *out], stderr=err) == 2
    assert expected in err.getvalue() and err.getvalue().startswith("usage:")
    assert listing(tmp_path) == []


def test_help_lists_the_block_form(capsys):
    assert main(["--help"]) == 0
    assert "--profile MAPPING.json --input SUPPLIER.csv|SUPPLIER.xlsx [--sheet SHEET] ...]" in capsys.readouterr().out


# Translation of several inputs (stand-in engine, runs without #299)


def _two_conversions():
    return [conversion_of(KEYBOARD, "a.csv"), conversion_of(MULTILINE, "b.csv")]


def test_each_input_gets_its_own_ordinal_and_rows():
    def win(report):
        report["groups"][0].update(winner="2:3", reason="lowest")

    report = translate(_two_conversions(), stand_in(win))
    assert [(o["id"], o["source"], o["row"]) for o in report["offers"]] == [
        ("1:2", "a.csv", 2),
        ("1:3", "a.csv", 3),
        ("2:2", "b.csv", 2),
        ("2:4", "b.csv", 4),
    ]
    assert report["groups"][0]["winner"] == "2:4"


def _swap_inputs(report):
    report["offers"][1], report["offers"][2] = report["offers"][2], report["offers"][1]


@pytest.mark.parametrize(
    ("edit", "expected"),
    [
        (lambda r: r["offers"][2].update(id="1:2"), "input 2 names a line that is not one of its quote rows"),
        (lambda r: r["offers"][2].update(source="a.csv", id="1:2"), "input 1 line 2 has two offers"),
        (lambda r: r["offers"][3].update(row=4, id="2:4"), "input 2 names a line that is not one of its quote rows"),
        (_swap_inputs, "not in input and row order"),
        (lambda r: r["offers"][2].update(source="B.CSV"), "names a file that is not an input"),
        (lambda r: r["issues"].append({"source": "b.csv", "row": 6, "message": "x"}), "issue for input 2 names a line"),
        (lambda r: r["issues"].append({"source": "c.csv", "row": None, "message": "x"}), "not an input"),
    ],
)
def test_evidence_mixed_up_between_inputs_is_refused(edit, expected):
    with pytest.raises(QuoteIntakeError, match=expected):
        translate(_two_conversions(), stand_in(edit))


def test_translate_refuses_two_inputs_with_one_name():
    with pytest.raises(QuoteIntakeError, match="same file name"):
        translate([conversion_of(KEYBOARD, "a.csv"), conversion_of(KEYBOARD, "A.csv")], stand_in())


def test_the_two_supplier_examples_are_the_synthetic_ones_these_tests_describe():
    assert A_CSV.read_bytes() == SUPPLIER_A.encode()
    assert B_XLSX.read_bytes() == supplier_b_workbook()
    for mapping in (A_MAP, B_MAP):
        assert json.loads(mapping.read_bytes())["kind"] == "quote_column_mapping"
    assert parse_profile(A_MAP.read_bytes()) != parse_profile(B_MAP.read_bytes())
