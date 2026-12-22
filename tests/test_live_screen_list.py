"""Live sends the model a numbered list of what is on screen as context that
starts no turn, and resolves `click #12` (and every other form the Live
models were seen to write) from it without a lookup or a model call.

Measured with the real Live models: a short text list puts the first tool
call at about 0.3 s, and the models wrote #4, @4, @"Send", "Send" with no @,
@"#114", @#114, #"4", @"114", @"button 'Send'", @930,633 and @t4."""

import asyncio
import json
from contextlib import contextmanager
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from PIL import Image

from freefall.capture.ring import FrameRing
from freefall.clock import SessionClock
from freefall.config import Config
from freefall.elements import ElementStore
from freefall.live.agent import LiveAgent, _scroll_words, live_prompt
from freefall.live.base import LiveEvent
from freefall.live.fake import FakeLiveBackend
from freefall.live.resolve import LIST_HEADER, LIST_MAX_CHARS, LIST_MAX_LINES, Resolver, ScreenList
from freefall.types import Frame


def el(role, title, x, y, w=80, h=24, **more):
    return dict(role=role, title=title, x=x, y=y, w=w, h=h, **more)


SEND = el("button", "Send", 900, 620)  # centre 940 632
CANCEL = el("button", "Cancel", 800, 620)  # centre 840 632
TO = el("field", "To", 40, 60, value="jev@example.com")  # centre 80 72
BODY = el("document", "Message body", 40, 140, 600, 400)  # one line: a place to click into and type


def _jpeg(w=1280, h=831):
    buf = BytesIO()
    Image.new("RGB", (w, h), "black").save(buf, "JPEG")
    return buf.getvalue()


def agent(elements, *, store=None):
    """A Live agent on the fake backend whose client answers ax.query with
    `elements` (a list the test may change), counting the queries."""
    calls = []

    async def ax_query():
        calls.append(1)
        return [dict(e) for e in elements]

    act = AsyncMock(side_effect=lambda lines: [f"{lines[0]} (ok)"])

    @contextmanager
    def live_turn():
        yield True

    ring = FrameRing()
    clock = SessionClock()
    ring.push(Frame(_jpeg(), 1280, 831, clock.now()))
    session = SimpleNamespace(
        ring=ring, clock=clock, live_act=act, live_turn=live_turn, emit=AsyncMock(), frames_held=None
    )
    resolver = Resolver(ax_query, None, ring.newest, elements=store, ring=ring)
    a = LiveAgent(session, FakeLiveBackend(), resolver, None)
    return a, calls, act


def number(a, title):
    """The list number the agent gave the element named `title`."""
    return next(n for (role, name, _), n in a.resolver.screen.numbers.items() if name == title)


# ------------------------------------------------------------------ the list


def test_text_and_values_are_listed_long_enough_to_read_and_a_cut_is_marked():
    # The model reads the screen from the list alone while the picture stays
    # with the client: a note cut at 60 characters lost its third sentence.
    note = "Note: Lisbon Q2 should be 4200. Porto Q3 should be 3150. Faro Q1 should be 980."
    text, _entries = ScreenList().build(
        [
            el("text", note, 10, 10),
            el("field", "Body", 10, 60, value="y" * 300),
            el("button", "b" * 90, 10, 110),
        ]
    )
    assert text.splitlines()[1:] == [
        f'#1 text "{note}"',
        '#2 field "Body" = "' + "y" * 240 + '\u2026"',
        '#3 button "' + "b" * 60 + '"',  # the name of a control is cut as before
    ]


def test_the_list_is_numbered_plain_and_has_no_coordinates():
    text, entries = ScreenList().build(
        [
            SEND,
            el("button", "Archive", 10, 10, enabled=False),
            el("menuitem", "Save as draft", 300, 300, layer="menu"),
            TO,
            BODY,
            el("link", "x" * 90, 10, 700),
        ]
    )
    lines = text.splitlines()
    assert lines[0] == LIST_HEADER == "[Screen list] What is on screen now:"
    assert lines[1:] == [
        '#1 button "Send"',
        '#2 button "Archive" (disabled)',
        '#3 menuitem "Save as draft" (in open menu)',
        '#4 field "To" = "jev@example.com"',
        '#5 document "Message body"',
        '#6 link "' + "x" * 60 + '"',
    ]
    assert "@" not in text.replace("jev@example.com", "") and "940" not in text
    assert sorted(entries) == [1, 2, 3, 4, 5, 6]


def test_the_list_is_capped_in_lines_and_characters():
    many = [el("button", f"Button number {i} " + "y" * 40, 10 + i, 10 + 30 * (i % 25)) for i in range(400)]
    text, entries = ScreenList().build(many)
    assert len(text) <= LIST_MAX_CHARS and len(text.splitlines()) - 1 <= LIST_MAX_LINES
    assert len(entries) == len(text.splitlines()) - 1
    short = [el("button", f"B{i}", 10, 10 + i) for i in range(400)]
    text, entries = ScreenList().build(short)
    assert len(entries) == LIST_MAX_LINES == 150


def test_the_header_says_when_the_app_has_more_than_the_list_holds():
    """25 mails of six controls each fill the client's 150 rows: later mails and
    every line of preview text are left out, and the model must know it."""
    from freefall.live import resolve

    names = ("Select", "Not starred", "Mail {}", "Archive", "Delete", "Snooze")
    mails = [el("link", n.format(r), 10 + 90 * i, 150 + 26 * r) for r in range(30) for i, n in enumerate(names)]
    text, _ = ScreenList().build(mails[: resolve.MAX_ELEMENTS])  # what a client sends at most
    assert text.splitlines()[0] == LIST_HEADER + resolve.LIST_PARTIAL
    # Cut by this list's own size, with fewer elements than the client's most.
    text, entries = ScreenList().build([el("text", f"{i} " + "word " * 40, 10, 10 + 20 * i) for i in range(60)])
    assert len(entries) < 60 and len(text) <= LIST_MAX_CHARS
    assert text.splitlines()[0] == LIST_HEADER + resolve.LIST_PARTIAL
    # Everything listed: the header reads as before.
    assert ScreenList().build(mails[:140])[0].splitlines()[0] == LIST_HEADER


def test_a_text_the_client_cut_is_marked_as_cut():
    """The Windows client ends a value at 200 characters without a word: a
    page of a document read as if those 200 were all of it."""
    from freefall.live import resolve

    page = ("It was a bright cold day in April. " * 40)[: resolve.MAX_TEXT]
    text, _ = ScreenList().build([el("document", "Essay", 10, 10, value=page)])
    assert text.endswith(resolve.LIST_CUT_MARK + '"')
    short, _ = ScreenList().build([el("document", "Essay", 10, 10, value=page[:150])])
    assert resolve.LIST_CUT_MARK not in short


def test_an_element_keeps_its_number_while_it_stays_on_screen():
    screen = ScreenList()
    _, first = screen.build([SEND, CANCEL])
    screen.record("a", first, 0)
    text, second = screen.build([el("button", "New", 10, 10), dict(SEND, x=500), CANCEL])
    by_name = {e.name: n for n, e in second.items()}
    assert by_name["Send"] == 1 and by_name["Cancel"] == 2 and by_name["New"] == 3
    assert text.splitlines()[1] == '#3 button "New"'


def test_a_list_is_sent_when_it_changes_and_not_when_it_does_not():
    screen = [SEND, CANCEL]
    a, _, _ = agent(screen)

    async def run():
        assert await a.refresh_list() is True  # the first one, as soon as elements are known
        a.last_voice_t = a.s.clock.now()  # the user is talking: the session is busy
        assert await a.refresh_list() is False  # the same screen
        screen.append(TO)
        assert await a.refresh_list() is True

    asyncio.run(run())
    contexts = a.backend.contexts
    assert len(contexts) == 2 and '#3 field "To"' in contexts[1]
    s = a.summary()
    assert s["lists_sent"] == 2 and s["list_chars"] == sum(len(c) for c in contexts)


def test_what_an_act_changed_is_listed_without_the_gap_once():
    from freefall.live.base import LiveEvent

    screen = [SEND, CANCEL]
    a, _, _ = agent(screen)

    async def run():
        assert await a.refresh_list() is True
        assert 0.5 < a._list_wait() <= a.LIST_GAP_S  # a list just went out
        await a._tool(LiveEvent("tool_call", name="act", call_id="c1", args={"lines": ["click #1"]}))
        assert a._list_wait() == 0.0  # the act's result is listed at once
        screen.append(TO)
        assert await a.refresh_list() is True
        assert 0.5 < a._list_wait() <= a.LIST_GAP_S  # once: the gap is back
        await a._tool(LiveEvent("tool_call", name="find", call_id="c2", args={"target": "#1"}))
        assert a._list_wait() > 0.5  # only an act earns it

    asyncio.run(run())


def test_the_trace_says_what_each_number_in_an_act_meant():
    """For the session report only: the model's reply is unchanged."""
    from freefall.live.base import LiveEvent

    screen = [SEND, CANCEL]
    a, _, _ = agent(screen)

    async def run():
        assert await a.refresh_list() is True
        await a._tool(LiveEvent("tool_call", name="act", call_id="c1", args={"lines": ["click #1", "click #9"]}))
        await a._tool(LiveEvent("tool_call", name="find", call_id="c2", args={"target": "#1"}))

    asyncio.run(run())
    act, find = [e for e in a.trace if "tool" in e]
    # #9 was never listed, so it has no entry; a call that is not an act has none at all.
    assert list(act["meant"]) == ["#1"] and act["meant"]["#1"] == a.resolver.screen.entry(1).describe()
    assert "meant" not in find


def test_when_idle_the_client_is_not_asked_again():
    screen = [SEND]
    a, calls, _ = agent(screen)

    async def run():
        await a.refresh_list()
        screen.append(CANCEL)
        return await a.refresh_list()  # nobody talking, nothing acted: no ax.query

    assert asyncio.run(run()) is False and len(calls) == 1


def test_no_list_while_frames_are_held():
    a, _, _ = agent([SEND])
    a.s.frames_held = ("a password field is on screen", 0.0)
    assert asyncio.run(a.refresh_list()) is False
    a.s.frames_held = None
    a.s.frame_hold = lambda f: ("held", 0.0)  # a frame from before the hold cleared
    assert asyncio.run(a.refresh_list()) is False
    assert a.backend.contexts == []


def test_a_pushed_element_table_is_used_without_asking_the_client():
    store = ElementStore()
    store.receive(
        {
            "table": "t1",
            "frame_seq": 1,
            "frame": [1280, 831],
            "elements": [dict(SEND, n=7), dict(CANCEL, n=8)],
        }
    )
    a, calls, _ = agent([], store=store)
    assert asyncio.run(a.refresh_list()) is True
    assert calls == [] and '#1 button "Send"' in a.backend.contexts[0]


def test_a_backend_without_context_input_gets_no_list():
    a, _, _ = agent([SEND])
    a.backend.takes_context = False

    async def run():
        assert await a.refresh_list() is False
        return await a._resolve_line("click #1")

    resolved, err = asyncio.run(run())
    assert a.lists_ok is False and a.backend.contexts == []
    assert resolved is None and "not in the screen list" in err


def test_the_live_session_sends_a_list_at_the_start():
    from freefall.server.session import Session

    cfg = Config(provider="fake:scripted", decider="local", grounder="", live_provider="fake:fixture")
    s = Session(cfg)
    s.capabilities = {"ax.query"}
    s.ring.push(Frame(_jpeg(), 1280, 831, s.clock.now()))

    async def ax_query():
        return [SEND, CANCEL]

    s.ax_query = ax_query

    async def run():
        await s.live_start()
        try:
            for _ in range(100):
                if s.live.backend.contexts:
                    break
                await asyncio.sleep(0.02)
            return list(s.live.backend.contexts)
        finally:
            await s.live_stop()

    contexts = asyncio.run(run())
    assert contexts and contexts[0].splitlines()[1] == '#1 button "Send"'


# --------------------------------------------------------------- the targets


@pytest.mark.parametrize(
    "line",
    [
        "click #{n}",
        "click @{n}",
        "click @#{n}",
        'click @"#{n}"',
        'click #"{n}"',
        'click @"{n}"',
        'click "Send"',
        "click 'Send'",
        'click @"Send"',
        "click @\"button 'Send'\"",
        'click @"button \\"Send\\""',
        "click @940,632",
        "click 935 628",  # a point read off the image, near a listed element
        "1. click #{n}",
    ],
)
def test_every_form_the_models_write_clicks_the_listed_element(line):
    a, _, _ = agent([SEND, CANCEL, TO])

    async def run():
        await a.refresh_list()
        return await a._resolve_line(line.format(n=number(a, "Send")))

    resolved, err = asyncio.run(run())
    assert err is None, err
    assert resolved.endswith("click 940 632"), resolved


def test_windows_scroll_example_uses_wheel_pixels_and_a_list_number_resolves():
    # The Windows client turns 120 px into one wheel notch: the prompt's
    # example must not be 5 px there. Plain "scroll down" stays the page key.
    a, _, act = agent([el("row", "Entry", 200, 300)])
    a.s.platform = "windows"

    async def run():
        await a.refresh_list()
        n = number(a, "Entry")
        for dy in (600, -600):
            line, error = await a._resolve_line(f"scroll #{n} 0 {dy}")
            assert error is None and line == f"scroll 240 312 0 {dy}"
        # act() turns a bare "scroll down" into the page key before resolving.
        assert _scroll_words("scroll down") == "press pagedown"
        act.assert_not_called()

    asyncio.run(run())
    assert 'scroll @"target" 0 600' in live_prompt("windows")
    assert 'scroll @"target" 0 5' in live_prompt("macos")


def test_a_name_written_after_a_hash_is_that_element():
    a, _, _ = agent([SEND, CANCEL])

    async def run():
        await a.refresh_list()
        assert await a._resolve_line('click #"Send"') == ("click 940 632", None)
        assert await a._resolve_line('double #"Cancel"') == ("double 840 632", None)
        # A number in quotes after # stays a list number.
        n = number(a, "Cancel")
        assert await a._resolve_line(f'click #"{n}"') == ("click 840 632", None)

    asyncio.run(run())


def test_one_click_sent_again_under_another_spelling_is_not_run_twice():
    a, _, act = agent([SEND, CANCEL])

    async def run():
        await a.refresh_list()
        n = number(a, "Send")
        first = await a.tool_act(['double #"Send"'])
        again = await a.tool_act([f"double #{n}"])
        other = await a.tool_act(['double @"Cancel"'])
        a.user_inputs += 1  # the user asked again
        asked = await a.tool_act([f"double #{n}"])
        return first, again, other, asked

    first, again, other, asked = asyncio.run(run())
    assert first["ok"] and not first.get("repeated")
    assert again.get("repeated") is True
    assert other["ok"] and not other.get("repeated")
    assert asked["ok"] and not asked.get("repeated")
    assert [c.args[0][0] for c in act.await_args_list] == ["double 940 632", "double 840 632", "double 940 632"]


def test_a_quoted_number_is_a_name_when_an_element_has_that_name():
    one = el("button", "1", 10, 10)  # centre 50 22, e.g. a page number
    a, _, _ = agent([SEND, one])

    async def run():
        await a.refresh_list()
        assert number(a, "Send") == 1
        return await a._resolve_line('click @"1"'), await a._resolve_line("click #1")

    (by_name, err), (by_number, err2) = asyncio.run(run())
    assert err is None and by_name == "click 50 22"
    assert err2 is None and by_number == "click 940 632"


def test_a_number_follows_its_element_when_it_moves():
    screen = [SEND, CANCEL]
    a, _, _ = agent(screen)

    async def run():
        await a.refresh_list()
        screen[0] = dict(SEND, x=100, y=300)  # the window moved
        await a.resolver.refresh()  # what the next poll after a frame reads
        return await a._resolve_line(f"click #{number(a, 'Send')}")

    assert asyncio.run(run()) == ("click 140 312", None)


def test_a_number_whose_element_is_gone_fails_and_a_fresh_list_is_sent():
    screen = [SEND, CANCEL]
    a, _, act = agent(screen)

    async def run():
        await a.refresh_list()
        n = number(a, "Send")
        screen.remove(SEND)
        await a.resolver.refresh()
        return n, await a.tool_act([f"click #{n}"])

    n, result = asyncio.run(run())
    assert result["ok"] is False and act.await_count == 0
    assert f'#{n} (button "Send") is no longer on screen; a new screen list was sent' == result["error"]
    assert len(a.backend.contexts) == 2 and "Send" not in a.backend.contexts[1]


def test_a_number_the_pushed_table_lacks_is_asked_for_before_it_is_called_gone():
    # Firefox on the Windows runner: the list held the page's button, the
    # table the client had pushed did not, and the click failed in 5 ms.
    store = ElementStore()
    store.receive({"table": "t1", "frame_seq": 1, "frame": [1280, 831], "elements": [dict(SEND, n=7), dict(CANCEL, n=8)]})
    a, calls, act = agent([SEND, CANCEL], store=store)

    async def run():
        await a.refresh_list()
        n = number(a, "Send")
        store.receive({"table": "t2", "frame_seq": 2, "frame": [1280, 831], "elements": [dict(CANCEL, n=8)]})
        return await a.tool_act([f"click #{n}"])

    result = asyncio.run(run())
    assert result["ok"] is True, result
    assert calls == [1] and act.await_args_list[0].args[0] == ["click 940 632"]


def test_a_short_read_from_a_slow_window_does_not_call_the_element_gone(monkeypatch):
    # Firefox on the Windows runner: the window did not answer in time, the
    # read came back with the browser's own buttons and none of the page,
    # and the click on the page's button failed as "no longer on screen".
    import freefall.live.agent as agent_mod

    monkeypatch.setattr(agent_mod, "GONE_RECHECK_S", 0)
    screen = [SEND, CANCEL]
    a, calls, act = agent(screen)

    async def run():
        await a.refresh_list()
        n = number(a, "Send")
        before = len(calls)
        whole = list(screen)
        screen.remove(SEND)
        await a.resolver.refresh()  # the short read is what is known
        real = a.resolver.ax_query

        async def slow_then_whole():
            out = await real()
            screen[:] = whole  # the window answers in full the next time
            return out

        a.resolver.ax_query = slow_then_whole
        return before, await a.tool_act([f"click #{n}"])

    before, result = asyncio.run(run())
    assert result["ok"] is True, result
    assert act.await_args_list[0].args[0] == ["click 940 632"]
    assert len(calls) - before == 3  # the short read, the first look and the second


def test_an_unknown_number_and_a_far_point_are_refused():
    a, _, _ = agent([SEND])

    async def run():
        await a.refresh_list()
        return [await a._resolve_line(x) for x in ("click #99", "click @t4", "click 300 300", "click @300,300")]

    out = asyncio.run(run())
    assert all(r is None for r, _ in out)
    assert "not in the screen list" in out[0][1] and "unknown ref t4" in out[1][1]
    assert "raw coordinates" in out[2][1] and "raw coordinates" in out[3][1]


@pytest.mark.parametrize(
    "line",
    [
        'type "#1"',
        'type "Send"',
        'type "click #1 and @1"',
        "type '@\"Send\"'",
        "press enter",
        "wait 300",
        'point "Click Send, then #1"',
    ],
)
def test_text_the_user_wants_typed_is_never_reinterpreted(line):
    a, _, _ = agent([SEND])

    async def run():
        await a.refresh_list()
        return await a._resolve_line(line)

    resolved, err = asyncio.run(run())
    assert (resolved, err) == (line, None)


def test_press_and_type_on_a_number_are_left_as_they_were():
    a, _, _ = agent([SEND])

    async def run():
        await a.refresh_list()
        return await a._resolve_line("press #1"), await a._resolve_line('type #1 "hi"')

    for resolved, err in asyncio.run(run()):
        assert resolved is None and "no element table" in err  # as before: never turned into a click


def test_draw_takes_numbers_and_keeps_its_label_text():
    a, _, act = agent([SEND])

    async def run():
        await a.refresh_list()
        return await a.tool_draw(['label #1 "Press #1 here, not @t2"'])

    result = asyncio.run(run())
    assert result["ok"] is True, result
    assert act.await_args.args[0] == ['label 940 632 "Press #1 here, not @t2"']


def test_a_description_is_matched_against_the_known_elements_without_asking_the_client():
    a, calls, _ = agent([SEND, CANCEL])

    async def run():
        await a.refresh_list()
        before = len(calls)
        resolved = await a._resolve_line('click @"the cancel button"')
        return before, resolved

    before, (resolved, err) = asyncio.run(run())
    assert err is None and resolved == "click 840 632"
    assert len(calls) == before, "no ax.query round trip"
    assert a.resolver.stats["ax_known"] == 1


def test_find_takes_a_number():
    a, _, _ = agent([SEND])

    async def run():
        await a.refresh_list()
        return await a.tool_find("#1")

    found = asyncio.run(run())
    assert found["found"] is True and found["via"] == "list" and found["label"] == 'button "Send"'


def test_the_prompt_says_how_to_use_the_list_once():
    for platform in ("windows", "macos"):
        p = live_prompt(platform)
        assert p.count("numbered list of what is on screen") == 1
        assert "click #12" in p and 'click @"blue Save button"' in p and "Never write coordinates" in p
        assert "goes twice in one act" in p
    assert "press win" in live_prompt("windows")


# ----------------------------------------------------------------- timings


def test_each_request_records_when_it_was_heard_decided_found_and_done():
    a, _, _ = agent([SEND])

    async def run():
        await a.refresh_list()
        a.last_voice_t = a.s.clock.now()  # the last voiced audio
        await asyncio.sleep(0.05)
        await a._on_event(
            LiveEvent("tool_call", call_id="c1", name="act", args={"lines": [f"click #{number(a, 'Send')}"]})
        )
        await asyncio.gather(*a.tasks)

    asyncio.run(run())
    (row,) = a.metrics.requests
    assert row.heard == "voice" and row.decided_s() >= 0.05
    assert row.action == "click" and row.ok is True and row.done_t >= row.call_t
    assert [how for how, _ in row.finds] == ["list"]
    t = a.summary()["timings"]
    assert t["requests"] == 1 and t["median_ms"]["heard_to_decided"] >= 50
    assert t["last"][0]["finds"][0]["how"] == "list"
    (line,) = t["lines"]
    assert line.startswith("Heard to click: ") and "heard to decided 0." in line
    assert "by list" in line and ", clicked " in line
    json.dumps(a.summary())  # the summary goes out as JSON


def test_a_follow_up_call_belongs_to_the_same_request_and_new_input_starts_another():
    a, _, _ = agent([SEND])

    async def call(cid, line):
        await a._on_event(LiveEvent("tool_call", call_id=cid, name="act", args={"lines": [line]}))
        await asyncio.gather(*a.tasks)

    async def run():
        await a.refresh_list()
        await a.request_text("send it")
        await call("c1", 'click @"Send"')
        await call("c2", "press enter")
        await a._on_event(LiveEvent("transcript_in", text="and cancel", final=True))
        await call("c3", "click #1")

    asyncio.run(run())
    first, second = a.metrics.requests
    assert first.heard == "typed" and first.action == "click" and len(first.finds) == 1
    assert first.done_t is not None and second.heard == "typed"
    assert a.summary()["timings"]["lines"][0].startswith("Typed to click: ")


def test_only_a_command_word_names_the_request_in_the_report():
    a, _, _ = agent([SEND])

    async def run():
        await a._on_event(LiveEvent("tool_call", call_id="c1", name="act", args={"lines": ["Jev123 is my code"]}))
        await asyncio.gather(*a.tasks)

    asyncio.run(run())
    assert a.metrics.requests[0].action == "act"
    assert "Jev123" not in json.dumps(a.summary()["timings"])


def test_screen_list_streams_compact_diff_on_small_change_and_resyncs(monkeypatch):
    from freefall.live import resolve
    from freefall.live.resolve import DIFF_HEADER, DIFF_MAX_STREAK

    monkeypatch.setattr(resolve, "LIST_DIFFS", True)  # off by default until measured with a real model

    screen = ScreenList()
    base = [el("button", f"Item {i}", 10, 10 + i * 30) for i in range(20)]
    full, entries = screen.build(base)
    assert screen.format_update(full, entries) == full
    screen.record(full, entries, 0.0, is_diff=False)

    # Change 1 control, add 1 control, remove 1 control -> compact diff.
    updated = [
        el("button", "Item 0", 10, 10, enabled=False),
        *base[1:19],
        el("button", "Saved", 300, 10),
    ]
    full2, entries2 = screen.build(updated)
    wire = screen.format_update(full2, entries2)
    assert wire.startswith(DIFF_HEADER)
    assert '~ #1 button "Item 0" (disabled)' in wire
    assert '+ #21 button "Saved"' in wire
    assert "- #20" in wire
    assert len(wire) < len(full2) * 0.4
    screen.record(full2, entries2, 1.0, is_diff=True)

    # Full page replacement -> falls back to full [Screen list].
    other_page = [el("link", f"Result {i}", 10, 10 + i * 30) for i in range(20)]
    full3, entries3 = screen.build(other_page)
    assert screen.format_update(full3, entries3) == full3
    screen.record(full3, entries3, 2.0, is_diff=False)

    # After DIFF_MAX_STREAK consecutive diffs, next update resyncs with a full list.
    for step in range(DIFF_MAX_STREAK):
        mut = [el("link", "Result 0", 10, 10, value=f"v{step}"), *other_page[1:]]
        t, e = screen.build(mut)
        w = screen.format_update(t, e)
        assert w.startswith(DIFF_HEADER)
        screen.record(t, e, 3.0 + step, is_diff=True)
    resync_mut = [el("link", "Result 0", 10, 10, value="resync"), *other_page[1:]]
    t_resync, e_resync = screen.build(resync_mut)
    assert screen.format_update(t_resync, e_resync) == t_resync


def test_whole_lists_go_out_unless_list_diffs_are_switched_on():
    from freefall.live import resolve

    assert resolve.LIST_DIFFS is False


def test_a_step_on_a_listed_element_carries_its_rectangle():
    """`step K #N` or a name: the resolver's own element, no extra query."""
    a, calls, _ = agent([SEND, CANCEL])
    act = AsyncMock(side_effect=lambda lines, rects=None: [f"{line} (ok)" for line in lines])
    a.s.live_act = act

    async def run():
        await a.refresh_list()
        before = len(calls)
        n = number(a, "Send")
        out = await a.tool_draw(
            [f'step 1 #{n} "Send it"', "step 2 @\"button 'Cancel'\"", f'label #{n} "x"', "step 3 @20,30"]
        )
        return before, out

    before, out = asyncio.run(run())
    assert out["ok"] is True, out
    assert len(calls) == before, "no ax.query round trip"
    lines = act.await_args.args[0]
    assert lines == ['step 1 940 632 "Send it"', "step 2 840 632", 'label 940 632 "x"', "step 3 20 30"]
    assert act.await_args.kwargs["rects"] == {0: (900, 620, 80, 24), 1: (800, 620, 80, 24)}


def test_a_draw_with_no_step_on_an_element_passes_no_rectangles():
    a, _, act = agent([SEND])

    async def run():
        await a.refresh_list()
        return await a.tool_draw(["step 1 @20,30", 'label #1 "x"'])

    assert asyncio.run(run())["ok"] is True
    assert act.await_args.kwargs == {}


# ------------------------------------------------- the app in front is not answering
NOT_ANSWERING = (
    "The app in front is not answering yet, so its controls are not listed. Wait a moment before the next step."
)
START = el("button", "Start", 600, 780)


def busy_table(store, seq, elements, unread="not_responding"):
    data = {"table": f"t{seq}", "frame_seq": seq, "frame": [1280, 831]}
    data["elements"] = [dict(e, n=i) for i, e in enumerate(elements, 1)]
    if unread:
        data["front_unread"] = unread
    store.receive(data)


def test_the_list_says_when_the_app_in_front_is_not_answering_and_stops_once_it_answers():
    store = ElementStore()
    busy_table(store, 1, [SEND, START], unread=None)
    a, _, _ = agent([], store=store)

    async def run():
        await a.refresh_list()
        busy_table(store, 2, [START])  # the app in front stops answering: the taskbar alone
        await a.refresh_list()
        busy_table(store, 3, [SEND, START], unread=None)
        await a.refresh_list()

    asyncio.run(run())
    first, busy, back = a.backend.contexts
    assert NOT_ANSWERING not in first
    assert busy.splitlines()[:2] == [LIST_HEADER, NOT_ANSWERING] and '"Start"' in busy
    assert NOT_ANSWERING not in back and '"Send"' in back


def test_the_line_alone_is_news_and_goes_with_a_list_of_changes(monkeypatch):
    from freefall.live import resolve
    from freefall.live.resolve import DIFF_HEADER

    monkeypatch.setattr(resolve, "LIST_DIFFS", True)
    screen = ScreenList()
    base = [el("button", f"Item {i}", 10, 10 + i * 30) for i in range(20)]
    full, entries = screen.build(base)
    screen.record(full, entries, 0.0)
    # Same controls, now not answering: the whole list, with the line.
    busy, entries = screen.build(base, not_answering=True)
    assert busy != full and screen.format_update(busy, entries) == busy
    screen.record(busy, entries, 1.0)
    # Still not answering and one control changed: the changes keep the line.
    changed, entries = screen.build([el("button", "Saved", 300, 10), *base[1:]], not_answering=True)
    wire = screen.format_update(changed, entries)
    assert wire.splitlines()[:2] == [DIFF_HEADER, NOT_ANSWERING]
    screen.record(changed, entries, 2.0, is_diff=True)
    # Answering again: the whole list, without it.
    calm, entries = screen.build([el("button", "Saved", 300, 10), *base[1:]])
    assert screen.format_update(calm, entries) == calm and NOT_ANSWERING not in calm


def test_a_control_not_found_while_the_app_in_front_is_not_answering_says_so(monkeypatch):
    import freefall.live.agent as agent_mod

    monkeypatch.setattr(agent_mod, "GONE_RECHECK_S", 0)
    store = ElementStore()
    busy_table(store, 1, [SEND, START], unread=None)
    screen = [SEND, START]
    a, _, act = agent(screen, store=store)

    async def run():
        await a.refresh_list()
        n = number(a, "Send")
        busy_table(store, 2, [START])
        screen.remove(SEND)
        by_number = await a.tool_act([f"click #{n}"])
        by_name = await a._resolve_line('click @"the send button"')
        return n, by_number, by_name

    n, by_number, (resolved, why) = asyncio.run(run())
    assert by_number["ok"] is False and act.await_count == 0
    assert by_number["error"] == (
        f'#{n} (button "Send") is not listed now: the app in front is not answering yet, '
        "so its controls are not listed; wait a moment and try again"
    )
    assert resolved is None and "the app in front is not answering yet" in why, why
