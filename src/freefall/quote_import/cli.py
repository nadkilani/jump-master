"""Command line: ``python -m freefall.quote_import``.

    python -m freefall.quote_import --profile PROFILE.json --input SUPPLIER.csv \\
        --out NEW.csv --provenance NEW.json
    python -m freefall.quote_import --profile PROFILE.json --input SUPPLIER.xlsx --sheet NAME \\
        --out NEW.csv --provenance NEW.json

Everything is checked first. Then the command says what it will write and asks
for a typed ``yes`` (or takes ``--yes`` given up front) before it writes the two
new files. Exit codes: 0 written, 1 not written (a problem, or not confirmed),
2 a usage error.
"""

from __future__ import annotations

import argparse
import sys
from typing import TextIO

from .contract import QuoteImportError, file_name
from .convert import check_outputs, import_quotes, write_outputs


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m freefall.quote_import",
        description="Convert a supplier CSV or .xlsx sheet to canonical quote CSV using a saved column mapping.",
    )
    p.add_argument("--profile", required=True, help="mapping profile JSON (quote_column_mapping, version 1)")
    p.add_argument("--input", required=True, help="supplier file: .csv, or .xlsx with --sheet")
    p.add_argument("--sheet", help="sheet name to read from an .xlsx file (exact)")
    p.add_argument("--out", required=True, help="new canonical quote CSV to create (never replaced)")
    p.add_argument("--provenance", required=True, help="new provenance JSON to create (never replaced)")
    p.add_argument("--yes", action="store_true", help="confirm the export without the typed prompt")
    return p


def main(argv: list[str] | None = None, stdin: TextIO | None = None, stderr: TextIO | None = None) -> int:
    args = _parser().parse_args(argv)
    stdin = stdin or sys.stdin
    err = stderr or sys.stderr
    source = file_name(args.input)
    try:
        check_outputs(args.out, args.provenance)
        conversion = import_quotes(args.profile, args.input, args.sheet)
    except QuoteImportError as exc:
        err.write(f"Cannot import {source}. Nothing was written.\n")
        for line in exc.summary().splitlines():
            err.write(f"  - {line}\n")
        return 1

    where = f'sheet "{conversion.sheet}" of {source}' if conversion.sheet else source
    err.write(f"Checked {where}: {len(conversion.rows)} quote rows, all 7 columns mapped.\n")
    for canonical, header in conversion.profile.columns:
        err.write(f'  {canonical:<10} <- "{header}"\n')
    err.write(f"Will create {args.out} (quotes) and {args.provenance} (provenance).\n")
    if not args.yes:
        err.write("Type yes to write these two new files: ")
        err.flush()
        if stdin.readline().strip().lower() not in ("y", "yes"):
            err.write("\nNot confirmed. Nothing was written.\n")
            return 1
    try:
        write_outputs(conversion, args.out, args.provenance)
    except QuoteImportError as exc:
        err.write(f"{exc.summary()}\n")
        return 1
    err.write(f"Wrote {len(conversion.rows)} quote rows to {args.out} and provenance to {args.provenance}.\n")
    return 0
