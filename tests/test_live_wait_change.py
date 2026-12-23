"""`wait change 30` in a Live act: the act waits until the screen list differs
from the one the model last read, then returns the lines that changed, and the
model decides what to do with them.

Asked to "click whatever new button shows up next", gemini-live-1 never
clicked in 10 of 10 tries: `wait @"OK"` needs a name, and the model only gets a
turn when the user speaks. With this line it clicked in 10 of 10, a median of
0.31 s after the button appeared (the reaction cells of the Live scorecard).

The wait reads the accessibility elements only, is never sent to the client,
and stops at once when the user talks over it, as `wait @"target"` does."""

import asyncio
import time

from unittest.mock import AsyncMock

import pytest

from freefall.elements import ElementStore
from freefall.live import agent as live_agent
from freefall.live import resolve
from freefall.live.agent import (
    ACT_CHANGED,
    ACT_REPEATED_WATCH,
    ACT_WATCH_ON,
    BARGED_IN,
    NUDGE_CHANGE,
    WAIT_FOR_LINE,
    WaitFor,
    live_prompt,
    wait_for_line,
)
from freefall.live.base import LiveEvent
from freefall.types import Frame
from test_live_wait_for import CANCEL, NAME, OK, _barge_agent, _jpeg, agent, el, sent


@pytest.fixture(autouse=True)
def quick_polls(monkeypatch):
    monkeypatch.setattr(live_agent, "WAIT_FOR_POLL_S", 0.02)


RETRY = el("button", "Retry", 300, 400)  # centre 340 412


def listed(a):
    """The agent has sent its first screen list, as it has before any act."""
    asyncio.run(a.refresh_list(force=True))
    return a


# --------------------------------------------------------------- the line


def test_the_line_is_read():
    assert wait_for_line("wait change 30") == WaitFor(None, None, 30.0, change=True)
    assert wait_for_line("wait change") == WaitFor(None, None, live_agent.WAIT_FOR_DEFAULT_S, change=True)
    assert wait_for_line("Wait for a change 5s") == WaitFor(None, None, 5.0, change=True)
    assert wait_for_line("wait changes 900").seconds == live_agent.WAIT_FOR_MAX_S
    assert "bad line" in wait_for_line("wait change soon")
    # A target named Change is still a target, and a set time is still a set time.
    assert wait_for_line('wait @"Change" 30') == WaitFor("Change", None, 30.0)
    assert wait_for_line("wait 300") is None


# --------------------------------------------------------------- the wait


def test_a_new_element_ends_the_wait_and_the_result_names_it_by_number():
    a, _calls, act = agent([NAME, CANCEL], appear_after=6, appear=[RETRY])
    listed(a)
    out = asyncio.run(a.tool_act(["wait change 5"]))
    assert out["ok"] is True, out
    assert out["screen_changes"] == '+ #3 button "Retry"'
    assert out["note"] == ACT_CHANGED
    assert out["done"][0].startswith("wait change 5 (ok: changed after ")
    assert act.await_count == 0  # the wait line never goes to the client
    # The number it was given can be clicked at once.
    asyncio.run(a.tool_act(["click #3"]))
    assert sent(act) == ["click 340 412"]


def test_a_value_that_changes_ends_the_wait():
    status = el("text", "Status", 40, 100, value="Copying files...")
    elements = [status, OK]
    a, _calls, _act = agent(elements)
    listed(a)

    async def run():
        task = asyncio.create_task(a.tool_act(["wait change 5"]))
        await asyncio.sleep(0.05)
        status["value"] = "Ready"
        return await task

    out = asyncio.run(run())
    assert out["ok"] is True and out["screen_changes"].startswith("~ #1 ") and "Ready" in out["screen_changes"]


def test_an_element_that_goes_away_ends_the_wait():
    elements = [NAME, OK]
    a, _calls, _act = agent(elements)
    listed(a)

    async def run():
        task = asyncio.create_task(a.tool_act(["wait change 5"]))
        await asyncio.sleep(0.05)
        elements.remove(OK)
        return await task

    assert asyncio.run(run())["screen_changes"] == "- #2"


def test_a_change_since_the_list_the_model_last_read_returns_at_once():
    elements = [NAME]
    a, _calls, _act = agent(elements)
    listed(a)
    elements.append(OK)  # after the list went out, before the wait begins
    t0 = time.perf_counter()
    out = asyncio.run(a.tool_act(["wait change 30"]))
    assert out["screen_changes"] == '+ #2 button "OK"' and time.perf_counter() - t0 < 0.5


def test_the_wait_wakes_on_a_new_frame_before_the_poll_is_due(monkeypatch):
    monkeypatch.setattr(live_agent, "WAIT_FOR_POLL_S", 5.0)
    elements = [NAME]
    a, _calls, _act = agent(elements)
    listed(a)

    async def run():
        task = asyncio.create_task(a.tool_act(["wait change 10"]))
        await asyncio.sleep(0.05)
        elements.append(OK)
        a.s.ring.push(Frame(_jpeg(1280, 831)[:-4] + b"\x00\x00\xff\xd9", 1280, 831, a.s.clock.now(), changed=True))
        t0 = time.perf_counter()
        out = await task
        return out, time.perf_counter() - t0

    out, took = asyncio.run(run())
    assert out["ok"] is True and took < 1.0


def test_nothing_changing_stops_the_act_and_nothing_after_it_runs():
    a, _calls, act = agent([NAME, OK])
    listed(a)
    out = asyncio.run(a.tool_act(["wait change 0.2", 'click @"OK"']))
    assert out["ok"] is False
    assert out["error"] == "nothing on screen changed in 0.2 s; nothing after the wait ran"
    assert act.await_count == 0


def test_after_a_click_the_wait_starts_from_the_screen_the_click_left():
    # `click #2`, `wait change`: what the click itself did (the button is
    # gone) is not the change waited for; the next button is.
    elements = [NAME, OK]
    a, _calls, act = agent(elements)
    listed(a)

    def clicked(lines):
        if OK in elements:
            elements.remove(OK)
        return [f"{lines[0]} (ok)"]

    act.side_effect = clicked

    async def run():
        task = asyncio.create_task(a.tool_act(["click #2", "wait change 5"]))
        await asyncio.sleep(0.5)
        assert not task.done(), "the click's own effect ended the wait"
        elements.append(RETRY)
        return await task

    out = asyncio.run(run())
    assert out["ok"] is True and '+ #3 button "Retry"' in out["screen_changes"]


class Client:
    """A client that pushes a table with each frame and has gone idle: the
    next frame is far off, unless a question finds its last table out of date
    (clients/core session.rs, `AxQuery`)."""

    def __init__(self, a, calls, elements):
        self.a, self.elements, self.calls = a, elements, calls
        self.store = a.resolver.elements = ElementStore()
        self.pushed = None
        ask = a.resolver.ax_query

        async def ax_query():
            answer = await ask()
            if self.elements != self.pushed:
                asyncio.get_running_loop().call_later(0.01, self.push)
            return answer

        a.resolver.ax_query = ax_query
        self.push()

    def push(self):
        self.pushed = [dict(e) for e in self.elements]
        seq = self.a.s.ring.push(Frame(_jpeg(), 1280, 831, self.a.s.clock.now(), changed=False)).seq
        numbered = [dict(e, n=i + 1) for i, e in enumerate(self.pushed)]
        self.store.receive(dict(table=f"t{seq}", frame_seq=seq, frame=[1280, 831], elements=numbered))


@pytest.mark.parametrize("line", ["wait change 1", 'wait @"Retry" 1'])
def test_an_idle_client_is_asked_to_look_while_an_act_waits(line):
    # An idle client pushes a table every 1 to 1.5 s, and the wait only read
    # those: the change was told 0.6 to 0.8 s late on average.
    elements = [NAME]
    a, calls, _act = agent(elements)

    async def run():
        Client(a, calls, elements)
        await a.refresh_list(force=True)
        assert not calls, "outside a wait the pushed table is enough"
        asyncio.get_running_loop().call_later(0.1, elements.append, RETRY)
        out = await a.tool_act([line])
        asked = len(calls)
        await asyncio.sleep(0.1)
        assert len(calls) == asked, "nobody waits any more"
        return out

    out = asyncio.run(run())
    assert out["ok"] is True, out
    assert float(out["done"][0].split("after ")[1].split()[0]) <= 0.5


def test_a_client_that_keeps_pushing_is_not_asked_as_well(monkeypatch):
    monkeypatch.setattr(live_agent, "WAIT_FOR_POLL_S", 0.2)
    elements = [NAME]
    a, calls, _act = agent(elements)

    async def run():
        client = Client(a, calls, elements)
        await a.refresh_list(force=True)
        task = asyncio.create_task(a.tool_act(["wait change 0.8"]))
        while not task.done():
            client.push()
            await asyncio.sleep(0.05)
        return await task

    assert asyncio.run(run())["ok"] is False
    assert not calls


def test_a_page_that_is_slow_to_read_is_read_less_often():
    elements = [NAME]
    a, calls, _act = agent(elements)

    async def run():
        Client(a, calls, elements)
        look = a.resolver.ax_query

        async def slow():
            await asyncio.sleep(0.1)
            return await look()

        a.resolver.ax_query = slow
        await a.refresh_list(force=True)
        await a.tool_act(["wait change 1.2"])

    asyncio.run(run())
    assert 1 <= len(calls) <= 3  # 0.1 s of reading, 0.4 s of rest


def test_talking_over_the_wait_ends_the_act_at_once():
    a, _, act = _barge_agent()

    async def run():
        await a._on_event(LiveEvent("tool_call", call_id="c1", name="act", args={"lines": ["wait change 30"]}))
        await asyncio.sleep(0.1)
        assert a.tasks, "still waiting"
        await a._on_event(LiveEvent("activity", active=True))
        while a.tasks:
            await asyncio.sleep(0.005)

    asyncio.run(run())
    assert a._reply.await_args.args[1] == {"ok": False, "error": BARGED_IN}
    assert act.await_count == 0


# --------------------------------------------------------------- repeats and watching on


def test_the_same_click_after_each_change_is_a_new_click():
    # "Click each new button": the same number comes back when a button of
    # the same name does, and the act that clicks it reads the same each time.
    elements = [NAME]
    a, _calls, act = agent(elements)
    listed(a)

    def clicked(lines):
        if RETRY in elements:
            elements.remove(RETRY)
        return [f"{lines[0]} (ok)"]

    act.side_effect = clicked

    async def run():
        elements.append(RETRY)
        first = await a.tool_act(["wait change 5"])
        task = asyncio.create_task(a.tool_act(["click #2", "wait change 5"]))
        await asyncio.sleep(0.5)
        elements.append(RETRY)
        second = await task
        task = asyncio.create_task(a.tool_act(["click #2", "wait change 5"]))
        await asyncio.sleep(0.5)
        elements.append(RETRY)
        return first, second, await task

    first, second, third = asyncio.run(run())
    assert first["ok"] and second["ok"] and third["ok"] and "repeated" not in third
    assert sent(act) == ["click 340 412", "click 340 412"]


def test_a_click_sent_again_with_a_wait_after_it_is_not_run_twice():
    # Seen on the real service: after `click #4` ran, the model sent
    # `click #4`, `wait change 30` and the button was clicked twice.
    elements = [NAME]
    a, _calls, act = agent(elements)
    listed(a)

    async def run():
        elements.append(RETRY)
        await a.tool_act(["wait change 5"])
        first = await a.tool_act(["click #2"])
        return first, await a.tool_act(["click #2", "wait change 5"])

    first, second = asyncio.run(run())
    assert first["ok"] is True and second.get("repeated") is True
    assert second["note"].endswith(ACT_REPEATED_WATCH)
    assert sent(act) == ["click 340 412"]


def test_an_act_that_answers_a_change_without_watching_on_is_told_how_to():
    elements = [NAME]
    a, _calls, _act = agent(elements)
    listed(a)

    async def run():
        plain = await a.tool_act(['click @"Name"'])
        await a._on_event(LiveEvent("transcript_in", text="click each new button", final=True))
        elements.append(RETRY)
        await a.tool_act(["wait change 5"])
        answered = await a.tool_act(["click #2"])
        await a._on_event(LiveEvent("transcript_in", text="thanks, now the name field", final=True))
        return plain, answered, await a.tool_act(['click @"Name"'])

    plain, answered, later = asyncio.run(run())
    assert not plain["note"].endswith(ACT_WATCH_ON)
    assert answered["note"].endswith(ACT_WATCH_ON)
    assert not later["note"].endswith(ACT_WATCH_ON)  # a new request: nothing is being watched


def test_words_about_a_change_with_no_call_get_one_note():
    elements = [NAME]
    a, _calls, _act = agent(elements)
    listed(a)
    a.backend.send_text = AsyncMock()

    async def run():
        elements.append(RETRY)
        await a._on_event(LiveEvent("tool_call", call_id="c1", name="act", args={"lines": ["wait change 5"]}))
        while a.tasks:
            await asyncio.sleep(0.005)
        # The service ends the turn of the tool call, and the model's words
        # come as a turn of their own.
        await a._on_event(LiveEvent("turn_complete"))
        silent = a.backend.send_text.await_count
        await a._on_event(LiveEvent("transcript_out", text="A Retry button just popped up."))
        await a._on_event(LiveEvent("turn_complete"))
        first = a.backend.send_text.await_count
        await a._on_event(LiveEvent("transcript_out", text="Still there."))
        await a._on_event(LiveEvent("turn_complete"))
        return silent, first, a.backend.send_text.await_count

    assert asyncio.run(run()) == (0, 1, 1)
    a.backend.send_text.assert_awaited_once_with(NUDGE_CHANGE)


def test_a_call_after_the_change_means_no_note():
    elements = [NAME]
    a, _calls, _act = agent(elements)
    listed(a)
    a.backend.send_text = AsyncMock()

    async def run():
        elements.append(RETRY)
        await a._on_event(LiveEvent("tool_call", call_id="c1", name="act", args={"lines": ["wait change 5"]}))
        while a.tasks:
            await asyncio.sleep(0.005)
        await a._on_event(LiveEvent("tool_call", call_id="c2", name="act", args={"lines": ["click #2"]}))
        while a.tasks:
            await asyncio.sleep(0.005)
        await a._on_event(LiveEvent("turn_complete"))
        await a._on_event(LiveEvent("transcript_out", text="Clicked Retry."))
        await a._on_event(LiveEvent("turn_complete"))

    asyncio.run(run())
    assert a.backend.send_text.await_count == 0


# --------------------------------------------------------------- the prompt


def test_the_prompt_says_how_to_wait_for_a_change_only_with_the_wait_lines(monkeypatch):
    monkeypatch.setattr(resolve, "LIVE_WAIT_FOR", True)
    for platform in ("windows", "macos"):
        assert "wait change 30" in live_prompt(platform) and "wait change 30" in WAIT_FOR_LINE
        assert "wait change" not in live_prompt(platform, wait_for=False)
