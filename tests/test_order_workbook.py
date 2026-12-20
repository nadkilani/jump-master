"""Order workbook exporter: verification of report and decision record, the .xlsx writer, and the CLI."""

from __future__ import annotations

import copy
import io
import json
import os
import zipfile
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from freefall.order_workbook import cli, records, workbook, xlsx

EXAMPLES = Path(__file__).resolve().parent.parent / "src" / "freefall" / "order_workbook" / "examples"
REPORT = EXAMPLES / "quotes_report.json"
DECISIONS = EXAMPLES / "quotes_report_decisions.json"
STALE = EXAMPLES / "quotes_report_decisions_stale.json"
VERIFIED = EXAMPLES / "verified"
DEMO_REPORT = VERIFIED / "report.json"
DEMO_DECISIONS = VERIFIED / "report_decisions.json"
DEMO_LEGACY = VERIFIED / "report_decisions_legacy.json"
CHANGED_LOSER = VERIFIED / "changed" / "report.json"


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _check(report: Any = None, record: Any = None) -> records.Shortlist:
    """Check parsed inputs; a bound record is rebound to the report as serialized here.

    Binding itself is tested against real file bytes further down.
    """
    report = report if report is not None else _load(REPORT)
    record = record if record is not None else _load(DECISIONS)
    digest = records.sha256_hex(json.dumps(report).encode("utf-8"))
    if isinstance(record, dict) and records.BINDING_KEY in record:
        record = {**record, records.BINDING_KEY: digest}
    return records.check(report, "quotes_report.json", record, "decisions.json", digest)


def _problems(report: Any = None, record: Any = None) -> str:
    with pytest.raises(records.RecordError) as err:
        _check(report, record)
    return "\n".join(err.value.problems)


def _decision(record: dict[str, Any], item: str) -> dict[str, Any]:
    return next(d for d in record["decisions"] if d["item"] == item)


def _run(
    tmp_path: Path, decisions: Path = DECISIONS, out: str = "shortlist.xlsx", report: Path = REPORT, *extra: str
) -> int:
    return cli.main(["--report", str(report), "--decisions", str(decisions), "--out", str(tmp_path / out), *extra])


def _sheet(data: bytes, name: str) -> list[list[Any]]:
    return dict(xlsx.read(data))[name]


# ----------------------------------------------------------------------------- the worked example


def test_example_writes_verified_shortlist(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(tmp_path) == 0
    out = capsys.readouterr().out
    assert "3 chosen, 1 deferred, 1 undecided, 1 flag." in out
    assert "58.00 EUR (1), 39.50 USD (2)" in out
    assert "Nothing was ordered or sent" in out
    assert str(tmp_path) not in out  # file names only

    data = (tmp_path / "shortlist.xlsx").read_bytes()
    assert [name for name, _ in xlsx.read(data)] == list(workbook.SHEET_NAMES)
    shortlist = _sheet(data, "Shortlist")
    assert shortlist[0][:3] == ["Item", "Supplier", "Offer ID"]
    assert [r[0] for r in shortlist[1:]] == ["Keyboard", "Mouse", "Webcam"]
    keyboard = shortlist[1]
    assert keyboard[1:11] == ["A", "1:2", 2, "12.50", "3.00", "1.00", "29.00", "USD", "A.csv", 2]
    assert keyboard[11:13] == ["lowest", "1:2"] and keyboard[-1] == "No"
    assert shortlist[2][-1] == "Report has no calculated winner (tie)"
    assert shortlist[3][-1] == "Report has no calculated winner (single)"

    assert _sheet(data, "Totals by currency")[1:] == [
        ["EUR", 1, "58.00", "Exact sum in this currency only; not converted or added to others"],
        ["USD", 2, "39.50", "Exact sum in this currency only; not converted or added to others"],
    ]
    not_ordered = _sheet(data, "Not ordered")
    assert [r[:2] for r in not_ordered[1:]] == [["Monitor", "Deferred"], ["Cable", "Undecided: not reviewed"]]
    assert _sheet(data, "Flags")[1][:6] == ["Cable", "One offer", "3:3", "C", "C.csv", 3]
    assert _sheet(data, "Report issues")[2] == ["B.csv", 4, "Missing tax"]
    about = dict((r[0], r[1]) for r in _sheet(data, "About")[1:])
    assert about["What this is"].endswith("Nothing has been ordered, purchased or sent.")
    assert "Who reviewed" in about["Not in the decision record"]


def test_cheaper_unit_price_loses_on_shipping() -> None:
    report = _load(REPORT)
    offers = {o["id"]: o for o in report["offers"]}
    a, b = offers["1:2"], offers["2:2"]
    assert (a["supplier"], a["unit_price"], a["shipping"], a["total"]) == ("A", "12.50", "3.00", "29.00")
    assert (b["supplier"], b["unit_price"], b["shipping"], b["total"]) == ("B", "11.00", "9.00", "32.00")
    keyboard = _check().decisions[0]
    assert keyboard.group.winner == "1:2" and keyboard.offer is not None and keyboard.offer.supplier == "A"


def test_contract_example_line_total() -> None:
    report = {"version": 1, "offers": [], "groups": [], "issues": []}
    offer = {"id": "1:2", "supplier": "A", "item": "Keyboard", "quantity": 2, "unit_price": "12.50"}
    offer |= {"currency": "USD", "shipping": "3.00", "tax": "1.00", "total": "29.00", "source": "A.csv", "row": 2}
    report["offers"] = [offer]
    report["groups"] = [{"item": "Keyboard", "ids": ["1:2"], "winner": None, "reason": "single"}]
    record = _record_for(report, [("Keyboard", "chosen", "1:2", "Only offer")])
    shortlist = _check(report, record)
    assert shortlist.totals == (records.CurrencyTotal("USD", 1, "29.00"),)
    offer["total"] = "28.00"
    assert "is not quantity x unit_price + shipping + tax" in _problems(report, record)


def test_stale_example_is_refused_and_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(tmp_path, STALE) == 1
    err = capsys.readouterr().err
    assert "no workbook was written" in err
    assert 'chosen_total is "26.00" but offer 2:2 in the report has "32.00" (stale)' in err
    assert "(stale record)" in err
    assert "report_sha256 does not match the bytes of" in err
    assert list(tmp_path.iterdir()) == []


def test_stale_example_is_bound_to_the_earlier_report() -> None:
    """The stale record's hash is that of the report before B's shipping went from 3.00 to 9.00."""
    now = REPORT.read_bytes()
    earlier = now.replace(
        b'"shipping": "9.00", "tax": "1.00", "total": "32.00"', b'"shipping": "3.00", "tax": "1.00", "total": "26.00"'
    ).replace(b'"winner": "1:2", "reason": "lowest"', b'"winner": "2:2", "reason": "lowest"')
    assert earlier.count(b"26.00") == 1 and earlier.count(b'"winner": "2:2"') == 1
    assert _load(STALE)["report_sha256"] == records.sha256_hex(earlier)


@pytest.mark.parametrize(
    "report, record", [(REPORT, DECISIONS), (DEMO_REPORT, DEMO_DECISIONS), (DEMO_REPORT, DEMO_LEGACY)]
)
def test_example_records_match_their_checked_out_reports(report: Path, record: Path) -> None:
    """Fails if a checkout rewrote line endings (examples/.gitattributes keeps the bytes exact)."""
    assert b"\r" not in report.read_bytes()
    raw = _load(record)
    assert raw.get("report_sha256", records.sha256_hex(report.read_bytes())) == records.sha256_hex(report.read_bytes())


# ----------------------------------------------------------------------------- decision record checks


def _set(item: str, **review: Any):  # type: ignore[no-untyped-def]
    def apply(record: dict[str, Any]) -> None:
        _decision(record, item)["review"].update(review)

    return apply


def _drop_keyboard(record: dict[str, Any]) -> None:
    record["decisions"] = record["decisions"][1:]


def _twice(record: dict[str, Any]) -> None:
    record["decisions"].append(copy.deepcopy(record["decisions"][0]))


def _unknown_item(record: dict[str, Any]) -> None:
    extra = copy.deepcopy(_decision(record, "Cable"))
    extra["item"] = "Printer"
    record["decisions"].append(extra)


def _extra_review_field(record: dict[str, Any]) -> None:
    _decision(record, "Keyboard")["review"]["approved_by"] = "someone"


def _calculated(record: dict[str, Any]) -> None:
    _decision(record, "Mouse")["calculated"] = {"reason": "lowest", "winner": "1:3"}


def _issues(record: dict[str, Any]) -> None:
    record["report_issues"][1]["message"] = "Missing shipping"


def _summary(record: dict[str, Any]) -> None:
    record["summary"]["chosen_count"] = 4


def _summary_bool(record: dict[str, Any]) -> None:
    record["summary"]["discrepancy_flag_count"] = True


def _flag(**changes: Any):  # type: ignore[no-untyped-def]
    def apply(record: dict[str, Any]) -> None:
        _decision(record, "Cable")["discrepancy_flags"][0].update(changes)

    return apply


@pytest.mark.parametrize(
    "change, expected",
    [
        (_set("Keyboard", chosen_total="27.00"), 'chosen_total is "27.00" but offer 1:2 in the report has "29.00"'),
        (_set("Keyboard", chosen_source="B.csv"), 'chosen_source is "B.csv" but offer 1:2'),
        (_set("Keyboard", chosen_row=3), "chosen_row is 3 but offer 1:2"),
        (_set("Keyboard", chosen_row="2"), 'chosen_row is "2" but offer 1:2'),
        (_set("Keyboard", chosen_row=Decimal("2.0")), "chosen_row is 2.0 but offer 1:2"),
        (_set("Keyboard", chosen_total=[Decimal("29")]), "chosen_total is [\"Decimal('29')\"] but offer 1:2"),
        (_set("Keyboard", chosen_supplier="B"), 'chosen_supplier is "B"'),
        (_set("Webcam", chosen_currency="USD"), 'chosen_currency is "USD" but offer 3:4'),
        (_set("Keyboard", chosen_offer_id="9:9"), 'chosen offer "9:9" is not in the report'),
        (_set("Keyboard", chosen_offer_id="1:3"), 'chosen offer 1:3 belongs to "Mouse", not this item'),
        (_set("Keyboard", matches_calculated_winner=False), "matches_calculated_winner must be true"),
        (_set("Mouse", matches_calculated_winner=None), "matches_calculated_winner must be false"),
        (_set("Keyboard", reason="   "), "a chosen item needs a written reason"),
        (_set("Monitor", reason=""), "a deferred item needs a written reason"),
        (_set("Cable", reason="looked at it"), "an undecided item must not carry a reason"),
        (_set("Cable", chosen_offer_id="3:3"), "chosen_offer_id must be null when status is undecided"),
        (_set("Monitor", matches_calculated_winner=False), "must be null when status is deferred"),
        (_set("Cable", status="approved"), "review.status must be one of chosen, deferred, undecided"),
        (_set("Keyboard", reason="ok\x1b[31m"), "review.reason has control, bidi or invalid characters"),
        (_set("Keyboard", reason="ok\u202e"), "review.reason has control, bidi or invalid characters"),
        (_drop_keyboard, 'report item "Keyboard" has no decision entry'),
        (_twice, 'item "Keyboard" is decided twice'),
        (_unknown_item, 'item "Printer" is not in the report'),
        (_extra_review_field, 'unknown field(s) "approved_by"'),
        (_calculated, 'the record saw "lowest"/"1:3" but the report says tie/null (stale record)'),
        (_issues, "report_issues differ from the report's issues"),
        (_summary, "summary.chosen_count is 4 but the decisions give 3"),
        (_summary_bool, "summary.discrepancy_flag_count is true"),
        (_flag(offer_id="1:2"), 'offer "1:2" is not one of this item\'s offers'),
        (_flag(row=4), "differ from offer 3:3"),
        (_flag(note=" "), "note must be non-empty text"),
        (_flag(scope="item"), "a whole-item flag must have null offer_id, source and row"),
        (_flag(scope="supplier"), 'scope must be "item" or "offer"'),
    ],
)
def test_record_problems_refuse(change: Any, expected: str) -> None:
    record = _load(DECISIONS)
    change(record)
    assert expected in _problems(record=record)


@pytest.mark.parametrize(
    "field, value, expected",
    [
        ("version", 2, "version must be 1"),
        ("version", True, "version must be 1"),
        ("record_type", "quote_report", 'record_type must be "quote_decision_record"'),
        ("report_version", 2, "report_version must be 1"),
        ("exported_at", "2026-12-20T09:48:23", "exported_at must be an ISO 8601 time with a time zone"),
        ("exported_at", "yesterday", "exported_at must be an ISO 8601 time with a time zone"),
        ("report_source", "other_report.json", 'was made from report "other_report.json", not "quotes_report.json"'),
        ("decisions", {}, "decisions and report_issues must be lists"),
    ],
)
def test_record_header_problems_refuse(field: str, value: Any, expected: str) -> None:
    record = _load(DECISIONS)
    record[field] = value
    assert expected in _problems(record=record)


def test_record_missing_field_and_wrong_root() -> None:
    record = _load(DECISIONS)
    del record["summary"]
    assert "decision record is missing summary" in _problems(record=record)
    assert "decision record must be an object" in _problems(record=[])


def test_override_of_calculated_lowest_stays_visible() -> None:
    record = _load(DECISIONS)
    _set(
        "Keyboard",
        chosen_offer_id="2:2",
        chosen_supplier="B",
        chosen_total="32.00",
        chosen_source="B.csv",
        chosen_row=2,
        matches_calculated_winner=False,
        reason="B is the approved vendor",
    )(record)
    keyboard = _check(record=record).decisions[0]
    assert keyboard.overrides_winner
    assert workbook.attention(keyboard) == "Chosen over the calculated lowest 1:2"


def test_flags_are_counted_in_attention() -> None:
    record = _load(DECISIONS)
    _decision(record, "Keyboard")["discrepancy_flags"] = [
        {"scope": "item", "offer_id": None, "source": None, "row": None, "note": "Check the box size"},
        {"scope": "offer", "offer_id": "2:2", "source": "B.csv", "row": 2, "note": "Shipping looks high"},
    ]
    record["summary"]["discrepancy_flag_count"] = 3
    keyboard = _check(record=record).decisions[0]
    assert workbook.attention(keyboard) == "2 discrepancy flags"


def test_nothing_reviewed_means_nothing_shortlisted(tmp_path: Path) -> None:
    report = _load(REPORT)
    record = _record_for(report, [(g["item"], "undecided", None, "") for g in report["groups"]])
    path = tmp_path / "undecided.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    assert _run(tmp_path, path) == 0
    data = (tmp_path / "shortlist.xlsx").read_bytes()
    assert _sheet(data, "Shortlist")[1:] == []
    assert _sheet(data, "Totals by currency")[1:] == []
    assert [r[1] for r in _sheet(data, "Not ordered")[1:]] == ["Undecided: not reviewed"] * 5


def test_currency_totals_are_exact_and_separate() -> None:
    def offer(oid: str, item: str, currency: str, price: str) -> dict[str, Any]:
        ordinal, row = oid.split(":")
        return {
            "id": oid,
            "supplier": f"S{ordinal}",
            "item": item,
            "quantity": 1,
            "unit_price": price,
            "currency": currency,
            "shipping": "0",
            "tax": "0",
            "total": price,
            "source": f"S{ordinal}.csv",
            "row": int(row),
        }

    offers = [
        offer("1:2", "Pen", "USD", "0.1"),
        offer("1:3", "Ink", "USD", "0.2"),
        offer("1:4", "Pad", "EUR", "999999999999.999999"),
        offer("1:5", "Tape", "EUR", "0.000001"),
    ]
    report = {
        "version": 1,
        "offers": offers,
        "groups": [{"item": o["item"], "ids": [o["id"]], "winner": None, "reason": "single"} for o in offers],
        "issues": [],
    }
    record = _record_for(report, [(o["item"], "chosen", o["id"], "fine") for o in offers])
    assert _check(report, record).totals == (
        records.CurrencyTotal("EUR", 2, "1000000000000.000000"),
        records.CurrencyTotal("USD", 2, "0.3"),
    )


# ----------------------------------------------------------------------------- report checks


def _offer(report: dict[str, Any], oid: str) -> dict[str, Any]:
    return next(o for o in report["offers"] if o["id"] == oid)


@pytest.mark.parametrize(
    "oid, field, value, expected",
    [
        ("1:2", "total", "28.00", "total 28.00 is not quantity x unit_price + shipping + tax"),
        ("1:2", "row", 3, "row 3 does not match the line in id 1:2"),
        ("1:2", "id", "1-2", "id must look like 1:2"),
        ("1:2", "source", "C:\\quotes\\A.csv", "source must be a file name only"),
        ("1:2", "source", "../A.csv", "source must be a file name only"),
        ("1:2", "source", "B.csv", 'input 1 is "B.csv" elsewhere but "A.csv" here'),
        ("1:2", "quantity", 2.0, "quantity must be a whole number"),
        ("1:2", "quantity", "2", "quantity must be a whole number"),
        ("1:2", "quantity", True, "quantity must be a whole number"),
        ("1:2", "unit_price", "1.25e1", "unit_price must be a plain decimal string"),
        ("1:2", "unit_price", "0", "unit_price must be more than 0"),
        ("1:2", "shipping", "10%", "shipping must be a plain decimal string"),
        ("1:2", "tax", None, "tax must be a plain decimal string"),
        ("1:2", "currency", "usd", "currency must be three capital letters"),
        ("1:2", "supplier", "A\x00", "supplier has control, bidi or invalid characters"),
        ("1:2", "item", "", "item must be non-empty text"),
    ],
)
def test_report_offer_problems_refuse(oid: str, field: str, value: Any, expected: str) -> None:
    report = _load(REPORT)
    _offer(report, oid)[field] = value
    assert expected in _problems(report=report)


def _group(report: dict[str, Any], item: str) -> dict[str, Any]:
    return next(g for g in report["groups"] if g["item"] == item)


def _winner_not_lowest(report: dict[str, Any]) -> None:
    _group(report, "Keyboard")["winner"] = "2:2"


def _lowest_across_currencies(report: dict[str, Any]) -> None:
    _group(report, "Monitor").update(reason="lowest", winner="3:2")


def _false_tie(report: dict[str, Any]) -> None:
    _offer(report, "2:3").update(unit_price="9.50", total="11.00")


def _offer_in_no_group(report: dict[str, Any]) -> None:
    _group(report, "Keyboard")["ids"] = ["1:2"]


def _offer_in_two_groups(report: dict[str, Any]) -> None:
    _group(report, "Mouse")["ids"].append("1:2")


def _winner_on_tie(report: dict[str, Any]) -> None:
    _group(report, "Mouse")["winner"] = "1:3"


def _unknown_reason(report: dict[str, Any]) -> None:
    _group(report, "Mouse")["reason"] = "cheapest"


def _extra_top_level(report: dict[str, Any]) -> None:
    report["generated_by"] = "x"


def _issue_with_path(report: dict[str, Any]) -> None:
    report["issues"][0]["source"] = "/home/a/A.csv"


@pytest.mark.parametrize(
    "change, expected",
    [
        (_winner_not_lowest, "winner 2:2 is not the one strictly lowest total"),
        (_lowest_across_currencies, "reason lowest but the offers differ in currency or quantity"),
        (_false_tie, "reason tie needs two or more comparable offers sharing the lowest total"),
        (_offer_in_no_group, "offer 2:2 is in no group"),
        (_offer_in_two_groups, 'offer 1:2 is for "Keyboard", not "Mouse"'),
        (_winner_on_tie, "winner must be null when reason is tie"),
        (_unknown_reason, "reason must be one of lowest, tie, single, mismatch, invalid"),
        (_extra_top_level, 'report has unknown field(s) "generated_by"'),
        (_issue_with_path, "issues[0].source must be a file name only"),
    ],
)
def test_report_group_problems_refuse(change: Any, expected: str) -> None:
    report = _load(REPORT)
    change(report)
    assert expected in _problems(report=report)


def test_long_engine_dispute_message_is_accepted() -> None:
    report = _load(REPORT)
    record = _load(DECISIONS)
    message = "Monitor: item is spelled differently (" + ", ".join(["M" * 200] * 5) + "); not compared"
    assert len(message) > records.MAX_TEXT_CHARS
    report["issues"][0]["message"] = record["report_issues"][0]["message"] = message
    assert _check(report, record).issues[0].message == message
    report["issues"][0]["message"] = "x" * (records.MAX_MESSAGE_CHARS + 1)
    assert "issues[0].message is longer than 4000 characters" in _problems(report=report)


def test_problem_messages_escape_hostile_text() -> None:
    record = _load(DECISIONS)
    record["report_source"] = "\x1b[2Jevil.json"
    text = _problems(record=record)
    assert "\x1b" not in text and "\\u001b[2Jevil.json" in text


# ----------------------------------------------------------------------------- strict JSON loading


@pytest.mark.parametrize(
    "raw, expected",
    [
        (b'{"version": 1, "version": 1}', 'duplicate key "version"'),
        (b'{"version": NaN}', "NaN is not allowed"),
        (b"\xff\xfe{}", "not valid UTF-8"),
        (b"{", "not valid JSON"),
    ],
)
def test_load_json_is_strict(tmp_path: Path, raw: bytes, expected: str) -> None:
    path = tmp_path / "bad.json"
    path.write_bytes(raw)
    with pytest.raises(records.RecordError) as err:
        records.load_json(str(path))
    assert err.value.problems[0].startswith("bad.json: ")
    assert expected in err.value.problems[0]


def test_load_json_accepts_bom_and_reports_missing(tmp_path: Path) -> None:
    path = tmp_path / "bom.json"
    path.write_bytes(b"\xef\xbb\xbf" + REPORT.read_bytes())
    assert records.load_json(str(path)) == _load(REPORT)
    with pytest.raises(records.RecordError, match="nope.json: file not found"):
        records.load_json(str(tmp_path / "nope.json"))


def test_load_json_size_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(records, "MAX_INPUT_BYTES", 10)
    path = tmp_path / "big.json"
    path.write_bytes(b'{"a": "0123456789"}')
    with pytest.raises(records.RecordError, match="larger than"):
        records.load_json(str(path))


# ----------------------------------------------------------------------------- formula safety and the writer


@pytest.mark.parametrize("text", ['=HYPERLINK("http://x","y")', "+1", "-cheap", "@SUM(A1)", "\tx", "\uff1d1+1"])
def test_formula_like_text_is_stored_as_text(tmp_path: Path, text: str) -> None:
    report = _load(REPORT)
    record = _load(DECISIONS)
    _decision(record, "Keyboard")["review"]["reason"] = text
    _decision(record, "Cable")["discrepancy_flags"][0]["note"] = text
    report["issues"][1]["message"] = text
    record["report_issues"][1]["message"] = text
    data = xlsx.build(workbook.sheets(_check(report, record)))
    assert _sheet(data, "Shortlist")[1][13] == "'" + text
    assert _sheet(data, "Flags")[1][6] == "'" + text
    assert _sheet(data, "Report issues")[2][2] == "'" + text
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for name in zf.namelist():
            body = zf.read(name)
            assert b"<f>" not in body and b"<f " not in body and b'="s"' not in body


def test_formula_like_report_text_is_escaped() -> None:
    sheet = xlsx.Sheet("S", [("h",), ("=1+1",), ("plain",), ("line\nbreak",)])
    data = xlsx.build([sheet])
    assert xlsx.read(data) == [("S", [["h"], ["'=1+1"], ["plain"], ["line\nbreak"]])]
    xlsx.verify(data, [sheet])


def test_workbook_is_deterministic() -> None:
    sheets = workbook.sheets(_check())
    assert xlsx.build(sheets) == xlsx.build(sheets)


def _replace_in_sheet(data: bytes, old: bytes, new: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dst:
        for info in src.infolist():
            body = src.read(info)
            if info.filename == "xl/worksheets/sheet1.xml":
                assert old in body
                body = body.replace(old, new, 1)
            dst.writestr(info, body)
    return out.getvalue()


def test_readback_catches_changed_cell_and_formula() -> None:
    sheets = workbook.sheets(_check())
    data = xlsx.build(sheets)
    xlsx.verify(data, sheets)
    with pytest.raises(xlsx.WorkbookError, match="row 2 differs"):
        xlsx.verify(_replace_in_sheet(data, b">29.00<", b">19.00<"), sheets)
    formula = _replace_in_sheet(data, b'<c r="D2"><v>2</v></c>', b'<c r="D2"><f>1+1</f><v>2</v></c>')
    with pytest.raises(xlsx.WorkbookError, match="formula"):
        xlsx.verify(formula, sheets)
    shared = _replace_in_sheet(data, b'<c r="D2"><v>2</v></c>', b'<c r="D2" t="s"><v>0</v></c>')
    with pytest.raises(xlsx.WorkbookError, match="unexpected type"):
        xlsx.read(shared)
    with pytest.raises(xlsx.WorkbookError, match="not a zip"):
        xlsx.verify(b"not a zip", sheets)


def test_writer_rejects_what_it_cannot_store_exactly() -> None:
    with pytest.raises(ValueError, match="15 digits"):
        xlsx.build([xlsx.Sheet("S", [("h",), (10**16,)])])
    with pytest.raises(TypeError):
        xlsx.build([xlsx.Sheet("S", [("h",), (1.5,)])])  # type: ignore[list-item]
    with pytest.raises(ValueError, match="bad sheet name"):
        xlsx.build([xlsx.Sheet("a/b", [("h",)])])


# ----------------------------------------------------------------------------- CLI destination rules


def test_cli_refuses_to_overwrite(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    existing = tmp_path / "shortlist.xlsx"
    existing.write_bytes(b"keep me")
    assert _run(tmp_path) == 1
    assert existing.read_bytes() == b"keep me"
    assert "shortlist.xlsx: already exists" in capsys.readouterr().err


@pytest.mark.parametrize(
    "out, expected",
    [("shortlist.csv", "must end in .xlsx"), ("missing/shortlist.xlsx", "its folder does not exist")],
)
def test_cli_refuses_bad_destination(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], out: str, expected: str
) -> None:
    assert _run(tmp_path, out=out) == 1
    assert expected in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_cli_refuses_same_file_twice(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(tmp_path, decisions=REPORT) == 1
    assert "must be two different files" in capsys.readouterr().err


def test_cli_swapped_inputs_are_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(tmp_path, decisions=REPORT, report=DECISIONS) == 1
    assert "report has unknown field(s)" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_cli_requires_every_argument(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["--report", str(REPORT)])
    assert exc.value.code == 2


def test_cli_removes_file_that_fails_disk_readback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    real = xlsx.verify

    def flaky(data: bytes, sheets: Any) -> None:
        calls.append(1)
        if len(calls) == 2:  # the check of the file as read from disk
            raise xlsx.WorkbookError("simulated")
        real(data, sheets)

    monkeypatch.setattr(xlsx, "verify", flaky)
    assert _run(tmp_path) == 1
    assert len(calls) == 2
    assert list(tmp_path.iterdir()) == []


# ----------------------------------------------------------------------------- report binding (report_sha256)


def _demo_inputs(tmp_path: Path, report: bytes | None = None, record: Any = None) -> tuple[Path, Path]:
    """A copy of the demo in its own folder; the report keeps the name report.json."""
    folder = tmp_path / "in"
    folder.mkdir()
    report_path, record_path = folder / "report.json", folder / "report_decisions.json"
    report_path.write_bytes(DEMO_REPORT.read_bytes() if report is None else report)
    if record is None:
        record_path.write_bytes(DEMO_DECISIONS.read_bytes())
    elif isinstance(record, bytes):
        record_path.write_bytes(record)
    else:
        record_path.write_text(json.dumps(record), encoding="utf-8")
    return report_path, record_path


def _demo(tmp_path: Path, report: Path, record: Path, *extra: str) -> int:
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    return _run(out, record, "shortlist.xlsx", report, *extra)


def test_demo_choice_of_b_exports_b_29_usd(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _demo(tmp_path, DEMO_REPORT, DEMO_DECISIONS) == 0
    out = capsys.readouterr().out
    assert "1 chosen, 0 deferred, 0 undecided, 0 flags. Totals by currency: 29.00 USD (1)." in out
    assert "Report binding: verified (report_sha256 matches)." in out
    data = (tmp_path / "out" / "shortlist.xlsx").read_bytes()
    keyboard = _sheet(data, "Shortlist")[1]
    assert keyboard[:11] == ["Keyboard", "B", "2:2", 2, "13.00", "2.00", "1.00", "29.00", "USD", "B.csv", 2]
    assert keyboard[11:13] == ["lowest", "2:2"] and keyboard[-1] == "No"
    about = dict((r[0], r[1]) for r in _sheet(data, "About")[1:])
    assert about["Report SHA-256"] == records.sha256_hex(DEMO_REPORT.read_bytes())
    assert about["Report binding"].startswith("Verified: ")
    assert os.listdir(tmp_path / "out") == ["shortlist.xlsx"]  # no temporary file left behind


def test_change_to_the_losing_offer_needs_fresh_review(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before, after = _load(DEMO_REPORT), _load(CHANGED_LOSER)
    a_before, a_after = before["offers"][0], after["offers"][0]
    assert (a_before["shipping"], a_before["total"], a_after["shipping"], a_after["total"]) == (
        "9.00",
        "35.00",
        "10.00",
        "36.00",
    )
    assert before["offers"][1] == after["offers"][1] and before["groups"] == after["groups"]  # B and winner unchanged
    # Every copied field still matches, so only the binding can catch this change.
    record = _load(DEMO_DECISIONS)
    digest = records.sha256_hex(CHANGED_LOSER.read_bytes())
    assert records.check(after, "report.json", {**record, "report_sha256": digest}, "d.json", digest).bound

    assert _demo(tmp_path, CHANGED_LOSER, DEMO_DECISIONS) == 1
    err = capsys.readouterr().err
    problems = [line for line in err.splitlines() if line.startswith("- ")]
    assert len(problems) == 1
    assert 'report_sha256 does not match the bytes of "report.json"' in problems[0]
    assert "even to an offer that did not win" in problems[0]
    assert 'Review again: open "report.json" in the quote review page' in problems[0]
    assert str(tmp_path) not in err
    assert list((tmp_path / "out").iterdir()) == []
    # Accepting legacy records does not excuse a record that is bound to other bytes.
    assert _demo(tmp_path, CHANGED_LOSER, DEMO_DECISIONS, "--allow-unbound-legacy") == 1
    assert list((tmp_path / "out").iterdir()) == []


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(lambda b: b"\xef\xbb\xbf" + b, id="bom-added"),
        pytest.param(lambda b: b.replace(b"\n", b"\r\n"), id="crlf"),
        pytest.param(lambda b: b.rstrip(b"\n"), id="final-newline-dropped"),
        pytest.param(lambda b: json.dumps(json.loads(b)).encode(), id="reserialized"),
    ],
)
def test_binding_covers_the_exact_report_bytes(tmp_path: Path, change: Any) -> None:
    changed = change(DEMO_REPORT.read_bytes())
    assert json.loads(changed.decode("utf-8-sig")) == _load(DEMO_REPORT)  # same data, other bytes
    report, record = _demo_inputs(tmp_path, report=changed)
    with pytest.raises(records.RecordError, match="report_sha256 does not match"):
        records.check_files(str(report), str(record))


def test_binding_with_bom_and_crlf_is_accepted_when_hashed_as_is(tmp_path: Path) -> None:
    raw = b"\xef\xbb\xbf" + DEMO_REPORT.read_bytes().replace(b"\n", b"\r\n")
    record = _load(DEMO_DECISIONS) | {"report_sha256": records.sha256_hex(raw)}
    report, record_path = _demo_inputs(tmp_path, report=raw, record=record)
    assert records.check_files(str(report), str(record_path)).bound


@pytest.mark.parametrize(
    "value",
    [
        "BDF063E75667F2E1B906DB3C66DFFAE9C207E751980697AC6B8651F001252406",
        "bdf063e75667f2e1b906db3c66dffae9c207e751980697ac6b8651f00125240",
        "bdf063e75667f2e1b906db3c66dffae9c207e751980697ac6b8651f0012524060",
        "sha256:bdf063e75667f2e1b906db3c66dffae9c207e751980697ac6b8651f001252406",
        " bdf063e75667f2e1b906db3c66dffae9c207e751980697ac6b8651f001252406",
        "gdf063e75667f2e1b906db3c66dffae9c207e751980697ac6b8651f001252406",
        "",
        None,
        1,
        ["bdf063e75667f2e1b906db3c66dffae9c207e751980697ac6b8651f001252406"],
    ],
)
@pytest.mark.parametrize("allow", [False, True])
def test_malformed_binding_is_refused(tmp_path: Path, value: Any, allow: bool) -> None:
    report, record = _demo_inputs(tmp_path, record=_load(DEMO_DECISIONS) | {"report_sha256": value})
    with pytest.raises(records.RecordError) as err:
        records.check_files(str(report), str(record), allow_unbound=allow)
    assert err.value.problems[0].startswith("report_decisions.json: report_sha256 must be 64 lowercase hex characters")
    assert "Review again" in err.value.problems[0]


def test_duplicate_binding_key_is_refused(tmp_path: Path) -> None:
    text = DEMO_DECISIONS.read_text(encoding="utf-8")
    line = next(x for x in text.splitlines() if '"report_sha256"' in x)
    report, record = _demo_inputs(tmp_path, record=text.replace(line, line + "\n" + line).encode())
    with pytest.raises(records.RecordError, match='duplicate key "report_sha256"'):
        records.check_files(str(report), str(record))


def test_extra_binding_fields_are_refused() -> None:
    record = _load(DECISIONS) | {"report_path": "C:\\quotes\\quotes_report.json"}
    assert 'unknown field(s) "report_path"' in _problems(record=record)
    record = _load(DECISIONS) | {"report_copy": _load(REPORT)}
    assert 'unknown field(s) "report_copy"' in _problems(record=record)


def test_unbound_legacy_record_is_refused_by_default(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _demo(tmp_path, DEMO_REPORT, DEMO_LEGACY) == 1
    err = capsys.readouterr().err
    assert "Refused; no workbook was written:" in err
    assert "has no report_sha256, so it is not bound to this exact report file" in err
    assert 'Review again: open "report.json" in the quote review page' in err
    assert "pass --allow-unbound-legacy" in err
    assert list((tmp_path / "out").iterdir()) == []
    with pytest.raises(ValueError):
        records.check(_load(DEMO_REPORT), "report.json", _load(DEMO_LEGACY), "d.json", "not a digest")


def test_opted_in_legacy_record_is_marked_unverified(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _demo(tmp_path, DEMO_REPORT, DEMO_LEGACY, "--allow-unbound-legacy") == 0
    captured = capsys.readouterr()
    assert captured.err.startswith("WARNING: UNVERIFIED. report_decisions_legacy.json has no report_sha256")
    assert "Report binding: UNVERIFIED." in captured.out
    data = (tmp_path / "out" / "shortlist.xlsx").read_bytes()
    assert _sheet(data, "Shortlist")[1][-1] == workbook.UNVERIFIED
    about = dict((r[0], r[1]) for r in _sheet(data, "About")[1:])
    assert about["Report binding"].startswith(workbook.UNVERIFIED)
    assert "--allow-unbound-legacy" in about["Report binding"]
    # Detailed checks still run on a legacy record.
    stale = _load(DEMO_LEGACY)
    _decision(stale, "Keyboard")["review"]["chosen_total"] = "28.00"
    report, record = _demo_inputs(tmp_path, record=stale)
    with pytest.raises(records.RecordError, match='chosen_total is "28.00"'):
        records.check_files(str(report), str(record), allow_unbound=True)


def test_input_changed_before_publishing_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    report, record = _demo_inputs(tmp_path)
    real, calls = xlsx.verify, []

    def change_report_mid_run(data: bytes, sheets: Any) -> None:
        calls.append(1)
        real(data, sheets)
        if len(calls) == 2:  # the temporary file checked; the losing offer changes now
            report.write_bytes(CHANGED_LOSER.read_bytes())

    monkeypatch.setattr(xlsx, "verify", change_report_mid_run)
    assert _demo(tmp_path, report, record) == 1
    assert len(calls) == 2
    assert list((tmp_path / "out").iterdir()) == []


def test_name_taken_before_publishing_is_left_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    real = cli._publish

    def another_program_wins(temp: str, path: str) -> None:
        Path(path).write_bytes(b"theirs")
        real(temp, path)

    monkeypatch.setattr(cli, "_publish", another_program_wins)
    assert _demo(tmp_path, DEMO_REPORT, DEMO_DECISIONS) == 1
    assert "another file took this name before it could be published" in capsys.readouterr().err
    assert os.listdir(tmp_path / "out") == ["shortlist.xlsx"]
    assert (tmp_path / "out" / "shortlist.xlsx").read_bytes() == b"theirs"


def _windows_rename(monkeypatch: pytest.MonkeyPatch) -> None:
    """Emulate Windows os.rename (MoveFileExW without replace): it never replaces an existing file."""
    real = os.rename

    def rename(src: str, dst: str) -> None:
        if os.path.lexists(dst):
            raise FileExistsError(dst)
        real(src, dst)

    monkeypatch.setattr(cli, "_WINDOWS", True)
    monkeypatch.setattr(os, "rename", rename)


def test_windows_publish_renames_without_replacing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _windows_rename(monkeypatch)
    assert _demo(tmp_path, DEMO_REPORT, DEMO_DECISIONS) == 0
    assert os.listdir(tmp_path / "out") == ["shortlist.xlsx"]
    real = cli._publish

    def another_program_wins(temp: str, path: str) -> None:
        Path(path).write_bytes(b"theirs")
        real(temp, path)

    monkeypatch.setattr(cli, "_publish", another_program_wins)
    out = tmp_path / "out2"
    out.mkdir()
    assert _run(out, DEMO_DECISIONS, "shortlist.xlsx", DEMO_REPORT) == 1
    assert os.listdir(out) == ["shortlist.xlsx"] and (out / "shortlist.xlsx").read_bytes() == b"theirs"


def test_file_replaced_after_publishing_is_reported_not_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    real = cli._publish

    def swapped_right_after(temp: str, path: str) -> None:
        real(temp, path)
        os.remove(path)
        Path(path).write_bytes(b"swapped in by another program")

    monkeypatch.setattr(cli, "_publish", swapped_right_after)
    assert _demo(tmp_path, DEMO_REPORT, DEMO_DECISIONS) == 1
    err = capsys.readouterr().err
    assert err.startswith("Refused:\n")
    assert "it was left in place, not deleted" in err
    assert os.listdir(tmp_path / "out") == ["shortlist.xlsx"]
    assert (tmp_path / "out" / "shortlist.xlsx").read_bytes() == b"swapped in by another program"


# ----------------------------------------------------------------------------- helpers


def _record_for(report: dict[str, Any], rows: list[tuple[str, str, str | None, str]]) -> dict[str, Any]:
    """A decision record shaped like the review page's export, for this report."""
    groups = {g["item"]: g for g in report["groups"]}
    offers = {o["id"]: o for o in report["offers"]}
    decisions = []
    for item, status, oid, reason in rows:
        g = groups[item]
        o = offers[oid] if oid else None
        decisions.append(
            {
                "item": item,
                "calculated": {"reason": g["reason"], "winner": g["winner"]},
                "review": {
                    "status": status,
                    "chosen_offer_id": o["id"] if o else None,
                    "chosen_supplier": o["supplier"] if o else None,
                    "chosen_total": o["total"] if o else None,
                    "chosen_currency": o["currency"] if o else None,
                    "chosen_source": o["source"] if o else None,
                    "chosen_row": o["row"] if o else None,
                    "matches_calculated_winner": (g["reason"] == "lowest" and g["winner"] == oid) if o else None,
                    "reason": reason,
                },
                "discrepancy_flags": [],
            }
        )
    return {
        "version": 1,
        "record_type": "quote_decision_record",
        "exported_at": "2026-12-20T09:00:00.000Z",
        "report_source": "quotes_report.json",
        "report_version": 1,
        "report_sha256": records.sha256_hex(REPORT.read_bytes()),
        "summary": {
            "total_groups": len(decisions),
            "chosen_count": sum(s == "chosen" for _, s, _, _ in rows),
            "deferred_count": sum(s == "deferred" for _, s, _, _ in rows),
            "undecided_count": sum(s == "undecided" for _, s, _, _ in rows),
            "discrepancy_flag_count": 0,
            "report_issue_count": len(report["issues"]),
        },
        "decisions": decisions,
        "report_issues": report["issues"],
    }
