"""One offline step from a supplier CSV or .xlsx sheet to a quote report (v1) for review.

Reuses the quote import layer (#304) to read the file with a saved column mapping,
and the quotes engine (#299, ``freefall.quotes``) to compare in memory. Every row
in the report is the supplier file's own row. See README.md in this folder.

    from freefall.quote_intake import make_report, publish
    intake = make_report("profile.json", "supplier.xlsx", sheet="Quotes")  # writes nothing
    publish(intake, "report.json", "profile.json", "supplier.xlsx")  # new file only
"""

from .intake import Intake, QuoteIntakeError, check_out, load_engine, make_report, publish, render, translate

__all__ = ["Intake", "QuoteIntakeError", "check_out", "load_engine", "make_report", "publish", "render", "translate"]
