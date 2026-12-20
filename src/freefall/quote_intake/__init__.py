"""Offline step from supplier CSV files and .xlsx sheets to one quote report (v1) for review.

Reuses the quote import layer (#304) to read each file with its own saved column
mapping, and the quotes engine (#299, ``freefall.quotes``) to compare them all in
one run in memory. Every row in the report is a supplier file's own row, and
offer ids are ``INPUT:ROW`` with inputs numbered from 1 in the order given. See
README.md in this folder.

    from freefall.quote_intake import Block, make_reports, publish
    intake = make_reports([Block("a_map.json", "A.csv"), Block("b_map.json", "B.xlsx", "Quotes")])
    publish(intake, "report.json")  # new file only
"""

from .intake import (
    Block,
    Intake,
    QuoteIntakeError,
    check_out,
    load_engine,
    make_report,
    make_reports,
    publish,
    render,
    translate,
)

__all__ = [
    "Block",
    "Intake",
    "QuoteIntakeError",
    "check_out",
    "load_engine",
    "make_report",
    "make_reports",
    "publish",
    "render",
    "translate",
]
