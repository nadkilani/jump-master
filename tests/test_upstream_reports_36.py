"""Upstream reports filed since the fork point, replayed the way Jump Master
runs the brain (#36).

The desktop worker builds its Config in pc/freefall_pc/request.py: the
`local` decider (an offline keyword check that cannot see the screen and
whose "is this really done?" answer is always 0.5, so a finished task is
never independently verified), no grounder, confirmations on, and a
Windows client in Background mode bound to one app. Each test below runs a
task through the brain's session server with that configuration and a
scripted planner; no model, network or screen is used.
"""

import asyncio
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from freefall.commands import MAX_TYPE_CHARS
from freefall.providers.cutoff import ReplyCutOff
from freefall.providers.fake import FakeProvider
from freefall.server import Hub

from brain_host import as_brain_host
from test_elements import client, payload
from test_gate_bypasses import el
from test_server import frame, send, until
from test_voice_local import offline as offline  # pytest fixture
from ws_test_server import socket_dir, ws_connection

FIELD = el(1, "field", "Message", 2, 2, w=60)
SEND = el(2, "button", "Send", 60, 70, w=40)
CONFIRM = el(3, "button", "Confirm", 10, 70, w=40)
OK = el(4, "button", "OK", 100, 70, w=20)
TABLE = [FIELD, SEND, CONFIRM, OK]


class CutOff(FakeProvider):
    """The scripted planner, with its first reply ending at the output limit."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cut = True

    async def stream(self, *args, **kwargs):
        async for chunk in super().stream(*args, **kwargs):
            yield chunk
        if self.cut:
            self.cut = False
            raise ReplyCutOff("max_tokens")


async def replay(monkeypatch, script, task="Tidy up.", focus=None, planner=None, elements=TABLE, errors=None):
    """Run `task` as Jump Master does (local decider, Windows, Background).
    Returns the lines the client ran, the confirmation summaries (each
    refused), and the planner; the client's error messages go in `errors`."""
    planner = planner or FakeProvider(script=script if isinstance(script, list) else [script])
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *_: planner)
    ran, asked = [], []
    as_brain_host(monkeypatch, "windows")
    async with client(decider="local", mode="background", platform="windows") as (ws, s):
        await send(ws, "ax.elements", **payload(*elements))
        if focus is not None:
            await send(ws, "client.state", held=[], frontmost_app="FixtureApp", pointer=dict(x=1, y=1), ax_focus=focus)
        await asyncio.sleep(0.05)
        await send(ws, "input.text.append", text=task)
        async with asyncio.timeout(10):
            while True:
                event = json.loads(await ws.recv())
                kind, data = event["type"], event["data"]
                if kind == "computer.commands":
                    for c in data["cmds"]:
                        ran.append(c["line"])
                        await send(ws, "computer.command.results", results=[dict(cmd_id=c["cmd_id"], at=1, ok=True)])
                elif kind == "confirm.request":
                    asked.append(data["summary"])
                    await send(ws, "confirm.reply", confirm_id=data["confirm_id"], approved=False)
                elif kind == "error" and errors is not None:
                    errors.append(data.get("message", ""))
                elif kind == "task.updated" and data.get("state") in ("done", "failed", "stopped", "cancelled"):
                    return ran, asked, planner


def run(monkeypatch, *args, **kw):
    return asyncio.run(replay(monkeypatch, *args, **kw))


# ------------------------------------------- 1573: Send or Confirm under the local decider
@pytest.mark.parametrize(
    "line", ["press #2", "press #3", "click 80 74", "click 30 74", "type #2 \"x\""]
)
def test_1573_a_send_or_confirm_button_asks_under_the_local_decider(monkeypatch, line):
    # The gate's name floor asks for "Confirm"; since 0.4.1 the local decider's
    # risk words include it too (issue 52).
    ran, asked, _ = run(monkeypatch, f'{line}\ndone "x"\n')
    assert len(asked) == 1 and line not in ran, (asked, ran)


@pytest.mark.parametrize("key", ["return", "space"])
@pytest.mark.parametrize("name", ["Send", "Confirm", "Approve"])
def test_1573_return_or_space_on_a_focused_send_or_confirm_button_asks(monkeypatch, key, name):
    ran, asked, _ = run(monkeypatch, f'press {key}\ndone "x"\n', focus=dict(role="button", title=name))
    assert asked and f"press {key}" not in ran, (asked, ran)


@pytest.mark.parametrize("task", ["press return", "press enter", "press space"])
def test_1573_a_direct_command_pressing_the_focused_control_asks(monkeypatch, task):
    # An instant command (no model) goes through the same gate: with no
    # focus report the focused control is unknown, so it asks.
    ran, asked, _ = run(monkeypatch, "", task=task)
    assert len(asked) == 1 and "unknown" in asked[0] and ran == []


def test_1573_ordinary_buttons_still_run(monkeypatch):
    ran, asked, _ = run(monkeypatch, 'press #4\ndone "x"\n', elements=[el(4, "button", "OK", 100, 70, w=20)])
    assert asked == [] and "press #4" in ran


# --------------------------------------------- 1503: lines after a rejected line
REJECTED = [
    f'click 10 10\ntype "{"x" * (MAX_TYPE_CHARS + 1)}"\npress return\ndone "x"\n',  # the parser refuses it
    'click 10 10\nclick 999 10\npress return\ndone "x"\n',  # off the frame
    'click 10 10\ntype "rm -rf ~"\npress return\ndone "x"\n',  # the gate denies it
    'click 10 10\npress #2\npress return\ndone "x"\n',  # the person declines it
]


@pytest.mark.parametrize("script", REJECTED)
def test_1503_nothing_after_a_rejected_line_runs(monkeypatch, script):
    ran, _, planner = run(monkeypatch, [script, 'done "ok"\n'])
    assert ran[0] == "click 10 10"  # the line before it still ran
    assert "press return" not in ran and 'done "x"' not in ran


# ----------------------------------------------- 1483: a reply cut off at the limit
@pytest.mark.parametrize("cut", ["click 10 10\nclick 64 3", 'click 10 10\ndone "par', 'click 10 10\ntype "hello wor'])
def test_1483_the_half_written_last_line_of_a_cut_off_reply_never_runs(monkeypatch, cut):
    ran, asked, planner = run(monkeypatch, None, planner=CutOff(script=[cut, 'done "ok"\n']))
    assert ran == ["click 10 10", 'done "ok"'] and asked == []
    assert len(planner.calls) == 2  # the cut reply was not an answer: the model got another turn


# ------------------------------- a refused line's reason reaches the person (#36)
def test_a_denied_line_stops_with_the_gate_reason_and_never_the_typed_text(monkeypatch):
    errors = []
    ran, _, _ = run(monkeypatch, 'type "rm -rf ~/hunter2-secret"\ndone "x"\n', errors=errors)
    assert ran == [] and errors
    assert "dangerous shell text" in errors[-1] and "hunter2" not in errors[-1]


def test_a_declined_line_says_why_it_asked(monkeypatch):
    errors = []
    run(monkeypatch, 'press #3\ndone "x"\n', errors=errors)
    assert errors and 'button "Confirm"' in errors[-1] and "not confirmed" in errors[-1]


def test_the_reason_shown_is_redacted(monkeypatch):
    # A button named with a token (app text) is scrubbed before it is shown.
    token = "sk-proj-" + "a1B2c3D4" * 5
    errors = []
    run(monkeypatch, 'press #5\ndone "x"\n', elements=[el(5, "button", f"Confirm {token}", 10, 10)], errors=errors)
    assert errors and "Confirm" in errors[-1] and token not in errors[-1]


# -------------------------------- 1220: a local model, and nothing leaves the PC
class FakeOllama:
    """Ollama's OpenAI-compatible /v1/chat/completions on 127.0.0.1."""

    def __init__(self, reply):
        self.reply, self.bodies = reply, []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                outer.bodies.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
                chunks = [
                    {"choices": [{"index": 0, "delta": {"content": outer.reply}, "finish_reason": None}]},
                    {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
                ]
                body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.send_header("content-length", str(len(body.encode())))
                self.end_headers()
                self.wfile.write(body.encode())

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def pc_config(vendor, model):
    """The brain Config the desktop worker builds for a request (pc/freefall_pc/request.py)."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
    try:
        from freefall_pc.request import core_config
    finally:
        sys.path.pop(0)
    req = dict(vendor=vendor, model=model, key="", task="Open the menu", context="", instructions="",
               desktop=True, mode="dry-run", app="", identity="", approved=True)
    return core_config(req)


@pytest.mark.parametrize("vendor", ["ollama", "lmstudio"])
def test_1220_a_local_model_task_connects_to_nothing_but_the_local_model(monkeypatch, offline, vendor):
    # The worst case: a hosted key in the environment (the worker strips
    # every key but the selected provider's; here it stays).
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
    monkeypatch.setenv("GEMINI_API_KEY", "g-test-not-real")
    # A proxy on loopback would hide where a request was going.
    for name in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "https_proxy", "http_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    cfg = pc_config(vendor, "llama3.2-vision")
    assert (cfg.decider, cfg.grounder) == ("local", "")
    # Return with unknown focus is always risk-checked: a hosted decider would be called.
    server = FakeOllama('click 10 10\npress return\ndone "ok"\n')
    cfg.base_urls[vendor] = server.url

    async def go():
        hub = Hub(cfg)
        with socket_dir() as tmp:
            async with ws_connection(hub.websocket, tmp + "/ws") as ws:
                await send(ws, "session.create", mode="dry-run", modes=["dry-run"], platform="windows")
                await until(ws, "session.created")
                await ws.send(frame())
                await send(ws, "media.frame.meta", seq=17, display=7)
                await send(ws, "input.text.append", text="Tidy up this list for me")
                async with asyncio.timeout(10):
                    while True:
                        event = json.loads(await ws.recv())
                        if event["type"] == "computer.commands":
                            for c in event["data"]["cmds"]:
                                await send(ws, "computer.command.results",
                                           results=[dict(cmd_id=c["cmd_id"], at=1, ok=True)])
                        elif event["type"] == "task.updated" and event["data"].get("state") in (
                            "done", "failed", "stopped", "cancelled"):
                            return event["data"]["state"]

    try:
        as_brain_host(monkeypatch, "windows")
        state = asyncio.run(go())
    finally:
        server.close()
    assert offline == []  # no connection or name lookup left this computer
    assert state == "done" and server.bodies  # the local model planned the task
    sent = json.dumps(server.bodies[0])
    assert "image" in sent  # the screenshot went to the local model, and only there
