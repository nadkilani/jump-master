"""Supplier file to quote report: import (#304), compare (#299) in memory, translate rows, publish.

One supplier CSV or one named ``.xlsx`` sheet goes through the quote import layer
(:func:`freefall.quote_import.import_quotes`), which checks every row against the
saved column mapping and remembers the source row of each canonical row. The
canonical CSV stays in memory and goes to the quotes engine
(:func:`freefall.quotes.compare_sources`) as one :class:`~freefall.quotes.Source`.
The engine numbers rows by canonical CSV line; every line it names (offer ids and
rows, group ids, winners, issue rows) is translated back to the supplier file's own
row, so the report points at what the person can open. Anything the translation
cannot place on exactly one source row is refused.

The report is quote report v1 exactly, with the engine's own rendering, so the
same input always gives the same bytes. It is published only as a new file, after
both inputs are read again and found unchanged.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
from collections.abc import Callable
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
# The one input's number in offer ids ("ordinal:row"): a single file is always 1.
ORDINAL = 1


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
class Intake:
    """A checked report, not yet written, and what it was made from."""

    conversion: Conversion
    report: dict[str, Any]
    data: bytes
    profile_sha256: str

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


def make_report(
    profile_path: str | os.PathLike[str],
    input_path: str | os.PathLike[str],
    sheet: str | None = None,
    engine: Engine | None = None,
) -> Intake:
    """Import, compare and translate. Writes nothing; raises QuoteImportError (or QuoteIntakeError)."""
    engine = engine or load_engine()
    profile_bytes = _read(profile_path, MAX_PROFILE_BYTES, "Profile")
    conversion = import_quotes(profile_path, input_path, sheet)
    # The mapping used must be the one in the bytes hashed here, which are checked again before publishing.
    if parse_profile(profile_bytes) != conversion.profile:
        raise QuoteIntakeError([f"Profile {file_name(os.fspath(profile_path))} changed while it was being read."])
    report = translate(conversion, engine)
    return Intake(conversion, report, render(report), _sha(profile_bytes))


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


def _fail(conversion: Conversion, what: str) -> QuoteIntakeError:
    return QuoteIntakeError(
        [f"The quotes engine's report for {conversion.source} cannot be traced to source rows: {what}."]
    )


def _exact(value: Any, keys: tuple[str, ...]) -> bool:
    return isinstance(value, dict) and tuple(value) == keys


def translate(conversion: Conversion, engine: Engine) -> dict[str, Any]:
    """Run the engine on the canonical CSV in memory and rewrite its lines as source rows."""
    name = conversion.source
    canonical = conversion.csv_text()
    if canonical.count("\n") != len(conversion.rows) + 1:
        raise _fail(conversion, "a canonical row spans more than one line")
    lines = _row_map(conversion)
    report = engine.compare_sources([engine.source(name, data=canonical.encode("utf-8"))])
    if not _exact(report, REPORT_KEYS) or report["version"] != REPORT_VERSION:
        raise _fail(conversion, "it is not quote report version 1")
    if not all(isinstance(report[k], list) for k in REPORT_KEYS[1:]):
        raise _fail(conversion, "it is not quote report version 1")

    ids: dict[str, str] = {}
    offers = []
    for offer in report["offers"]:
        if not _exact(offer, OFFER_KEYS) or offer["source"] != name:
            raise _fail(conversion, "an offer has unexpected fields or another file name")
        line = offer["row"]
        if type(line) is not int or line == 1 or line not in lines or offer["id"] != f"{ORDINAL}:{line}":
            raise _fail(conversion, "an offer names a line that is not one quote row")
        expected = conversion.rows[line - 2].values
        got = tuple(str(offer[k]) for k in CANONICAL)
        if got != expected:
            raise _fail(conversion, f"the offer on line {line} does not hold that row's values")
        new_id = f"{ORDINAL}:{lines[line]}"
        if offer["id"] in ids:
            raise _fail(conversion, f"line {line} has two offers")
        ids[offer["id"]] = new_id
        offers.append({**offer, "id": new_id, "row": lines[line]})
    if len(offers) != len(conversion.rows):
        raise _fail(conversion, f"{len(conversion.rows)} rows were imported but {len(offers)} offers came back")

    groups = []
    grouped: list[str] = []
    for group in report["groups"]:
        if not _exact(group, GROUP_KEYS) or not isinstance(group["ids"], list):
            raise _fail(conversion, "a group has unexpected fields")
        if any(i not in ids for i in group["ids"]):
            raise _fail(conversion, "a group names an offer that is not in the report")
        winner = group["winner"]
        if winner is not None and winner not in group["ids"]:
            raise _fail(conversion, "a group's winner is not one of its offers")
        grouped.extend(group["ids"])
        groups.append(
            {**group, "ids": [ids[i] for i in group["ids"]], "winner": None if winner is None else ids[winner]}
        )
    if sorted(grouped) != sorted(ids):
        raise _fail(conversion, "an offer is in no group or in more than one")

    issues = []
    for issue in report["issues"]:
        if not _exact(issue, ISSUE_KEYS) or issue["source"] != name:
            raise _fail(conversion, "an issue has unexpected fields or another file name")
        row = issue["row"]
        if row is not None and (type(row) is not int or row not in lines):
            raise _fail(conversion, "an issue names a line that is not one source row")
        issues.append({**issue, "row": None if row is None else lines[row]})

    return {"version": REPORT_VERSION, "offers": offers, "groups": groups, "issues": issues}


def check_out(out: str | os.PathLike[str], *inputs: str | os.PathLike[str]) -> None:
    """Refuse an output path that is not a new .json file in an existing folder."""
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


def _unchanged(intake: Intake, profile_path: str | os.PathLike[str], input_path: str | os.PathLike[str]) -> None:
    problems = []
    if _sha(_read(input_path, MAX_FILE_BYTES, "Supplier file")) != intake.conversion.sha256:
        problems.append(f"{intake.conversion.source} changed after it was checked.")
    if _sha(_read(profile_path, MAX_PROFILE_BYTES, "Profile")) != intake.profile_sha256:
        problems.append(f"Profile {file_name(os.fspath(profile_path))} changed after it was checked.")
    if problems:
        raise QuoteIntakeError([*problems, "Run the import again so the report matches the files."])


def _place(temp: str, out: str) -> None:
    """Give the finished temporary file its name, failing if the name is taken. Never replaces."""
    if os.name == "nt":
        os.rename(temp, out)  # raises FileExistsError on Windows when out exists
    else:
        os.link(temp, out)  # raises FileExistsError when out exists


def publish(
    intake: Intake,
    out: str | os.PathLike[str],
    profile_path: str | os.PathLike[str],
    input_path: str | os.PathLike[str],
) -> None:
    """Write the report as a new file, or nothing.

    The bytes go to a new hidden file beside ``out`` (exclusive create), are
    flushed and read back, then both inputs are read again and must be the
    bytes that were checked. Only then is the file given its name, by an
    operation that fails if the name exists. Any failure or cancellation
    before that removes only this run's temporary file.
    """
    path = os.fspath(out)
    check_out(path, profile_path, input_path)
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
        _unchanged(intake, profile_path, input_path)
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
