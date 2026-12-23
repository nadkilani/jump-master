"""What was sent (pc/freefall_pc/features/sent.py, pc/features/Sent.cs): the app is told exactly what the model
service gets. A server on this machine stands in for the service and keeps every request it receives."""
import base64
import json
from io import BytesIO
from types import SimpleNamespace

from PIL import Image

from freefall.providers.chatgpt import build_input
from freefall.types import Message
from freefall_pc import model_calls
from freefall_pc.features import sent
from freefall_pc.features.decisions import checks_elsewhere
from freefall_pc.features.sent import Sent
from mock_model import MockModel
from test_decisions import fake_client, posix


def received(body):
    """(words, pictures) of one request as it arrived."""
    words, pictures = [], []
    for m in body["messages"]:
        parts = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
        for p in parts:
            if p["type"] == "text":
                words.append((m["role"], p["text"]))
            else:
                pictures.append(p["image_url"]["url"].split("base64,", 1)[1])
    return words, pictures


def run(bridge, tmp_path, model, **fields):
    w = bridge.start(client=fake_client(bridge, tmp_path), vendor="ollama", model="m", base_url=model.url, task="Say hello", **fields)
    w.finish()
    return w


@posix
def test_the_app_is_told_what_the_service_received(bridge, tmp_path):
    with MockModel(plan=['click 10 20\n', 'say "second"\ndone "ok"\n']) as model:
        w = run(bridge, tmp_path, model)
    pictures = {e["id"]: e["jpeg"] for e in w.events if e["kind"] == "sent_picture"}
    told = [e for e in w.events if e["kind"] == "sent"]
    assert len(told) == len(model.requests) >= 2, w.stderr
    words = set()
    for n, (event, request) in enumerate(zip(told, model.requests), 1):
        got_words, got_pictures = received(request["body"])
        assert event["n"] == n and event["others"] is False
        words |= {(x["role"], x["text"]) for x in event["words"]}
        assert set(got_words) <= words, "words were sent that the app was not told of"
        assert [pictures[i] for i in event["pictures"]] == got_pictures
    assert words == {x for r in model.requests for x in received(r["body"])[0]}, "the app shows words that were not sent"
    assert any(p for p in pictures.values()) and Image.open(BytesIO(base64.b64decode(next(iter(pictures.values()))))).width > 0
    assert len(told[1]["words"]) < len(received(model.requests[1]["body"])[0])   # what went before is not repeated


@posix
def test_a_second_model_is_named_as_not_shown(bridge, tmp_path):
    with MockModel(plan=['done "ok"\n']) as model:
        w = run(bridge, tmp_path, model, decider="structured:ollama:judge")
    assert all(e["others"] for e in w.events if e["kind"] == "sent") and "sent" in w.kinds()


def test_local_commands_and_the_demo_send_nothing_to_show(bridge):
    for fields in ({}, {"vendor": "controls", "task": "click Save", "mode": "background"}):
        w = bridge.start(**fields)
        w.finish()
        assert not {"sent", "sent_picture"} & set(w.kinds())


class Ctx:
    request = {}

    def __init__(self):
        self.lines = []

    def emit(self, kind, text="", **data):
        self.lines.append({"kind": kind, **data})


def test_a_very_long_text_is_cut_and_says_so():
    for character in ("\u0007", "\U0001F600", "a"):
        ctx = Ctx()
        Sent(ctx).take(1, [Message("system", "b" * 900_000), Message("user", character * 1_600_000)], [])
        line = json.dumps(ctx.lines[-1])
        assert len(line) < 2_000_000 and "more characters were sent" in line


def test_the_default_step_check_with_an_openai_key_is_a_second_model():
    openai = dict(vendor="openai", key="sk-task")
    assert checks_elsewhere(openai) and checks_elsewhere({**openai, "decider": "openai:gpt-x"})
    assert not checks_elsewhere({**openai, "decider": "local"})
    assert not checks_elsewhere(dict(vendor="gemini", key="k"))
    assert checks_elsewhere(dict(vendor="gemini", key="k", pointer_url="wss://p.example", app="notepad"))


def test_live_and_its_tasks_are_not_shown_as_a_typed_task(monkeypatch):
    calls = SimpleNamespace(takers=[])
    monkeypatch.setattr(model_calls, "install", lambda ctx: calls)
    sent.start(SimpleNamespace(request=dict(vendor="gemini", desktop=True, live={"provider": "gemini-live"})))
    assert not calls.takers
    sent.start(SimpleNamespace(request=dict(vendor="gemini", desktop=True)))
    assert len(calls.takers) == 1


def test_the_chatgpt_plan_shows_the_words_its_provider_adds():
    ctx = Ctx()
    ctx.request = {"vendor": "chatgpt"}
    messages = [Message("system", "rules"), Message("user", "hello")]
    Sent(ctx).take(1, messages, [])
    system, items = build_input(messages, [])
    assert "".join(w["text"] for w in ctx.lines[-1]["words"] if w["role"] == "system") == system
    assert ctx.lines[-1]["words"][-1]["text"] == items[-1]["text"]
