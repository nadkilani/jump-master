"""Frames reach the Live model only while the screen list cannot stand in for
them (resolve.LIVE_FRAMES_WITH_LIST off, the default).

Round 19 on gemini-live-1 with the client ending the turn: one screen frame in
the context put the first tool call 0.75 s after the end of the turn, against
0.46 s with none; the instruction, the tool list and the screen list cost
nothing measurable. So a changed frame stays with the client while the newest
list shows the app in front, and the list is brought up to date instead. A
frame still goes when there is no list, or the list cannot show the app in
front. The scripted fake backend, no network."""

import asyncio
from io import BytesIO

import pytest
from PIL import Image

from freefall.live import agent as agent_mod
from freefall.live import resolve
from freefall.live.agent import SIGHT_LIST, SIGHT_VIDEO, live_prompt
from freefall.types import Frame

from test_live import local_session


def jpeg(color):
    b = BytesIO()
    Image.new("RGB", (1280, 831), color).save(b, "JPEG")
    return b.getvalue()


async def frames_sent_after(s, colors=("red", "blue")):
    """Start Live, record every frame sent to the backend, push changed frames."""
    sent = []
    await s.live_start()
    agent = s.live
    real = agent.backend.send_frame

    async def spy(frame, note=""):
        sent.append(frame.seq)
        return await real(frame, note)

    agent.backend.send_frame = spy
    for i, color in enumerate(colors, 2):
        s.ring.push(Frame(jpeg(color), 1280, 831, s.clock.now() + i, seq=i))
        await asyncio.sleep(1.2)  # the fake's 1 fps pacing
    return agent, sent


def test_a_changed_frame_stays_with_the_client_while_the_list_shows_the_screen(monkeypatch):
    monkeypatch.setattr(resolve, "LIVE_FRAMES_WITH_LIST", False)

    async def run():
        s, seen = local_session()
        try:
            agent, sent = await frames_sent_after(s)
            assert sent == [], "no frame goes to the model while the list stands in"
            assert agent.metrics.frames_withheld >= 1
            assert agent.metrics.lists_sent >= 1 and seen, "the list went out instead"
        finally:
            await s.live_stop()

    asyncio.run(run())


def test_visual_changes_keep_controls_and_send_colour_changes_once(monkeypatch):
    monkeypatch.setattr(resolve, "LIVE_FRAMES_WITH_LIST", False)

    async def run():
        s, seen = local_session()
        s.cfg.live_visual_changes = True
        try:
            agent, sent = await frames_sent_after(s, ("red", (0, 130, 0), (0, 130, 0)))
            assert 2 in sent and 3 in sent and 4 not in sent
            assert agent.metrics.lists_sent and seen
            assert agent.frame_gap() == 1.0
        finally:
            await s.live_stop()

    asyncio.run(run())


def test_visual_changes_ignore_noise_but_keep_a_small_indicator_and_resize():
    img = Image.new("RGB", (1280, 720), "white")
    before = agent_mod.visual_thumb(img)

    def changed():
        return agent_mod.diff_thumbs(before, (1280, 720), agent_mod.visual_thumb(img), img.size)[1]

    img.putpixel((410, 210), (0, 0, 0))
    assert changed() is None
    img.paste("red", (400, 200, 416, 216))
    assert changed() is not None
    img = img.resize((640, 360))
    assert changed() == (0, 0, 640, 360)


def test_visual_changes_preserve_a_small_status_light_on_a_4k_view():
    area = (444, 120, 452, 128)
    screen = Image.new("RGB", (3840, 2160), "white")
    screen.paste("red", area)
    before = agent_mod.visual_thumb(screen)
    screen.paste((0, 130, 0), area)
    after = agent_mod.visual_thumb(screen)
    assert agent_mod.diff_thumbs(before, screen.size, after, screen.size)[1] is not None


def test_with_the_switch_on_every_changed_frame_goes_as_before(monkeypatch):
    monkeypatch.setattr(resolve, "LIVE_FRAMES_WITH_LIST", True)

    async def run():
        s, _ = local_session()
        try:
            agent, sent = await frames_sent_after(s)
            assert sent, "frames go to the model"
            assert getattr(agent.metrics, "frames_withheld", 0) == 0
        finally:
            await s.live_stop()

    asyncio.run(run())


def test_a_backend_that_was_not_measured_gets_every_frame(monkeypatch):
    """Only gemini-live-1 was measured, so OpenAI Realtime and the others do
    not set `frames_by_list` and keep the video."""
    from freefall.live.fake import FakeLiveBackend
    from freefall.live.gemini import GeminiLiveBackend
    from freefall.live.openai import OpenAIRealtimeBackend

    assert GeminiLiveBackend.frames_by_list is True
    assert not getattr(OpenAIRealtimeBackend, "frames_by_list", False)
    monkeypatch.setattr(resolve, "LIVE_FRAMES_WITH_LIST", False)
    monkeypatch.setattr(FakeLiveBackend, "frames_by_list", False)

    async def run():
        s, _ = local_session()
        try:
            agent, sent = await frames_sent_after(s)
            assert sent, "frames go to a backend that does not ask for the list instead"
            assert getattr(agent.metrics, "frames_withheld", 0) == 0
        finally:
            await s.live_stop()

    asyncio.run(run())


def test_a_frame_goes_when_the_list_has_nothing_to_show(monkeypatch):
    monkeypatch.setattr(resolve, "LIVE_FRAMES_WITH_LIST", False)

    async def run():
        s, _ = local_session()

        async def nothing():
            return []

        s.ax_query = nothing  # the app in front gives no elements: no list stands in
        try:
            _, sent = await frames_sent_after(s)
            assert sent, "with no list the model gets the picture"
        finally:
            await s.live_stop()

    asyncio.run(run())


def item(role, title, y, **extra):
    return dict(role=role, title=title, x=10, y=y, w=300, h=20, **extra)


CHROME = [item("menuitem", "File", 100), item("button", "Bold (Ctrl+B)", 130)]
LONG = ("It was a bright cold day in April. " * 40)[: resolve.MAX_TEXT]


@pytest.mark.parametrize(
    "app,elements,drawn",
    [
        ("chrome", [item("document", "Essay draft - Google Docs", 80), *CHROME], True),
        ("msedge", [item("document", "Budget - Google Sheets", 80), *CHROME], True),
        ("msedge", [item("document", "Pitch - Google Slides", 80), *CHROME], True),
        ("winword", [item("document", "Essay.docx", 80, value="Short."), *CHROME], True),
        ("EXCEL.EXE", [item("cell", "B7", 80), *CHROME], True),
        ("notepad", [item("document", "Text editor", 80, value=LONG)], True),
        ("notepad", [item("document", "Text editor", 80, value="milk")], False),
        # Mail and a course page are text the list holds, also one that names a document.
        ("chrome", [item("document", "Essay - Google Docs - sam@example.com - Gmail", 80), *CHROME], False),
        ("chrome", [item("document", "Assignments", 80), item("link", "Essay - Google Docs", 120)], False),
    ],
)
def test_a_document_the_list_cannot_hold_comes_with_its_picture(monkeypatch, app, elements, drawn):
    """Google's editors and Office gave the model a toolbar and no word of the
    document, and the picture was held back because a list had gone out."""
    monkeypatch.setattr(resolve, "LIVE_FRAMES_WITH_LIST", False)

    async def run():
        s, _ = local_session()
        s.state["frontmost_bundle"] = app

        async def query(**_):
            return elements

        s.ax_query = query
        try:
            agent, sent = await frames_sent_after(s)
            assert bool(sent) is drawn
            assert (resolve.LIST_DRAWN in agent.resolver.screen.last_text) is drawn
            assert agent.metrics.lists_sent, "the list goes out either way"
        finally:
            await s.live_stop()

    asyncio.run(run())


def test_the_picture_follows_when_the_app_is_named_after_its_frame(monkeypatch):
    """Word came to the front, its frame was held back for the list, and only
    then did the client say which app it is: no other frame need come."""
    monkeypatch.setattr(resolve, "LIVE_FRAMES_WITH_LIST", False)

    async def run():
        s, _ = local_session()
        try:
            agent, sent = await frames_sent_after(s, ("red",))
            assert sent == [] and agent.metrics.frames_withheld >= 1
            s.state["frontmost_bundle"] = "winword"
            await asyncio.sleep(2.2)
            assert sent == [2]
        finally:
            await s.live_stop()

    asyncio.run(run())


def test_the_prompt_says_how_the_model_knows_the_screen(monkeypatch):
    assert SIGHT_VIDEO in live_prompt("windows") and SIGHT_LIST not in live_prompt("windows")
    p = live_prompt("windows", pictures=False)
    assert SIGHT_LIST in p and "as a video" not in p
    assert live_prompt("macos", pictures=False).count(SIGHT_LIST) == 1

    monkeypatch.setattr(resolve, "LIVE_FRAMES_WITH_LIST", False)
    prompts = []

    async def run():
        s, _ = local_session()
        real = agent_mod.LiveAgent.start

        async def start(self):
            orig = self.backend.connect

            async def connect(system, tools):
                prompts.append(system)
                return await orig(system, tools)

            self.backend.connect = connect
            return await real(self)

        monkeypatch.setattr(agent_mod.LiveAgent, "start", start)
        await s.live_start()
        await s.live_stop()

    asyncio.run(run())
    assert prompts and SIGHT_LIST in prompts[0]
