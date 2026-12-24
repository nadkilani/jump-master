"""The table of a file: the model copies, and the adding up is done here. pc/freefall_pc/features/view_table.py, pc/features/FileTable.cs."""
import asyncio
import json
from decimal import Decimal

import pytest

from freefall_pc import own_file
from freefall_pc.features import view_table
from freefall_pc.features.view_table import number, numbers_of, sums_of, table_of

from harness import script_client
from test_view_files import KEY, calls, model, posix

HEAD = {"columns": ["Date", "What", "Amount"], "decimal": ".", "totals": {"Amount": "$1,222.40"}, "others": 1}
ROWS = [["03/02/2026", "Coffee beans", "$18.40"], ["03/05/2026", "Refund", "($7.00)"], ["03/06/2026", "Rent", "$1,211.00"]]


def reply(head=HEAD, rows=ROWS):
    return "\n".join(json.dumps(x) for x in [head, *rows])


def ask(bridge, tmp_path, answer, file):
    client = script_client(tmp_path, """
from io import BytesIO
from PIL import Image
if int((sys.argv[3:] or ["1"])[0]) > 2:
    sys.exit(3)
buf = BytesIO()
Image.new("RGB", (90, 120), "white").save(buf, "JPEG")
sys.stdout.buffer.write(buf.getvalue())
""")
    w = bridge.start(client=client, features=[model(tmp_path, [answer])], vendor="openai", model="gpt-4.1-mini", key=KEY, task="Make a table",
                     file_table={"ask": "Put this in Excel", "file": str(tmp_path / file)})
    w.finish()
    (said,) = [e for e in w.events if e["kind"] == "file_table"]
    assert w.kinds()[-1] == "stopped"
    return said


@posix
def test_the_pages_become_a_table_whose_amounts_are_added_up(bridge, tmp_path):
    said = ask(bridge, tmp_path, "```json\n" + reply() + "\n```", "statement.pdf")
    assert said["columns"] == HEAD["columns"] and said["rows"] == ROWS and said["values"][1] == ["", "", "-$7.00"] and said["values"][2][2] == "$1211.00"
    assert said["sums"] == [{"column": "Amount", "sum": "1,222.40", "said": "1,222.40", "agrees": True}]
    assert said["pages"] == 2 and said["others"] == 1 and said["units"] == ["", "", ""] and said["texts"] == said["unchecked"] == [] and not said["cut"] and said["left"] == 0 and said["check"] == []
    (call,) = calls(tmp_path)
    assert len(call["sizes"]) == 2 and "statement.pdf" not in json.dumps(call)


@posix
def test_a_value_a_word_file_does_not_have_is_marked(bridge, tmp_path):
    from test_word_text import docx, p
    docx(tmp_path / "prices.docx", p("Tea | 3.50") + p("Rent | 1\u00a0250.00") + p("Oat cake, large | 14.50") + p("Refund | -7.00"))
    said = ask(bridge, tmp_path, reply({"columns": ["What", "Price"]}, [["Tea", "3.50"], ["Oat cake large", "4.50"], ["Refund", "7.00"], ["Refund", "-7.00"], ["Cake", "3.50"], ["ake", ""], ["Rent", "1 250.00"]]), "prices.docx")
    assert said["check"] == [[1, 1], [2, 1], [5, 0]] and said["sums"] == [] and said["pages"] == 0


@posix
@pytest.mark.parametrize("answer, problem", [('{"columns": []}', view_table.NOTHING), ("I cannot see a table.", view_table.UNREADABLE), (reply(rows=[["a"]]), view_table.UNREADABLE), (reply(rows=[]), view_table.NOTHING), (json.dumps(HEAD) + "\n[1, 2", view_table.UNREADABLE)])
def test_what_went_wrong_is_said(bridge, tmp_path, answer, problem):
    assert ask(bridge, tmp_path, answer, "a.pdf")["problem"] == problem


def added(columns, rows, totals, mark="."):
    return sums_of(columns, rows, numbers_of(columns, rows, mark)[0], totals, mark)


def test_a_missing_row_shows_in_the_sum():
    (one,), _ = added(HEAD["columns"], ROWS[:2], HEAD["totals"])
    assert one == {"column": "Amount", "sum": "11.40", "said": "1,222.40", "agrees": False}
    assert added(["A", "A"], [["1", "2"]], {"A": "1"}) == added(["A"], [["1"]], {"B": "1"}) == added(["A"], [["1"]], ["A"]) == ([], [])
    assert added(["A"], [["10"], ["-"], ["2.5"]], {"A": "12.5"})[0][0]["agrees"]


@pytest.mark.parametrize("rows, total", [([["$18.40"], ["about 5"]], "$23.40"), ([["$10.00"], ["€20.00"]], "$30.00"), ([["45.00 CR"]], "45.00"), ([["1.00"]], "one")])
def test_a_total_that_cannot_be_compared_is_named_and_nothing_is_claimed(rows, total):
    assert added(["A"], rows, {"A": total}) == ([], ["A"])


def test_a_total_of_debits_is_written_without_the_sign():
    (one,), _ = added(["A"], [["-20.00"], ["-5.00"]], {"A": "25.00"})
    assert one["agrees"] and one["sum"] == one["said"] == "25.00"
    assert not added(["A"], [["-20.00"], ["5.00"]], {"A": "15.00"})[0][0]["agrees"]


@pytest.mark.parametrize("text, mark, value, plain", [
    ("1.234,50", ",", "1234.50", "1234.50"), ("+2.500,00", ",", "2500", "2500.00"), ("12,50 €", ",", "12.5", "€12.50"), ("1 234,5", ",", "1234.5", "1234.5"), ("(1,200)", ".", "-1200", "-1200"),
    ("45.00-", ".", "-45", "-45.00"), ("−3", ".", "-3", "-3"), ("- $5.00", ".", "-5", "-$5.00"), ("$-5.00", ".", "-5", "-$5.00"), ("CHF 1'200.50", ".", "1200.5", "1200.50"), ("USD 12.50", ".", "12.5", "12.50"),
    ("0,5", ",", "0.5", "0.5"), ("$1,204.50", ".", "1204.5", "$1204.50"), ("1,859", ",", "1.859", "1.859"), ("25,-", ",", "25", "25"), ("1,23,456.00", ".", "123456", "123456.00"), ("₹ 500", ".", "500", "500"), ("18", ",", "18", "18")])
def test_numbers_of_several_countries(text, mark, value, plain):
    got = number(text, mark)
    assert (got.value, got.plain) == (Decimal(value), plain)


@pytest.mark.parametrize("text, mark", [("(3)", "."), ("007", "."), ("10.10.2026", ","), ("12,34", "."), ("12 kg", "."), ("", "."), ("--5", "."), ("(5", "."), ("$5€", "."), ("1.5", ","), ("1234567890123456", "."), ("5%", "."), ("45.00 CR", "."), ("1:30", ".")])
def test_what_is_no_plain_number_stays_as_it_is(text, mark):
    assert number(text, mark) is None


def test_ids_stay_and_amounts_left_as_text_are_counted():
    rows = [["612 345 678", "1 200,50", "USD 5,00", "CHF 5"], ["732 829 320", "3 400", "USD 6,00", "EUR 5"], ["", "12 kg", "", ""]]
    got, units, texts = numbers_of(["Id", "Sum", "Paid", "Mixed"], rows, ",")
    assert [[n.plain if n else "" for n in r] for r in got] == [["", "1200.50", "5.00", ""], ["", "3400", "6.00", ""], ["", "", "", ""]]
    assert units == ["", "", "USD", ""] and texts == [{"column": "Sum", "count": 1}, {"column": "Mixed", "count": 2}]


def told(cells, mark="."):
    got, _, texts = numbers_of(["A"], [[c] for c in cells], mark)
    return [n[0].plain if n[0] else "" for n in got], [t["count"] for t in texts]


def test_amounts_that_excel_leaves_out_of_a_sum_are_never_left_out_quietly():
    assert told(["1 250", "980", "2 400"]) == (["", "980", ""], [2])
    assert told(["1.00", "2.00 CR", "3.00 CR"]) == (["1.00", "", ""], [2])
    assert told(["1.250", "980"]) == (["", "980"], [1]), "a thousand, or one and a quarter"
    assert told(["1.250", "0.5"]) == (["1.250", "0.5"], [])
    assert told(["+4512345678", "612 345 678"]) == (["", ""], []), "telephone numbers"


def test_an_answer_that_was_cut_keeps_its_whole_rows():
    assert table_of(reply() + '\n["03/07/2026", "Tax') == (HEAD, ROWS, 1)
    whole = json.dumps({"columns": ["A"], "rows": [["1"], ["2"]]})
    assert table_of("Here: " + whole)[1:] == ([["1"], ["2"]], 0)
    head, rows, _ = table_of(whole[:-6])
    assert head["columns"] == ["A"] and rows == [["1"]]
    head, rows, _ = table_of(json.dumps({"columns": ["A"], "rows": [["1"], ["2"]]}, indent=2)[:-4])
    assert rows == [["1"], ["2"]]
    assert table_of(json.dumps(HEAD) + "\n" + json.dumps(ROWS))[1] == ROWS
    assert table_of(json.dumps(HEAD) + "\n" + json.dumps(ROWS)[:-1])[1] == ROWS
    assert table_of("[1] no table") is None


def test_rows_that_are_not_right_are_put_right_or_counted():
    head = '{"columns": ["What", "Price"]}\n'
    assert table_of(head + '["15" monitor", "200"]\n["Desk", "200",]\n["a\nb", "1"]\n["Lamp", "3"')[1:] == ([['15" monitor', "200"], ["Desk", "200"], ["a\nb", "1"]], 1)
    assert table_of(head + '["Desk", "200"], ["15" x", y], ["Lamp", "3"]')[1:] == ([["Desk", "200"], ["Lamp", "3"]], 1), "rows on one line"
    assert table_of(head + '["Desk", "200"]\n{"columns": ["Other"]}\n["x", "y"]')[1] == [["Desk", "200"]], "another table is not part of this one"


@posix
def test_rows_as_objects_and_rows_that_do_not_fit(bridge, tmp_path):
    said = ask(bridge, tmp_path, json.dumps({"columns": ["What", "Price"]}) + '\n{"What": "Desk", "Price": "200"}\n{"Price": "5"}\n["only one"]\n{"x": 1}\n["a", b]', "a.pdf")
    assert said["rows"] == [["Desk", "200"], ["", "5"]] and said["left"] == 3


def test_what_came_before_the_time_was_up_is_kept():
    class Slow:
        def __init__(self, *parts):
            self.parts = parts

        async def stream(self, messages, images, max_tokens):
            for part in self.parts:
                yield part
            await asyncio.sleep(30)

    assert asyncio.run(own_file.answer(Slow("a", "b"), "", "", [], 9, 0.05, partly=True)) == ("ab", True)
    for model_, partly in [(Slow(), True), (Slow("a"), False)]:
        with pytest.raises(asyncio.TimeoutError):
            asyncio.run(own_file.answer(model_, "", "", [], 9, 0.05, partly=partly))


@pytest.mark.parametrize("value, req", [({"ask": "x", "file": "a.pdf"}, {}), ({"ask": "", "file": "/a.pdf"}, {}), ({"ask": "x"}, {}), ({"ask": "x", "file": "/a.txt"}, {}), ({"ask": "x", "file": "/a.pdf"}, {"app": "notepad"}), ({"ask": "x", "file": "/a.pdf"}, {"vendor": "fake"})])
def test_a_request_that_does_not_fit_is_refused(value, req):
    with pytest.raises(ValueError):
        view_table.check(value, {"vendor": "openai", **req})
