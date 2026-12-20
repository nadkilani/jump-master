"""Compare supplier quotes from CSV exports, offline, with exact decimal sums.

Contract v1. Each input file is UTF-8 CSV with exactly this header:

    supplier,item,quantity,unit_price,currency,shipping,tax

One row is one complete offer for one item. ``shipping`` and ``tax`` are amounts
for the whole line, never percentages, so a row's total is
``quantity * unit_price + shipping + tax``.

The engine is conservative on purpose. It never guesses a missing cost, never
converts currencies, and never names a winner when the offers in a group do not
line up (different quantities, currencies or item spellings, the same supplier
twice) or when a row that might compete could not be read. Valid offers stay in
the report either way, and every problem points at a file name and CSV line.
"""

from __future__ import annotations

import csv
import io
import os
import re
from dataclasses import dataclass, field
from decimal import Context, Decimal, Inexact, Rounded, localcontext
from typing import Any

HEADER = ("supplier", "item", "quantity", "unit_price", "currency", "shipping", "tax")
VERSION = 1

# Limits keep a hostile or broken export from eating memory or time.
MAX_FILES = 100
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_ROWS_PER_FILE = 50_000
MAX_TEXT_CHARS = 200
MAX_FIELD_CHARS = 1_000
# Values listed in one dispute message; more are summarised as a count.
MAX_LISTED = 5

# Plain decimals only: no sign, exponent, thousands separator or currency symbol.
_AMOUNT = re.compile(r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?")
_QUANTITY = re.compile(r"[1-9][0-9]{0,8}")
_CURRENCY = re.compile(r"[A-Z]{3}")
# Leading characters a spreadsheet may run as a formula (CSV injection).
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r", "\n")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]")
_SPACES = re.compile(r"\s+")
# Wide enough that sums of in-limit values are exact; Inexact and Rounded trap if not.
_EXACT = Context(prec=80, traps=[Inexact, Rounded])

REASONS = ("lowest", "tie", "single", "mismatch", "invalid")


@dataclass(frozen=True)
class Source:
    """One input: a file name for evidence, its bytes, or why it could not be read."""

    name: str
    data: bytes | None = None
    error: str | None = None


@dataclass
class Offer:
    ordinal: int
    source: str
    row: int
    supplier: str
    item: str
    quantity: int
    unit_price: str
    currency: str
    shipping: str
    tax: str
    total: Decimal

    @property
    def id(self) -> str:
        return f"{self.ordinal}:{self.row}"

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "supplier": self.supplier,
            "item": self.item,
            "quantity": self.quantity,
            "unit_price": self.unit_price,
            "currency": self.currency,
            "shipping": self.shipping,
            "tax": self.tax,
            "total": format(self.total, "f"),
            "source": self.source,
            "row": self.row,
        }


@dataclass
class Issue:
    ordinal: int
    source: str
    row: int | None
    message: str

    def to_json(self) -> dict[str, Any]:
        return {"source": self.source, "row": self.row, "message": self.message}


@dataclass
class _Group:
    item: str
    offers: list[Offer] = field(default_factory=list)
    bad_rows: int = 0
    spellings: list[str] = field(default_factory=list)


@dataclass
class _Parsed:
    offers: list[Offer] = field(default_factory=list)
    # (item key, item as written) for rows that name an item but are not valid offers.
    bad_items: list[tuple[str, str]] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    # False when some rows of this file could not be read or matched to an item,
    # so any item might have a competing offer nobody can see.
    complete: bool = True


def source_name(path: str) -> str:
    """The file name alone: reports never carry folders."""
    return re.split(r"[\\/]", path.rstrip("\\/"))[-1] or path


def read_source(path: str) -> Source:
    """Read one file within the size limit, turning OS errors into plain words."""
    name = source_name(path)
    try:
        if not os.path.isfile(path):
            return Source(name, error="File not found" if not os.path.exists(path) else "Not a file")
        with open(path, "rb") as fh:
            data = fh.read(MAX_FILE_BYTES + 1)
    except OSError:
        return Source(name, error="Cannot read file")
    if len(data) > MAX_FILE_BYTES:
        return Source(name, error=f"File is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB")
    return Source(name, data=data)


def compare_files(paths: list[str]) -> dict[str, Any]:
    """Read the given CSV files and return the report as a JSON-ready dict."""
    if len(paths) > MAX_FILES:
        raise ValueError(f"At most {MAX_FILES} files at a time")
    return compare_sources([read_source(p) for p in paths])


def compare_sources(sources: list[Source]) -> dict[str, Any]:
    """Build the report from already loaded sources (1-based ordinals in order)."""
    if len(sources) > MAX_FILES:
        raise ValueError(f"At most {MAX_FILES} files at a time")
    offers: list[Offer] = []
    issues: list[Issue] = []
    groups: dict[str, _Group] = {}
    complete = True

    for ordinal, src in enumerate(sources, start=1):
        if src.error is not None or src.data is None:
            issues.append(Issue(ordinal, src.name, None, f"{src.error or 'No data'}; no item gets a winner"))
            complete = False
            continue
        parsed = _parse(ordinal, src.name, src.data)
        offers.extend(parsed.offers)
        issues.extend(parsed.issues)
        complete = complete and parsed.complete
        for offer in parsed.offers:
            group = groups.setdefault(_key(offer.item), _Group(offer.item))
            group.offers.append(offer)
            group.spellings.append(offer.item)
        for key, item in parsed.bad_items:
            group = groups.setdefault(key, _Group(item))
            group.bad_rows += 1
            group.spellings.append(item)

    group_json = []
    for group in groups.values():
        winner, reason, disputes = _decide(group, complete)
        for offer in group.offers:
            for message in disputes:
                issues.append(Issue(offer.ordinal, offer.source, offer.row, message))
        group_json.append({"item": group.item, "ids": [o.id for o in group.offers], "winner": winner, "reason": reason})

    issues.sort(key=lambda i: (i.ordinal, i.row if i.row is not None else -1))
    return {
        "version": VERSION,
        "offers": [o.to_json() for o in offers],
        "groups": group_json,
        "issues": [i.to_json() for i in issues],
    }


def _decide(group: _Group, complete: bool) -> tuple[str | None, str, list[str]]:
    """Winner id (or None), reason, and dispute messages for each offer in the group."""
    if not complete or group.bad_rows:
        return None, "invalid", []
    offers = group.offers
    disputes = []
    spellings = _distinct(group.spellings)
    if len(spellings) > 1:
        disputes.append(f"{group.item}: item is spelled differently ({_list(spellings)}); not compared")
    quantities = sorted({o.quantity for o in offers})
    if len(quantities) > 1:
        disputes.append(f"{group.item}: quantities differ ({_list([str(q) for q in quantities])}); not compared")
    currencies = sorted({o.currency for o in offers})
    if len(currencies) > 1:
        disputes.append(f"{group.item}: currencies differ ({_list(currencies)}); not compared")
    seen: dict[str, int] = {}
    for o in offers:
        seen[_key(o.supplier)] = seen.get(_key(o.supplier), 0) + 1
    repeated = _distinct([o.supplier for o in offers if seen[_key(o.supplier)] > 1])
    if repeated:
        disputes.append(f"{group.item}: more than one offer from {_list(repeated)}; not compared")
    if disputes:
        return None, "mismatch", disputes
    if len(offers) == 1:
        return None, "single", []
    lowest = min(o.total for o in offers)
    best = [o for o in offers if o.total == lowest]
    if len(best) == 1:
        return best[0].id, "lowest", []
    return None, "tie", []


def _parse(ordinal: int, name: str, data: bytes) -> _Parsed:
    out = _Parsed()

    def issue(row: int | None, message: str) -> None:
        out.issues.append(Issue(ordinal, name, row, message))

    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        issue(data[: exc.start].count(b"\n") + 1, "File is not valid UTF-8; no item gets a winner")
        out.complete = False
        return out

    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    end = 0  # last physical line the reader consumed
    header_seen = False
    rows = 0
    try:
        for record in reader:
            start, end = end + 1, reader.line_num
            if not record:
                continue  # a blank line is not data
            if not header_seen:
                header_seen = True
                if tuple(f.strip() for f in record) != HEADER:
                    issue(start, f"Header must be exactly {','.join(HEADER)}; no item gets a winner")
                    out.complete = False
                    return out
                continue
            rows += 1
            if rows > MAX_ROWS_PER_FILE:
                issue(start, f"More than {MAX_ROWS_PER_FILE} rows; stopped reading, no item gets a winner")
                out.complete = False
                return out
            _row(record, start, ordinal, name, out, issue)
    except csv.Error:
        issue(end + 1, "Malformed CSV; stopped reading, no item gets a winner")
        out.complete = False
        return out
    if not header_seen:
        issue(1, "Missing header row")
    return out


def _row(record: list[str], line: int, ordinal: int, name: str, out: _Parsed, issue: Any) -> None:
    if all(not f.strip() for f in record):
        issue(line, "Empty row skipped")
        return
    if len(record) != len(HEADER):
        issue(line, f"Expected {len(HEADER)} fields, found {len(record)}; no item gets a winner")
        out.complete = False
        return
    values = dict(zip(HEADER, (f.strip() for f in record)))
    problems: list[str] = []
    too_long = {col for col in HEADER if len(values[col]) > MAX_FIELD_CHARS}
    problems.extend(f"{col} is longer than {MAX_FIELD_CHARS} characters" for col in HEADER if col in too_long)

    def check(col: str, fn: Any, *args: Any) -> Any:
        return None if col in too_long else fn(*args)

    supplier = check("supplier", _text, "supplier", values["supplier"], problems)
    item = check("item", _text, "item", values["item"], problems)
    quantity = check("quantity", _quantity, values["quantity"], problems)
    unit_price = check("unit_price", _amount, "unit_price", values["unit_price"], problems, True)
    currency = check("currency", _currency, values["currency"], problems)
    shipping = check("shipping", _amount, "shipping", values["shipping"], problems)
    tax = check("tax", _amount, "tax", values["tax"], problems)

    for message in problems:
        issue(line, message)
    if item is None:
        issue(line, "Row cannot be matched to an item; no item gets a winner")
        out.complete = False
        return
    if (
        problems
        or supplier is None
        or quantity is None
        or unit_price is None
        or currency is None
        or shipping is None
        or tax is None
    ):
        out.bad_items.append((_key(item), item))
        return
    with localcontext(_EXACT):
        total = quantity * unit_price + shipping + tax
    out.offers.append(
        Offer(
            ordinal=ordinal,
            source=name,
            row=line,
            supplier=supplier,
            item=item,
            quantity=quantity,
            unit_price=values["unit_price"],
            currency=currency,
            shipping=values["shipping"],
            tax=values["tax"],
            total=total,
        )
    )


def _text(col: str, value: str, problems: list[str]) -> str | None:
    if not value:
        problems.append(f"Missing {col}")
        return None
    if len(value) > MAX_TEXT_CHARS:
        problems.append(f"{col} is longer than {MAX_TEXT_CHARS} characters")
        return None
    if value.startswith(_FORMULA_START):
        problems.append(f"{col} starts like a spreadsheet formula")
        return None
    if _CONTROL.search(value):
        problems.append(f"{col} has control characters")
        return None
    return value


def _currency(value: str, problems: list[str]) -> str | None:
    if not value:
        problems.append("Missing currency")
        return None
    if not _CURRENCY.fullmatch(value):
        problems.append("Bad currency: use a 3-letter code like USD")
        return None
    return value


def _quantity(value: str, problems: list[str]) -> int | None:
    if not value:
        problems.append("Missing quantity")
        return None
    if not _QUANTITY.fullmatch(value):
        problems.append("Bad quantity: use a whole number from 1 to 999999999")
        return None
    return int(value)


def _amount(col: str, value: str, problems: list[str], positive: bool = False) -> Decimal | None:
    if not value:
        problems.append(f"Missing {col}")
        return None
    if not _AMOUNT.fullmatch(value):
        problems.append(f"Bad {col}: use a plain number like 12.50 (up to 6 decimals, no symbols)")
        return None
    amount = Decimal(value)
    if positive and amount == 0:
        problems.append(f"{col} must be more than 0")
        return None
    return amount


def _key(text: str) -> str:
    """Grouping key: case and runs of spaces do not split an item or a supplier."""
    return _SPACES.sub(" ", text).casefold()


def _distinct(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _list(values: list[str]) -> str:
    shown = ", ".join(values[:MAX_LISTED])
    more = len(values) - MAX_LISTED
    return f"{shown} and {more} more" if more > 0 else shown
