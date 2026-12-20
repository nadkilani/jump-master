"""python -m freefall.order_workbook --report R.json --decisions D.json --out NEW.xlsx

Writes the workbook only when every check passes, only to a new .xlsx file, and
only after the bytes read back as exactly what was meant. Exit 0 when written,
1 when refused (nothing is written), 2 on a usage error.
"""

from __future__ import annotations

import argparse
import os
import sys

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
    args = parser.parse_args(argv)

    out_name = records.file_name(args.out)
    problem = _destination_problem(args.out)
    if problem:
        return _refuse([f"{out_name}: {problem}"])
    try:
        shortlist = records.check_files(args.report, args.decisions)
        sheets = workbook.sheets(shortlist)
        data = xlsx.build(sheets)
        xlsx.verify(data, sheets)
    except records.RecordError as exc:
        return _refuse(exc.problems)
    except xlsx.WorkbookError as exc:
        return _refuse([f"{out_name}: {exc}"])
    try:
        _write_new(args.out, data, sheets)
    except FileExistsError:
        return _refuse([f"{out_name}: already exists; choose a new file name"])
    except (OSError, xlsx.WorkbookError) as exc:
        return _refuse([f"{out_name}: could not be written and checked ({type(exc).__name__})"])

    totals = ", ".join(f"{t.total} {t.currency} ({t.lines})" for t in shortlist.totals) or "none"
    print(
        f"Wrote {out_name}: {shortlist.count('chosen')} chosen, {shortlist.count('deferred')} deferred, "
        f"{shortlist.count('undecided')} undecided, {_plural(shortlist.flag_count, 'flag')}. "
        f"Totals by currency: {totals}. "
        "Nothing was ordered or sent."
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


def _write_new(path: str, data: bytes, sheets: list[xlsx.Sheet]) -> None:
    """Create the file (never replace one), then read it back from disk and check it."""
    with open(path, "xb") as fh:
        fh.write(data)
    try:
        with open(path, "rb") as fh:
            written = fh.read()
        if written != data:
            raise xlsx.WorkbookError("file on disk differs from what was written")
        xlsx.verify(written, sheets)
    except BaseException:
        os.remove(path)  # this run created it, so removing it leaves things as they were
        raise


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _refuse(problems: list[str]) -> int:
    print("Refused; no workbook was written:", file=sys.stderr)
    for line in problems:
        print(f"- {line}", file=sys.stderr)
    return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
