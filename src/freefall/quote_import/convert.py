"""Turn a supplier table into canonical quote CSV and a separate provenance record.

The converter only renames and checks. It never fills a blank, converts a
currency, reformats a decimal or says which offer is best: that is the quote
comparison engine's job (#299). Output is written only after every row has
passed, to new files only, and both files or neither.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any

from .contract import (
    CANONICAL,
    CONTROL,
    EDGE_NON_ASCII_SPACE,
    MAX_COLUMNS,
    MAX_TEXT_CHARS,
    Profile,
    QuoteImportError,
    check_value,
    file_name,
    load_profile,
    loose_key,
    trim,
)
from .sources import Cell, Table, read_source

PROVENANCE_KIND = "quote_import_provenance"
PROVENANCE_VERSION = 1

_KIND_PROBLEMS = {
    "date": "is formatted as a date or time in Excel",
    "percent": "is formatted as a percentage in Excel; amounts must be whole-line amounts, never percentages",
    "bool": "is a TRUE/FALSE cell",
    "error": "is an Excel error value",
}


@dataclass(frozen=True)
class QuoteRow:
    """One canonical row and the source row it came from."""

    values: tuple[str, ...]
    source_row: int


@dataclass(frozen=True)
class Conversion:
    """A checked import, ready to write. Holds no file paths, only the source's base name."""

    source: str
    sheet: str | None
    sha256: str
    profile: Profile
    rows: tuple[QuoteRow, ...]

    def csv_text(self) -> str:
        """Canonical CSV exactly as the mapping page (#302) exports it: UTF-8, LF, minimal quoting."""
        lines = [",".join(CANONICAL)]
        lines.extend(",".join(_csv_escape(v) for v in row.values) for row in self.rows)
        return "\n".join(lines) + "\n"

    def provenance(self) -> dict[str, Any]:
        """Where each output row came from. ``output_line`` counts the header as line 1."""
        return {
            "version": PROVENANCE_VERSION,
            "kind": PROVENANCE_KIND,
            "source": {"file": self.source, "sheet": self.sheet, "sha256": self.sha256},
            "columns": dict(self.profile.columns),
            "rows": [{"output_line": i + 2, "source_row": row.source_row} for i, row in enumerate(self.rows)],
        }

    def provenance_text(self) -> str:
        return json.dumps(self.provenance(), indent=2, ensure_ascii=False) + "\n"


def _csv_escape(value: str) -> str:
    if any(ch in value for ch in ',"\r\n'):
        return '"' + value.replace('"', '""') + '"'
    return value


def _check_headers(table: Table) -> list[str]:
    problems = []
    if len(table.headers) > MAX_COLUMNS:
        return [f"{table.source} has more than {MAX_COLUMNS} columns."]
    exact: dict[str, int] = {}
    loose: dict[str, tuple[str, int]] = {}
    for col, raw in enumerate(table.headers, start=1):
        header = trim(raw)
        if not header:
            problems.append(f"Column {col} has an empty header. Name it or delete the column.")
            continue
        if len(header) > MAX_TEXT_CHARS or CONTROL.search(header):
            problems.append(
                f"Column {col} header is longer than {MAX_TEXT_CHARS} characters or has control characters."
            )
            continue
        if EDGE_NON_ASCII_SPACE.search(header):
            problems.append(f"Column {col} header has a non-ASCII space at one end, which is ambiguous.")
            continue
        if header in exact:
            problems.append(f'Header "{header}" appears in columns {exact[header]} and {col}.')
            continue
        key = loose_key(header)
        if key in loose:
            other, other_col = loose[key]
            problems.append(
                f'Headers "{other}" (column {other_col}) and "{header}" (column {col}) differ only by case or spacing.'
            )
            continue
        exact[header] = col
        loose[key] = (header, col)
    return problems


def _locate(table: Table, profile: Profile) -> list[int]:
    """Column index of each canonical column's source header, or raise naming every missing one."""
    headers = [trim(h) for h in table.headers]
    found = []
    problems = []
    for canonical, source in profile.columns:
        if source in headers:
            found.append(headers.index(source))
            continue
        near = [h for h in headers if loose_key(h) == loose_key(source)]
        hint = f' Found "{near[0]}"; header names are case sensitive.' if near else ""
        problems.append(f'Column "{source}" (mapped to {canonical}) is not in the header of {table.source}.{hint}')
    if problems:
        listed = ", ".join(f'"{h}"' for h in headers)
        problems.append(f"Headers found: {listed}. Fix the file or the profile; nothing is guessed.")
        raise QuoteImportError(problems)
    return found


def _check_cell(canonical: str, header: str, cell: Cell) -> tuple[str, str | None]:
    value = trim(cell.text)
    where = f'{canonical} (column "{header}")'
    if cell.kind in _KIND_PROBLEMS:
        return value, f"{where} {_KIND_PROBLEMS[cell.kind]}."
    if cell.kind == "number" and canonical in ("supplier", "item") and ("E" in value or "e" in value):
        return value, f"{where} is a number in scientific notation in Excel. Format the column as text."
    return value, check_value(canonical, header, value)


def convert(table: Table, profile: Profile) -> Conversion:
    """Map and check every row. Raise :class:`QuoteImportError` listing what to fix; nothing is dropped."""
    problems = _check_headers(table)
    if problems:
        raise QuoteImportError(problems)
    columns = _locate(table, profile)
    if not table.rows:
        raise QuoteImportError([f"{table.source} has a header but no quote rows."])

    width = len(table.headers)
    out: list[QuoteRow] = []
    for row in table.rows:
        prefix = f"Row {row.number}: "
        if len(row.cells) != width:
            problems.append(f"{prefix}has {len(row.cells)} fields; the header has {width}.")
            continue
        if all(not trim(c.text) for c in row.cells):
            problems.append(f"{prefix}is empty. Remove empty rows between quote rows.")
            continue
        values = []
        for (canonical, header), index in zip(profile.columns, columns):
            value, problem = _check_cell(canonical, header, row.cells[index])
            if problem:
                problems.append(prefix + problem)
            values.append(value)
        out.append(QuoteRow(tuple(values), row.number))
    if problems:
        raise QuoteImportError(problems)
    return Conversion(table.source, table.sheet, table.sha256, profile, tuple(out))


def import_quotes(
    profile_path: str | os.PathLike[str], input_path: str | os.PathLike[str], sheet: str | None = None
) -> Conversion:
    """Load the profile, read the supplier file and convert it. Writes nothing."""
    profile = load_profile(profile_path)
    return convert(read_source(input_path, sheet), profile)


def check_outputs(csv_path: str | os.PathLike[str], provenance_path: str | os.PathLike[str]) -> None:
    """Refuse output paths that exist, share a file, or sit in a missing folder."""
    paths = [os.fspath(csv_path), os.fspath(provenance_path)]
    if os.path.abspath(paths[0]) == os.path.abspath(paths[1]):
        raise QuoteImportError(["The quote CSV and the provenance file must be different files."])
    problems = []
    for path in paths:
        if os.path.lexists(path):
            problems.append(f"{file_name(path)} already exists. Choose a new name; existing files are never replaced.")
        elif not os.path.isdir(os.path.dirname(os.path.abspath(path))):
            problems.append(f"The folder for {file_name(path)} does not exist.")
    if problems:
        raise QuoteImportError(problems)


def write_outputs(
    conversion: Conversion, csv_path: str | os.PathLike[str], provenance_path: str | os.PathLike[str]
) -> None:
    """Write both files as new files, or neither: a failure part way removes what this call created."""
    check_outputs(csv_path, provenance_path)
    payloads = [
        (os.fspath(csv_path), conversion.csv_text().encode("utf-8")),
        (os.fspath(provenance_path), conversion.provenance_text().encode("utf-8")),
    ]
    created: list[str] = []
    try:
        for path, data in payloads:
            with open(path, "xb") as fh:  # x: fail rather than replace a file that appeared since the check
                created.append(path)
                fh.write(data)
    except BaseException as exc:
        for path in created:
            try:
                os.remove(path)
            except OSError:
                pass
        if isinstance(exc, FileExistsError):
            raise QuoteImportError(
                [f"{file_name(exc.filename or '')} appeared while writing. Nothing was kept."]
            ) from None
        if isinstance(exc, OSError):
            raise QuoteImportError(
                [f"Could not write the output ({exc.strerror or 'error'}). Nothing was kept."]
            ) from None
        raise
