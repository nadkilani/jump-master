"""Quote import contract v1: supplier CSV and .xlsx to canonical quote CSV (freefall.quote_import).

Offline. Workbooks are built here from their XML parts, so the tests need no
spreadsheet library. Totals are worked out here from the contract formula
(quantity * unit_price + shipping + tax) rather than imported from the
comparison engine, which is not merged.
"""

from __future__ import annotations

import ast
import csv
import importlib
import io
import json
import zipfile
from decimal import Decimal
from pathlib import Path

import pytest

from freefall.quote_import import (
    CANONICAL,
    QuoteImportError,
    convert,
    import_quotes,
    parse_profile,
    read_csv_bytes,
    read_source,
    read_xlsx_bytes,
    write_outputs,
)
from freefall.quote_import import sources
from freefall.quote_import.cli import main

convert_module = importlib.import_module("freefall.quote_import.convert")

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "freefall" / "quote_import"
EXAMPLES = PACKAGE / "examples"

# The profile exactly as the contract and the mapping page (#302) write it.
PROFILE_TEXT = (
    '{"version":1,"kind":"quote_column_mapping","columns":{"supplier":"Vendor","item":"Part",'
    '"quantity":"Count","unit_price":"Each","currency":"Currency","shipping":"Freight","tax":"Tax"}}'
)
ACCEPTANCE = (
    "Vendor,Part,Count,Each,Currency,Freight,Tax\nA,Keyboard,2,10.00,USD,15.00,0.00\nB,Keyboard,2,12.50,USD,3.00,1.00\n"
)
CANONICAL_OUT = (
    "supplier,item,quantity,unit_price,currency,shipping,tax\n"
    "A,Keyboard,2,10.00,USD,15.00,0.00\n"
    "B,Keyboard,2,12.50,USD,3.00,1.00\n"
)
REORDERED = (
    "\ufeffNotes, Tax ,Freight,Currency,Each,Count,\tPart\t,Vendor,InternalCode\r\n"
    '"Ships Monday,\r\nmaybe",0.00,15.00,USD,10.00,2,Keyboard,A,X-1\r\n'
    ",1.00,3.00,USD,12.50,2,Keyboard,B,X-2\r\n"
)


def profile():
    return parse_profile(PROFILE_TEXT.encode())


def landed_totals(canonical_csv: str) -> dict[str, Decimal]:
    rows = csv.DictReader(io.StringIO(canonical_csv, newline=""))
    return {
        r["supplier"]: Decimal(r["quantity"]) * Decimal(r["unit_price"]) + Decimal(r["shipping"]) + Decimal(r["tax"])
        for r in rows
    }


def csv_problems(text: str | bytes, name: str = "supplier.csv") -> list[str]:
    data = text.encode() if isinstance(text, str) else text
    with pytest.raises(QuoteImportError) as info:
        convert(read_csv_bytes(data, name), profile())
    return info.value.problems


# A minimal .xlsx writer: just enough parts for Excel's reader and ours.

_NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
_RNS = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
# Style indexes: 0 general, 1 percent (built in), 2 date (built in), 3 custom "0.00%", 4 custom "0.00".
_STYLES = (
    f'<styleSheet {_NS}><numFmts count="2"><numFmt numFmtId="164" formatCode="0.00%"/>'
    '<numFmt numFmtId="165" formatCode="&quot;$&quot;#,##0.00"/></numFmts>'
    '<cellXfs count="5"><xf numFmtId="0"/><xf numFmtId="9"/><xf numFmtId="14"/><xf numFmtId="164"/>'
    '<xf numFmtId="165"/></cellXfs></styleSheet>'
)


def _col(n: int) -> str:
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def make_xlsx(
    sheets: dict[str, dict[int, list[object]]],
    *,
    extra_parts: dict[str, str] | None = None,
    content_types_extra: str = "",
    sheet_tail: str = "",
    shared_strings: bool = True,
) -> bytes:
    """Rows are {row number: cells}. A cell is a str (shared or inline string), an int or
    float (number), None (no cell), or a tuple (kind, value[, style]) for numbers with a
    style, formulas ("f"), booleans ("b") and errors ("e")."""
    strings: list[str] = []
    sheet_xml = {}
    for index, rows in enumerate(sheets.values(), start=1):
        xml_rows = []
        for number, cells in sorted(rows.items()):
            xml_cells = []
            for col, cell in enumerate(cells, start=1):
                ref = f"{_col(col)}{number}"
                if cell is None:
                    continue
                if isinstance(cell, str):
                    if shared_strings:
                        strings.append(cell)
                        xml_cells.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
                    else:
                        xml_cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{_esc(cell)}</t></is></c>')
                elif isinstance(cell, (int, float)):
                    xml_cells.append(f'<c r="{ref}"><v>{cell}</v></c>')
                else:
                    kind, value, *style = cell  # type: ignore[misc]
                    s = f' s="{style[0]}"' if style else ""
                    if kind == "n":
                        xml_cells.append(f'<c r="{ref}"{s}><v>{value}</v></c>')
                    elif kind == "f":
                        xml_cells.append(f'<c r="{ref}"><f>{_esc(value)}</f><v>2</v></c>')
                    else:
                        xml_cells.append(f'<c r="{ref}" t="{kind}"><v>{value}</v></c>')
            xml_rows.append(f'<row r="{number}">{"".join(xml_cells)}</row>')
        sheet_xml[index] = (
            f'<?xml version="1.0" encoding="UTF-8"?><worksheet {_NS}><sheetData>{"".join(xml_rows)}</sheetData>'
            f"{sheet_tail}</worksheet>"
        )
    names = list(sheets)
    workbook = (
        f'<?xml version="1.0" encoding="UTF-8"?><workbook {_NS} {_RNS}><sheets>'
        + "".join(f'<sheet name="{_esc(n)}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(names, start=1))
        + "</sheets></workbook>"
    )
    rels = "".join(
        f'<Relationship Id="rId{i}" Type="{_REL}/worksheet" Target="worksheets/sheet{i}.xml"/>'
        for i in range(1, len(names) + 1)
    )
    rels += f'<Relationship Id="rIdS" Type="{_REL}/styles" Target="styles.xml"/>'
    rels += f'<Relationship Id="rIdT" Type="{_REL}/sharedStrings" Target="/xl/sharedStrings.xml"/>'
    pkg = "http://schemas.openxmlformats.org/package/2006/relationships"
    parts = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/'
            'content-types"><Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.'
            f'spreadsheetml.sheet.main+xml"/>{content_types_extra}</Types>'
        ),
        "_rels/.rels": (
            f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{pkg}"><Relationship Id="rId1" '
            f'Type="{_REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>'
        ),
        "xl/workbook.xml": workbook,
        "xl/_rels/workbook.xml.rels": f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{pkg}">{rels}'
        "</Relationships>",
        "xl/styles.xml": _STYLES,
        "xl/sharedStrings.xml": f"<sst {_NS}>" + "".join(f"<si><t>{_esc(s)}</t></si>" for s in strings) + "</sst>",
    }
    for i, xml in sheet_xml.items():
        parts[f"xl/worksheets/sheet{i}.xml"] = xml
    parts.update(extra_parts or {})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in parts.items():
            zf.writestr(name, text)
    return buf.getvalue()


HEADER = ["Vendor", "Part", "Count", "Each", "Currency", "Freight", "Tax"]


def quotes_sheet(**overrides: object) -> dict[int, list[object]]:
    """The acceptance quotes in reordered columns, with numbers stored as text (as Excel keeps typed text)."""
    rows: dict[int, list[object]] = {
        1: ["Tax", "Freight", "Currency", "Each", "Count", "Part", "Vendor", "Comment"],
        2: ["0.00", "15.00", "USD", "10.00", 2, "Keyboard", "A", "first"],
        3: ["1.00", "3.00", "USD", "12.50", 2, "Keyboard", "B", None],
    }
    rows.update(overrides)  # type: ignore[arg-type]
    return rows


def xlsx_problems(data: bytes, sheet: str | None = "Quotes") -> list[str]:
    with pytest.raises(QuoteImportError) as info:
        convert(read_xlsx_bytes(data, "supplier.xlsx", sheet), profile())
    return info.value.problems


# Profile


def test_contract_profile_parses_and_saves_only_the_mapping():
    p = profile()
    assert [k for k, _ in p.columns] == list(CANONICAL)
    assert p.source("shipping") == "Freight"
    assert p.to_json() == json.loads(PROFILE_TEXT)
    assert json.loads(p.dumps()) == json.loads(PROFILE_TEXT)
    assert set(json.loads(p.dumps())) == {"version", "kind", "columns"}
    # The example profile shipped here is byte for byte the one in #302.
    assert (EXAMPLES / "profile.json").read_text() == p.dumps()


def test_profile_accepts_keys_in_any_order_and_trims_ascii_edges():
    cols = json.loads(PROFILE_TEXT)["columns"]
    shuffled = {k: cols[k] for k in reversed(CANONICAL)}
    shuffled["tax"] = " \tTax\t "
    p = parse_profile(json.dumps({"columns": shuffled, "kind": "quote_column_mapping", "version": 1}).encode())
    assert p == profile()


def _with(**columns: object) -> bytes:
    base = json.loads(PROFILE_TEXT)
    base["columns"].update(columns)
    return json.dumps(base).encode()


@pytest.mark.parametrize(
    "data, expected",
    [
        (b"{broken", "not valid JSON"),
        (b"[]", "must be a JSON object"),
        (b"\xff\xfe", "not UTF-8"),
        (PROFILE_TEXT.replace('"version":1', '"version":2').encode(), "version must be 1"),
        (PROFILE_TEXT.replace('"version":1', '"version":true').encode(), "version must be 1"),
        (PROFILE_TEXT.replace("quote_column_mapping", "other").encode(), "kind must be"),
        (PROFILE_TEXT.replace('{"version"', '{"rows":[],"version"').encode(), 'Unexpected top-level key "rows"'),
        (PROFILE_TEXT.replace('{"version"', '{"file_path":"a.csv","version"').encode(), "Unexpected top-level key"),
        (PROFILE_TEXT.replace('{"version"', '{"version":1,"version"').encode(), 'duplicate key "version"'),
        (PROFILE_TEXT.replace(',"tax":"Tax"', "").encode(), 'Missing canonical column "tax"'),
        (PROFILE_TEXT.replace('"tax":"Tax"', '"tax":"Tax","price":"P"').encode(), 'Unexpected column key "price"'),
        (PROFILE_TEXT.replace('"columns":{', '"columns":[').replace("}}", "]}").encode(), "not valid JSON"),
        (PROFILE_TEXT.replace('"columns":{"supplier"', '"columns":5,"x":{"supplier"').encode(), "must be a JSON"),
        (_with(tax="Freight"), "mapped twice"),
        (_with(shipping="   "), "is empty"),
        (_with(shipping=7), "must be a header name"),
        (_with(tax="freight"), "differ only by case or spacing"),
        (_with(tax="Tax\u00a0"), "non-ASCII space"),
        (_with(tax="T\nax"), "control characters"),
        (b"{" + b" " * (64 * 1024) + b"}", "larger than"),
        (b'{"version": NaN}', "not valid JSON"),
    ],
)
def test_invalid_profiles_are_refused(data, expected):
    with pytest.raises(QuoteImportError) as info:
        parse_profile(data)
    assert expected in str(info.value)


# CSV conversion


def test_acceptance_csv_converts_and_the_comparison_prefers_b():
    result = convert(read_csv_bytes(ACCEPTANCE.encode(), "acceptance.csv"), profile())
    assert result.csv_text() == CANONICAL_OUT
    totals = landed_totals(result.csv_text())
    assert totals == {"A": Decimal("35.00"), "B": Decimal("29.00")}
    assert result.provenance()["rows"] == [
        {"output_line": 2, "source_row": 2},
        {"output_line": 3, "source_row": 3},
    ]


def test_reordered_columns_with_bom_crlf_padding_and_extras_give_the_same_result():
    result = convert(read_csv_bytes(REORDERED.encode(), "reordered.csv"), profile())
    assert result.csv_text() == CANONICAL_OUT
    assert landed_totals(result.csv_text())["B"] < landed_totals(result.csv_text())["A"]
    prov = result.provenance()
    assert prov["source"] == {"file": "reordered.csv", "sheet": None, "sha256": prov["source"]["sha256"]}
    # The first record spans lines 2 and 3 (a quoted line break in Notes), so B starts on line 4.
    assert [r["source_row"] for r in prov["rows"]] == [2, 4]


def test_example_files_match_the_tests():
    assert (EXAMPLES / "acceptance_supplier.csv").read_text() == ACCEPTANCE
    for name in ("acceptance_supplier.csv", "reordered_supplier.csv"):
        result = import_quotes(EXAMPLES / "profile.json", EXAMPLES / name)
        assert result.csv_text() == CANONICAL_OUT
    with pytest.raises(QuoteImportError, match='"Freight"'):
        import_quotes(EXAMPLES / "profile.json", EXAMPLES / "missing_freight.csv")


def test_values_are_trimmed_but_decimal_text_is_kept_and_quoting_round_trips():
    text = 'Vendor,Part,Count,Each,Currency,Freight,Tax\n" A ","Keyboard, ""pro""",2, 10.500000 ,USD,0,0.0\n'
    out = convert(read_csv_bytes(text.encode(), "s.csv"), profile()).csv_text()
    assert out.splitlines()[1] == 'A,"Keyboard, ""pro""",2,10.500000,USD,0,0.0'
    assert next(csv.reader(io.StringIO(out.splitlines()[1]))) == [
        "A",
        'Keyboard, "pro"',
        "2",
        "10.500000",
        "USD",
        "0",
        "0.0",
    ]


def test_trailing_blank_lines_are_ignored():
    out = convert(read_csv_bytes((ACCEPTANCE + "\n,,,,,,\n\n").encode(), "s.csv"), profile())
    assert len(out.rows) == 2


def test_missing_freight_column_blocks_and_names_the_column():
    problems = csv_problems(
        "Vendor,Part,Count,Each,Currency,Tax\nA,Keyboard,2,10.00,USD,0.00\nB,Keyboard,2,12.50,USD,1.00\n"
    )
    assert problems[0] == 'Column "Freight" (mapped to shipping) is not in the header of supplier.csv.'
    assert '"Tax"' in problems[1] and "nothing is guessed" in problems[1]


def test_case_only_header_mismatch_is_not_guessed():
    problems = csv_problems(ACCEPTANCE.replace("Freight", "freight"))
    assert 'Found "freight"; header names are case sensitive.' in problems[0]


@pytest.mark.parametrize(
    "header, expected",
    [
        ("Vendor,Part,Count,Each,Currency,Freight,Tax,Vendor", 'Header "Vendor" appears in columns 1 and 8'),
        ("Vendor,vendor,Part,Count,Each,Currency,Freight,Tax", "differ only by case or spacing"),
        ("Vendor,Part,Count,Each,Currency,Freight,Tax,Unit  cost,unit cost", "differ only by case or spacing"),
        ("Vendor,,Part,Count,Each,Currency,Freight,Tax", "Column 2 has an empty header"),
        ("Vendor\u00a0,Part,Count,Each,Currency,Freight,Tax", "non-ASCII space"),
        ("Vendor,Part,Count,Each,Currency,Freight,Tax," + "x" * 201, "longer than 200"),
    ],
)
def test_bad_headers_are_refused(header, expected):
    columns = header.count(",") + 1
    problems = csv_problems(header + "\n" + ",".join(["1"] * columns) + "\n")
    assert any(expected in p for p in problems), problems


@pytest.mark.parametrize(
    "data, expected",
    [
        ('Vendor,Part\nA,"Keyboard\n', "line 2 has a quoted field that is never closed"),
        ('Vendor,Part\nA,Key"board\n', 'line 2 has a " inside a field'),
        ('Vendor,Part\nA,"Key"board\n', "line 2 has text right after a closing quote"),
        (b"Vendor,Part\nA,Key\xffboard\n", "line 2 is not UTF-8"),
        ("Vendor,Part\rA,B\r", "line 1 ends with a lone carriage return"),
        ("", "is empty"),
        ("Vendor,Part\x00\n", "NUL"),
        (b"PK\x03\x04rest", "looks like an Excel workbook"),
        ("a" + ",a" * 200 + "\n", "more than 200 columns"),
    ],
)
def test_malformed_csv_is_refused_with_a_line_number(data, expected):
    assert expected in "\n".join(csv_problems(data))


@pytest.mark.parametrize(
    "row, expected",
    [
        ("A,Keyboard,2,10.00,USD,,0.00", 'Row 2: shipping (column "Freight") is missing.'),
        ("A,Keyboard,2,10.00,USD,15.00,", 'Row 2: tax (column "Tax") is missing.'),
        ("A,Keyboard,2,10.00,USD,15.00,8%", "never percentages"),
        ("=HYPERLINK(1),Keyboard,2,10.00,USD,15.00,0.00", "starts like a spreadsheet formula"),
        ("A,@SUM(1),2,10.00,USD,15.00,0.00", "starts like a spreadsheet formula"),
        ("A,Keyboard,2.5,10.00,USD,15.00,0.00", "whole number from 1 to 999999999"),
        ("A,Keyboard,0,10.00,USD,15.00,0.00", "whole number"),
        ("A,Keyboard,2,0.00,USD,15.00,0.00", "must be above 0"),
        ("A,Keyboard,2,-1.00,USD,15.00,0.00", "plain decimal"),
        ('A,Keyboard,2,"1,000.00",USD,15.00,0.00', "plain decimal"),
        ("A,Keyboard,2,$10.00,USD,15.00,0.00", "plain decimal"),
        ("A,Keyboard,2,1e3,USD,15.00,0.00", "plain decimal"),
        ("A,Keyboard,2,10.0000001,USD,15.00,0.00", "plain decimal"),
        ("A,Keyboard,2,10.00,usd,15.00,0.00", "three-letter code"),
        ('A,"Key\nboard",2,10.00,USD,15.00,0.00', "line-break"),
        ("A,Key\u202eboard,2,10.00,USD,15.00,0.00", "text-direction"),
        ("A," + "k" * 201 + ",2,10.00,USD,15.00,0.00", "longer than 200"),
        ("A," + "k" * 1001 + ",2,10.00,USD,15.00,0.00", "longer than 1000"),
        ("A,Keyboard,2,10.00,USD,15.00", "Row 2: has 6 fields; the header has 7."),
    ],
)
def test_bad_values_are_refused_without_echoing_them(row, expected):
    problems = csv_problems("Vendor,Part,Count,Each,Currency,Freight,Tax\n" + row + "\n")
    assert any(expected in p for p in problems), problems
    for secret in ("HYPERLINK", "SUM", "10.0000001", "1,000.00", "usd", "8%", "kkkk"):
        assert all(secret not in p for p in problems)


def test_every_bad_row_is_reported_and_an_empty_row_between_quotes_blocks():
    problems = csv_problems(
        "Vendor,Part,Count,Each,Currency,Freight,Tax\nA,Keyboard,2,10.00,USD,,0.00\n,,,,,,\nB,Keyboard,x,1,USD,1,1\n"
    )
    assert problems == [
        'Row 2: shipping (column "Freight") is missing.',
        "Row 3: is empty. Remove empty rows between quote rows.",
        'Row 4: quantity (column "Count") must be a whole number from 1 to 999999999.',
    ]


def test_header_only_file_is_refused():
    assert csv_problems("Vendor,Part,Count,Each,Currency,Freight,Tax\n") == [
        "supplier.csv has a header but no quote rows."
    ]


def test_long_error_lists_are_cut_short():
    rows = "".join("A,Keyboard,2,10.00,USD,,0.00\n" for _ in range(25))
    with pytest.raises(QuoteImportError) as info:
        convert(read_csv_bytes(("Vendor,Part,Count,Each,Currency,Freight,Tax\n" + rows).encode(), "s.csv"), profile())
    assert len(info.value.problems) == 25
    assert str(info.value).splitlines()[-1] == "... and 5 more"


def test_size_and_row_bounds(tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "MAX_ROWS", 3)
    assert "more than 3 rows" in csv_problems(ACCEPTANCE + "C,K,1,1,USD,1,1\nD,K,1,1,USD,1,1\nE,K,1,1,USD,1,1\n")[0]
    monkeypatch.setattr(sources, "MAX_FILE_BYTES", 10)
    path = tmp_path / "big.csv"
    path.write_text(ACCEPTANCE)
    with pytest.raises(QuoteImportError, match="larger than"):
        read_source(path)


@pytest.mark.parametrize(
    "name, sheet, expected",
    [
        ("quotes.xlsm", None, ".xlsm files are not read"),
        ("quotes.xls", "S", ".xls files are not read"),
        ("quotes.txt", None, "only .csv and .xlsx"),
        ("quotes.csv", "S", "--sheet is only for .xlsx"),
        ("absent.csv", None, "absent.csv was not found"),
    ],
)
def test_unsupported_inputs(tmp_path, name, sheet, expected):
    with pytest.raises(QuoteImportError, match=expected):
        read_source(tmp_path / name, sheet)


# Excel


def test_xlsx_round_trip_with_reordered_columns_and_provenance(tmp_path):
    data = make_xlsx({"Notes": {1: ["ignore me"]}, "Quotes": quotes_sheet()})
    path = tmp_path / "supplier.xlsx"
    path.write_bytes(data)
    result = import_quotes(EXAMPLES / "profile.json", path, sheet="Quotes")
    assert result.csv_text() == CANONICAL_OUT
    prov = result.provenance()
    assert prov["source"]["file"] == "supplier.xlsx" and prov["source"]["sheet"] == "Quotes"
    assert [r["source_row"] for r in prov["rows"]] == [2, 3]
    # Written CSV reads back through the same layer with an identity mapping.
    out, trail = tmp_path / "q.csv", tmp_path / "q.json"
    write_outputs(result, out, trail)
    identity = parse_profile(
        json.dumps({"version": 1, "kind": "quote_column_mapping", "columns": {c: c for c in CANONICAL}}).encode()
    )
    again = convert(read_source(out), identity)
    assert again.csv_text() == CANONICAL_OUT
    assert json.loads(trail.read_text()) == prov


def test_xlsx_inline_strings_numbers_and_styles_that_are_plain_numbers():
    rows = {1: HEADER, 2: ["B", "Keyboard", 2, ("n", "12.5", 4), "USD", 3, 1], 9: [None]}
    result = convert(read_xlsx_bytes(make_xlsx({"Quotes": rows}, shared_strings=False), "s.xlsx", "Quotes"), profile())
    # Numbers arrive as Excel stores them ("$#,##0.00" shows 12.50, the cell holds 12.5).
    assert result.csv_text().splitlines()[1] == "B,Keyboard,2,12.5,USD,3,1"
    assert result.rows[0].source_row == 2
    assert landed_totals(result.csv_text()) == {"B": Decimal("29.0")}


def test_xlsx_missing_row_between_quotes_is_an_empty_row():
    rows = {1: HEADER, 3: ["B", "Keyboard", 2, "12.50", "USD", "3.00", "1.00"]}
    assert xlsx_problems(make_xlsx({"Quotes": rows})) == ["Row 2: is empty. Remove empty rows between quote rows."]


@pytest.mark.parametrize(
    "cell, expected",
    [
        (("n", "0.08", 1), "formatted as a percentage"),
        (("n", "0.08", 3), "formatted as a percentage"),
        (("n", "45000", 2), "formatted as a date"),
        (("b", "1"), "TRUE/FALSE"),
        (("e", "#N/A"), "Excel error value"),
        (("n", "0.30000000000000004"), "plain decimal"),
        (("n", "1E-3"), "plain decimal"),
        (None, 'tax (column "Tax") is missing'),
    ],
)
def test_xlsx_cells_that_are_not_plain_amounts_are_refused(cell, expected):
    sheet = quotes_sheet()
    sheet[3] = [cell, "3.00", "USD", "12.50", 2, "Keyboard", "B"]
    problems = xlsx_problems(make_xlsx({"Quotes": sheet}))
    assert any(expected in p and p.startswith("Row 3:") for p in problems), problems


def test_xlsx_item_in_scientific_notation_is_refused():
    sheet = quotes_sheet()
    sheet[2] = ["0.00", "15.00", "USD", "10.00", 2, ("n", "1.23E+15"), "A"]
    assert "scientific notation" in xlsx_problems(make_xlsx({"Quotes": sheet}))[0]


def test_xlsx_value_past_the_last_header_is_refused():
    sheet = quotes_sheet()
    sheet[2] = sheet[2] + ["stray"]
    assert xlsx_problems(make_xlsx({"Quotes": sheet}))[0] == "Row 2: has 9 fields; the header has 8."


@pytest.mark.parametrize(
    "kwargs, expected",
    [
        ({"extra_parts": {"xl/vbaProject.bin": "x"}}, "contains macros"),
        ({"extra_parts": {"xl/externalLinks/externalLink1.xml": "<x/>"}}, "external links"),
        ({"extra_parts": {"xl/connections.xml": "<x/>"}}, "data connections"),
        ({"extra_parts": {"xl/embeddings/oleObject1.bin": "x"}}, "embedded objects"),
        (
            {
                "content_types_extra": '<Override PartName="/a" ContentType="application/vnd.ms-excel.sheet.macroEnabled.main+xml"/>'
            },
            "macro-enabled",
        ),
        ({"sheet_tail": '<mergeCells count="1"><mergeCell ref="A2:A3"/></mergeCells>'}, "merged cells"),
        ({"extra_parts": {"xl/worksheets/sheet1.xml": '<!DOCTYPE x [<!ENTITY a "b">]><worksheet/>'}}, "document type"),
        (
            {"extra_parts": {"xl/workbook.xml": '<workbook xmlns="http://purl.oclc.org/ooxml/spreadsheetml/main"/>'}},
            "Strict Open XML",
        ),
        ({"extra_parts": {"xl/worksheets/sheet1.xml": "<worksheet"}}, "damaged part"),
    ],
)
def test_xlsx_active_or_unsupported_content_is_refused(kwargs, expected):
    assert expected in "\n".join(xlsx_problems(make_xlsx({"Quotes": quotes_sheet()}, **kwargs)))


def _sheet_rels(rel_type: str) -> dict[str, str]:
    pkg = "http://schemas.openxmlformats.org/package/2006/relationships"
    rel = f'<Relationship Id="rId1" Type="{_REL}/{rel_type}" Target="https://example.invalid/" TargetMode="External"/>'
    return {"xl/worksheets/_rels/sheet1.xml.rels": f'<Relationships xmlns="{pkg}">{rel}</Relationships>'}


def test_xlsx_hyperlinks_are_fine_but_other_outside_links_are_refused():
    ok = make_xlsx({"Quotes": quotes_sheet()}, extra_parts=_sheet_rels("hyperlink"))
    assert convert(read_xlsx_bytes(ok, "s.xlsx", "Quotes"), profile()).csv_text() == CANONICAL_OUT
    bad = make_xlsx({"Quotes": quotes_sheet()}, extra_parts=_sheet_rels("oleObject"))
    assert 'has outside links on sheet "Quotes"' in xlsx_problems(bad)[0]


def test_xlsx_with_a_formula_anywhere_on_the_sheet_is_refused():
    sheet = quotes_sheet()
    sheet[5] = [None, None, None, None, None, None, None, ("f", "SUM(E2:E3)")]
    problems = xlsx_problems(make_xlsx({"Quotes": sheet}))
    assert problems == [
        'supplier.xlsx: sheet "Quotes" has formulas (first at H5). Copy the sheet, paste values only, '
        "and save it as a new .xlsx."
    ]


def test_xlsx_sheet_must_be_named_exactly():
    data = make_xlsx({"Notes": {1: ["x"]}, "Quotes": quotes_sheet()})
    assert xlsx_problems(data, "quotes") == [
        'supplier.xlsx has no sheet "quotes". Sheets: "Notes", "Quotes". Did you mean "Quotes"? '
        "Sheet names must match exactly."
    ]
    assert 'give the sheet to read with --sheet NAME. Sheets: "Notes", "Quotes".' in xlsx_problems(data, None)[0]


def test_xlsx_header_must_be_in_row_one_and_file_must_be_a_workbook():
    assert "row 1 of sheet" in xlsx_problems(make_xlsx({"Quotes": {2: HEADER, 3: ["A"] * 7}}))[0]
    assert "not a valid .xlsx" in xlsx_problems(b"not a zip")[0]
    empty = io.BytesIO()
    with zipfile.ZipFile(empty, "w") as zf:
        zf.writestr("hello.txt", "x")
    assert "missing its [Content_Types].xml" in xlsx_problems(empty.getvalue())[0]


# Writing and the command line


def _run(tmp_path, *extra: str, answer: str = "", input_name: str = "supplier.csv", content: str = REORDERED):
    src = tmp_path / input_name
    if not src.exists():
        src.write_text(content, encoding="utf-8", newline="")
    err = io.StringIO()
    args = ["--profile", str(EXAMPLES / "profile.json"), "--input", str(src)]
    args += ["--out", str(tmp_path / "quotes.csv"), "--provenance", str(tmp_path / "quotes.json"), *extra]
    code = main(args, stdin=io.StringIO(answer), stderr=err)
    return code, err.getvalue()


def test_cli_writes_both_files_after_typed_confirmation(tmp_path):
    code, err = _run(tmp_path, answer="yes\n")
    assert code == 0, err
    assert (tmp_path / "quotes.csv").read_bytes() == CANONICAL_OUT.encode()
    trail = json.loads((tmp_path / "quotes.json").read_text())
    assert trail["kind"] == "quote_import_provenance" and trail["source"]["file"] == "supplier.csv"
    assert "Type yes" in err and 'shipping   <- "Freight"' in err
    # Neither the provenance nor the messages carry prices or folders.
    assert "15.00" not in (tmp_path / "quotes.json").read_text() and str(tmp_path) not in json.dumps(trail)
    assert "15.00" not in err


@pytest.mark.parametrize("answer", ["", "no\n", "n\n", "maybe\n"])
def test_cli_writes_nothing_without_confirmation(tmp_path, answer):
    code, err = _run(tmp_path, answer=answer)
    assert code == 1 and "Not confirmed. Nothing was written." in err
    assert not (tmp_path / "quotes.csv").exists() and not (tmp_path / "quotes.json").exists()


def test_cli_yes_flag_and_xlsx_sheet(tmp_path):
    (tmp_path / "supplier.xlsx").write_bytes(make_xlsx({"Quotes": quotes_sheet()}))
    code, err = _run(tmp_path, "--sheet", "Quotes", "--yes", input_name="supplier.xlsx")
    assert code == 0, err
    assert 'sheet "Quotes" of supplier.xlsx' in err
    assert json.loads((tmp_path / "quotes.json").read_text())["source"]["sheet"] == "Quotes"


def test_cli_missing_freight_writes_nothing(tmp_path):
    code, err = _run(tmp_path, "--yes", content=(EXAMPLES / "missing_freight.csv").read_text())
    assert code == 1
    assert 'Column "Freight" (mapped to shipping) is not in the header' in err and "Nothing was written" in err
    assert sorted(p.name for p in tmp_path.iterdir()) == ["supplier.csv"]


@pytest.mark.parametrize("existing", ["quotes.csv", "quotes.json"])
def test_cli_refuses_to_overwrite_and_leaves_the_other_file_uncreated(tmp_path, existing):
    (tmp_path / existing).write_text("keep me")
    code, err = _run(tmp_path, "--yes")
    assert code == 1 and f"{existing} already exists" in err
    assert (tmp_path / existing).read_text() == "keep me"
    other = "quotes.json" if existing == "quotes.csv" else "quotes.csv"
    assert not (tmp_path / other).exists()


def test_cli_bad_output_paths(tmp_path):
    src = tmp_path / "supplier.csv"
    src.write_text(ACCEPTANCE)
    base = ["--profile", str(EXAMPLES / "profile.json"), "--input", str(src)]
    same = base + ["--out", str(tmp_path / "a"), "--provenance", str(tmp_path / "a"), "--yes"]
    assert main(same, stderr=io.StringIO()) == 1
    err = io.StringIO()
    nodir = base + ["--out", str(tmp_path / "no" / "a.csv"), "--provenance", str(tmp_path / "b.json"), "--yes"]
    assert main(nodir, stderr=err) == 1 and "folder for a.csv does not exist" in err.getvalue()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["supplier.csv"]


def test_cli_usage_error_exits_2(tmp_path):
    with pytest.raises(SystemExit) as info:
        main(["--input", "x.csv"], stderr=io.StringIO())
    assert info.value.code == 2


def test_a_failed_second_write_removes_the_first(tmp_path, monkeypatch):
    result = convert(read_csv_bytes(ACCEPTANCE.encode(), "s.csv"), profile())
    real_open = open
    calls = []

    def flaky_open(path, mode="r", *args, **kwargs):
        calls.append(path)
        if len(calls) == 2:
            raise OSError(28, "No space left on device")
        return real_open(path, mode, *args, **kwargs)

    monkeypatch.setattr("builtins.open", flaky_open)
    with pytest.raises(QuoteImportError, match="No space left on device"):
        write_outputs(result, tmp_path / "q.csv", tmp_path / "q.json")
    monkeypatch.undo()
    assert list(tmp_path.iterdir()) == []


def test_a_file_that_appears_mid_write_is_never_replaced(tmp_path, monkeypatch):
    result = convert(read_csv_bytes(ACCEPTANCE.encode(), "s.csv"), profile())
    monkeypatch.setattr(convert_module, "check_outputs", lambda *a: None)
    (tmp_path / "q.json").write_text("someone else's")
    with pytest.raises(QuoteImportError, match="q.json appeared while writing"):
        write_outputs(result, tmp_path / "q.csv", tmp_path / "q.json")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["q.json"]
    assert (tmp_path / "q.json").read_text() == "someone else's"


def test_the_package_imports_nothing_that_reaches_the_network():
    banned = {"socket", "urllib", "http", "ssl", "requests", "httpx", "subprocess", "ftplib", "smtplib"}
    for path in PACKAGE.glob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module or ""]
            for name in names:
                assert name.split(".")[0] not in banned, f"{path.name} imports {name}"
