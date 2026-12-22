"""Setup check (#26): "Test model connection" sends one short text-only
message, only when asked, shares nothing, never starts the native client, and
never shows the key. pc/freefall_pc/features/setup_check.py."""
import sys

import pytest

from harness import script_client

posix = pytest.mark.skipif(sys.platform == "win32", reason="stand-in clients are POSIX scripts")
KEY = "sk-proj-SENTINELab12cd34ef56gh78ij90kl"


def recording_provider(tmp_path, error=None, reply="ok"):
    """A test feature: the model the ping reaches is a recording stand-in."""
    feature = tmp_path / "stand_in_model.py"
    feature.write_text(
        "import json\n"
        "import freefall.providers as providers\n"
        "from freefall.providers.base import ProviderError\n"
        f"LOG = {str(tmp_path / 'calls.jsonl')!r}\n"
        "class Model:\n"
        "    async def stream(self, messages, images=(), tools=(), max_tokens=800):\n"
        "        with open(LOG, 'a') as fh:\n"
        "            fh.write(json.dumps({'messages': [m.content for m in messages], 'images': len(images),\n"
        "                                 'max_tokens': max_tokens}) + '\\n')\n"
        f"        if {error!r}:\n"
        f"            raise ProviderError({error!r})\n"
        f"        yield {reply!r}\n"
        "providers.get_provider = lambda spec, cfg=None: Model()\n")
    return feature


def ping(bridge, tmp_path, **fields):
    marker = tmp_path / "client-started"
    client = script_client(tmp_path, f"open({str(marker)!r}, 'w').close()\n")
    req = dict(vendor="openai", model="gpt-4.1-mini", key=KEY, task="Check the model connection",
               setup_ping=True)
    req.update(fields)
    w = bridge.start(client=client, **req)
    return w, marker


@posix
def test_the_ping_is_text_only_and_shares_nothing(bridge, tmp_path):
    w, marker = ping(bridge, tmp_path, features=[recording_provider(tmp_path)])
    assert w.finish() == 0, w.events
    event = w.wait_kind("setup_ping")
    assert event["ok"] is True and event["text"].startswith("OpenAI answered in ")
    assert w.kinds()[-1] == "stopped"
    assert not marker.exists()  # the native client never started: nothing captured
    calls = [line for line in (tmp_path / "calls.jsonl").read_text().splitlines()]
    assert len(calls) == 1
    import json
    call = json.loads(calls[0])
    assert call["images"] == 0 and call["messages"] == ["Reply with the single word: ok"]
    assert call["max_tokens"] >= 512  # room for reasoning models
    assert "task_report" not in w.kinds()


@posix
@pytest.mark.parametrize("error, says", [
    (f"HTTP 401: Incorrect API key provided: {KEY}", "refused the key"),
    (f"HTTP 401: invalid key {KEY[:14]}****{KEY[-6:]}", "refused the key"),
    (f"HTTP 404: The model `gpt-4.1-mini` does not exist (key {KEY[3:20]})", "does not know this model name"),
    (f"HTTP 500: upstream said {KEY[5:30]}", "did not answer the check"),
    ("HTTP 503: The model is overloaded.", "is too busy to answer right now. Wait a minute, then test again."),
])
def test_errors_never_show_the_key(bridge, tmp_path, error, says):
    w, marker = ping(bridge, tmp_path, features=[recording_provider(tmp_path, error=error)])
    assert w.finish() == 0, w.events
    event = w.wait_kind("setup_ping")
    assert event["ok"] is False and says in event["text"], event
    everything = "\n".join(e["text"] for e in w.events) + w.stderr
    for i in range(len(KEY) - 7):
        assert KEY[i:i + 8] not in everything, KEY[i:i + 8]
    assert not marker.exists()


def test_the_offline_demo_answers_without_network(bridge):
    w = bridge.start(task="Check the model connection", setup_ping=True)
    assert w.finish() == 0, w.events
    assert w.wait_kind("setup_ping")["ok"] is True


@pytest.mark.parametrize("fields", [
    dict(setup_ping="yes"),
    dict(setup_ping=True, vendor="controls", model="controls", app="notepad", identity="1-2"),
    dict(setup_ping=True, vendor="openai", model="m", key="k", app="notepad", identity="1-2"),
])
def test_the_ping_is_refused_with_an_app_or_bad_value(bridge, fields):
    w = bridge.start(**fields)
    assert w.finish() == 1
    assert w.kinds() == ["error"]


def test_scrub_key_removes_every_piece():
    from freefall_pc.features.setup_check import scrub_key
    assert scrub_key("x " + KEY + " y", KEY) == "x [key] y"
    assert KEY[4:16] not in scrub_key("echo " + KEY[4:16], KEY)
    assert scrub_key("nothing here", KEY) == "nothing here"
    assert scrub_key("short", "abc") == "short"


@posix
def test_the_ping_for_a_custom_server_needs_the_address_settings_shows(bridge, tmp_path):
    """SetupCheck.cs PingRequest: without base_url (what it sent before) the
    custom server test is refused before any model is asked; with the address
    and the key's address, the stand-in model answers."""
    old, _ = ping(bridge, tmp_path, vendor="openai-compatible", model="m", key="",
                  features=[recording_provider(tmp_path)])
    assert old.finish() == 1 and old.kinds() == ["error"], old.events
    url = "https://gw.example.com/v1"
    w, marker = ping(bridge, tmp_path, vendor="openai-compatible", model="m", base_url=url, key_for=url,
                     features=[recording_provider(tmp_path)])
    assert w.finish() == 0, w.events
    assert w.wait_kind("setup_ping")["ok"] is True
    assert not marker.exists()


# ---- the first screen's key check (pc/features/FirstKey.cs): a reason and a retry


class Refused(Exception):
    pass


@pytest.mark.parametrize("error, reason", [
    ("HTTP 400: API key not valid. Please pass a valid API key. (API_KEY_INVALID)", "key"),
    ("HTTP 401: UNAUTHENTICATED ACCESS_TOKEN_TYPE_UNSUPPORTED", "key"),
    ("HTTP 400: FAILED_PRECONDITION User location is not supported for the API use.", "location"),
    ("HTTP 429: The Gemini API free tier is not available for this project. To use the Gemini API, please set up billing", "billing"),
    ("HTTP 403: PERMISSION_DENIED Your project has been denied access", "access"),
    ("HTTP 404: models/nope is not found", "model"),
    ("HTTP 429: RESOURCE_EXHAUSTED quota exceeded", "quota"),
    ("HTTP 500: upstream broke", "other"),
    ("ProxyError: 407 Proxy Authentication Required", "network"),
])
def test_a_failed_check_names_its_reason(error, reason):
    from freefall_pc.features import setup_check

    assert setup_check.reason_for(Refused(error), KEY) == reason


def test_a_place_google_does_not_serve_and_an_account_with_no_free_use_are_said_plainly():
    from freefall_pc.features import setup_check

    where = setup_check.explain(Refused("HTTP 400: User location is not supported for the API use."), "Google Gemini", KEY)
    assert where.startswith("Google Gemini is not offered from this location.")
    paid = setup_check.explain(Refused("The Gemini API free tier is not available for this project."), "Google Gemini", KEY)
    assert "no free use for this account" in paid


def waiting_ping(monkeypatch, answers):
    """ping_why with _ping_once answering from `answers` in turn and no real sleeping."""
    import asyncio

    from freefall_pc.features import setup_check

    calls = []

    async def once(req, cfg):
        calls.append(1)
        return answers[min(len(calls), len(answers)) - 1]

    clock = [0.0]

    async def nap(seconds):
        clock[0] += seconds

    monkeypatch.setattr(setup_check, "_ping_once", once)
    monkeypatch.setattr(setup_check.asyncio, "sleep", nap)
    monkeypatch.setattr(setup_check.time, "perf_counter", lambda: clock[0])
    return lambda **req: (asyncio.run(setup_check.ping_why(req, None)), len(calls))


def test_a_new_key_refused_at_first_is_tried_again_until_it_works(monkeypatch):
    refused = (False, "Google Gemini refused the key.", "key")
    run = waiting_ping(monkeypatch, [refused, refused, (True, "Google Gemini answered in 0.4 s.", "")])
    (ok, text, reason), calls = run(setup_ping_wait=60)
    assert ok is True and reason == "" and calls == 3


def test_a_key_that_stays_refused_is_reported_when_the_wait_is_over(monkeypatch):
    run = waiting_ping(monkeypatch, [(False, "Google Gemini refused the key.", "key")])
    (ok, text, reason), calls = run(setup_ping_wait=20)
    assert ok is False and reason == "key" and calls == 5  # at 0, 5, 10, 15 and 20 seconds


def test_with_no_wait_and_for_any_other_reason_there_is_one_try(monkeypatch):
    run = waiting_ping(monkeypatch, [(False, "Google Gemini refused the key.", "key")])
    assert run()[1] == 1
    run = waiting_ping(monkeypatch, [(False, "Could not reach Google Gemini.", "network")])
    assert run(setup_ping_wait=60)[1] == 1


@pytest.mark.parametrize("value", [True, -1, 91, "60"])
def test_the_wait_is_a_number_of_seconds_up_to_ninety(value):
    from freefall_pc.features import setup_check

    with pytest.raises(ValueError):
        setup_check.check_wait(value, {"setup_ping": True})
    with pytest.raises(ValueError):
        setup_check.check_wait(60, {})
    setup_check.check_wait(60, {"setup_ping": True})


@posix
def test_the_answer_carries_the_reason(bridge, tmp_path):
    error = f"HTTP 400: API key not valid. Please pass a valid API key. {KEY}"
    w, _ = ping(bridge, tmp_path, features=[recording_provider(tmp_path, error=error)])
    assert w.finish() == 0, w.events
    event = w.wait_kind("setup_ping")
    assert event["ok"] is False and event["reason"] == "key", event


def test_google_words_for_an_old_key_and_a_live_only_model():
    from freefall_pc.features import setup_check

    # What Google answered on 18 December 2026: 400 for a made-up key of the old shape,
    # and 400 for a Live model asked for plain text.
    old = Refused("HTTP 400 from generativelanguage.googleapis.com: API key not valid. Please pass a valid API key. (400)")
    assert setup_check.reason_for(old, KEY) == "key"
    assert "refused the key" in setup_check.explain(old, "Google Gemini", KEY)
    live = Refused("HTTP 400 from generativelanguage.googleapis.com: models/gemini-live-1 is only available through the Interactions API. (400)")
    assert setup_check.reason_for(live, KEY) == "model"
    assert "Live voice only" in setup_check.explain(live, "Google Gemini", KEY)
