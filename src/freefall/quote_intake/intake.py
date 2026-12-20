"""Supplier files to one quote report: import (#304), compare (#299) once, translate rows, publish.

Each input is one supplier CSV or one named ``.xlsx`` sheet with its own saved
column mapping. Each goes through the quote import layer
(:func:`freefall.quote_import.import_quotes`), which checks every row and
remembers the source row of each canonical row. The canonical CSVs stay in
memory and go to the quotes engine (:func:`freefall.quotes.compare_sources`) in
one call, one :class:`~freefall.quotes.Source` per input, in the order given, so
input *n* is ordinal *n* in offer ids (``"n:ROW"``). The engine numbers rows by
canonical CSV line; every line it names (offer ids and rows, group ids, winners,
issue rows) is translated back to that input's own row, so the report points at
what the person can open. Anything the translation cannot place on exactly one
row of exactly one input is refused.

The report is quote report v1 exactly, with the engine's own rendering, so the
same inputs in the same order always give the same bytes. It is published only
as a new file, after every input and every profile is read again and found
unchanged.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from freefall.quote_import import Conversion, QuoteImportError, import_quotes, parse_profile
from freefall.quote_import.contract import CANONICAL, MAX_FILE_BYTES, MAX_PROFILE_BYTES, file_name

REPORT_VERSION = 1
REPORT_KEYS = ("version", "offers", "groups", "issues")
OFFER_KEYS = (
    "id",
    "supplier",
    "item",
    "quantity",
    "unit_price",
    "currency",
    "shipping",
    "tax",
    "total",
    "source",
    "row",
)
GROUP_KEYS = ("item", "ids", "winner", "reason")
ISSUE_KEYS = ("source", "row", "message")
# Bounds on one run as a whole; each file is also bounded by the import layer (10 MB, 50,000 rows).
MAX_INPUTS = 20
MAX_TOTAL_BYTES = 40 * 1024 * 1024
MAX_TOTAL_ROWS = 50_000


class QuoteIntakeError(QuoteImportError):
    """A reason no report was written. Same shape as the import layer's errors: plain words, no prices.

    ``left_in_place`` is true only when a file another program put at the output path was left alone.
    """

    left_in_place = False


@dataclass(frozen=True)
class Engine:
    """The two names this layer uses from the quotes engine (#299)."""

    source: Any
    compare_sources: Callable[[list[Any]], dict[str, Any]]


@dataclass(frozen=True)
class Block:
    """One input as given: its mapping profile, the supplier file and, for .xlsx, the sheet."""

    profile: str | os.PathLike[str]
    input: str | os.PathLike[str]
    sheet: str | None = None


@dataclass(frozen=True)
class Part:
    """One input after checking: what was given, what was read, and the hash of the profile bytes used."""

    block: Block
    conversion: Conversion
    profile_sha256: str


@dataclass(frozen=True)
class Intake:
    """A checked report, not yet written, and the inputs it was made from, in order (ordinal 1 first)."""

    parts: tuple[Part, ...]
    report: dict[str, Any]
    data: bytes

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


def load_engine() -> Engine:
    """Import the quotes engine, or say plainly that it is missing."""
    try:
        from freefall.quotes import VERSION, Source, compare_sources
    except ImportError:
        raise QuoteIntakeError(
            [
                "The quotes engine (freefall.quotes, pull request #299) is not installed, so no report can be made.",
                "Install a Jump Master build that includes it, then run this again.",
            ]
        ) from None
    if VERSION != REPORT_VERSION:
        raise QuoteIntakeError(
            [f"The installed quotes engine makes report version {VERSION}; this needs version {REPORT_VERSION}."]
        )
    return Engine(Source, compare_sources)


def render(report: dict[str, Any]) -> bytes:
    """The engine's own report bytes: UTF-8, two-space indent, non-ASCII kept, final newline."""
    return (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _read(path: str | os.PathLike[str], limit: int, what: str) -> bytes:
    name = file_name(os.fspath(path))
    try:
        with open(path, "rb") as fh:
            data = fh.read(limit + 1)
    except OSError:
        raise QuoteIntakeError([f"{what} {name} could not be read."]) from None
    if len(data) > limit:
        raise QuoteIntakeError([f"{what} {name} is too large."])
    return data


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _label(blocks: Sequence[Block], ordinal: int) -> str:
    """How a problem names its input: nothing for one input, "Input 2 (B.xlsx): " for several."""
    if len(blocks) == 1:
        return ""
    return f"Input {ordinal} ({file_name(os.fspath(blocks[ordinal - 1].input))}): "


def _preflight(blocks: Sequence[Block]) -> None:
    """Checks that need no file content: count, distinct base names, sizes. Raises with every problem found."""
    if not blocks:
        raise QuoteIntakeError(["Give at least one supplier file."])
    if len(blocks) > MAX_INPUTS:
        raise QuoteIntakeError([f"{len(blocks)} supplier files were given; at most {MAX_INPUTS} go in one report."])
    problems = []
    seen: dict[str, int] = {}
    for ordinal, block in enumerate(blocks, start=1):
        # The report names an input by base name only, so two inputs must not share one (case ignored, as on Windows).
        key = file_name(os.fspath(block.input)).casefold()
        if key in seen:
            problems.append(
                f"Inputs {seen[key]} and {ordinal} have the same file name, "
                f"{file_name(os.fspath(block.input))}, so the report could not tell them apart. "
                "Rename one copy."
            )
        seen.setdefault(key, ordinal)
    total = 0
    for block in blocks:
        try:
            total += os.stat(block.input).st_size if os.path.isfile(block.input) else 0
        except OSError:
            pass  # the import names a missing or unreadable file
    if total > MAX_TOTAL_BYTES:
        problems.append(f"The supplier files add up to more than {MAX_TOTAL_BYTES // (1024 * 1024)} MB.")
    if problems:
        raise QuoteIntakeError(problems)


def _import(block: Block) -> Part:
    profile_bytes = _read(block.profile, MAX_PROFILE_BYTES, "Profile")
    conversion = import_quotes(block.profile, block.input, block.sheet)
    # The mapping used must be the one in the bytes hashed here, which are checked again before publishing.
    if parse_profile(profile_bytes) != conversion.profile:
        raise QuoteIntakeError([f"Profile {file_name(os.fspath(block.profile))} changed while it was being read."])
    return Part(block, conversion, _sha(profile_bytes))


def make_reports(blocks: Sequence[Block], engine: Engine | None = None) -> Intake:
    """Check every input, then compare them all in one engine call. Writes nothing.

    Every input is imported even when an earlier one fails, so one error lists the
    problems of all of them. Raises QuoteImportError (or QuoteIntakeError).
    """
    blocks = tuple(blocks)
    engine = engine or load_engine()
    _preflight(blocks)
    parts: list[Part] = []
    if len(blocks) == 1:
        parts.append(_import(blocks[0]))  # one input: the import layer's error, unchanged
    else:
        problems: list[str] = []
        for ordinal, block in enumerate(blocks, start=1):
            try:
                parts.append(_import(block))
            except QuoteImportError as exc:
                problems.extend(_label(blocks, ordinal) + p for p in exc.problems)
        if problems:
            raise QuoteIntakeError(problems)
    rows = sum(len(p.conversion.rows) for p in parts)
    if rows > MAX_TOTAL_ROWS:
        raise QuoteIntakeError(
            [f"The supplier files hold {rows} quote rows; at most {MAX_TOTAL_ROWS} go in one report."]
        )
    report = translate([p.conversion for p in parts], engine)
    return Intake(tuple(parts), report, render(report))


def make_report(
    profile_path: str | os.PathLike[str],
    input_path: str | os.PathLike[str],
    sheet: str | None = None,
    engine: Engine | None = None,
) -> Intake:
    """One input: :func:`make_reports` with a single :class:`Block`."""
    return make_reports([Block(profile_path, input_path, sheet)], engine)


def _row_map(conversion: Conversion) -> dict[int, int]:
    """Canonical CSV line to source row, header included; refused unless one to one and in order."""
    lines = {1: 1}
    last = 1
    for line, row in enumerate(conversion.rows, start=2):
        if row.source_row <= last:
            raise QuoteIntakeError(
                [f"{conversion.source}: source rows are not in order, so evidence would be unclear."]
            )
        lines[line] = last = row.source_row
    return lines


def _fail(names: Sequence[str], what: str) -> QuoteIntakeError:
    return QuoteIntakeError(
        [f"The quotes engine's report for {', '.join(names)} cannot be traced to source rows: {what}."]
    )


def _exact(value: Any, keys: tuple[str, ...]) -> bool:
    return isinstance(value, dict) and tuple(value) == keys


def translate(conversions: Sequence[Conversion], engine: Engine) -> dict[str, Any]:
    """Run the engine once on all canonical CSVs in memory and rewrite its lines as each input's own rows.

    Input *n* (1-based, in the order given) is the engine's ordinal *n*. Offers must
    come back in input order and row order, each naming its input's file and a line
    that is one imported row of that input, with that row's values.
    """
    names = [c.source for c in conversions]
    if len({n.casefold() for n in names}) != len(names):
        raise QuoteIntakeError(["Two inputs have the same file name, so the report could not tell them apart."])
    ordinal_of = {name: k for k, name in enumerate(names, start=1)}
    maps = []
    sources = []
    for conversion in conversions:
        canonical = conversion.csv_text()
        if canonical.count("\n") != len(conversion.rows) + 1:
            raise _fail([conversion.source], "a canonical row spans more than one line")
        maps.append(_row_map(conversion))
        sources.append(engine.source(conversion.source, data=canonical.encode("utf-8")))
    report = engine.compare_sources(sources)
    if not _exact(report, REPORT_KEYS) or report["version"] != REPORT_VERSION:
        raise _fail(names, "it is not quote report version 1")
    if not all(isinstance(report[k], list) for k in REPORT_KEYS[1:]):
        raise _fail(names, "it is not quote report version 1")

    ids: dict[str, str] = {}
    offers = []
    last: tuple[int, int] = (0, 0)
    for offer in report["offers"]:
        if not _exact(offer, OFFER_KEYS) or offer["source"] not in ordinal_of:
            raise _fail(names, "an offer has unexpected fields or names a file that is not an input")
        k = ordinal_of[offer["source"]]
        lines, line = maps[k - 1], offer["row"]
        if type(line) is not int or line == 1 or line not in lines or offer["id"] != f"{k}:{line}":
            raise _fail(names, f"an offer for input {k} names a line that is not one of its quote rows")
        if offer["id"] in ids:
            raise _fail(names, f"input {k} line {line} has two offers")
        if (k, line) < last:
            raise _fail(names, "offers are not in input and row order")
        last = (k, line)
        expected = conversions[k - 1].rows[line - 2].values
        if tuple(str(offer[c]) for c in CANONICAL) != expected:
            raise _fail(names, f"the offer on input {k} line {line} does not hold that row's values")
        new_id = f"{k}:{lines[line]}"
        ids[offer["id"]] = new_id
        offers.append({**offer, "id": new_id, "row": lines[line]})
    imported = sum(len(c.rows) for c in conversions)
    if len(offers) != imported:
        raise _fail(names, f"{imported} rows were imported but {len(offers)} offers came back")

    groups = []
    grouped: list[str] = []
    for group in report["groups"]:
        if not _exact(group, GROUP_KEYS) or not isinstance(group["ids"], list):
            raise _fail(names, "a group has unexpected fields")
        if any(i not in ids for i in group["ids"]):
            raise _fail(names, "a group names an offer that is not in the report")
        winner = group["winner"]
        if winner is not None and winner not in group["ids"]:
            raise _fail(names, "a group's winner is not one of its offers")
        grouped.extend(group["ids"])
        groups.append(
            {**group, "ids": [ids[i] for i in group["ids"]], "winner": None if winner is None else ids[winner]}
        )
    if sorted(grouped) != sorted(ids):
        raise _fail(names, "an offer is in no group or in more than one")

    issues = []
    for issue in report["issues"]:
        if not _exact(issue, ISSUE_KEYS) or issue["source"] not in ordinal_of:
            raise _fail(names, "an issue has unexpected fields or names a file that is not an input")
        k, row = ordinal_of[issue["source"]], issue["row"]
        if row is not None and (type(row) is not int or row not in maps[k - 1]):
            raise _fail(names, f"an issue for input {k} names a line that is not one of its rows")
        issues.append({**issue, "row": None if row is None else maps[k - 1][row]})

    return {"version": REPORT_VERSION, "offers": offers, "groups": groups, "issues": issues}


def check_out(out: str | os.PathLike[str], *inputs: str | os.PathLike[str]) -> None:
    """Refuse an output path that is not a new .json file in an existing folder, or that is an input."""
    path = os.fspath(out)
    name = file_name(path)
    if not name.lower().endswith(".json"):
        raise QuoteIntakeError([f"{name}: the report must be a new .json file."])
    if os.path.lexists(path):
        raise QuoteIntakeError([f"{name} already exists. Choose a new name; existing files are never replaced."])
    if not os.path.isdir(os.path.dirname(os.path.abspath(path))):
        raise QuoteIntakeError([f"The folder for {name} does not exist."])
    for other in inputs:
        if os.path.normcase(os.path.abspath(other)) == os.path.normcase(os.path.abspath(path)):
            raise QuoteIntakeError([f"{name} is one of the inputs. Choose a new name."])


def paths_of(blocks: Sequence[Block]) -> list[str | os.PathLike[str]]:
    """Every profile and supplier file given, for :func:`check_out`."""
    return [p for b in blocks for p in (b.profile, b.input)]


def _unchanged(intake: Intake) -> None:
    """Read every input and every profile again; all must be the bytes that were checked."""
    problems = []
    for ordinal, part in enumerate(intake.parts, start=1):
        label = _label([p.block for p in intake.parts], ordinal)
        try:
            if _sha(_read(part.block.input, MAX_FILE_BYTES, "Supplier file")) != part.conversion.sha256:
                problems.append(f"{label}{part.conversion.source} changed after it was checked.")
        except QuoteIntakeError as exc:
            problems.extend(label + p for p in exc.problems)
        try:
            if _sha(_read(part.block.profile, MAX_PROFILE_BYTES, "Profile")) != part.profile_sha256:
                problems.append(
                    f"{label}Profile {file_name(os.fspath(part.block.profile))} changed after it was checked."
                )
        except QuoteIntakeError as exc:
            problems.extend(label + p for p in exc.problems)
    if problems:
        raise QuoteIntakeError([*problems, "Run the import again so the report matches the files."])


def _place(temp: str, out: str) -> None:
    """Give the finished temporary file its name, failing if the name is taken. Never replaces."""
    if os.name == "nt":
        os.rename(temp, out)  # raises FileExistsError on Windows when out exists
    else:
        os.link(temp, out)  # raises FileExistsError when out exists


def publish(intake: Intake, out: str | os.PathLike[str]) -> None:
    """Write the report as a new file, or nothing.

    The bytes go to a new hidden file beside ``out`` (exclusive create), are
    flushed and read back, then every input and profile is read again and must
    be the bytes that were checked. Only then is the file given its name, by an
    operation that fails if the name exists. Any failure or cancellation
    before that removes only this run's temporary file.
    """
    path = os.fspath(out)
    check_out(path, *paths_of([p.block for p in intake.parts]))
    folder = os.path.dirname(os.path.abspath(path))
    temp = os.path.join(folder, f".{file_name(path)}.{secrets.token_hex(8)}.partial")
    created = False
    try:
        with open(temp, "xb") as fh:
            created = True
            fh.write(intake.data)
            fh.flush()
            os.fsync(fh.fileno())
        if _read(temp, len(intake.data), "Report") != intake.data:
            raise QuoteIntakeError(["The report did not read back as written. Nothing was kept."])
        _unchanged(intake)
        try:
            _place(temp, path)
        except FileExistsError:
            raise QuoteIntakeError(
                [f"{file_name(path)} appeared before the report was saved. It was left alone; nothing was written."]
            ) from None
    except OSError as exc:
        raise QuoteIntakeError([f"Could not write the report ({exc.strerror or 'error'}). Nothing was kept."]) from None
    finally:
        if created:
            try:
                os.remove(temp)  # after a hard link the report stays under its new name
            except OSError:
                pass
    if _read(path, len(intake.data), "Report") != intake.data:
        error = QuoteIntakeError(
            [f"{file_name(path)} was changed by another program right after saving. It was left in place; check it."]
        )
        error.left_in_place = True
        raise error
