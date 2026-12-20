"""Command line: ``python -m freefall.quote_intake``.

    python -m freefall.quote_intake --profile MAPPING.json --input SUPPLIER.csv --out NEW_REPORT.json --yes
    python -m freefall.quote_intake --profile MAPPING.json --input SUPPLIER.xlsx --sheet NAME \\
        --out NEW_REPORT.json --yes

Everything is checked and compared first, in memory. The command then shows each
item's result and asks for a typed ``yes`` (or takes ``--yes`` given up front)
before it writes the one new report. Exit codes: 0 one complete new report was
written, 1 no report was written (a problem, not confirmed, or cancelled), 2 a
usage error.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any, TextIO

from freefall.quote_import import QuoteImportError
from freefall.quote_import.contract import file_name

from .intake import Intake, check_out, make_report, publish


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m freefall.quote_intake",
        description="Turn one supplier CSV or .xlsx sheet into a new quote report (v1) for review. Offline.",
    )
    p.add_argument("--profile", required=True, help="mapping profile JSON (quote_column_mapping, version 1)")
    p.add_argument("--input", required=True, help="supplier file: .csv, or .xlsx with --sheet")
    p.add_argument("--sheet", help="sheet to read from an .xlsx file (exact name)")
    p.add_argument("--out", required=True, help="new report .json to create (never replaced)")
    p.add_argument("--yes", action="store_true", help="confirm writing the report without the typed prompt")
    return p


def _describe(intake: Intake, err: TextIO) -> None:
    c = intake.conversion
    report = intake.report
    where = f'sheet "{c.sheet}" of {c.source}' if c.sheet else c.source
    err.write(f"Checked {where}: {len(c.rows)} quote rows, compared by the quotes engine.\n")
    offers: dict[str, dict[str, Any]] = {o["id"]: o for o in report["offers"]}
    for group in report["groups"]:
        winner = offers.get(group["winner"]) if group["winner"] else None
        if winner:
            row = f"{'sheet row' if c.sheet else 'line'} {winner['row']}"
            err.write(
                f"  {group['item']}: {winner['supplier']} is lowest at {winner['total']} {winner['currency']}"
                f" ({winner['source']} {row}, offer {winner['id']})\n"
            )
        else:
            err.write(f"  {group['item']}: no winner ({group['reason']})\n")
    if report["issues"]:
        err.write(f"  {len(report['issues'])} issue(s) listed in the report.\n")


def main(argv: list[str] | None = None, stdin: TextIO | None = None, stderr: TextIO | None = None) -> int:
    args = _parser().parse_args(argv)
    stdin = stdin or sys.stdin
    err = stderr or sys.stderr
    source = file_name(args.input)
    try:
        try:
            check_out(args.out, args.profile, args.input)
            intake = make_report(args.profile, args.input, args.sheet)
        except QuoteImportError as exc:
            err.write(f"Cannot make a report from {source}. No report was written.\n")
            for line in exc.summary().splitlines():
                err.write(f"  - {line}\n")
            return 1

        _describe(intake, err)
        err.write(f"Will create {file_name(args.out)} ({len(intake.data)} bytes, sha256 {intake.sha256}).\n")
        if not args.yes:
            err.write("Type yes to write this new report: ")
            err.flush()
            if stdin.readline().strip().lower() != "yes":
                err.write("\nNot confirmed. No report was written.\n")
                return 1
        try:
            publish(intake, args.out, args.profile, args.input)
        except QuoteImportError as exc:
            if not getattr(exc, "left_in_place", False):
                err.write("No report was written.\n")
            for line in exc.summary().splitlines():
                err.write(f"  - {line}\n")
            return 1
    except KeyboardInterrupt:
        err.write("\nCancelled. No report was written.\n")
        return 1
    err.write(f"Wrote {file_name(args.out)}: report v1, sha256 {intake.sha256}.\n")
    return 0
