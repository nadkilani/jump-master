"""Lay a verified shortlist out as workbook sheets.

Only items the reviewer chose, with a written reason, reach the Shortlist
sheet. Deferred and undecided items are listed apart with no supplier picked.
Disputes stay in view: every shortlist line says whether the report had a
calculated winner, whether the choice overrides it, and how many flags it has.
Amounts are copied as exact text; the only sums are per currency. A legacy
record accepted without a report hash is marked unverified on every chosen
line and in About.
"""

from __future__ import annotations

from .records import Decision, Shortlist
from .xlsx import Sheet

SHEET_NAMES = ("Shortlist", "Totals by currency", "Not ordered", "Flags", "Report issues", "About")


def sheets(shortlist: Shortlist) -> list[Sheet]:
    return [
        Sheet(
            "Shortlist",
            [
                (
                    "Item",
                    "Supplier",
                    "Offer ID",
                    "Quantity",
                    "Unit price",
                    "Shipping (line)",
                    "Tax (line)",
                    "Total",
                    "Currency",
                    "Source file",
                    "Source row",
                    "Report calculation",
                    "Calculated winner",
                    "Review reason",
                    "Flags",
                    "Needs attention",
                )
            ]
            + [_chosen_row(d, shortlist.bound) for d in shortlist.chosen],
            (24, 20, 10, 10, 12, 14, 12, 14, 9, 18, 10, 18, 16, 48, 7, 48),
        ),
        Sheet(
            "Totals by currency",
            [("Currency", "Chosen lines", "Total of chosen lines", "Note")]
            + [
                (t.currency, t.lines, t.total, "Exact sum in this currency only; not converted or added to others")
                for t in shortlist.totals
            ],
            (10, 14, 22, 64),
        ),
        Sheet(
            "Not ordered",
            [("Item", "Status", "Report calculation", "Calculated winner", "Review reason", "Flags")]
            + [
                (
                    d.group.item,
                    "Deferred" if d.status == "deferred" else "Undecided: not reviewed",
                    d.group.reason,
                    d.group.winner or "None",
                    d.reason,
                    len(d.flags),
                )
                for d in shortlist.not_ordered
            ],
            (24, 24, 18, 16, 48, 7),
        ),
        Sheet(
            "Flags",
            [("Item", "Applies to", "Offer ID", "Supplier", "Source file", "Source row", "Note")]
            + [
                (
                    d.group.item,
                    "Whole item" if f.offer is None else "One offer",
                    f.offer.id if f.offer else "",
                    f.offer.supplier if f.offer else "",
                    f.offer.source if f.offer else "",
                    f.offer.row if f.offer else "",
                    f.note,
                )
                for d in shortlist.decisions
                for f in d.flags
            ],
            (24, 12, 10, 20, 18, 10, 60),
        ),
        Sheet(
            "Report issues",
            [("Source file", "Source row", "Message")]
            + [(i.source, i.row if i.row is not None else "Whole file", i.message) for i in shortlist.issues],
            (18, 12, 80),
        ),
        Sheet("About", [("Field", "Value"), *_about(shortlist)], (28, 100)),
    ]


UNVERIFIED = "UNVERIFIED: legacy record not bound to this report file"


def attention(d: Decision, bound: bool = True) -> str:
    """Why a chosen line should be looked at again, or "No"."""
    notes = [] if bound else [UNVERIFIED]
    if d.group.reason != "lowest":
        notes.append(f"Report has no calculated winner ({d.group.reason})")
    elif d.overrides_winner:
        notes.append(f"Chosen over the calculated lowest {d.group.winner}")
    if d.flags:
        notes.append(f"{len(d.flags)} discrepancy flag{'s' if len(d.flags) != 1 else ''}")
    return "; ".join(notes) or "No"


def _chosen_row(d: Decision, bound: bool) -> tuple[str | int, ...]:
    o = d.offer
    assert o is not None  # only chosen decisions reach here, and each has a verified offer
    return (
        d.group.item,
        o.supplier,
        o.id,
        o.quantity,
        o.unit_price,
        o.shipping,
        o.tax,
        o.total,
        o.currency,
        o.source,
        o.row,
        d.group.reason,
        d.group.winner or "None",
        d.reason,
        len(d.flags),
        attention(d, bound),
    )


def _binding(s: Shortlist) -> str:
    if s.bound:
        return (
            "Verified: the record's report_sha256 equals the SHA-256 of the report file's exact bytes, "
            "checked before writing and again just before this file was published."
        )
    return (
        f"{UNVERIFIED}. The record has no report_sha256 and was accepted only because "
        "--allow-unbound-legacy was given; the report may have changed after the review."
    )


def _about(s: Shortlist) -> list[tuple[str | int, ...]]:
    return [
        ("What this is", "A shortlist for review. Nothing has been ordered, purchased or sent."),
        ("Report file", s.report_name),
        ("Report SHA-256", s.report_sha256),
        ("Report binding", _binding(s)),
        ("Decision record file", s.record_name),
        ("Record exported at", f"{s.exported_at} (the reviewer's clock, as written in the record)"),
        ("Items in report", len(s.decisions)),
        ("Chosen", s.count("chosen")),
        ("Deferred", s.count("deferred")),
        ("Undecided", s.count("undecided")),
        ("Discrepancy flags", s.flag_count),
        ("Report issues", len(s.issues)),
        (
            "Checked before writing",
            "Every report total equals quantity x unit price + shipping + tax; each calculated winner is the "
            "one strictly lowest of comparable offers; every chosen offer's ID, supplier, total, currency, "
            "source file and row match the report; summary counts, calculations and issues match the report.",
        ),
        (
            "Not in the decision record",
            "Who reviewed, any approval or signature, and when each decision was made. The report hash links "
            "the record to one exact report file; it does not prove who made either file.",
        ),
        (
            "Amounts",
            "Copied as exact text from the report. Shipping and tax are amounts for the whole line. "
            "Currencies are never converted or added together.",
        ),
        ("Text", "Text that starts like a spreadsheet formula is shown with a leading apostrophe."),
    ]
