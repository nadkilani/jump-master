"""LIVE_TIDY_LINES: small slips in how the Live model writes a step are read
as the step they plainly are. Every form here was seen in the scorecard runs,
where the line was refused and the model sent it again a second later."""

from __future__ import annotations

import asyncio
import time

import pytest

from freefall.commands import parse_line
from freefall.live import resolve
from freefall.live.agent import _type_on_one_line, tidy_line
from tests.test_live_screen_list import CANCEL, SEND, TO, agent, number


@pytest.mark.parametrize(
    "line, steps",
    [
        ('click #1"', ["click #1"]),
        ("click #1}", ["click #1"]),
        ('click #1\\"', ["click #1"]),
        # gemini-live-1 wrote these too; each was refused, and once the model
        # did not send it again and the dictation was never typed.
        ("click #1;", ["click #1"]),
        ("click #1&nbsp;", ["click #1"]),
        ("click #1 &nbsp;", ["click #1"]),
        ("click #1\u201d", ["click #1"]),
        ("click #1 .", ["click #1"]),
        ("click #1`", ["click #1"]),
        ('click #1, type "hello world"', ["click #1", 'type "hello world"']),
        ('click #1,type "hello world"', ["click #1", 'type "hello world"']),
        ('wait @"France" 10,click @"France"', ['wait @"France" 10', 'click @"France"']),
        ('wait @"France" 10,', ['wait @"France" 10']),
        ("ctrl+s", ["press ctrl+s"]),
        ("Ctrl + Shift+S", ["press Ctrl+Shift+S"]),
        ('click #1\x08thought\n "Undo"\n#3 button "Save"\n\nLet\'s execute this.', ["click #1"]),
        ("press ctrl+a, press ctrl+c", ["press ctrl+a", "press ctrl+c"]),
    ],
)
def test_a_slip_is_read_as_the_step_it_is(line, steps):
    assert tidy_line(line) == steps


@pytest.mark.parametrize(
    "line",
    [
        "click #12",
        "click 100 200",
        "press ctrl+a",
        'click @"Send"',
        'type "a, click b"',
        'type "line one\nline two"',
        'type "#5"',
        'type #3 "x, press return"',
        'type "He said \\"hi\\", click it"',
        'click #1, "Dear team, the meeting"',
        'click #1"Export as PDF"',
        'wait @"OK" 30',
        "",
    ],
)
def test_a_line_with_no_slip_and_text_between_quotes_are_left_alone(line):
    assert tidy_line(line) == [line]


def listed(elements):
    """An agent that has sent the list of `elements`, with the act mock."""
    a, _, act = agent(elements)
    asyncio.run(a.refresh_list())
    return a, act


def acted(act):
    return [c.args[0][0] for c in act.await_args_list]


def test_it_is_on_by_default():
    assert resolve.LIVE_TIDY_LINES is True


def test_a_stray_quote_after_the_number_still_clicks():
    a, act = listed([SEND, CANCEL])
    n = number(a, "Send")
    result = asyncio.run(a.tool_act([f'click #{n}"']))
    assert result["ok"] is True
    assert acted(act) == ["click 940 632"]


def test_two_steps_on_one_line_both_run_in_order():
    a, act = listed([SEND, TO])
    n = number(a, "To")
    result = asyncio.run(a.tool_act([f'click #{n}, type "hello world"']))
    assert result["ok"] is True
    assert acted(act) == ["click 80 72", 'type "hello world"']


def test_the_elements_own_name_after_its_number_is_dropped():
    a, act = listed([SEND, CANCEL])
    n = number(a, "Send")
    result = asyncio.run(a.tool_act([f'click #{n}"send""']))
    assert result["ok"] is True
    assert acted(act) == ["click 940 632"]


def test_other_text_after_the_number_is_still_refused_and_nothing_runs():
    a, act = listed([SEND, TO])
    n = number(a, "To")
    result = asyncio.run(a.tool_act([f'click #{n}"Dear team"']))
    assert result["ok"] is False and "bad line" in result["error"]
    assert act.await_count == 0


def test_a_bare_shortcut_is_pressed():
    a, act = listed([SEND])
    result = asyncio.run(a.tool_act(["ctrl+s"]))
    assert result["ok"] is True
    assert acted(act) == ["press ctrl+s"]


def test_the_switch_turns_it_off(monkeypatch):
    monkeypatch.setattr(resolve, "LIVE_TIDY_LINES", False)
    a, act = listed([SEND])
    n = number(a, "Send")
    result = asyncio.run(a.tool_act([f'click #{n}"']))
    assert result["ok"] is False and act.await_count == 0


def test_a_long_run_of_spaces_after_a_number_is_read_at_once():
    # The model's line is read on the event loop. With two patterns that both
    # took spaces, "click #1", 20,000 spaces and a letter took 6 to 7 s here.
    import time

    t0 = time.perf_counter()
    tidy_line("click #1" + " " * 20000 + "x")
    assert time.perf_counter() - t0 < 1.0
    assert tidy_line("click #1" + " " * 20000 + ";") == ["click #1"]


@pytest.mark.parametrize("lines", [['type "eggs\nmilk\r\nflour"'], 'type "eggs\nmilk\nflour"'], ids=["list", "text"])
def test_text_with_real_line_breaks_is_typed_as_one_line_break_each(lines):
    """It was refused as "not a command", so a dictated list was never typed."""
    a, act = listed([TO])
    assert asyncio.run(a.tool_act(lines))["ok"]
    assert acted(act) == ['type "eggs\\nmilk\\nflour"']


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
@pytest.mark.parametrize(
    "written,typed",
    [
        ("one \\", "one \\"),  # a shell line that goes on
        ("one \\\\", "one \\"),  # the same, already escaped
        ("one \\\\\\", "one \\\\"),
        ("one", "one"),
    ],
)
def test_a_backslash_before_a_real_line_break_is_typed_with_the_break(written, typed, newline):
    a, act = listed([TO])
    assert asyncio.run(a.tool_act([f'type "{written}{newline}two"']))["ok"]
    (line,) = acted(act)
    assert parse_line(line).args["text"] == f"{typed}\ntwo"


def test_a_long_run_of_backslashes_is_read_at_once():
    t0 = time.perf_counter()
    _type_on_one_line('type "' + "\\" * 50000 + 'x"')
    assert time.perf_counter() - t0 < 1.0


def test_several_steps_in_one_item_are_never_typed_as_text():
    steps = 'type "a"\npress enter\ntype "b"'
    a, act = listed([TO])
    asyncio.run(a.tool_act([steps]))
    assert acted(act) == ['type "a"']  # the first step, as before
    a, act = listed([TO])
    assert asyncio.run(a.tool_act(steps))["ok"]
    assert acted(act) == ['type "a"', "press enter", 'type "b"']
