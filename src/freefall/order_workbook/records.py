"""Check a quote report and the reviewer's decision record against each other.

Both inputs are untrusted JSON. The report follows shared contract v1 (the
offline quotes engine); the decision record is what the quote review page
exports. Nothing is repaired or guessed: any problem refuses the whole
shortlist, so a stale or edited selection can never reach the workbook.

A record binds itself to one report file with ``report_sha256``: the SHA-256 of
the report file's exact bytes as read from disk (a byte order mark and line
endings included; never the parsed or reserialized JSON). Any change to the
report, even to an offer that lost, breaks that link and asks for a fresh
review. The hash links the two files; it does not prove who made either one.
A record without the field (made before it existed) is refused unless the
caller explicitly accepts it as unverified.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Context, Decimal, Inexact, Rounded, localcontext
from typing import Any

MAX_INPUT_BYTES = 20 * 1024 * 1024
MAX_OFFERS = 100_000
MAX_TEXT_CHARS = 1_000
# A quotes engine dispute message can list five item spellings of 200 characters each.
MAX_MESSAGE_CHARS = 4_000
MAX_LISTED_PROBLEMS = 50

REASONS = ("lowest", "tie", "single", "mismatch", "invalid")
STATUSES = ("chosen", "deferred", "undecided")

_ID = re.compile(r"([1-9][0-9]{0,8}):([1-9][0-9]{0,9})")
_AMOUNT = re.compile(r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?")
_TOTAL = re.compile(r"(?:0|[1-9][0-9]{0,39})(?:\.[0-9]{1,12})?")
_CURRENCY = re.compile(r"[A-Z]{3}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
# Field text: no control, bidi, line or unpaired surrogate characters.
_FIELD_UNSAFE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069\ud800-\udfff\ufffe\uffff]")
# Free text a person typed (reasons, notes) may keep tabs and line breaks.
_NOTE_UNSAFE = re.compile(
    r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069\ud800-\udfff\ufffe\uffff]"
)
_SPACES = re.compile(r"\s+")
_EXACT = Context(prec=80, traps=[Inexact, Rounded])

_OFFER_KEYS = (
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
_RECORD_KEYS = (
    "version",
    "record_type",
    "exported_at",
    "report_source",
    "report_version",
    "summary",
    "decisions",
    "report_issues",
)
# The one field that binds a record to the exact bytes of its report file.
BINDING_KEY = "report_sha256"
_SUMMARY_KEYS = (
    "total_groups",
    "chosen_count",
    "deferred_count",
    "undecided_count",
    "discrepancy_flag_count",
    "report_issue_count",
)
_REVIEW_KEYS = (
    "status",
    "chosen_offer_id",
    "chosen_supplier",
    "chosen_total",
    "chosen_currency",
    "chosen_source",
    "chosen_row",
    "matches_calculated_winner",
    "reason",
)
# Review field -> offer field it must copy exactly.
_CHOSEN_FIELDS = (
    ("chosen_offer_id", "id"),
    ("chosen_supplier", "supplier"),
    ("chosen_total", "total"),
    ("chosen_currency", "currency"),
    ("chosen_source", "source"),
    ("chosen_row", "row"),
)


class RecordError(Exception):
    """The inputs cannot be turned into a shortlist; ``problems`` says why."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class Offer:
    id: str
    supplier: str
    item: str
    quantity: int
    unit_price: str
    currency: str
    shipping: str
    tax: str
    total: str
    source: str
    row: int

    def field(self, name: str) -> Any:
        return getattr(self, name)


@dataclass(frozen=True)
class Group:
    item: str
    ids: tuple[str, ...]
    winner: str | None
    reason: str


@dataclass(frozen=True)
class ReportIssue:
    source: str
    row: int | None
    message: str


@dataclass(frozen=True)
class Flag:
    scope: str
    offer: Offer | None
    note: str


@dataclass(frozen=True)
class Decision:
    group: Group
    status: str
    offer: Offer | None
    reason: str
    flags: tuple[Flag, ...]

    @property
    def overrides_winner(self) -> bool:
        return self.offer is not None and self.group.winner is not None and self.offer.id != self.group.winner


@dataclass(frozen=True)
class CurrencyTotal:
    currency: str
    lines: int
    total: str


@dataclass(frozen=True)
class Shortlist:
    report_name: str
    record_name: str
    exported_at: str
    decisions: tuple[Decision, ...]
    issues: tuple[ReportIssue, ...]
    totals: tuple[CurrencyTotal, ...]
    report_sha256: str  # of the report file as read, whether or not the record carried it
    bound: bool  # False only for a legacy record the caller explicitly accepted as unverified

    @property
    def chosen(self) -> list[Decision]:
        return [d for d in self.decisions if d.status == "chosen"]

    @property
    def not_ordered(self) -> list[Decision]:
        return [d for d in self.decisions if d.status != "chosen"]

    def count(self, status: str) -> int:
        return sum(1 for d in self.decisions if d.status == status)

    @property
    def flag_count(self) -> int:
        return sum(len(d.flags) for d in self.decisions)


def file_name(path: str) -> str:
    """The file name alone: messages and the workbook never carry folders."""
    return re.split(r"[\\/]", path.rstrip("\\/"))[-1] or path


def show(value: Any, limit: int = 80) -> str:
    """An untrusted value made safe to print: quoted, escaped, cut short."""
    # Floats are parsed as Decimal, which json cannot write; show those as written.
    text = str(value) if isinstance(value, Decimal) else json.dumps(value, ensure_ascii=True, default=repr)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def sha256_hex(data: bytes) -> str:
    """The binding value for these exact bytes: 64 lowercase hex characters."""
    return hashlib.sha256(data).hexdigest()


def load_json(path: str) -> Any:
    """Read one UTF-8 JSON file strictly: no duplicate keys, NaN or floats-for-ints."""
    return parse_json(read_input(path), file_name(path))


def read_input(path: str) -> bytes:
    """The file's bytes, read once, so what is hashed is exactly what is parsed."""
    name = file_name(path)
    try:
        with open(path, "rb") as fh:
            data = fh.read(MAX_INPUT_BYTES + 1)
    except FileNotFoundError:
        raise RecordError([f"{name}: file not found"]) from None
    except OSError:
        raise RecordError([f"{name}: cannot read file"]) from None
    if len(data) > MAX_INPUT_BYTES:
        raise RecordError([f"{name}: larger than {MAX_INPUT_BYTES // (1024 * 1024)} MB"])
    return data


def parse_json(data: bytes, name: str) -> Any:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise RecordError([f"{name}: not valid UTF-8"]) from None

    def pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, value in items:
            if key in out:
                raise ValueError(f"duplicate key {show(key)}")
            out[key] = value
        return out

    def no_constant(token: str) -> Any:
        raise ValueError(f"{token} is not allowed")

    try:
        return json.loads(text, object_pairs_hook=pairs, parse_constant=no_constant, parse_float=Decimal)
    except (ValueError, RecursionError) as exc:
        raise RecordError([f"{name}: not valid JSON ({str(exc)[:120]})"]) from None


def read_pair(report_path: str, record_path: str) -> tuple[bytes, bytes]:
    """Both files' bytes. Called again just before publishing to see that neither changed."""
    if os.path.normcase(os.path.abspath(report_path)) == os.path.normcase(os.path.abspath(record_path)):
        raise RecordError(["The report and the decision record must be two different files"])
    return read_input(report_path), read_input(record_path)


def check_files(report_path: str, record_path: str, allow_unbound: bool = False) -> Shortlist:
    """Load both files and return the verified shortlist, or raise RecordError."""
    report_bytes, record_bytes = read_pair(report_path, record_path)
    return check_bytes(report_bytes, file_name(report_path), record_bytes, file_name(record_path), allow_unbound)


def check_bytes(
    report_bytes: bytes, report_name: str, record_bytes: bytes, record_name: str, allow_unbound: bool = False
) -> Shortlist:
    """Verify the two files from the exact bytes read; the report's hash is taken from those bytes."""
    report_raw = parse_json(report_bytes, report_name)
    record_raw = parse_json(record_bytes, record_name)
    return check(report_raw, report_name, record_raw, record_name, sha256_hex(report_bytes), allow_unbound)


def check(
    report_raw: Any,
    report_name: str,
    record_raw: Any,
    record_name: str,
    report_sha256: str,
    allow_unbound: bool = False,
) -> Shortlist:
    """Verify already parsed inputs. All problems are collected before refusing.

    ``report_sha256`` must be the SHA-256 of the report file's bytes that ``report_raw`` was parsed
    from. ``allow_unbound`` accepts a legacy record without ``report_sha256`` as unverified; it never
    excuses a record whose ``report_sha256`` is present but wrong or malformed.
    """
    problems: list[str] = []
    if not isinstance(report_sha256, str) or not _SHA256.fullmatch(report_sha256):
        raise ValueError("report_sha256 must be the 64 lowercase hex SHA-256 of the report file")
    report = _check_report(report_raw, report_name, problems)
    if report is None or problems:
        raise RecordError(_capped(problems))
    shortlist = _check_record(record_raw, record_name, report_name, report, problems, report_sha256, allow_unbound)
    if shortlist is None or problems:
        raise RecordError(_capped(problems))
    return shortlist


def _capped(problems: list[str]) -> list[str]:
    if len(problems) <= MAX_LISTED_PROBLEMS:
        return problems
    return problems[:MAX_LISTED_PROBLEMS] + [f"and {len(problems) - MAX_LISTED_PROBLEMS} more problems"]


# ----------------------------------------------------------------------------- report


class _Bad:
    """Collects problems for one input file; ``count`` shows whether a step added any."""

    def __init__(self, name: str, problems: list[str]):
        self.name = name
        self.problems = problems

    def __call__(self, message: str) -> None:
        self.problems.append(f"{self.name}: {message}")

    @property
    def count(self) -> int:
        return len(self.problems)


@dataclass
class _Report:
    offers: dict[str, Offer]
    groups: list[Group]
    issues: list[ReportIssue]
    group_of: dict[str, Group]


def _check_report(raw: Any, name: str, problems: list[str]) -> _Report | None:
    bad = _Bad(name, problems)

    if not _exact_keys(raw, ("version", "offers", "groups", "issues"), "report", bad):
        return None
    if not _is_int(raw["version"]) or raw["version"] != 1:
        bad("version must be 1")
    for key in ("offers", "groups", "issues"):
        if not isinstance(raw[key], list):
            bad(f"{key} must be a list")
    if problems:
        return None
    if len(raw["offers"]) > MAX_OFFERS or len(raw["groups"]) > MAX_OFFERS or len(raw["issues"]) > MAX_OFFERS:
        bad(f"more than {MAX_OFFERS} offers, groups or issues")
        return None

    offers: dict[str, Offer] = {}
    source_of_ordinal: dict[str, str] = {}
    for i, entry in enumerate(raw["offers"]):
        offer = _check_offer(entry, f"offers[{i}]", bad)
        if offer is None:
            continue
        if offer.id in offers:
            bad(f"offers[{i}]: id {show(offer.id)} appears twice")
            continue
        ordinal = offer.id.split(":")[0]
        known = source_of_ordinal.setdefault(ordinal, offer.source)
        if known != offer.source:
            bad(f"offers[{i}]: input {ordinal} is {show(known)} elsewhere but {show(offer.source)} here")
        offers[offer.id] = offer

    groups: list[Group] = []
    group_of: dict[str, Group] = {}
    keys: set[str] = set()
    for g, entry in enumerate(raw["groups"]):
        group = _check_group(entry, f"groups[{g}]", offers, bad)
        if group is None:
            continue
        if _key(group.item) in keys:
            bad(f"groups[{g}]: item {show(group.item)} appears in more than one group")
            continue
        keys.add(_key(group.item))
        for oid in group.ids:
            if oid in group_of:
                bad(f"groups[{g}]: offer {oid} is already in group {show(group_of[oid].item)}")
            group_of[oid] = group
        groups.append(group)
    for oid in offers:
        if oid not in group_of:
            bad(f"offer {oid} is in no group")

    issues: list[ReportIssue] = []
    for j, entry in enumerate(raw["issues"]):
        p = f"issues[{j}]"
        if not _exact_keys(entry, ("source", "row", "message"), p, bad):
            continue
        ok = _file_name_ok(entry["source"], f"{p}.source", bad)
        if entry["row"] is not None and not _positive(entry["row"]):
            bad(f"{p}.row must be a positive whole number or null")
            ok = False
        ok = _text_ok(entry["message"], f"{p}.message", bad, _NOTE_UNSAFE, MAX_MESSAGE_CHARS) and ok
        if ok:
            issues.append(ReportIssue(entry["source"], entry["row"], entry["message"]))
    return _Report(offers, groups, issues, group_of)


def _check_offer(entry: Any, p: str, bad: _Bad) -> Offer | None:
    if not _exact_keys(entry, _OFFER_KEYS, p, bad):
        return None
    before = bad.count
    match = _ID.fullmatch(entry["id"]) if isinstance(entry["id"], str) else None
    if match is None:
        bad(f"{p}.id must look like 1:2 (input number:CSV line)")
    for key in ("supplier", "item", "source"):
        _text_ok(entry[key], f"{p}.{key}", bad)
    if isinstance(entry["source"], str):
        _file_name_ok(entry["source"], f"{p}.source", bad)
    if not _positive(entry["quantity"]) or entry["quantity"] > 999_999_999:
        bad(f"{p}.quantity must be a whole number from 1 to 999999999")
    for key in ("unit_price", "shipping", "tax"):
        if not isinstance(entry[key], str) or not _AMOUNT.fullmatch(entry[key]):
            bad(f"{p}.{key} must be a plain decimal string such as 12.50")
    if (
        isinstance(entry["unit_price"], str)
        and _AMOUNT.fullmatch(entry["unit_price"])
        and not Decimal(entry["unit_price"])
    ):
        bad(f"{p}.unit_price must be more than 0")
    if not isinstance(entry["currency"], str) or not _CURRENCY.fullmatch(entry["currency"]):
        bad(f"{p}.currency must be three capital letters")
    if not isinstance(entry["total"], str) or not _TOTAL.fullmatch(entry["total"]):
        bad(f"{p}.total must be a plain decimal string")
    if not _positive(entry["row"]):
        bad(f"{p}.row must be a positive whole number")
    elif match is not None and str(entry["row"]) != match.group(2):
        bad(f"{p}.row {entry['row']} does not match the line in id {entry['id']}")
    if bad.count != before:
        return None
    with localcontext(_EXACT):
        line = entry["quantity"] * Decimal(entry["unit_price"]) + Decimal(entry["shipping"]) + Decimal(entry["tax"])
    if line != Decimal(entry["total"]):
        bad(
            f"{p}: total {entry['total']} is not quantity x unit_price + shipping + tax "
            f"({entry['quantity']} x {entry['unit_price']} + {entry['shipping']} + {entry['tax']})"
        )
        return None
    return Offer(**{k: entry[k] for k in _OFFER_KEYS})


def _check_group(entry: Any, p: str, offers: dict[str, Offer], bad: _Bad) -> Group | None:
    if not _exact_keys(entry, ("item", "ids", "winner", "reason"), p, bad):
        return None
    before = bad.count
    _text_ok(entry["item"], f"{p}.item", bad)
    reason = entry["reason"]
    if reason not in REASONS:
        bad(f"{p}.reason must be one of {', '.join(REASONS)}")
    ids = entry["ids"]
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        bad(f"{p}.ids must be a list of offer ids")
        return None
    if len(set(ids)) != len(ids):
        bad(f"{p}.ids lists an offer twice")
    for oid in ids:
        if oid not in offers:
            bad(f"{p}.ids names unknown offer {show(oid)}")
        elif isinstance(entry["item"], str) and _key(offers[oid].item) != _key(entry["item"]):
            bad(f"{p}: offer {oid} is for {show(offers[oid].item)}, not {show(entry['item'])}")
    winner = entry["winner"]
    if winner is not None and not isinstance(winner, str):
        bad(f"{p}.winner must be an offer id or null")
    if bad.count != before:
        return None

    members = [offers[i] for i in ids]
    comparable = len({o.currency for o in members}) == 1 and len({o.quantity for o in members}) == 1
    totals = sorted(Decimal(o.total) for o in members)
    if reason == "lowest":
        if winner not in ids or len(ids) < 2:
            bad(f"{p}: reason lowest needs two or more offers and a winner from ids")
        elif not comparable:
            bad(f"{p}: reason lowest but the offers differ in currency or quantity")
        elif Decimal(offers[winner].total) != totals[0] or totals[0] == totals[1]:
            bad(f"{p}: winner {winner} is not the one strictly lowest total")
    elif winner is not None:
        bad(f"{p}.winner must be null when reason is {reason}")
    elif reason == "tie" and (len(ids) < 2 or not comparable or totals[0] != totals[1]):
        bad(f"{p}: reason tie needs two or more comparable offers sharing the lowest total")
    elif reason == "single" and len(ids) != 1:
        bad(f"{p}: reason single needs exactly one offer")
    elif reason == "mismatch" and not ids:
        bad(f"{p}: reason mismatch needs at least one offer")
    if bad.count != before:
        return None
    return Group(entry["item"], tuple(ids), winner, reason)


# ----------------------------------------------------------------------------- decision record


def _check_record(
    raw: Any,
    name: str,
    report_name: str,
    report: _Report,
    problems: list[str],
    report_sha256: str,
    allow_unbound: bool,
) -> Shortlist | None:
    bad = _Bad(name, problems)

    bound = isinstance(raw, dict) and BINDING_KEY in raw
    if not _exact_keys(raw, (_RECORD_KEYS + (BINDING_KEY,)) if bound else _RECORD_KEYS, "decision record", bad):
        return None
    if not _is_int(raw["version"]) or raw["version"] != 1:
        bad("version must be 1")
    if raw["record_type"] != "quote_decision_record":
        bad('record_type must be "quote_decision_record"')
    if not _is_int(raw["report_version"]) or raw["report_version"] != 1:
        bad("report_version must be 1")
    exported_at = raw["exported_at"]
    if not _timestamp_ok(exported_at):
        bad("exported_at must be an ISO 8601 time with a time zone")
    if raw["report_source"] != report_name:
        bad(f"was made from report {show(raw['report_source'])}, not {show(report_name)}")
    if not isinstance(raw["decisions"], list) or not isinstance(raw["report_issues"], list):
        bad("decisions and report_issues must be lists")
        return None
    if problems:
        return None
    # Binding goes first but does not stop the detailed checks: a stale record still says what moved.
    _check_binding(raw, bound, report_name, report_sha256, allow_unbound, bad)

    groups = {g.item: g for g in report.groups}
    decided: dict[str, Decision] = {}
    for i, entry in enumerate(raw["decisions"]):
        decision = _check_decision(entry, f"decisions[{i}]", groups, report, bad)
        if decision is None:
            continue
        if decision.group.item in decided:
            bad(f"decisions[{i}]: item {show(decision.group.item)} is decided twice")
            continue
        decided[decision.group.item] = decision
    for item in groups:
        if item not in decided and not any(isinstance(e, dict) and e.get("item") == item for e in raw["decisions"]):
            bad(f"report item {show(item)} has no decision entry")

    expected_issues = [{"source": i.source, "row": i.row, "message": i.message} for i in report.issues]
    if raw["report_issues"] != expected_issues:
        bad("report_issues differ from the report's issues (the record was made from another report)")
    if problems:
        return None

    decisions = tuple(decided[g.item] for g in report.groups)
    counts = {
        "total_groups": len(decisions),
        "chosen_count": sum(d.status == "chosen" for d in decisions),
        "deferred_count": sum(d.status == "deferred" for d in decisions),
        "undecided_count": sum(d.status == "undecided" for d in decisions),
        "discrepancy_flag_count": sum(len(d.flags) for d in decisions),
        "report_issue_count": len(report.issues),
    }
    summary = raw["summary"]
    if _exact_keys(summary, _SUMMARY_KEYS, "summary", bad):
        for key in _SUMMARY_KEYS:
            if not _is_int(summary[key]) or summary[key] != counts[key]:
                bad(f"summary.{key} is {show(summary[key])} but the decisions give {counts[key]}")
    if problems:
        return None
    return Shortlist(
        report_name=report_name,
        record_name=name,
        exported_at=exported_at,
        decisions=decisions,
        issues=tuple(report.issues),
        totals=_totals(decisions),
        report_sha256=report_sha256,
        bound=bound,
    )


def review_again(report_name: str) -> str:
    """How to recover from any binding refusal."""
    return (
        f"Review again: open {show(report_name)} in the quote review page, confirm each choice, "
        "and export a new decision record"
    )


def _check_binding(
    raw: dict[str, Any], bound: bool, report_name: str, report_sha256: str, allow_unbound: bool, bad: _Bad
) -> None:
    if not bound:
        if not allow_unbound:
            bad(
                f"has no {BINDING_KEY}, so it is not bound to this exact report file (an older record); "
                f"the report may have changed since it was reviewed. {review_again(report_name)}. "
                "To export it anyway, marked UNVERIFIED, pass --allow-unbound-legacy"
            )
        return
    value = raw[BINDING_KEY]
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        bad(f"{BINDING_KEY} must be 64 lowercase hex characters, not {show(value)}. {review_again(report_name)}")
    elif value != report_sha256:
        bad(
            f"{BINDING_KEY} does not match the bytes of {show(report_name)}: the report file changed after "
            f"this review (any change counts, even to an offer that did not win). {review_again(report_name)}"
        )


def _check_decision(entry: Any, p: str, groups: dict[str, Group], report: _Report, bad: _Bad) -> Decision | None:
    if not _exact_keys(entry, ("item", "calculated", "review", "discrepancy_flags"), p, bad):
        return None
    group = groups.get(entry["item"]) if isinstance(entry["item"], str) else None
    if group is None:
        bad(f"{p}: item {show(entry['item'])} is not in the report")
        return None
    p = f"{p} ({show(group.item, 40)})"
    before = bad.count

    calculated = entry["calculated"]
    if _exact_keys(calculated, ("reason", "winner"), f"{p}.calculated", bad):
        if calculated["reason"] != group.reason or calculated["winner"] != group.winner:
            bad(
                f"{p}: the record saw {show(calculated['reason'])}/{show(calculated['winner'])} "
                f"but the report says {group.reason}/{show(group.winner)} (stale record)"
            )

    review = entry["review"]
    offer: Offer | None = None
    reason = ""
    status = None
    if _exact_keys(review, _REVIEW_KEYS, f"{p}.review", bad):
        status = review["status"]
        reason = review["reason"]
        if status not in STATUSES:
            bad(f"{p}.review.status must be one of {', '.join(STATUSES)}")
        elif not isinstance(reason, str):
            bad(f"{p}.review.reason must be text")
        elif status == "chosen":
            offer = _check_chosen(review, p, group, report, bad)
        else:
            for key, _ in _CHOSEN_FIELDS:
                if review[key] is not None:
                    bad(f"{p}.review.{key} must be null when status is {status}")
            if review["matches_calculated_winner"] is not None:
                bad(f"{p}.review.matches_calculated_winner must be null when status is {status}")
        if isinstance(reason, str) and status in STATUSES:
            if status == "undecided" and reason != "":
                bad(f"{p}: an undecided item must not carry a reason")
            elif status != "undecided" and not reason.strip():
                bad(f"{p}: a {status} item needs a written reason")
            elif reason:
                _text_ok(reason, f"{p}.review.reason", bad, _NOTE_UNSAFE)

    flags = _check_flags(entry["discrepancy_flags"], p, group, report, bad)
    if bad.count != before or status is None:
        return None
    return Decision(group=group, status=status, offer=offer, reason=reason, flags=flags)


def _check_chosen(review: dict[str, Any], p: str, group: Group, report: _Report, bad: _Bad) -> Offer | None:
    oid = review["chosen_offer_id"]
    if not isinstance(oid, str) or oid not in report.offers:
        bad(f"{p}: chosen offer {show(oid)} is not in the report (stale or edited selection)")
        return None
    offer = report.offers[oid]
    if oid not in group.ids:
        bad(f"{p}: chosen offer {oid} belongs to {show(report.group_of[oid].item)}, not this item")
        return None
    stale = False
    for key, field in _CHOSEN_FIELDS[1:]:
        value = review[key]
        if type(value) is not type(offer.field(field)) or value != offer.field(field):
            bad(f"{p}: {key} is {show(value)} but offer {oid} in the report has {show(offer.field(field))} (stale)")
            stale = True
    expected = group.reason == "lowest" and group.winner == oid
    if review["matches_calculated_winner"] is not expected:
        bad(f"{p}.review.matches_calculated_winner must be {str(expected).lower()} for offer {oid}")
        stale = True
    return None if stale else offer


def _check_flags(raw: Any, p: str, group: Group, report: _Report, bad: _Bad) -> tuple[Flag, ...]:
    if not isinstance(raw, list):
        bad(f"{p}.discrepancy_flags must be a list")
        return ()
    flags: list[Flag] = []
    for k, entry in enumerate(raw):
        q = f"{p}.discrepancy_flags[{k}]"
        if not _exact_keys(entry, ("scope", "offer_id", "source", "row", "note"), q, bad):
            continue
        if not _text_ok(entry["note"], f"{q}.note", bad, _NOTE_UNSAFE):
            continue
        if entry["scope"] == "item":
            if any(entry[key] is not None for key in ("offer_id", "source", "row")):
                bad(f"{q}: a whole-item flag must have null offer_id, source and row")
                continue
            flags.append(Flag("item", None, entry["note"]))
        elif entry["scope"] == "offer":
            oid = entry["offer_id"]
            if not isinstance(oid, str) or oid not in group.ids:
                bad(f"{q}: offer {show(oid)} is not one of this item's offers")
                continue
            offer = report.offers[oid]
            if entry["source"] != offer.source or not _is_int(entry["row"]) or entry["row"] != offer.row:
                bad(f"{q}: source/row {show(entry['source'])}/{show(entry['row'])} differ from offer {oid}")
                continue
            flags.append(Flag("offer", offer, entry["note"]))
        else:
            bad(f'{q}.scope must be "item" or "offer"')
    return tuple(flags)


def _totals(decisions: tuple[Decision, ...]) -> tuple[CurrencyTotal, ...]:
    """Exact sums of chosen totals, one per currency. Currencies are never added together."""
    sums: dict[str, tuple[int, Decimal]] = {}
    with localcontext(_EXACT):
        for d in decisions:
            if d.offer is not None:
                lines, total = sums.get(d.offer.currency, (0, Decimal(0)))
                sums[d.offer.currency] = (lines + 1, total + Decimal(d.offer.total))
    return tuple(CurrencyTotal(c, n, format(t, "f")) for c, (n, t) in sorted(sums.items()))


# ----------------------------------------------------------------------------- small checks


def _exact_keys(value: Any, keys: tuple[str, ...], p: str, bad: _Bad) -> bool:
    if not isinstance(value, dict):
        bad(f"{p} must be an object")
        return False
    missing = [k for k in keys if k not in value]
    extra = [k for k in value if k not in keys]
    if missing:
        bad(f"{p} is missing {', '.join(missing)}")
    if extra:
        bad(f"{p} has unknown field(s) {', '.join(show(k, 40) for k in extra[:5])}")
    return not missing and not extra


def _text_ok(
    value: Any, p: str, bad: _Bad, unsafe: re.Pattern[str] = _FIELD_UNSAFE, limit: int = MAX_TEXT_CHARS
) -> bool:
    if not isinstance(value, str) or not value.strip():
        bad(f"{p} must be non-empty text")
        return False
    if len(value) > limit:
        bad(f"{p} is longer than {limit} characters")
        return False
    if unsafe.search(value):
        bad(f"{p} has control, bidi or invalid characters")
        return False
    return True


def _file_name_ok(value: Any, p: str, bad: _Bad) -> bool:
    if not _text_ok(value, p, bad):
        return False
    if value in (".", "..") or value != value.strip() or re.search(r"[\\/:]", value) or len(value) > 255:
        bad(f"{p} must be a file name only, with no folder")
        return False
    return True


def _timestamp_ok(value: Any) -> bool:
    if not isinstance(value, str) or len(value) > 40:
        return False
    try:
        return datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def _is_int(value: Any) -> bool:
    return type(value) is int


def _positive(value: Any) -> bool:
    return _is_int(value) and value >= 1


def _key(text: str) -> str:
    """Same grouping key as the quotes engine: case and runs of spaces do not split an item."""
    return _SPACES.sub(" ", text).casefold()
