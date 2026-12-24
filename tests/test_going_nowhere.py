"""A model that goes nowhere ends long before its turns do: with the time as the
limit of a typed task there may be 600 of them, and each is a model call."""

import asyncio
from io import BytesIO

import pytest
from PIL import Image, ImageDraw

from freefall.brain import loop
from freefall.brain.loop import DONE_REFUSALS, IDLE_NUDGE, IDLE_TURNS, MAX_REFUSALS, STILL_TURNS
from freefall.types import Frame
from test_brain import DISPLAY, _clicks, _live, _screen_moves_after_each_action

MANY = 60


def run(script, task="tidy the list", moves=False, before=None, **cfg):
    brain, provider, backend, decider = _live(script, max_turns=MANY, early_done_threshold=None, **cfg)
    if moves:
        _screen_moves_after_each_action(brain)
    if before:
        before(brain)
    return asyncio.run(brain.run(task)), provider, backend, decider


@pytest.fixture(autouse=True)
def no_real_waits(monkeypatch):
    """`wait 5000` counts as five seconds without taking them."""
    real = asyncio.sleep
    monkeypatch.setattr("freefall.act.executor.asyncio.sleep", lambda s, *a: real(min(s, 0.001), *a))


def context(provider, turn):
    return provider.calls[turn - 1]["messages"][1].content


def screen(*rects):
    """A page of text as the Windows client sends it: a JPEG, with no word on what changed."""
    im = Image.new("RGB", (1280, 800), "white")
    draw = ImageDraw.Draw(im)
    for n in range(20):
        draw.text((40, 40 + 30 * n), f"Row {n} of the list", fill="black")
    for rect in rects:
        draw.rectangle(rect, fill="black")
    out = BytesIO()
    im.save(out, "JPEG", quality=70)
    return Frame(
        out.getvalue(),
        1280,
        800,
        0.0,
        display=DISPLAY,
        meta={"changed_rect": None, "windows": 1, "meta_received": True},
    )


def caret(n):
    return [(301, 100, 302, 120)] if n % 2 else []


def caret_and_clock(n):
    return [*caret(n), (1200, 780, 1206, 788), (1210, 780, 1210 + n % 7, 788)]


def bar(n):
    return [(600, 300, 600 + n, 308)]


def shows(rects):
    """The screen before turn 1 is rects(0); a changed frame, rects(n), arrives in turn n."""

    def patch(brain):
        def push(n):
            f = screen(*rects(n))
            f.t = brain.clock.now()
            brain.ring.push(f)

        push(0)
        turn = brain._turn

        async def _turn(n):
            out = await turn(n)
            push(n)
            return out

        brain._turn = _turn

    return patch


def test_a_done_refused_three_times_on_the_same_screen_ends_unverified():
    result, provider, _, decider = run('done "tidied"\n')
    assert result.status == "unverified" and len(provider.calls) == DONE_REFUSALS
    assert result.summary == "tidied" and result.error.endswith("no turns left)")  # as when the turns run out
    assert sum("step_done" in c["questions"] for c in decider.calls) == DONE_REFUSALS


def test_a_done_after_actions_that_change_nothing_ends_the_same_way():
    clicks = [f'click {n} 100\ndone "saved"\n' for n in range(100, 100 + MANY)]
    result, provider, _, _ = run(clicks)
    assert result.status == "unverified" and len(provider.calls) == DONE_REFUSALS
    assert "changed nothing on screen (no turns left)" in result.error


def test_a_refused_done_goes_on_while_the_screen_changes():
    script = [f'click {n} 100\ndone "saved"\n' for n in range(100, 105)] + ['say "stuck"\n']
    result, provider, _, _ = run(script, moves=True)
    assert result.status == "asked" and len(provider.calls) == 6


@pytest.mark.parametrize("rects", [caret, caret_and_clock])
def test_a_caret_or_a_clock_does_not_hide_a_refused_done(rects):
    result, provider, _, _ = run('done "tidied"\n', before=shows(rects))
    assert result.status == "unverified" and len(provider.calls) == DONE_REFUSALS


@pytest.mark.parametrize("script", ['note "looking"\n', "wait 100\n", [f"click {n} 9\n" for n in range(MANY)]])
def test_a_caret_does_not_hide_turns_that_do_nothing(script):
    result, provider, _, _ = run(script, before=shows(caret))
    assert result.status == "stuck" and len(provider.calls) <= IDLE_TURNS + 1


def test_a_caret_does_not_hide_alternating_clicks():
    result, provider, _, _ = run(["click 100 100\n", "click 300 300\n"] * 10, before=shows(caret))
    assert result.status == "stuck" and len(provider.calls) == 4


def test_clicks_that_each_tick_a_box_go_on():
    """A small mark is what a click is for, however small beside the screen."""
    script = [f"click {n} 9\n" for n in range(12)] + ['say "ticked"\n']
    ticks = lambda n: [(700, 100 + 30 * i, 708, 108 + 30 * i) for i in range(n)]  # noqa: E731
    result, provider, _, _ = run(script, before=shows(ticks))
    assert result.status == "asked" and len(provider.calls) == 13


def test_the_same_click_with_done_stops_at_the_third_refusal_though_the_screen_changes():
    """Each Add changed the list, so nothing else stopped it: 40 turns, 40 rows added."""
    result, _, backend, _ = run('click 100 100\ndone "added"\n', moves=True)
    assert result.status == "unverified" and _clicks(backend) == DONE_REFUSALS
    assert result.error.endswith("no turns left)")


def test_the_same_click_with_done_in_the_next_turn_stops_there_too():
    result, _, backend, _ = run(["click 100 100\n", 'done "added"\n'] * MANY, moves=True)
    assert result.status == "unverified" and _clicks(backend) == DONE_REFUSALS


def test_done_is_refused_six_times_in_a_run_at_most():
    script = [f'click {n} 100\ndone "added"\n' for n in range(100, 100 + MANY)]
    result, _, backend, _ = run(script, moves=True)
    assert result.status == "unverified" and _clicks(backend) == MAX_REFUSALS


@pytest.mark.parametrize("line", ["wait 100", 'note "looking"', "I will now click the button.", "inspect 10 10 50 50"])
def test_turns_that_do_nothing_end_as_stuck(line):
    result, provider, _, _ = run(line + "\n")
    assert result.status == "stuck" and IDLE_TURNS <= len(provider.calls) <= IDLE_TURNS + 1
    assert not any("Nothing has changed on screen for" in context(provider, n) for n in range(1, IDLE_NUDGE + 1))
    assert "If you are waiting for something, say what" in "".join(
        context(provider, n) for n in range(IDLE_NUDGE + 1, len(provider.calls) + 1)
    )


def test_new_clicks_that_change_nothing_end_as_stuck():
    result, provider, backend, _ = run([f"click {n} 100\n" for n in range(100, 100 + MANY)])
    assert result.status == "stuck" and len(provider.calls) == IDLE_TURNS == _clicks(backend)


def test_clicks_that_alternate_on_a_still_screen_end_after_each_ran_twice():
    result, provider, backend, _ = run(["click 100 100\n", "click 300 300\n"] * 10)
    assert result.status == "stuck" and len(provider.calls) == 4 == _clicks(backend)
    assert "the same actions 2 turns ago: click 100 100" in context(provider, 4)


def test_text_is_not_in_the_words_of_an_alternating_end():
    result, *_ = run(['click 1 1\ntype "hunter2"\n', "click 300 300\n"] * 10)
    assert result.status == "stuck" and "hunter2" not in result.error


def test_clicks_that_alternate_and_change_the_screen_go_on():
    result, _, backend, _ = run(["click 100 100\n", "click 300 300\n"] * 10 + ['say "stuck"\n'], moves=True)
    assert result.status == "asked" and _clicks(backend) == 20


def test_reading_a_long_page_into_notes_goes_on():
    """Each turn writes down something new from a screen that stays the same."""
    result, provider, _, _ = run([f'note "row {n}"\n' for n in range(12)] + ['say "what next?"\n'])
    assert result.status == "asked" and len(provider.calls) == 13
    assert not any("Nothing has changed on screen" in context(provider, n) for n in range(1, 14))


def test_new_notes_without_end_stop_too():
    result, provider, _, _ = run([f'note "thought {n}"\n' for n in range(MANY)])
    assert result.status == "stuck" and len(provider.calls) == STILL_TURNS


WAITS = 30


@pytest.mark.parametrize(
    "first,wait,task",
    [
        ("wait 1000\n", "wait 1000\n", "wait until the download ends, then open it"),
        ("wait 1000\n", "wait 1000\n", "attends la fin du téléchargement"),
        ('say "Waiting for the download"\nwait 1000\n', "wait 1000\n", "download it"),
        ('note "download running"\nwait 1000\n', "wait 1000\n", "download it"),
        ("wait 5000\n", "wait 5000\n", "download it"),
    ],
    ids=["asked for", "asked for in French", "said", "noted", "long"],
)
def test_a_wait_for_something_is_never_cut(first, wait, task):
    result, provider, _, _ = run([first] + [wait] * WAITS + ['say "ready"\n'], task=task)
    assert result.status == "asked" and len(provider.calls) == WAITS + 2


def test_a_done_checked_again_while_waiting_has_the_run_limit_only():
    result, provider, _, _ = run('wait 5000\ndone "downloaded"\n')
    assert result.status == "unverified" and len(provider.calls) == MAX_REFUSALS


def test_a_done_checked_again_while_a_download_moves_is_not_cut():
    script = ['wait 5000\ndone "downloaded"\n'] * (MAX_REFUSALS + 6) + ['say "still loading"\n']
    result, provider, _, _ = run(script, before=shows(bar))
    assert result.status == "asked" and len(provider.calls) == MAX_REFUSALS + 7


def test_a_reason_to_wait_is_closed_by_the_next_action():
    script = ['say "Waiting for the list"\nwait 100\n', "click 100 100\n"] + ["wait 100\n"] * MANY
    result, provider, _, _ = run(script)
    assert result.status == "stuck" and len(provider.calls) == 1 + IDLE_TURNS


def test_a_wait_while_a_progress_bar_moves_is_never_cut():
    result, provider, _, _ = run(["wait 100\n"] * WAITS + ['say "ready"\n'], before=shows(bar))
    assert result.status == "asked" and len(provider.calls) == WAITS + 1


def test_the_request_words_only_spare_waits():
    result, provider, _, _ = run('note "looking"\n', task="wait until it is done")
    assert result.status == "stuck" and len(provider.calls) <= IDLE_TURNS + 1
    assert loop.ASKS_TO_WAIT.search("tidy the list") is None


def test_a_dry_run_whose_screen_never_answers_keeps_its_turns():
    brain, provider, _, _ = _live('note "looking"\n', max_turns=12)
    brain.cfg.dry_run = True
    result = asyncio.run(brain.run("tidy the list"))
    assert result.status == "max_turns" and len(provider.calls) == 12
