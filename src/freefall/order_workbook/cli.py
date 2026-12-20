"""python -m freefall.order_workbook --report R.json --decisions D.json --out NEW.xlsx

Writes the workbook only when every check passes, only to a new .xlsx file, and
only after the bytes read back as exactly what was meant. Exit 0 when written,
1 when refused (nothing is written), 2 on a usage error.

Publishing never replaces or deletes a file this run did not create. The
workbook is written to a private temporary file in the destination folder,
read back and checked, the two inputs are read again to see they did not
change, and only then is the temporary file given the destination name with an
operation that fails if that name exists (a rename on Windows, a hard link
elsewhere). A destination that changes after that is reported, never removed.
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
from collections.abc import Callable

from . import records, workbook, xlsx


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m freefall.order_workbook",
        description="Turn a quote report and its decision record into a verified Excel shortlist. "
        "Offline; nothing is ordered or sent.",
    )
    parser.add_argument("--report", required=True, help="quote report JSON (contract v1)")
    parser.add_argument("--decisions", required=True, help="decision record JSON exported by the review page")
    parser.add_argument("--out", required=True, help="new .xlsx file to create; an existing file is never replaced")
    parser.add_argument(
        "--allow-unbound-legacy",
        action="store_true",
        help="accept an older decision record that has no report_sha256; the workbook is marked UNVERIFIED",
    )
    args = parser.parse_args(argv)

    out_name = records.file_name(args.out)
    problem = _destination_problem(args.out)
    if problem:
        return _refuse([f"{out_name}: {problem}"])
    report_name, record_name = records.file_name(args.report), records.file_name(args.decisions)
    try:
        verified = records.read_pair(args.report, args.decisions)
        shortlist = records.check_bytes(verified[0], report_name, verified[1], record_name, args.allow_unbound_legacy)
        sheets = workbook.sheets(shortlist)
        data = xlsx.build(sheets)
        xlsx.verify(data, sheets)
    except records.RecordError as exc:
        return _refuse(exc.problems)
    except xlsx.WorkbookError as exc:
        return _refuse([f"{out_name}: {exc}"])

    def inputs_unchanged() -> None:
        if records.read_pair(args.report, args.decisions) != verified:
            raise records.RecordError(
                [
                    f"{report_name} or {record_name} changed while the workbook was being made. "
                    f"{records.review_again(report_name)}, or run again if the change was expected"
                ]
            )

    try:
        _write_new(args.out, data, sheets, inputs_unchanged)
    except records.RecordError as exc:
        return _refuse(exc.problems)
    except FileExistsError:
        return _refuse([f"{out_name}: another file took this name before it could be published; it was left as is"])
    except _LeftInPlace as exc:
        return _refuse([f"{out_name}: {exc}"], written=True)
    except (OSError, xlsx.WorkbookError) as exc:
        return _refuse([f"{out_name}: could not be written and checked ({type(exc).__name__})"])

    totals = ", ".join(f"{t.total} {t.currency} ({t.lines})" for t in shortlist.totals) or "none"
    if not shortlist.bound:
        print(
            f"WARNING: UNVERIFIED. {record_name} has no report_sha256, so nothing shows it was reviewed "
            f"against this exact {report_name}. {records.review_again(report_name)}.",
            file=sys.stderr,
        )
    print(
        f"Wrote {out_name}: {shortlist.count('chosen')} chosen, {shortlist.count('deferred')} deferred, "
        f"{shortlist.count('undecided')} undecided, {_plural(shortlist.flag_count, 'flag')}. "
        f"Totals by currency: {totals}. "
        + ("Report binding: verified (report_sha256 matches). " if shortlist.bound else "Report binding: UNVERIFIED. ")
        + "Nothing was ordered or sent."
    )
    return 0


def _destination_problem(path: str) -> str | None:
    if not path.lower().endswith(".xlsx"):
        return "the destination must end in .xlsx"
    if os.path.lexists(path):
        return "already exists; choose a new file name"
    parent = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(parent):
        return "its folder does not exist"
    return None


class _LeftInPlace(Exception):
    """The destination was published but no longer reads back as this run's workbook."""


def _write_new(path: str, data: bytes, sheets: list[xlsx.Sheet], inputs_unchanged: Callable[[], None]) -> None:
    """Write to a private temporary file, check it, recheck the inputs, then publish without replacing anything."""
    folder = os.path.dirname(os.path.abspath(path))
    temp = os.path.join(folder, f"~order_workbook_{secrets.token_hex(8)}.partial")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o644)
    ours = os.fstat(fd)
    published = False
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        _check_on_disk(temp, data, sheets, ours)
        inputs_unchanged()  # immediately before publishing
        _publish(temp, path)
        published = True
    finally:
        if not published or not _WINDOWS:
            _remove_if_ours(temp, ours)  # a hard link was published; the temporary name goes
    try:
        _check_on_disk(path, data, sheets, ours)
    except (OSError, xlsx.WorkbookError):
        raise _LeftInPlace(
            "was published but no longer reads back as this workbook (another program changed or replaced it); "
            "it was left in place, not deleted. Do not use it; export again to a new name"
        ) from None


_WINDOWS = os.name == "nt"


def _publish(temp: str, path: str) -> None:
    """Give the checked file its name; raises FileExistsError rather than replace anything."""
    if _WINDOWS:
        os.rename(temp, path)  # MoveFileExW without MOVEFILE_REPLACE_EXISTING: fails if path exists
    else:
        os.link(temp, path)  # fails if path exists; os.rename would replace it on POSIX


def _check_on_disk(path: str, data: bytes, sheets: list[xlsx.Sheet], ours: os.stat_result) -> None:
    with open(path, "rb") as fh:
        same = os.path.samestat(os.fstat(fh.fileno()), ours)
        written = fh.read(len(data) + 1)
    if not same:
        raise xlsx.WorkbookError("file on disk is not the one this run created")
    if written != data:
        raise xlsx.WorkbookError("file on disk differs from what was written")
    xlsx.verify(written, sheets)


def _remove_if_ours(path: str, ours: os.stat_result) -> None:
    """Remove the temporary file only while it is still the one this run created."""
    try:
        if os.path.samestat(os.stat(path), ours):
            os.remove(path)
    except OSError:
        pass


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _refuse(problems: list[str], written: bool = False) -> int:
    print("Refused:" if written else "Refused; no workbook was written:", file=sys.stderr)
    for line in problems:
        print(f"- {line}", file=sys.stderr)
    return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
