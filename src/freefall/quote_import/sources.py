"""Read a supplier file into a plain table of text cells, offline and within fixed bounds.

Two formats, chosen by extension and checked by content:

- ``.csv``: UTF-8 (a byte order mark is fine), commas, RFC 4180 double quotes,
  CRLF or LF line ends. Parsed strictly here rather than with :mod:`csv`, which
  quietly accepts a stray quote inside a field.
- ``.xlsx``: one sheet, named explicitly. Read with :mod:`zipfile` and
  :mod:`xml.etree` only. A workbook with macros, embedded objects, external
  links or data connections is refused, and so is a sheet with any formula or
  merged cell: a cached formula result is a value nobody typed, and a merged
  cell has no single row. Numbers are read as stored, so a price shown as
  ``10.00`` arrives as ``10``; a cell formatted as a date or percentage is
  marked so the converter can refuse it rather than pass on a serial number or
  a fraction.

Nothing is executed, extracted to disk or fetched over the network. Row numbers
are the ones a person sees: the first line of a CSV record, or the sheet row.
Trailing empty rows are dropped; empty rows in between are kept so the
converter can point at them.
"""

from __future__ import annotations

import hashlib
import io
import os
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass

from .contract import MAX_COLUMNS, MAX_FILE_BYTES, MAX_ROWS, QuoteImportError, file_name

# Workbook parts read whole into memory; anything larger is refused.
MAX_XLSX_MEMBERS = 2_000
MAX_XLSX_PART_BYTES = 64 * 1024 * 1024
MAX_XLSX_TOTAL_BYTES = 256 * 1024 * 1024

_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_STRICT_NS = "http://purl.oclc.org/ooxml/spreadsheetml/main"
_PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_DOC_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_M = "{" + _MAIN_NS + "}"
_R = "{" + _PKG_REL_NS + "}"

# Parts that run code, pull data from elsewhere or carry other programs.
_ACTIVE_PREFIXES = (
    "xl/activex/",
    "xl/embeddings/",
    "xl/externallinks/",
    "xl/querytables/",
    "xl/macrosheets/",
    "xl/dialogsheets/",
    "customui/",
)
_ACTIVE_NAMES = ("xl/connections.xml",)

# Built-in number formats: 9 and 10 are percentages; these show dates or times.
_PERCENT_FORMATS = {9, 10}
_DATE_FORMATS = set(range(14, 23)) | {45, 46, 47} | set(range(27, 37)) | set(range(50, 59))
_FORMAT_NOISE = re.compile(r'"[^"]*"|\\.|\[[^\]]*\]|_.|\*.')
_CELL_REF = re.compile(r"([A-Z]{1,3})([1-9][0-9]{0,6})")

_CSV_UNQUOTED = re.compile(r'[^,"\r\n]*')
_CSV_QUOTED = re.compile(r'"((?:[^"]|"")*)"')


@dataclass(frozen=True)
class Cell:
    """One cell as text. ``kind`` is ``text`` or ``number`` unless the source marks it otherwise:
    ``date``, ``percent``, ``bool`` or ``error`` (Excel only)."""

    text: str
    kind: str = "text"


@dataclass(frozen=True)
class Row:
    number: int
    cells: tuple[Cell, ...]


@dataclass(frozen=True)
class Table:
    """A supplier file reduced to its header and rows, with where it came from."""

    source: str
    sheet: str | None
    sha256: str
    headers: tuple[str, ...]
    rows: tuple[Row, ...]


def read_source(path: str | os.PathLike[str], sheet: str | None = None) -> Table:
    """Read a ``.csv`` file, or one named sheet of a ``.xlsx`` file, into a :class:`Table`."""
    raw = os.fspath(path)
    name = file_name(raw)
    ext = os.path.splitext(name)[1].lower()
    if ext in (".xlsm", ".xltm", ".xlsb", ".xls", ".xla", ".xlam"):
        raise QuoteImportError(
            [f"{name}: {ext} files are not read (they can hold macros or use an old format). Save as .xlsx or CSV."]
        )
    if ext not in (".csv", ".xlsx"):
        raise QuoteImportError([f"{name}: only .csv and .xlsx files are read."])
    if ext == ".csv" and sheet is not None:
        raise QuoteImportError([f"{name}: --sheet is only for .xlsx files."])
    data = _read_bounded(raw, name)
    if ext == ".csv":
        return read_csv_bytes(data, name)
    return read_xlsx_bytes(data, name, sheet)


def _read_bounded(path: str, name: str) -> bytes:
    try:
        if not os.path.isfile(path):
            raise QuoteImportError([f"{name} was not found." if not os.path.exists(path) else f"{name} is not a file."])
        with open(path, "rb") as fh:
            data = fh.read(MAX_FILE_BYTES + 1)
    except OSError:
        raise QuoteImportError([f"{name} could not be read."]) from None
    if len(data) > MAX_FILE_BYTES:
        raise QuoteImportError([f"{name} is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB."])
    return data


def _trim_trailing_blank(rows: list[Row]) -> list[Row]:
    while rows and all(not c.text.strip(" \t") for c in rows[-1].cells):
        rows.pop()
    return rows


# CSV


def read_csv_bytes(data: bytes, name: str) -> Table:
    """Parse CSV bytes; the first record is the header."""
    if data.startswith(b"PK\x03\x04"):
        raise QuoteImportError([f"{name} looks like an Excel workbook, not CSV. Rename it .xlsx and give --sheet."])
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        line = data[: exc.start].count(b"\n") + 1
        raise QuoteImportError([f"{name}: line {line} is not UTF-8 text. Save the file as CSV UTF-8."]) from None
    if "\x00" in text:
        raise QuoteImportError([f"{name} has NUL characters; it is not a text CSV file."])
    records = _csv_records(text, name)
    if not records:
        raise QuoteImportError([f"{name} is empty; the first line must be the header."])
    header_line, headers = records[0]
    if header_line != 1:  # pragma: no cover - the first record always starts on line 1
        raise QuoteImportError([f"{name}: the header must be on line 1."])
    rows = [Row(line, tuple(Cell(f) for f in fields)) for line, fields in records[1:]]
    return Table(name, None, hashlib.sha256(data).hexdigest(), tuple(headers), tuple(_trim_trailing_blank(rows)))


def _csv_records(text: str, name: str) -> list[tuple[int, list[str]]]:
    records: list[tuple[int, list[str]]] = []
    i, n, line = 0, len(text), 1
    while i < n:
        start = line
        fields: list[str] = []
        while True:
            if i < n and text[i] == '"':
                m = _CSV_QUOTED.match(text, i)
                if m is None:
                    raise QuoteImportError([f"{name}: line {start} has a quoted field that is never closed."])
                fields.append(m.group(1).replace('""', '"'))
                line += m.group(0).count("\n")
                i = m.end()
                if i < n and text[i] not in ",\r\n":
                    raise QuoteImportError([f"{name}: line {line} has text right after a closing quote."])
            else:
                m = _CSV_UNQUOTED.match(text, i)
                assert m is not None
                i = m.end()
                if i < n and text[i] == '"':
                    raise QuoteImportError(
                        [f'{name}: line {line} has a " inside a field. Quote the whole field and double the quote.']
                    )
                fields.append(m.group(0))
            if len(fields) > MAX_COLUMNS:
                raise QuoteImportError([f"{name}: line {start} has more than {MAX_COLUMNS} columns."])
            if i >= n:
                break
            ch = text[i]
            if ch == ",":
                i += 1
                continue
            if ch == "\r":
                if i + 1 >= n or text[i + 1] != "\n":
                    raise QuoteImportError([f"{name}: line {line} ends with a lone carriage return. Use CRLF or LF."])
                i += 1
            i += 1  # the LF
            line += 1
            break
        records.append((start, fields))
        if len(records) > MAX_ROWS + 1:
            raise QuoteImportError([f"{name} has more than {MAX_ROWS} rows."])
    return records


# XLSX


def read_xlsx_bytes(data: bytes, name: str, sheet: str | None) -> Table:
    """Read one worksheet of an .xlsx workbook, refusing active content and formulas.

    ``sheet`` must name it exactly; without one the error lists the sheets.
    """
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, ValueError):
        raise QuoteImportError([f"{name} is not a valid .xlsx workbook."]) from None
    with zf:
        book = _Workbook(zf, name)
        return book.table(sheet, hashlib.sha256(data).hexdigest())


class _Workbook:
    def __init__(self, zf: zipfile.ZipFile, name: str):
        self.zf = zf
        self.name = name
        infos = zf.infolist()
        if len(infos) > MAX_XLSX_MEMBERS:
            self._fail("has too many parts to be a plain workbook")
        total = 0
        self.parts: dict[str, zipfile.ZipInfo] = {}
        for info in infos:
            if info.flag_bits & 0x1:
                self._fail("is encrypted or password protected. Save an unprotected copy")
            total += info.file_size
            if info.file_size > MAX_XLSX_PART_BYTES or total > MAX_XLSX_TOTAL_BYTES:
                self._fail("is too large once unpacked")
            lower = info.filename.lower()
            if lower.endswith("vbaproject.bin") or lower.startswith(_ACTIVE_PREFIXES) or lower in _ACTIVE_NAMES:
                self._fail(
                    f"contains macros, embedded objects, external links or data connections ({info.filename}). "
                    "Save a plain .xlsx copy with values only"
                )
            self.parts[info.filename] = info
        types = self._bytes("[Content_Types].xml")
        if b"macroenabled" in types.lower():
            self._fail("is a macro-enabled workbook. Save it as a plain .xlsx")

    def _fail(self, reason: str) -> None:
        raise QuoteImportError([f"{self.name} {reason}."])

    def _bytes(self, part: str) -> bytes:
        if part not in self.parts:
            self._fail(f"is missing its {part} part; it is not a complete .xlsx workbook")
        with self.zf.open(self.parts[part]) as fh:
            data = fh.read(MAX_XLSX_PART_BYTES + 1)
        if len(data) > MAX_XLSX_PART_BYTES:
            self._fail("is too large once unpacked")
        return data

    def _xml(self, part: str) -> ET.Element:
        data = self._bytes(part)
        head = data[:4096].lower()
        if b"<!doctype" in head or b"<!entity" in data.lower():
            self._fail(f"has a document type declaration in {part}, which a plain workbook never has")
        try:
            return ET.fromstring(data)
        except ET.ParseError:
            self._fail(f"has a damaged part ({part})")
            raise  # pragma: no cover - _fail always raises

    def _rels(self, part: str) -> dict[str, tuple[str, str, str]]:
        """Relationship id to (type, target, target mode) for one part."""
        rels_part = posixpath.join(posixpath.dirname(part), "_rels", posixpath.basename(part) + ".rels")
        if rels_part not in self.parts:
            return {}
        out = {}
        for rel in self._xml(rels_part).iter(_R + "Relationship"):
            out[rel.get("Id", "")] = (rel.get("Type", ""), rel.get("Target", ""), rel.get("TargetMode", ""))
        return out

    def _resolve(self, base: str, target: str) -> str:
        path = (
            target[1:]
            if target.startswith("/")
            else posixpath.normpath(posixpath.join(posixpath.dirname(base), target))
        )
        if path not in self.parts:
            self._fail(f"points at a part that is not there ({target})")
        return path

    def table(self, sheet: str | None, sha256: str) -> Table:
        workbook = ""
        for rel_type, target, _ in self._rels("").values():
            if rel_type.endswith("/officeDocument"):
                workbook = self._resolve("", target)
        if not workbook:
            self._fail("has no workbook part; it is not an .xlsx workbook")
        root = self._xml(workbook)
        if root.tag == "{" + _STRICT_NS + "}workbook":
            self._fail("is saved as Strict Open XML. Save it as a normal Excel Workbook (.xlsx)")
        if root.tag != _M + "workbook":
            self._fail("has no workbook part; it is not an .xlsx workbook")
        sheets = [(s.get("name", ""), s.get("{" + _DOC_REL_NS + "}id", "")) for s in root.iter(_M + "sheet")]
        names = [n for n, _ in sheets]
        listed = ", ".join(f'"{n}"' for n in names) or "none"
        if not sheet:
            raise QuoteImportError([f"{self.name}: give the sheet to read with --sheet NAME. Sheets: {listed}."])
        rid = next((r for n, r in sheets if n == sheet), None)
        if rid is None:
            hint = next(
                (f' Did you mean "{n}"? Sheet names must match exactly.' for n in names if n.lower() == sheet.lower()),
                "",
            )
            raise QuoteImportError([f'{self.name} has no sheet "{sheet}". Sheets: {listed}.{hint}'])

        rels = self._rels(workbook)
        rel_type, target, mode = rels.get(rid, ("", "", ""))
        if mode.lower() == "external":
            self._fail(f'links sheet "{sheet}" to an outside file')
        if not rel_type.endswith("/worksheet"):
            self._fail(f'has no worksheet for "{sheet}" (it may be a chart sheet)')
        sheet_part = self._resolve(workbook, target)

        shared: list[str] = []
        formats: list[str] = []
        for rel_type, target, mode in rels.values():
            if mode.lower() == "external":
                self._fail("links to an outside file")
            if rel_type.endswith("/sharedStrings"):
                shared = self._shared_strings(self._resolve(workbook, target))
            elif rel_type.endswith("/styles"):
                formats = self._cell_formats(self._resolve(workbook, target))
        # A clickable hyperlink is only text to us; any other outside link could pull data in.
        for rel_type, _, mode in self._rels(sheet_part).values():
            if mode.lower() == "external" and not rel_type.endswith("/hyperlink"):
                self._fail(f'has outside links on sheet "{sheet}"')
        return self._sheet(sheet, sheet_part, shared, formats, sha256)

    def _shared_strings(self, part: str) -> list[str]:
        out = []
        for si in self._xml(part).iter(_M + "si"):
            # Phonetic runs (rPh) are reading guides, not cell text.
            texts = [si.find(_M + "t")] + [r.find(_M + "t") for r in si.findall(_M + "r")]
            out.append("".join(t.text or "" for t in texts if t is not None))
        return out

    def _cell_formats(self, part: str) -> list[str]:
        """For each cell style index: ``number``, ``date`` or ``percent``."""
        root = self._xml(part)
        custom = {}
        fmts = root.find(_M + "numFmts")
        for f in fmts if fmts is not None else []:
            custom[f.get("numFmtId", "")] = f.get("formatCode", "")
        out = []
        xfs = root.find(_M + "cellXfs")
        for xf in xfs if xfs is not None else []:
            fid = xf.get("numFmtId", "0")
            out.append(_format_kind(int(fid) if fid.isdigit() else 0, custom.get(fid)))
        return out

    def _sheet(self, sheet: str, part: str, shared: list[str], formats: list[str], sha256: str) -> Table:
        root = self._xml(part)
        if root.tag != _M + "worksheet":
            self._fail(f'has no worksheet for "{sheet}"')
        for c in root.iter(_M + "c"):
            if c.find(_M + "f") is not None:
                raise QuoteImportError(
                    [
                        f'{self.name}: sheet "{sheet}" has formulas (first at {c.get("r", "an unnamed cell")}). '
                        "Copy the sheet, paste values only, and save it as a new .xlsx."
                    ]
                )
        merged = root.find(_M + "mergeCells")
        if merged is not None and len(merged):
            self._fail(f'has merged cells on sheet "{sheet}". Unmerge them so every value has its own row and column')
        data = root.find(_M + "sheetData")
        grid: dict[int, dict[int, Cell]] = {}
        last_row = 0
        for row in data if data is not None else []:
            if row.tag != _M + "row":
                continue
            r = row.get("r")
            number = int(r) if r and r.isdigit() else last_row + 1
            if number <= last_row:
                self._fail(f'has rows out of order on sheet "{sheet}"')
            if number > MAX_ROWS + 1:
                raise QuoteImportError([f'{self.name}: sheet "{sheet}" has more than {MAX_ROWS} rows.'])
            last_row = number
            cells: dict[int, Cell] = {}
            col = 0
            for c in row.findall(_M + "c"):
                ref = c.get("r")
                if ref:
                    m = _CELL_REF.fullmatch(ref)
                    if m is None or int(m.group(2)) != number:
                        self._fail(f'has a damaged cell reference on sheet "{sheet}" row {number}')
                        raise AssertionError  # pragma: no cover
                    index = _column_index(m.group(1))
                else:
                    index = col + 1
                if index <= col:
                    self._fail(f'has cells out of order on sheet "{sheet}" row {number}')
                col = index
                cell = self._cell(c, shared, formats)
                if cell.text == "" and cell.kind in ("text", "number"):
                    continue
                if index > MAX_COLUMNS:
                    raise QuoteImportError([f'{self.name}: sheet "{sheet}" has values past column {MAX_COLUMNS}.'])
                cells[index] = cell
            if cells:
                grid[number] = cells

        header_cells = grid.get(1)
        if not header_cells:
            raise QuoteImportError([f'{self.name}: row 1 of sheet "{sheet}" is empty; it must hold the headers.'])
        width = max(header_cells)
        headers = tuple(header_cells.get(i, Cell("")).text for i in range(1, width + 1))
        rows = []
        for number in range(2, max(grid) + 1):
            found = grid.get(number, {})
            span = max([width, *found])
            rows.append(Row(number, tuple(found.get(i, Cell("")) for i in range(1, span + 1))))
        return Table(self.name, sheet, sha256, headers, tuple(_trim_trailing_blank(rows)))

    def _cell(self, c: ET.Element, shared: list[str], formats: list[str]) -> Cell:
        kind = c.get("t", "n")
        v = c.find(_M + "v")
        value = (v.text or "") if v is not None else ""
        if kind == "s":
            try:
                return Cell(shared[int(value)])
            except (ValueError, IndexError):
                self._fail("has a cell pointing at a missing shared string")
        if kind == "inlineStr":
            node = c.find(_M + "is")
            if node is None:
                return Cell("")
            texts = [node.find(_M + "t")] + [r.find(_M + "t") for r in node.findall(_M + "r")]
            return Cell("".join(t.text or "" for t in texts if t is not None))
        if kind == "str":
            return Cell(value)
        if kind == "b":
            return Cell(value, "bool")
        if kind == "e":
            return Cell(value, "error")
        if kind == "d":
            return Cell(value, "date")
        if kind != "n":
            self._fail(f'has a cell of unknown type "{kind}"')
        style = c.get("s", "0")
        index = int(style) if style.isdigit() else 0
        return Cell(value, formats[index] if value and index < len(formats) else "number")


def _column_index(letters: str) -> int:
    index = 0
    for ch in letters:
        index = index * 26 + (ord(ch) - 64)
    return index


def _format_kind(fmt_id: int, code: str | None) -> str:
    """Whether a number format shows a plain number, a date or time, or a percentage."""
    if code is None:
        if fmt_id in _PERCENT_FORMATS:
            return "percent"
        return "date" if fmt_id in _DATE_FORMATS else "number"
    bare = _FORMAT_NOISE.sub("", code)
    if "%" in bare:
        return "percent"
    if re.search(r"[dmyhs]", bare, re.IGNORECASE):
        return "date"
    return "number"
