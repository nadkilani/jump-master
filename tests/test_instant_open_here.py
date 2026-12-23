""""open the Layout tab" is about the chosen app when it shows a control by that name."""

import asyncio
from types import SimpleNamespace

import pytest

from freefall import instant
from test_instant import NoNetwork, as_brain_host, client

NAMES = ["Home", "Layout", "Syllabus", "Downloads (pinned)", "Outlook", "Page 2 of 9"]
TABLE = {n: dict(n=n, role="tab", title=t, x=9, y=n * 30, w=60, h=20) for n, t in enumerate(NAMES, 1)}
TABLE[7] = dict(n=7, role="button", title="Spotify", enabled=False, x=9, y=300, w=60, h=20)
TABLE[8] = dict(n=8, role="button", title="Export to Excel or Notepad", x=9, y=330, w=60, h=20)
TABLE[9] = dict(n=9, role="text", title="Teams was updated", x=9, y=360, w=60, h=20)


def here(text, app=None):
    return instant.open_here(text, instant.match(text, platform="windows"), TABLE, app)


def test_a_named_kind_of_control_is_the_same_click():
    click, named = here("open the layout tab")
    assert named and click == instant.match_element("click the layout tab", TABLE)


@pytest.mark.parametrize("text", ["open the syllabus", "Open downloads.", "open Outlook", "open the syllabus page"])
def test_a_bare_name_is_left_to_the_model(text):
    assert here(text) == (None, True)


@pytest.mark.parametrize("text", ["open Notepad", "open the Downloads folder", "open the Outlook app",
                                  "open the downloads folder please", "open Excel", "open Teams",
                                  "open Outlook application", "open outlook.com", "open Spotify", "open Out"])
def test_an_app_a_folder_and_a_link_stay_what_they_were(text):
    assert here(text) == (None, False)


def test_the_chosen_app_by_its_own_name_stays_an_open():
    assert here("open Outlook", "Outlook.exe") == (None, False)


@pytest.mark.parametrize("mode, text, sent", [
    ("background", "open the layout tab", "press #2"),
    ("background", "open notepad", 'open "notepad"'),
    ("background", "open the syllabus", None),
    ("guide", "open the layout tab", None),
])
def test_what_the_session_sends(monkeypatch, mode, text, sent):
    as_brain_host(monkeypatch, "macos")
    net, planned = NoNetwork(monkeypatch), []

    def to_the_model(*args, **kwargs):
        planned.append(args[:1])
        raise ValueError("test: the phrase reached the model")

    monkeypatch.setattr("freefall.server.session.get_provider", to_the_model)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    async def run():
        async with client("background") as (_ws, s):
            began = []
            monkeypatch.setattr(s, "start_instant", lambda t, intent, *a, **k: began.append(intent))
            monkeypatch.setattr(s, "validate_mode", lambda _mode: None)  # this client offers no Guide
            monkeypatch.setattr(type(s), "private_capture", True)
            s.target_app = "Word"
            s.capabilities = {*s.capabilities, "ax.elements"}
            s.elements = SimpleNamespace(latest=SimpleNamespace(elements=TABLE))
            try:
                await s.start(text, mode=mode)
            except ValueError as exc:
                assert "reached the model" in str(exc)
            s.elements = None
            return began

    began = asyncio.run(run())
    if sent is None:
        assert planned and not began
    else:
        assert not planned and len(began) == 1
        assert (began[0].kind == "click_element") is sent.startswith("press")
    assert net.calls == []
