"""Quote import contract v1: the mapping profile and the canonical field rules.

The profile is the one written by the offline mapping page (#302). It names, for
each of the seven canonical columns, the exact source header to read it from:

    {"version": 1, "kind": "quote_column_mapping",
     "columns": {"supplier": "Vendor", "item": "Part", "quantity": "Count",
                 "unit_price": "Each", "currency": "Currency",
                 "shipping": "Freight", "tax": "Tax"}}

It holds nothing else: no rows, file paths or default prices. Header names are
case sensitive; ASCII spaces and tabs at either end are ignored. The field rules
match the quote comparison engine (#299), so a file this layer writes is one the
engine accepts, and a problem shows up here with the source column named.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

CANONICAL = ("supplier", "item", "quantity", "unit_price", "currency", "shipping", "tax")
PROFILE_VERSION = 1
PROFILE_KIND = "quote_column_mapping"

# Bounds keep a broken or hostile file from eating memory or time. They match #302.
MAX_PROFILE_BYTES = 64 * 1024
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_ROWS = 50_000
MAX_COLUMNS = 200
MAX_TEXT_CHARS = 200
MAX_FIELD_CHARS = 1_000
# Problems listed in one error; the rest are counted.
MAX_LISTED = 20

AMOUNT = re.compile(r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?")
ZERO = re.compile(r"0(?:\.0+)?")
QUANTITY = re.compile(r"[1-9][0-9]{0,8}")
CURRENCY = re.compile(r"[A-Z]{3}")
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]")
EDGE_NON_ASCII_SPACE = re.compile(
    r"^[\u00a0\u1680\u2000-\u200b\u202f\u205f\u3000\ufeff]|[\u00a0\u1680\u2000-\u200b\u202f\u205f\u3000\ufeff]$"
)
# Leading characters a spreadsheet may run as a formula (CSV injection).
FORMULA_START = ("=", "+", "-", "@", "\t", "\r", "\n")
_SPACES = re.compile(r"\s+")


class QuoteImportError(Exception):
    """One or more reasons an import cannot go ahead, in plain words.

    Messages name rows, columns and headers, never the values in the rows, so
    they can be shown or logged without leaking a supplier's prices.
    """

    def __init__(self, problems: Iterable[str]):
        self.problems = list(problems) or ["Unknown problem"]
        super().__init__(self.summary())

    def summary(self) -> str:
        shown = self.problems[:MAX_LISTED]
        lines = list(shown)
        if len(self.problems) > len(shown):
            lines.append(f"... and {len(self.problems) - len(shown)} more")
        return "\n".join(lines)


def trim(text: str) -> str:
    """Drop ASCII spaces and tabs at both ends, the only trimming the contract allows."""
    return text.strip(" \t")


def loose_key(header: str) -> str:
    """Two headers with the same loose key differ only by case or spacing: ambiguous."""
    return _SPACES.sub(" ", header).lower()


def file_name(path: str) -> str:
    """The base name alone: messages and provenance never carry folders."""
    return re.split(r"[\\/]", os.fspath(path).rstrip("\\/"))[-1] or os.fspath(path)


@dataclass(frozen=True)
class Profile:
    """A validated mapping: canonical column name to trimmed source header, in output order."""

    columns: tuple[tuple[str, str], ...]

    def source(self, canonical: str) -> str:
        return dict(self.columns)[canonical]

    def to_json(self) -> dict[str, Any]:
        return {"version": PROFILE_VERSION, "kind": PROFILE_KIND, "columns": dict(self.columns)}

    def dumps(self) -> str:
        """The profile as the mapping page saves it: indented JSON and a final newline."""
        return json.dumps(self.to_json(), indent=2, ensure_ascii=False) + "\n"


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    seen: dict[str, Any] = {}
    for key, value in pairs:
        if key in seen:
            raise ValueError(f'duplicate key "{key}"')
        seen[key] = value
    return seen


def _no_constants(name: str) -> Any:
    raise ValueError(f"{name} is not allowed")


def parse_profile(data: bytes) -> Profile:
    """Validate profile bytes against contract v1 and return the mapping, or raise QuoteImportError."""
    if len(data) > MAX_PROFILE_BYTES:
        raise QuoteImportError([f"Profile is larger than {MAX_PROFILE_BYTES // 1024} KB; a mapping profile is tiny."])
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise QuoteImportError(["Profile is not UTF-8 text."]) from None
    try:
        parsed = json.loads(text, object_pairs_hook=_no_duplicate_keys, parse_constant=_no_constants)
    except ValueError as exc:
        reason = str(exc) if "duplicate key" in str(exc) else "not valid JSON"
        raise QuoteImportError([f"Profile is {reason}."]) from None
    if not isinstance(parsed, dict):
        raise QuoteImportError(["Profile must be a JSON object with version, kind and columns."])

    problems: list[str] = []
    for key in parsed:
        if key not in ("version", "kind", "columns"):
            problems.append(f'Unexpected top-level key "{key}". A profile holds only version, kind and columns.')
    version = parsed.get("version")
    if isinstance(version, bool) or version != PROFILE_VERSION:
        problems.append(f"Profile version must be {PROFILE_VERSION}.")
    if parsed.get("kind") != PROFILE_KIND:
        problems.append(f'Profile kind must be "{PROFILE_KIND}".')
    columns = parsed.get("columns")
    if not isinstance(columns, dict):
        problems.append('Profile "columns" must be a JSON object.')
        raise QuoteImportError(problems)

    for key in columns:
        if key not in CANONICAL:
            problems.append(f'Unexpected column key "{key}". The keys are: {", ".join(CANONICAL)}.')
    mapped: list[tuple[str, str]] = []
    by_exact: dict[str, str] = {}
    by_loose: dict[str, tuple[str, str]] = {}
    for key in CANONICAL:
        if key not in columns:
            problems.append(f'Missing canonical column "{key}" in profile columns.')
            continue
        value = columns[key]
        if not isinstance(value, str):
            problems.append(f'Mapping for "{key}" must be a header name in quotes.')
            continue
        header = trim(value)
        if not header:
            problems.append(f'Mapping for "{key}" is empty.')
            continue
        if len(header) > MAX_TEXT_CHARS or CONTROL.search(header):
            problems.append(
                f'Mapping for "{key}" is longer than {MAX_TEXT_CHARS} characters or has control characters.'
            )
            continue
        if EDGE_NON_ASCII_SPACE.search(header):
            problems.append(f'Mapping for "{key}" has non-ASCII space at one end, which is ambiguous.')
            continue
        if header in by_exact:
            problems.append(f'Source column "{header}" is mapped twice ({by_exact[header]} and {key}).')
            continue
        loose = loose_key(header)
        if loose in by_loose:
            other, other_key = by_loose[loose]
            problems.append(
                f'Mapped headers "{other}" ({other_key}) and "{header}" ({key}) differ only by case or spacing.'
            )
            continue
        by_exact[header] = key
        by_loose[loose] = (header, key)
        mapped.append((key, header))
    if problems:
        raise QuoteImportError(problems)
    return Profile(tuple(mapped))


def load_profile(path: str | os.PathLike[str]) -> Profile:
    """Read and validate a profile file, within its size bound."""
    try:
        with open(path, "rb") as fh:
            data = fh.read(MAX_PROFILE_BYTES + 1)
    except FileNotFoundError:
        raise QuoteImportError([f"Profile {file_name(os.fspath(path))} was not found."]) from None
    except OSError:
        raise QuoteImportError([f"Profile {file_name(os.fspath(path))} could not be read."]) from None
    return parse_profile(data)


def check_value(canonical: str, header: str, value: str) -> str | None:
    """Why a trimmed value breaks the field rules for its canonical column, or None.

    The message names the column, never the value.
    """
    where = f'{canonical} (column "{header}")'
    if not value:
        return f"{where} is missing."
    if len(value) > MAX_FIELD_CHARS:
        return f"{where} is longer than {MAX_FIELD_CHARS} characters."
    if CONTROL.search(value):
        return f"{where} has control, line-break or text-direction characters."
    if canonical in ("supplier", "item"):
        if len(value) > MAX_TEXT_CHARS:
            return f"{where} is longer than {MAX_TEXT_CHARS} characters."
        if value.startswith(FORMULA_START):
            return f"{where} starts like a spreadsheet formula (=, +, - or @). Formulas are not allowed."
        return None
    if canonical == "quantity":
        if not QUANTITY.fullmatch(value):
            return f"{where} must be a whole number from 1 to 999999999."
        return None
    if canonical == "currency":
        if not CURRENCY.fullmatch(value):
            return f"{where} must be a three-letter code in capitals, such as USD."
        return None
    if "%" in value:
        return f"{where} looks like a percentage. Shipping, tax and prices are whole-line amounts, never percentages."
    if not AMOUNT.fullmatch(value):
        return (
            f"{where} must be a plain decimal such as 12.50: no sign, symbol, thousands separator or exponent, "
            "up to 12 digits and 6 decimals."
        )
    if canonical == "unit_price" and ZERO.fullmatch(value):
        return f"{where} must be above 0."
    return None
