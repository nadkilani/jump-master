"""Command line: ``python -m freefall.quote_intake``.

    python -m freefall.quote_intake --profile MAPPING.json --input SUPPLIER.csv --out NEW_REPORT.json --yes
    python -m freefall.quote_intake --profile A_MAP.json --input A.csv \\
        --profile B_MAP.json --input B.xlsx --sheet NAME --out NEW_REPORT.json --yes

Each supplier file is one block, ``--profile MAP --input FILE [--sheet SHEET]``,
in that order and nothing in between, so a mapping and a sheet always belong to
the file in their own block. Blocks are numbered from 1 in the order given; that
number is the first half of every offer id (``2:5`` is row 5 of the second
file). With a single file the three options may come in any order, as before.

Everything is checked and compared first, in memory, in one engine run. The
command then shows each item's result and asks for a typed ``yes`` (or takes
``--yes`` given up front) before it writes the one new report. Exit codes: 0 one
complete new report was written, 1 no report was written (a problem, not
confirmed, or cancelled), 2 a usage error.
"""

from __future__ import annotations

import sys
from typing import Any, TextIO

from freefall.quote_import import QuoteImportError
from freefall.quote_import.contract import file_name

from .intake import Block, Intake, check_out, make_reports, paths_of, publish

PROG = "python -m freefall.quote_intake"
USAGE = (
    f"usage: {PROG} --profile MAPPING.json --input SUPPLIER.csv|SUPPLIER.xlsx [--sheet SHEET]\n"
    f"       {' ' * len(PROG)} [--profile MAPPING.json --input SUPPLIER.csv|SUPPLIER.xlsx [--sheet SHEET] ...]\n"
    f"       {' ' * len(PROG)} --out NEW_REPORT.json [--yes]\n"
)
HELP = (
    USAGE
    + """
Turn supplier CSV files and .xlsx sheets into one new quote report (v1) for review. Offline.

Each supplier file is one block: --profile then --input then, for .xlsx, --sheet,
with nothing in between. Blocks are numbered 1, 2, ... in the order given.

  --profile MAPPING.json  mapping profile (quote_column_mapping, version 1) for the next --input
  --input FILE            supplier file: .csv, or .xlsx with --sheet
  --sheet SHEET           exact name of the sheet to read from this block's .xlsx file
  --out NEW_REPORT.json   new report to create (never replaced)
  --yes                   confirm writing the report without the typed prompt
  -h, --help              show this help
"""
)
_VALUED = ("--profile", "--input", "--sheet", "--out")


class _Usage(Exception):
    pass


def _tokens(argv: list[str]) -> list[tuple[str, str | None]]:
    out: list[tuple[str, str | None]] = []
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--yes":
            out.append((arg, None))
            i += 1
            continue
        option, eq, value = arg.partition("=")
        if option not in _VALUED:
            raise _Usage(f"unrecognized argument: {arg}")
        if not eq:
            if i + 1 >= len(argv) or argv[i + 1].startswith("-"):
                raise _Usage(f"{option} needs a value (use {option}=VALUE for a value that starts with -)")
            value = argv[i + 1]
            i += 1
        out.append((option, value))
        i += 1
    return out


def parse(argv: list[str]) -> tuple[list[Block], str, bool]:
    """Blocks in the order given, the output path, and whether --yes was given. Raises _Usage."""
    tokens = _tokens(argv)
    outs = [v for o, v in tokens if o == "--out"]
    yes = sum(o == "--yes" for o, _ in tokens)
    if len(outs) != 1:
        raise _Usage("give --out exactly once")
    if yes > 1:
        raise _Usage("--yes is given more than once")
    count = {o: sum(t == o for t, _ in tokens) for o in ("--profile", "--input", "--sheet")}
    if count["--profile"] == count["--input"] == 1 and count["--sheet"] <= 1:
        # One file: the options may come in any order, as before multiple files were accepted.
        values = {o: v for o, v in tokens}
        return [Block(str(values["--profile"]), str(values["--input"]), values.get("--sheet"))], str(outs[0]), yes == 1
    if count["--profile"] == 0 or count["--input"] == 0:
        raise _Usage("give --profile and --input for each supplier file")

    blocks: list[dict[str, str]] = []
    state = "free"  # free: no open block; input: --profile seen, its --input must follow; sheet: --sheet may follow
    for option, value in tokens:
        if option == "--profile":
            if state == "input":
                raise _Usage(f"--profile for file {len(blocks)} must be followed directly by its --input")
            blocks.append({"profile": str(value)})
            state = "input"
        elif option == "--input":
            if state != "input":
                raise _Usage(f"--input {file_name(str(value))} must come directly after its own --profile")
            blocks[-1]["input"] = str(value)
            state = "sheet"
        elif option == "--sheet":
            if state != "sheet":
                raise _Usage("--sheet must come directly after the --input of the file it belongs to")
            blocks[-1]["sheet"] = str(value)
            state = "free"
        else:  # --out, --yes: allowed only between blocks
            if state == "input":
                raise _Usage(f"--profile for file {len(blocks)} must be followed directly by its --input")
            state = "free"
    if state == "input":
        raise _Usage(f"--profile for file {len(blocks)} has no --input")
    return [Block(b["profile"], b["input"], b.get("sheet")) for b in blocks], str(outs[0]), yes == 1


def _where(intake: Intake, ordinal: int) -> str:
    c = intake.parts[ordinal - 1].conversion
    return f'sheet "{c.sheet}" of {c.source}' if c.sheet else c.source


def _describe(intake: Intake, err: TextIO) -> None:
    report = intake.report
    if len(intake.parts) == 1:
        rows = len(intake.parts[0].conversion.rows)
        err.write(f"Checked {_where(intake, 1)}: {rows} quote rows, compared by the quotes engine.\n")
    else:
        err.write(f"Checked {len(intake.parts)} supplier files, compared together by the quotes engine:\n")
        for ordinal, part in enumerate(intake.parts, start=1):
            err.write(f"  {ordinal}. {_where(intake, ordinal)}: {len(part.conversion.rows)} quote rows\n")
    offers: dict[str, dict[str, Any]] = {o["id"]: o for o in report["offers"]}
    for group in report["groups"]:
        winner = offers.get(group["winner"]) if group["winner"] else None
        if winner:
            ordinal = int(winner["id"].split(":")[0])
            sheet = intake.parts[ordinal - 1].conversion.sheet
            row = f"{'sheet row' if sheet else 'line'} {winner['row']}"
            err.write(
                f"  {group['item']}: {winner['supplier']} is lowest at {winner['total']} {winner['currency']}"
                f" ({winner['source']} {row}, offer {winner['id']})\n"
            )
        else:
            err.write(f"  {group['item']}: no winner ({group['reason']})\n")
    if report["issues"]:
        err.write(f"  {len(report['issues'])} issue(s) listed in the report.\n")


def main(argv: list[str] | None = None, stdin: TextIO | None = None, stderr: TextIO | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    stdin = stdin or sys.stdin
    err = stderr or sys.stderr
    if "-h" in argv or "--help" in argv:
        sys.stdout.write(HELP)
        return 0
    try:
        blocks, out, yes = parse(argv)
    except _Usage as exc:
        err.write(USAGE)
        err.write(f"{PROG}: error: {exc}\n")
        return 2
    names = ", ".join(file_name(str(b.input)) for b in blocks)
    try:
        try:
            check_out(out, *paths_of(blocks))
            intake = make_reports(blocks)
        except QuoteImportError as exc:
            err.write(f"Cannot make a report from {names}. No report was written.\n")
            for line in exc.summary().splitlines():
                err.write(f"  - {line}\n")
            return 1

        _describe(intake, err)
        err.write(f"Will create {file_name(out)} ({len(intake.data)} bytes, sha256 {intake.sha256}).\n")
        if not yes:
            err.write("Type yes to write this new report: ")
            err.flush()
            if stdin.readline().strip().lower() != "yes":
                err.write("\nNot confirmed. No report was written.\n")
                return 1
        try:
            publish(intake, out)
        except QuoteImportError as exc:
            if not getattr(exc, "left_in_place", False):
                err.write("No report was written.\n")
            for line in exc.summary().splitlines():
                err.write(f"  - {line}\n")
            return 1
    except KeyboardInterrupt:
        err.write("\nCancelled. No report was written.\n")
        return 1
    err.write(f"Wrote {file_name(out)}: report v1, sha256 {intake.sha256}.\n")
    return 0
