"""Quotes engine: contract v1 report from supplier CSV exports (src/freefall/quotes)."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from freefall.quotes import Source, compare_files, compare_sources
from freefall.quotes import engine
from freefall.quotes.cli import main

HEAD = "supplier,item,quantity,unit_price,currency,shipping,tax\n"
EXAMPLES = Path(__file__).resolve().parent.parent / "src" / "freefall" / "quotes" / "examples"


def csv(*rows: str, header: str = HEAD) -> bytes:
    return (header + "".join(r + "\n" for r in rows)).encode("utf-8")


def report(*files: tuple[str, bytes]) -> dict:
    return compare_sources([Source(name, data=data) for name, data in files])


def group(rep: dict, item: str) -> dict:
    return next(g for g in rep["groups"] if g["item"] == item)


def messages(rep: dict) -> list[tuple[str, int | None, str]]:
    return [(i["source"], i["row"], i["message"]) for i in rep["issues"]]


# The contract example, field for field.


def test_contract_example_report_shape() -> None:
    rep = report(("A.csv", csv("A,Keyboard,2,12.50,USD,3.00,1.00")), ("B.csv", csv("B,Keyboard,2,10.00,USD,0,")))
    assert rep == {
        "version": 1,
        "offers": [
            {
                "id": "1:2",
                "supplier": "A",
                "item": "Keyboard",
                "quantity": 2,
                "unit_price": "12.50",
                "currency": "USD",
                "shipping": "3.00",
                "tax": "1.00",
                "total": "29.00",
                "source": "A.csv",
                "row": 2,
            }
        ],
        "groups": [{"item": "Keyboard", "ids": ["1:2"], "winner": None, "reason": "invalid"}],
        "issues": [{"source": "B.csv", "row": 2, "message": "Missing tax"}],
    }
    assert list(rep) == ["version", "offers", "groups", "issues"]
    assert list(rep["offers"][0]) == [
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
    ]


def test_single_offer_has_no_winner() -> None:
    rep = report(("A.csv", csv("A,Keyboard,2,12.50,USD,3.00,1.00")))
    assert rep["groups"] == [{"item": "Keyboard", "ids": ["1:2"], "winner": None, "reason": "single"}]
    assert rep["issues"] == []


# Comparison.


def test_lowest_total_wins_not_lowest_unit_price() -> None:
    rep = report(
        ("A.csv", csv("A,Keyboard,2,12.50,USD,3.00,1.00")),  # 29.00
        ("B.csv", csv("B,Keyboard,2,11.00,USD,9.00,1.00")),  # cheaper unit, 32.00 total
    )
    g = group(rep, "Keyboard")
    assert (g["winner"], g["reason"]) == ("1:2", "lowest")
    assert [o["total"] for o in rep["offers"]] == ["29.00", "32.00"]


def test_tax_and_shipping_flip_the_cheapest() -> None:
    rep = report(("A.csv", csv("A,Desk,1,100,USD,50,8", "B,Desk,1,120,USD,0,9.6")))
    assert group(rep, "Desk")["winner"] == "1:3"


def test_equal_totals_are_a_tie_even_with_different_scale() -> None:
    rep = report(("A.csv", csv("A,Pen,4,1.5,USD,0,0")), ("B.csv", csv("B,Pen,4,1.25,USD,1.00,0.000")))
    g = group(rep, "Pen")
    assert (g["winner"], g["reason"]) == (None, "tie")
    assert [o["total"] for o in rep["offers"]] == ["6.0", "6.000"]


def test_tie_for_lowest_with_a_dearer_third_offer() -> None:
    rep = report(("q.csv", csv("A,Pen,1,1,USD,0,0", "B,Pen,1,1,USD,0,0", "C,Pen,1,2,USD,0,0")))
    assert group(rep, "Pen")["reason"] == "tie"


def test_exact_decimal_totals() -> None:
    rep = report(("a.csv", csv("A,Bolt,3,0.1,USD,0.2,0.000001", "B,Bolt,3,0.100001,USD,0.2,0")))
    assert [o["total"] for o in rep["offers"]] == ["0.500001", "0.500003"]
    assert group(rep, "Bolt")["winner"] == "1:2"


def test_largest_allowed_values_stay_exact() -> None:
    big = "999999999999.999999"
    rep = report(("a.csv", csv(f"A,Ship,999999999,{big},USD,{big},{big}")))
    assert rep["offers"][0]["total"] == "1000000000999999998999.999999"  # (10**9 + 1) * big


def test_quantity_mismatch_blocks_winner_and_flags_each_row() -> None:
    rep = report(("A.csv", csv("A,Keyboard,2,12.50,USD,3,1")), ("B.csv", csv("B,Keyboard,5,1,USD,0,0")))
    g = group(rep, "Keyboard")
    assert (g["winner"], g["reason"]) == (None, "mismatch")
    assert messages(rep) == [
        ("A.csv", 2, "Keyboard: quantities differ (2, 5); not compared"),
        ("B.csv", 2, "Keyboard: quantities differ (2, 5); not compared"),
    ]


def test_currency_mismatch_is_never_converted() -> None:
    rep = report(("A.csv", csv("A,Monitor,1,180,USD,0,0")), ("B.csv", csv("B,Monitor,1,1,EUR,0,0")))
    assert group(rep, "Monitor")["reason"] == "mismatch"
    assert {o["currency"] for o in rep["offers"]} == {"USD", "EUR"}
    assert "currencies differ (EUR, USD)" in rep["issues"][0]["message"]


def test_duplicate_supplier_blocks_winner() -> None:
    rep = report(
        ("A.csv", csv("Acme,Mouse,1,4,USD,0,0")), ("A2.csv", csv(" acme ,Mouse,1,3,USD,0,0", "B,Mouse,1,5,USD,0,0"))
    )
    g = group(rep, "Mouse")
    assert (g["winner"], g["reason"]) == (None, "mismatch")
    assert "more than one offer from Acme, acme" in rep["issues"][0]["message"]
    assert len(rep["issues"]) == 3  # one flag per offer in the group


def test_same_file_twice_is_a_duplicate_not_a_winner() -> None:
    data = csv("A,Mouse,1,4,USD,0,0", "B,Mouse,1,5,USD,0,0")
    rep = report(("q.csv", data), ("q.csv", data))
    assert group(rep, "Mouse")["reason"] == "mismatch"
    assert [o["id"] for o in rep["offers"]] == ["1:2", "1:3", "2:2", "2:3"]


def test_item_spelling_differences_group_but_need_a_person() -> None:
    rep = report(("a.csv", csv("A,USB  Cable,1,1,USD,0,0", "B,usb cable,1,2,USD,0,0")))
    g = group(rep, "USB  Cable")
    assert (g["ids"], g["winner"], g["reason"]) == (["1:2", "1:3"], None, "mismatch")
    assert "spelled differently" in rep["issues"][0]["message"]


def test_bad_competing_row_blocks_winner_but_keeps_valid_offers() -> None:
    rep = report(("A.csv", csv("A,Chair,1,50,USD,0,0", "B,Chair,1,40,USD,0,0")), ("C.csv", csv("C,Chair,1,1,USD,,0")))
    g = group(rep, "Chair")
    assert (g["ids"], g["winner"], g["reason"]) == (["1:2", "1:3"], None, "invalid")
    assert messages(rep) == [("C.csv", 2, "Missing shipping")]


def test_other_items_still_get_a_winner_when_one_item_is_bad() -> None:
    rep = report(("a.csv", csv("A,Chair,1,50,USD,0,0", "B,Chair,1,40,USD,0,0", "B,Desk,1,x,USD,0,0")))
    assert group(rep, "Chair")["winner"] == "1:3"
    assert group(rep, "Desk") == {"item": "Desk", "ids": [], "winner": None, "reason": "invalid"}


def test_groups_and_offers_keep_input_order() -> None:
    rep = report(("a.csv", csv("A,Z,1,1,USD,0,0", "A,Y,1,1,USD,0,0")), ("b.csv", csv("B,Y,1,1,USD,0,0")))
    assert [g["item"] for g in rep["groups"]] == ["Z", "Y"]
    assert [o["id"] for o in rep["offers"]] == ["1:2", "1:3", "2:2"]


# Field validation: no hidden costs, no guesses.


@pytest.mark.parametrize(
    "row, message",
    [
        ("A,Pen,1,1,USD,,0", "Missing shipping"),
        ("A,Pen,1,1,USD,0,", "Missing tax"),
        ("A,Pen,1,1,,0,0", "Missing currency"),
        (",Pen,1,1,USD,0,0", "Missing supplier"),
        ("A,Pen,,1,USD,0,0", "Missing quantity"),
        ("A,Pen,1,,USD,0,0", "Missing unit_price"),
        ("A,Pen,0,1,USD,0,0", "Bad quantity: use a whole number from 1 to 999999999"),
        ("A,Pen,1.5,1,USD,0,0", "Bad quantity: use a whole number from 1 to 999999999"),
        ("A,Pen,1000000000,1,USD,0,0", "Bad quantity: use a whole number from 1 to 999999999"),
        ("A,Pen,1,0,USD,0,0", "unit_price must be more than 0"),
        ("A,Pen,1,-1,USD,0,0", "Bad unit_price: use a plain number like 12.50 (up to 6 decimals, no symbols)"),
        ("A,Pen,1,$1,USD,0,0", "Bad unit_price: use a plain number like 12.50 (up to 6 decimals, no symbols)"),
        ('A,Pen,1,"1,000",USD,0,0', "Bad unit_price: use a plain number like 12.50 (up to 6 decimals, no symbols)"),
        ("A,Pen,1,1e3,USD,0,0", "Bad unit_price: use a plain number like 12.50 (up to 6 decimals, no symbols)"),
        ("A,Pen,1,NaN,USD,0,0", "Bad unit_price: use a plain number like 12.50 (up to 6 decimals, no symbols)"),
        ("A,Pen,1,1.1234567,USD,0,0", "Bad unit_price: use a plain number like 12.50 (up to 6 decimals, no symbols)"),
        ("A,Pen,1,1,USD,10%,0", "Bad shipping: use a plain number like 12.50 (up to 6 decimals, no symbols)"),
        ("A,Pen,1,1,USD,0,8%", "Bad tax: use a plain number like 12.50 (up to 6 decimals, no symbols)"),
        ("A,Pen,1,1,usd,0,0", "Bad currency: use a 3-letter code like USD"),
        ("A,Pen,1,1,US$,0,0", "Bad currency: use a 3-letter code like USD"),
    ],
)
def test_bad_fields_are_reported_and_not_offers(row: str, message: str) -> None:
    rep = report(("a.csv", csv(row)))
    assert rep["offers"] == []
    assert messages(rep) == [("a.csv", 2, message)]
    assert group(rep, "Pen")["reason"] == "invalid"


def test_every_problem_in_a_row_is_listed() -> None:
    rep = report(("a.csv", csv("A,Pen,x,,usd,,")))
    assert [m for _, _, m in messages(rep)] == [
        "Bad quantity: use a whole number from 1 to 999999999",
        "Missing unit_price",
        "Bad currency: use a 3-letter code like USD",
        "Missing shipping",
        "Missing tax",
    ]


def test_zero_shipping_and_tax_are_fine_when_written() -> None:
    rep = report(("a.csv", csv("A,Pen,3,2.00,USD,0,0.00")))
    assert rep["offers"][0]["total"] == "6.00"


def test_surrounding_spaces_are_trimmed() -> None:
    rep = report(("a.csv", csv(" A , Pen , 2 , 1.50 , USD , 0 , 0 ")))
    o = rep["offers"][0]
    assert (o["supplier"], o["item"], o["quantity"], o["unit_price"], o["total"]) == ("A", "Pen", 2, "1.50", "3.00")


@pytest.mark.parametrize("value", ["=1+1", "+1", "-1", "@SUM(A1)", '=HYPERLINK("http://x")'])
def test_formula_like_supplier_is_rejected(value: str) -> None:
    rep = report(("a.csv", csv(f'"{value.replace(chr(34), chr(34) * 2)}",Pen,1,1,USD,0,0', "B,Pen,1,2,USD,0,0")))
    assert [o["supplier"] for o in rep["offers"]] == ["B"]
    assert messages(rep) == [("a.csv", 2, "supplier starts like a spreadsheet formula")]
    assert group(rep, "Pen")["reason"] == "invalid"


def test_formula_like_item_cannot_be_matched_so_nothing_wins() -> None:
    rep = report(("a.csv", csv("A,=cmd|' /C calc'!A0,1,1,USD,0,0", "A,Pen,1,1,USD,0,0", "B,Pen,1,2,USD,0,0")))
    assert messages(rep) == [
        ("a.csv", 2, "item starts like a spreadsheet formula"),
        ("a.csv", 2, "Row cannot be matched to an item; no item gets a winner"),
    ]
    assert group(rep, "Pen") == {"item": "Pen", "ids": ["1:3", "1:4"], "winner": None, "reason": "invalid"}


@pytest.mark.parametrize("value", ["A\u202eB", "A\x00B", "A\x1bB"])
def test_control_characters_are_rejected(value: str) -> None:
    rep = report(("a.csv", csv(f"{value},Pen,1,1,USD,0,0")))
    assert messages(rep) == [("a.csv", 2, "supplier has control characters")]


def test_long_text_is_rejected() -> None:
    rep = report(("a.csv", csv(f"{'S' * 201},Pen,1,1,USD,0,0", f"B,Pen,1,1,USD,{'1' * 1001},0")))
    assert messages(rep) == [
        ("a.csv", 2, "supplier is longer than 200 characters"),
        ("a.csv", 3, "shipping is longer than 1000 characters"),
    ]
    assert rep["offers"] == []


# CSV structure.


def test_wrong_field_count_blocks_every_winner() -> None:
    rep = report(("a.csv", csv("A,Pen,1,1,USD,0,0", "B,Pen,1,2,USD,0,0", "C,Pen,1,1,USD,0")))
    assert messages(rep) == [("a.csv", 4, "Expected 7 fields, found 6; no item gets a winner")]
    assert group(rep, "Pen") == {"item": "Pen", "ids": ["1:2", "1:3"], "winner": None, "reason": "invalid"}


def test_extra_field_is_not_ignored() -> None:
    rep = report(("a.csv", csv("A,Pen,1,1,USD,0,0,5")))
    assert messages(rep) == [("a.csv", 2, "Expected 7 fields, found 8; no item gets a winner")]


@pytest.mark.parametrize(
    "header",
    [
        "supplier,item,quantity,unit_price,currency,shipping\n",
        "supplier,item,quantity,unit_price,currency,shipping,tax,discount\n",
        "item,supplier,quantity,unit_price,currency,shipping,tax\n",
        "Supplier,Item,Quantity,Unit_price,Currency,Shipping,Tax\n",
        "supplier,item,quantity,unit_price,currency,shipping,tax_rate\n",
    ],
)
def test_header_must_match_exactly(header: str) -> None:
    rep = report(("a.csv", csv("A,Pen,1,1,USD,0,0", header=header)), ("b.csv", csv("B,Pen,1,2,USD,0,0")))
    assert messages(rep) == [
        (
            "a.csv",
            1,
            "Header must be exactly supplier,item,quantity,unit_price,currency,shipping,tax; no item gets a winner",
        )
    ]
    assert rep["offers"][0]["supplier"] == "B"
    assert group(rep, "Pen")["reason"] == "invalid"


def test_empty_file_and_header_only_file() -> None:
    rep = report(
        ("empty.csv", b""), ("head.csv", HEAD.encode()), ("a.csv", csv("A,Pen,1,1,USD,0,0", "B,Pen,1,2,USD,0,0"))
    )
    assert messages(rep) == [("empty.csv", 1, "Missing header row")]
    assert group(rep, "Pen")["winner"] == "3:2"


def test_bom_crlf_and_blank_lines_are_accepted() -> None:
    data = b"\xef\xbb\xbf" + HEAD.replace("\n", "\r\n").encode() + b"\r\nA,Pen,1,1,USD,0,0\r\n\r\nB,Pen,1,2,USD,0,0\r\n"
    rep = report(("a.csv", data))
    assert [o["id"] for o in rep["offers"]] == ["1:3", "1:5"]
    assert rep["issues"] == []
    assert group(rep, "Pen")["winner"] == "1:3"


def test_all_empty_row_is_reported_and_skipped() -> None:
    rep = report(("a.csv", csv("A,Pen,1,1,USD,0,0", ",,,,,,", "B,Pen,1,2,USD,0,0")))
    assert messages(rep) == [("a.csv", 3, "Empty row skipped")]
    assert group(rep, "Pen")["winner"] == "1:2"


def test_row_is_the_starting_line_of_a_multiline_record() -> None:
    rep = report(("a.csv", csv('A,"Desk\nlamp",1,1,USD,0,0', "B,Pen,1,1,USD,0,0")))
    assert messages(rep) == [
        ("a.csv", 2, "item has control characters"),
        ("a.csv", 2, "Row cannot be matched to an item; no item gets a winner"),
    ]
    assert rep["offers"][0]["id"] == "1:4"


@pytest.mark.parametrize(
    "body, row",
    [
        (b'A,"Pen,1,1,USD,0,0\n', 2),  # quote never closed
        (b'A,"Pen"x,1,1,USD,0,0\n', 2),  # text after a closing quote
        (b'A,Pen,1,1,USD,0,0\nB,"P,1,1,USD,0,0\nC,Pen,1,1,USD,0,0\n', 3),  # swallows the rest of the file
    ],
)
def test_malformed_csv_keeps_earlier_offers_and_blocks_winners(body: bytes, row: int) -> None:
    rep = report(("a.csv", HEAD.encode() + body), ("b.csv", csv("B,Pen,1,9,USD,0,0", "C,Pen,1,8,USD,0,0")))
    assert ("a.csv", row, "Malformed CSV; stopped reading, no item gets a winner") in messages(rep)
    assert group(rep, "Pen")["winner"] is None
    assert {"2:2", "2:3"} <= {o["id"] for o in rep["offers"]}


def test_not_utf8_points_at_the_line() -> None:
    rep = report(("a.csv", csv("A,Pen,1,1,USD,0,0") + b"B,Caf\xe9,1,1,USD,0,0\n"), ("b.csv", csv("B,Pen,1,1,USD,0,0")))
    assert messages(rep)[0] == ("a.csv", 3, "File is not valid UTF-8; no item gets a winner")
    assert [o["id"] for o in rep["offers"]] == ["2:2"]
    assert group(rep, "Pen")["reason"] == "invalid"


def test_unicode_text_round_trips() -> None:
    rep = report(("ü.csv", csv("Müller GmbH,Tastatur – DE,1,9.99,EUR,0,1.90")))
    assert rep["offers"][0]["supplier"] == "Müller GmbH"
    assert rep["offers"][0]["source"] == "ü.csv"


# Limits and scale.


def test_many_rows_across_files() -> None:
    a = csv(*[f"A,Part {i},3,{i}.10,USD,1.00,0.50" for i in range(2000)])
    b = csv(*[f"B,Part {i},3,{i}.05,USD,1.20,0.50" for i in range(2000)])
    rep = report(("a.csv", a), ("b.csv", b))
    assert len(rep["offers"]) == 4000 and len(rep["groups"]) == 2000 and rep["issues"] == []
    # B: 3 * x.05 + 1.20 = 3x + 1.35 vs A: 3x + 1.30, so A wins every item.
    assert all(g["winner"] == "1:" + str(int(g["item"].split()[1]) + 2) for g in rep["groups"])


def test_row_limit_stops_reading_and_blocks_winners(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engine, "MAX_ROWS_PER_FILE", 3)
    rep = report(("a.csv", csv(*[f"A,P{i},1,1,USD,0,0" for i in range(5)])), ("b.csv", csv("B,P0,1,2,USD,0,0")))
    assert ("a.csv", 5, "More than 3 rows; stopped reading, no item gets a winner") in messages(rep)
    assert len(rep["offers"]) == 4
    assert all(g["winner"] is None for g in rep["groups"])


def test_file_limits_and_unreadable_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engine, "MAX_FILE_BYTES", 100)
    good = tmp_path / "good.csv"
    good.write_bytes(csv("A,Pen,1,1,USD,0,0", "B,Pen,1,2,USD,0,0"))
    big = tmp_path / "big.csv"
    big.write_bytes(csv(*["A,Pen,1,1,USD,0,0"] * 10))
    rep = compare_files([str(good), str(big), str(tmp_path / "gone.csv"), str(tmp_path)])
    assert messages(rep) == [
        ("big.csv", None, "File is larger than 0 MB; no item gets a winner"),
        ("gone.csv", None, "File not found; no item gets a winner"),
        (tmp_path.name, None, "Not a file; no item gets a winner"),
    ]
    assert [o["id"] for o in rep["offers"]] == ["1:2", "1:3"]
    assert group(rep, "Pen")["reason"] == "invalid"
    assert str(tmp_path) not in json.dumps(rep)


def test_too_many_files_is_refused() -> None:
    with pytest.raises(ValueError):
        compare_sources([Source("a.csv", data=b"")] * (engine.MAX_FILES + 1))


def test_source_is_the_file_name_only() -> None:
    assert engine.source_name("/home/me/quotes/A.csv") == "A.csv"
    assert engine.source_name(r"C:\Users\me\B.csv") == "B.csv"


# Command line.


def test_cli_writes_utf8_json_to_stdout(tmp_path: Path) -> None:
    (tmp_path / "A.csv").write_bytes(csv("A,Keyboard,2,12.50,USD,3.00,1.00"))
    (tmp_path / "B.csv").write_bytes(csv("Bé,Keyboard,2,15.00,USD,0,1.00"))
    out = io.BytesIO()
    assert main([str(tmp_path / "A.csv"), str(tmp_path / "B.csv")], out=out) == 0
    raw = out.getvalue()
    assert "Bé".encode() in raw
    rep = json.loads(raw.decode("utf-8"))
    assert group(rep, "Keyboard") == {"item": "Keyboard", "ids": ["1:2", "2:2"], "winner": "1:2", "reason": "lowest"}


def test_cli_needs_at_least_one_file(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2


def test_cli_refuses_too_many_files() -> None:
    with pytest.raises(SystemExit) as exc:
        main(["x.csv"] * (engine.MAX_FILES + 1), out=io.BytesIO())
    assert exc.value.code == 2


def test_module_runs_on_the_bundled_examples() -> None:
    files = sorted(str(p) for p in EXAMPLES.glob("*.csv"))
    run = subprocess.run([sys.executable, "-m", "freefall.quotes", *files], capture_output=True, timeout=60, check=True)
    rep = json.loads(run.stdout.decode("utf-8"))
    reasons = {g["item"]: (g["winner"], g["reason"]) for g in rep["groups"]}
    assert reasons == {
        "Keyboard": ("1:2", "lowest"),
        "Mouse": (None, "tie"),
        "Monitor": (None, "mismatch"),
        "Cable": (None, "invalid"),
        "Headset": (None, "invalid"),
    }
    assert run.stderr == b""
