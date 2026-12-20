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
    (src,) = sources
    lines = src.data.decode().splitlines()
    offers = []
    for line_no, line in enumerate(lines[1:], start=2):
        s, item, q, p, c, sh, t = line.split(",")
        offers.append(
            {
                "id": f"1:{line_no}",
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
    ids = [o["id"] for o in offers]
    issues = [
        {"source": src.name, "row": 3, "message": "stand-in issue"},
        {"source": src.name, "row": None, "message": "x"},
    ]
    return {
        "version": 1,
        "offers": offers,
        "groups": [{"item": "Keyboard", "ids": ids, "winner": None, "reason": "tie"}],
        "issues": issues,
    }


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
    report = translate(conversion_of(MULTILINE, "m.csv"), stand_in())
    assert [(o["id"], o["row"]) for o in report["offers"]] == [("1:2", 2), ("1:4", 4)]
    assert report["groups"][0]["ids"] == ["1:2", "1:4"]
    assert [i["row"] for i in report["issues"]] == [4, None]  # engine line 3 is source line 4
    assert list(report) == ["version", "offers", "groups", "issues"]


def test_the_winner_is_translated_too():
    def win(report):
        report["groups"][0].update(winner="1:3", reason="lowest")

    report = translate(conversion_of(MULTILINE), stand_in(win))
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
        (lambda r: r["offers"][0].update(note="x"), "unexpected fields or another file name"),
        (lambda r: r["offers"][0].update(source="other.csv"), "unexpected fields or another file name"),
        (lambda r: r["offers"][0].update(row=9, id="1:9"), "names a line that is not one quote row"),
        (lambda r: r["offers"][0].update(row=1, id="1:1"), "names a line that is not one quote row"),
        (lambda r: r["offers"][0].update(row="2"), "names a line that is not one quote row"),
        (lambda r: r["offers"][0].update(id="2:2"), "names a line that is not one quote row"),
        (lambda r: r["offers"][1].update(supplier="A"), "does not hold that row's values"),
        (lambda r: r["offers"].append(dict(r["offers"][0])), "line 2 has two offers"),
        (_drop_last_offer, "2 rows were imported but 1 offers came back"),
        (lambda r: r["groups"][0].update(colour="x"), "a group has unexpected fields"),
        (lambda r: r["groups"][0]["ids"].append("1:7"), "names an offer that is not in the report"),
        (lambda r: r["groups"][0].update(ids=["1:2"], winner="1:3"), "winner is not one of its offers"),
        (lambda r: r["groups"][0]["ids"].pop(), "in no group or in more than one"),
        (lambda r: r["groups"].append(dict(r["groups"][0])), "in no group or in more than one"),
        (lambda r: r["issues"][0].update(source="x.csv"), "issue has unexpected fields or another file name"),
        (lambda r: r["issues"][0].update(row=12), "issue names a line that is not one source row"),
        (lambda r: r["issues"][0].update(row=True), "issue names a line that is not one source row"),
    ],
)
def test_evidence_that_cannot_be_placed_on_one_source_row_is_refused(edit, expected):
    with pytest.raises(QuoteIntakeError, match=expected):
        translate(conversion_of(KEYBOARD), stand_in(edit))


def test_rows_out_of_order_or_spanning_lines_are_refused():
    conv = conversion_of(KEYBOARD)
    swapped = type(conv)(conv.source, conv.sheet, conv.sha256, conv.profile, conv.rows[::-1])
    with pytest.raises(QuoteIntakeError, match="not in order"):
        translate(swapped, stand_in())
    broken = type(conv.rows[0])(("A\nB", *conv.rows[0].values[1:]), conv.rows[0].source_row)
    spanning = type(conv)(conv.source, conv.sheet, conv.sha256, conv.profile, (broken, conv.rows[1]))
    with pytest.raises(QuoteIntakeError, match="spans more than one line"):
        translate(spanning, stand_in())


def test_the_canonical_csv_goes_to_the_engine_in_memory_only(tmp_path, monkeypatch):
    seen = []

    def compare(sources):
        seen.extend(sources)
        return stand_in_report(sources)

    src = _write(tmp_path / "s.csv", MULTILINE)
    intake = make_report(PROFILE, src, engine=Engine(FakeSource, compare))
    (only,) = seen
    assert only.name == "s.csv" and only.data == intake.conversion.csv_text().encode()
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
    with pytest.raises(SystemExit) as info:
        main(["--input", "x.csv"], stderr=io.StringIO())
    assert info.value.code == 2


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
