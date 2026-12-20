"""Command line: python -m freefall.quotes A.csv B.csv > report.json

Reads only the files named on the command line, writes the UTF-8 JSON report to
stdout and nothing else. Exit 0 when a report was written, even if it lists
issues; exit 2 on a usage error.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import BinaryIO

from freefall.quotes.engine import HEADER, MAX_FILES, compare_files


def render(report: dict) -> bytes:
    return (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def main(argv: list[str] | None = None, out: BinaryIO | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m freefall.quotes",
        description=(
            "Compare supplier quotes from CSV files with the header "
            f"{','.join(HEADER)} and print a JSON report. "
            "Total = quantity x unit_price + shipping + tax, exact decimals, no currency conversion."
        ),
    )
    parser.add_argument("files", nargs="+", metavar="FILE", help=f"supplier CSV export (up to {MAX_FILES})")
    args = parser.parse_args(argv)
    if len(args.files) > MAX_FILES:
        parser.error(f"at most {MAX_FILES} files at a time")
    stream = out if out is not None else sys.stdout.buffer
    stream.write(render(compare_files(args.files)))
    stream.flush()
    return 0
