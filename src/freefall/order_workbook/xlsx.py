"""A small .xlsx writer and reader, standard library only.

The writer emits text as inline strings and whole numbers as plain values, and
nothing else: no formulas, shared strings, macros, links or document
properties. Text that a spreadsheet could read as a formula when it is copied
out or retyped gets a leading apostrophe, so it always shows as written.

The reader exists to check the writer. It accepts only that same narrow shape
and returns the cell values, so a workbook can be compared, cell for cell, with
what was meant to be written before anyone opens it.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from xml.etree import ElementTree
from xml.sax.saxutils import escape, quoteattr

Cell = str | int

# Leading characters spreadsheets treat as the start of a formula, plus their full-width forms.
FORMULA_START = ("=", "+", "-", "@", "\t", "\r", "\n", "\uff1d", "\uff0b", "\uff0d", "\uff20")
MAX_CELL_CHARS = 32_767  # Excel's own limit for one cell

_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_FIXED_TIME = (1980, 1, 1, 0, 0, 0)  # same bytes for the same inputs
_HEADER_STYLE, _TEXT_STYLE = 1, 2
_INT = re.compile(r"-?[0-9]{1,15}")


class WorkbookError(Exception):
    """A workbook did not read back as exactly what was written."""


@dataclass(frozen=True)
class Sheet:
    """One worksheet: the first row is the header; widths are in characters."""

    name: str
    rows: Sequence[Sequence[Cell]]
    widths: Sequence[int] = ()


def safe_text(text: str) -> str:
    """Text as it is stored: formula-like starts get a leading apostrophe."""
    return "'" + text if text.startswith(FORMULA_START) else text


def build(sheets: Sequence[Sheet]) -> bytes:
    """The .xlsx file for these sheets, as bytes."""
    parts = _parts(sheets)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, body in parts.items():
            info = zipfile.ZipInfo(name, date_time=_FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, body.encode("utf-8"))
    return buffer.getvalue()


def verify(data: bytes, sheets: Sequence[Sheet]) -> None:
    """Raise WorkbookError unless ``data`` reads back as exactly these sheets."""
    expected = [(s.name, [[_stored(c) for c in row] for row in s.rows]) for s in sheets]
    if list(_parts(sheets)) != _names(data):
        raise WorkbookError("workbook parts differ from what was written")
    actual = read(data)
    if len(actual) != len(expected):
        raise WorkbookError("sheet count differs")
    for (name, rows), (want_name, want_rows) in zip(actual, expected):
        if name != want_name:
            raise WorkbookError(f"sheet {want_name!r} reads back as {name!r}")
        for r, want in enumerate(want_rows):
            got = rows[r] if r < len(rows) else []
            padded = got + [""] * (len(want) - len(got))
            if padded != want:
                raise WorkbookError(f"sheet {name!r} row {r + 1} differs from what was written")
        if len(rows) != len(want_rows):
            raise WorkbookError(f"sheet {name!r} has {len(rows)} rows, expected {len(want_rows)}")


def read(data: bytes) -> list[tuple[str, list[list[Cell]]]]:
    """Cell values per sheet. Refuses formulas and any cell type this writer does not make."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            workbook = _xml(zf.read("xl/workbook.xml"))
            names = [s.get("name", "") for s in workbook.iter(f"{{{_NS}}}sheet")]
            return [(name, _read_sheet(zf.read(f"xl/worksheets/sheet{i}.xml"))) for i, name in enumerate(names, 1)]
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as exc:
        raise WorkbookError(f"not a readable workbook ({type(exc).__name__})") from None


def _names(data: bytes) -> list[str]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            return zf.namelist()
    except zipfile.BadZipFile:
        raise WorkbookError("not a zip file") from None


def _xml(raw: bytes) -> ElementTree.Element:
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        raise WorkbookError("unexpected DTD in workbook XML")
    return ElementTree.fromstring(raw)


def _read_sheet(raw: bytes) -> list[list[Cell]]:
    root = _xml(raw)
    if root.find(f".//{{{_NS}}}f") is not None:
        raise WorkbookError("workbook contains a formula")
    rows: list[list[Cell]] = []
    for r, row in enumerate(root.iter(f"{{{_NS}}}row"), 1):
        if row.get("r") != str(r):
            raise WorkbookError(f"row {r} is out of order")
        values: list[Cell] = []
        for cell in row.findall(f"{{{_NS}}}c"):
            ref = cell.get("r", "")
            while _ref(len(values), r) != ref:
                if len(values) > 16_384:
                    raise WorkbookError(f"bad cell reference {ref!r}")
                values.append("")
            kind = cell.get("t")
            if kind == "inlineStr":
                text = cell.find(f"{{{_NS}}}is/{{{_NS}}}t")
                values.append((text.text or "") if text is not None else "")
            elif kind is None:
                v = cell.find(f"{{{_NS}}}v")
                if v is None or not _INT.fullmatch(v.text or ""):
                    raise WorkbookError(f"cell {ref} is not a whole number")
                values.append(int(v.text or "0"))
            else:
                raise WorkbookError(f"cell {ref} has unexpected type {kind!r}")
        rows.append(values)
    return rows


def _stored(value: Cell) -> Cell:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise TypeError(f"cells hold text or whole numbers, not {type(value).__name__}")
    return safe_text(value) if isinstance(value, str) else value


def _column(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def _ref(col: int, row: int) -> str:
    return f"{_column(col)}{row}"


def _sheet_xml(sheet: Sheet) -> str:
    out = [_XML, f'<worksheet xmlns="{_NS}">']
    out.append(
        '<sheetViews><sheetView workbookViewId="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        "</sheetView></sheetViews>"
    )
    if sheet.widths:
        out.append("<cols>")
        for i, width in enumerate(sheet.widths, 1):
            out.append(f'<col min="{i}" max="{i}" width="{width}" customWidth="1"/>')
        out.append("</cols>")
    out.append("<sheetData>")
    width = 1
    for r, row in enumerate(sheet.rows, 1):
        out.append(f'<row r="{r}">')
        style = _HEADER_STYLE if r == 1 else _TEXT_STYLE
        for c, value in enumerate(row):
            stored = _stored(value)
            if stored == "":
                continue
            width = max(width, c + 1)
            if isinstance(stored, int):
                if not _INT.fullmatch(str(stored)):
                    raise ValueError("whole numbers above 15 digits do not survive a spreadsheet")
                out.append(f'<c r="{_ref(c, r)}"><v>{stored}</v></c>')
            else:
                if len(stored) > MAX_CELL_CHARS:
                    raise ValueError("text is longer than one cell can hold")
                text = escape(stored)
                out.append(
                    f'<c r="{_ref(c, r)}" t="inlineStr" s="{style}"><is><t xml:space="preserve">{text}</t></is></c>'
                )
        out.append("</row>")
    out.append("</sheetData>")
    # Amounts are kept as exact text on purpose; do not flag them as "number stored as text".
    last = _ref(width - 1, max(len(sheet.rows), 1))
    out.append(f'<ignoredErrors><ignoredError sqref="A1:{last}" numberStoredAsText="1"/></ignoredErrors>')
    out.append("</worksheet>")
    return "".join(out)


def _parts(sheets: Sequence[Sheet]) -> dict[str, str]:
    if not sheets:
        raise ValueError("a workbook needs at least one sheet")
    seen: set[str] = set()
    for s in sheets:
        if not 1 <= len(s.name) <= 31 or re.search(r"[\[\]:*?/\\']", s.name) or s.name.casefold() in seen:
            raise ValueError(f"bad sheet name {s.name!r}")
        seen.add(s.name.casefold())
    count = len(sheets)
    overrides = "".join(
        f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for i in range(1, count + 1)
    )
    sheet_entries = "".join(
        f'<sheet name={quoteattr(s.name)} sheetId="{i}" r:id="rId{i}"/>' for i, s in enumerate(sheets, 1)
    )
    sheet_rels = "".join(
        f'<Relationship Id="rId{i}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        f'Target="worksheets/sheet{i}.xml"/>'
        for i in range(1, count + 1)
    )
    parts = {
        "[Content_Types].xml": _XML + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        f"{overrides}</Types>",
        "_rels/.rels": _XML + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": _XML
        + f'<workbook xmlns="{_NS}" xmlns:r="{_REL_NS}"><sheets>{sheet_entries}</sheets></workbook>',
        "xl/_rels/workbook.xml.rels": _XML
        + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{sheet_rels}"
        f'<Relationship Id="rId{count + 1}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/></Relationships>',
        # Styles: 0 default, 1 bold header text, 2 text that stays text when edited (quotePrefix).
        "xl/styles.xml": _XML + f'<styleSheet xmlns="{_NS}">'
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="49" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1" applyNumberFormat="1"/>'
        '<xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" quotePrefix="1"/>'
        "</cellXfs>"
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        "</styleSheet>",
    }
    for i, sheet in enumerate(sheets, 1):
        parts[f"xl/worksheets/sheet{i}.xml"] = _sheet_xml(sheet)
    return parts
