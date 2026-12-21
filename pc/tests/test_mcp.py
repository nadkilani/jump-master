"""Local MCP control (#27): the gateway JumpMaster.exe starts (bridge.py
--mcp-host) and the stdio server an MCP host starts (bridge.py --mcp).

Each property is tested here: loopback only with a random key checked in
constant time; a wrong or missing key, a malformed line, an unknown tool or an
unexpected argument is refused and does nothing; no task starts without the
person's answer in the app; a caller cannot name an app or a mode, approve a
step or change a setting; results carry no typed text or keys; and a step the
gate asks about is declined in the app, not by the caller. The app side
(approval dialog, binding to the chosen app and mode, disconnect on Stop, Esc
twice, lock) is pc/features/Mcp.cs and its Check_Mcp."""
import asyncio
import json
import os
import stat
import subprocess
import sys

import pytest

from freefall_pc.features import mcp
from harness import PC, script_client
from mock_model import MockModel

posix = pytest.mark.skipif(sys.platform == "win32", reason="script clients and file modes are POSIX")


class Gw:
    """A gateway in this test's loop; `emitted` is what the app would read."""

    def __init__(self, mode="guide", app="notepad"):
        self.emitted = []
        self.gw = mcp.Gateway(app, mode, lambda kind, text="", **a: self.emitted.append(dict(kind=kind, text=text, **a)))

    async def __aenter__(self):
        await self.gw.start()
        return self

    async def __aexit__(self, *exc):
        self.gw.close()

    async def raw(self, data, read=True):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.gw.port)
        writer.write(data)
        await writer.drain()
        if not data.endswith(b"\n"):
            writer.write_eof()  # a line that never ends
        try:
            line = await asyncio.wait_for(reader.readline(), 10) if read else b""
        finally:
            writer.close()
        return json.loads(line) if line else None

    async def call(self, tool, args=None, token=None, **extra):
        msg = {"token": self.gw.token if token is None else token, "tool": tool, "args": {} if args is None else args}
        msg.update(extra)
        return await self.raw(json.dumps(msg).encode() + b"\n")

    def tasks(self):
        return [e for e in self.emitted if e["kind"] == "mcp_task"]


def test_the_key_is_long_and_random_and_the_socket_is_loopback_only():
    async def run():
        async with Gw() as a, Gw() as b:
            assert len(a.gw.token) >= 32 and a.gw.token != b.gw.token
            for g in (a, b):
                assert all(s.getsockname()[0] == "127.0.0.1" for s in g.gw.server.sockets)
    asyncio.run(run())


@pytest.mark.parametrize("token", ["", "x" * 43, None, 12345, ["t"], "\u00e9" * 43])
def test_a_wrong_or_missing_key_is_refused_and_does_nothing(token):
    async def run():
        async with Gw(mode="background") as g:
            for tool, args in (("freefall_run_task", {"text": "Click Export"}), ("freefall_stop", {}), ("freefall_status", {})):
                msg = {"token": token, "tool": tool, "args": args} if token is not None else {"tool": tool, "args": args}
                reply = await g.raw(json.dumps(msg).encode() + b"\n")
                assert reply["ok"] is False and reply["error"] in ("unauthorized", "malformed request")
            assert g.emitted == []
    asyncio.run(run())


def test_five_wrong_keys_disconnect_for_good():
    async def run():
        async with Gw() as g:
            for _ in range(mcp.MAX_WRONG):
                assert (await g.call("freefall_status", token="wrong" * 10))["error"] == "unauthorized"
            assert [e["kind"] for e in g.emitted] == ["mcp_closed"]
            # Even the right key does nothing now: the person connects again from the app.
            await g.gw.call({"token": g.gw.token, "tool": "freefall_run_task", "args": {"text": "x"}})
    with pytest.raises(mcp.Refused, match="not accepting"):
        asyncio.run(run())


@pytest.mark.parametrize("data", [
    b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n",
    b"POST /mcp HTTP/1.1\r\nAuthorization: Bearer x\r\n\r\n{}",
    b"not json\n", b"[1, 2]\n", b"{}\n", b'{"token": "t"}\n', b"\xff\xfe\n",
    b'{"token": "t", "tool": "freefall_status", "args": {}}',   # no end of line
])
def test_malformed_requests_are_refused(data):
    async def run():
        async with Gw() as g:
            reply = await g.raw(data)
            assert reply == {"ok": False, "error": "malformed request"}
            assert g.emitted == []
    asyncio.run(run())


@pytest.mark.parametrize("tool,args", [
    ("freefall_act", {"lines": ["press #2"]}),
    ("freefall_decide", {"questions": []}),
    ("freefall_set_mode", {"mode": "background"}),
    ("review", {"id": "x", "approve": True}),
    ("settings", {}), ("", {}), (None, {}),
    # A caller cannot name an app, a mode, an approval or a model for its task.
    ("freefall_run_task", {"text": "Click Export", "app": "calc"}),
    ("freefall_run_task", {"text": "Click Export", "mode": "background"}),
    ("freefall_run_task", {"text": "Click Export", "approved": True}),
    ("freefall_run_task", {"text": "Click Export", "provider": "openai:gpt-4.1"}),
    ("freefall_run_task", {}),
    ("freefall_run_task", {"text": ""}),
    ("freefall_run_task", {"text": "x" * 32001}),  # past what the wire to the client carries
    ("freefall_run_task", {"text": ["Click Export"]}),
    ("freefall_run_task", "Click Export"),
    ("freefall_status", {"verbose": True}),
])
def test_unknown_tools_and_unexpected_arguments_are_refused(tool, args):
    async def run():
        async with Gw(mode="guide") as g:
            reply = await g.call(tool, args)
            assert reply["ok"] is False, reply
            assert g.emitted == []
    asyncio.run(run())


def test_an_extra_field_in_the_request_is_refused():
    async def run():
        async with Gw() as g:
            reply = await g.call("freefall_run_task", {"text": "Click Export"}, approve=True)
            assert reply == {"ok": False, "error": "malformed request"} and g.emitted == []
    asyncio.run(run())


async def _answer_when_asked(g, answer):
    for _ in range(500):
        if g.tasks():
            break
        await asyncio.sleep(0.01)
    [task] = g.tasks()
    g.gw.answer(dict(answer, op="answer", id=task["id"]))
    return task


def test_no_task_runs_without_the_person_and_a_declined_task_says_so():
    async def run():
        async with Gw(mode="guide") as g:
            pending = asyncio.ensure_future(g.call("freefall_run_task", {"text": "Show me the Export button"}))
            task = await _answer_when_asked(g, {"outcome": "declined", "problem": "The person did not approve this task."})
            reply = await pending
            # The app only got the text: the app and mode are the ones the person chose.
            assert set(task) == {"kind", "text", "id"} and task["text"] == "Show me the Export button"
            assert reply["ok"] and reply["result"]["outcome"] == "declined"
            assert reply["result"]["app"] == "notepad" and reply["result"]["mode"] == "Guide"
            status = (await g.call("freefall_status"))["result"]
            assert status["mode"] == "Guide" and status["last"]["outcome"] == "declined" and status["task"] == "none"
    asyncio.run(run())


def test_one_task_at_a_time_and_stop_reaches_the_app():
    async def run():
        async with Gw(mode="background") as g:
            pending = asyncio.ensure_future(g.call("freefall_run_task", {"text": "Click Export"}))
            while not g.tasks():
                await asyncio.sleep(0.01)
            second = await g.call("freefall_run_task", {"text": "Click Save"})
            assert second["ok"] is False and len(g.tasks()) == 1
            assert (await g.call("freefall_stop"))["result"] == {"stopping": True}
            assert any(e["kind"] == "mcp_stop" and e["id"] == g.tasks()[0]["id"] for e in g.emitted)
            g.gw.answer({"op": "answer", "id": g.tasks()[0]["id"], "outcome": "stopped"})
            assert (await pending)["result"]["outcome"] == "stopped"
    asyncio.run(run())


def test_disconnecting_refuses_a_waiting_task_and_every_later_call():
    async def run():
        async with Gw(mode="background") as g:
            pending = asyncio.ensure_future(g.call("freefall_run_task", {"text": "Click Export"}))
            while not g.tasks():
                await asyncio.sleep(0.01)
            g.gw.close()
            assert (await pending)["result"]["outcome"] == "refused"
            with pytest.raises(mcp.Refused):
                await g.gw.call({"token": g.gw.token, "tool": "freefall_status", "args": {}})
    asyncio.run(run())


def test_a_caller_that_goes_away_stops_its_task():
    async def run():
        async with Gw(mode="background") as g:
            reader, writer = await asyncio.open_connection("127.0.0.1", g.gw.port)
            msg = {"token": g.gw.token, "tool": "freefall_run_task", "args": {"text": "Click Export"}}
            writer.write(json.dumps(msg).encode() + b"\n")
            await writer.drain()
            while not g.tasks():
                await asyncio.sleep(0.01)
            writer.close()
            for _ in range(200):
                if any(e["kind"] == "mcp_stop" for e in g.emitted):
                    break
                await asyncio.sleep(0.01)
            assert any(e["kind"] == "mcp_stop" for e in g.emitted)
    asyncio.run(run())


def test_results_carry_no_keys_and_are_bounded():
    async def run():
        async with Gw(mode="background") as g:
            pending = asyncio.ensure_future(g.call("freefall_run_task", {"text": "Click Export"}))
            secret = "sk-" + "a1B2" * 12
            await _answer_when_asked(g, {"outcome": "done", "reply": "Your key is " + secret + " " + "x" * 5000,
                                         "summary": "Exported", "problem": None, "steps": ['type "hunter2"']})
            result = (await pending)["result"]
            assert secret not in json.dumps(result) and "hunter2" not in json.dumps(result)
            assert len(result["reply"]) <= 2000 and result["outcome"] == "done"
            assert set(result) == {"outcome", "reply", "summary", "problem", "app", "mode"}
    asyncio.run(run())


def test_the_gateway_refuses_a_bad_setup():
    for app, mode in (("", "guide"), ("a/b", "guide"), ("notepad", "drive"), ("notepad", None), (None, "guide")):
        with pytest.raises(ValueError):
            mcp.Gateway(app, mode, lambda *a, **k: None)


# ---- the two processes, as JumpMaster.exe and an MCP host start them
def _python():
    return [sys.executable, "-I", "-B", str(PC / "bridge.py")]


def _host(tmp_path, app="notepad", mode="guide"):
    endpoint = tmp_path / "FreefallPC" / "mcp-endpoint.json"
    env = dict(os.environ, FREEFALL_SECRET_TEST="x", OPENAI_API_KEY="sk-not-for-mcp")
    proc = subprocess.Popen(_python() + ["--mcp-host"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=env)
    proc.stdin.write(json.dumps({"app": app, "mode": mode, "endpoint": str(endpoint)}).encode() + b"\n")
    proc.stdin.flush()
    ready = json.loads(proc.stdout.readline())
    assert ready["kind"] == "mcp_ready", ready
    return proc, endpoint


class Stdio:
    """An MCP host speaking JSON-RPC to bridge.py --mcp over stdio."""

    def __init__(self, endpoint):
        self.proc = subprocess.Popen(_python() + ["--mcp", str(endpoint)], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.n = 0
        init = self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                           "clientInfo": {"name": "test", "version": "1"}})
        assert init["result"]["serverInfo"]["name"] == "freefall-pc"
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def send(self, msg):
        self.proc.stdin.write(json.dumps(msg).encode() + b"\n")
        self.proc.stdin.flush()

    def request(self, method, params=None):
        self.n += 1
        self.send({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}})
        while True:
            msg = json.loads(self.proc.stdout.readline())
            if msg.get("id") == self.n:
                return msg

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(10)


@posix
def test_the_host_writes_an_owner_only_endpoint_and_removes_it_when_the_app_goes(tmp_path):
    proc, endpoint = _host(tmp_path)
    try:
        data = json.loads(endpoint.read_text())
        assert set(data) == {"port", "token", "pid"} and len(data["token"]) >= 32
        assert stat.S_IMODE(endpoint.stat().st_mode) == 0o600
    finally:
        proc.stdin.close()  # the app is gone
        assert proc.wait(10) == 0
    assert not endpoint.exists()


@posix
def test_an_mcp_host_lists_three_tools_and_a_task_waits_for_the_app(tmp_path):
    proc, endpoint = _host(tmp_path, mode="dry-run")
    shim = Stdio(endpoint)
    try:
        tools = shim.request("tools/list")["result"]["tools"]
        assert sorted(t["name"] for t in tools) == [
            "freefall_list_routines", "freefall_run_routine", "freefall_run_task", "freefall_status", "freefall_stop",
        ]
        status = shim.request("tools/call", {"name": "freefall_status", "arguments": {}})["result"]
        assert not status.get("isError") and "Dry run" in json.dumps(status)
        bad = shim.request("tools/call", {"name": "freefall_act", "arguments": {"lines": ["press #2"]}})
        assert bad.get("error") or bad["result"].get("isError")
        shim.send({"jsonrpc": "2.0", "id": 99, "method": "tools/call",
                   "params": {"name": "freefall_run_task", "arguments": {"text": "Click Export"}}})
        asked = json.loads(proc.stdout.readline())
        assert asked["kind"] == "mcp_task" and asked["text"] == "Click Export"
        proc.stdin.write(json.dumps({"op": "answer", "id": asked["id"], "outcome": "declined",
                                     "problem": "The person did not approve this task."}).encode() + b"\n")
        proc.stdin.flush()
        while True:
            msg = json.loads(shim.proc.stdout.readline())
            if msg.get("id") == 99:
                break
        assert "declined" in json.dumps(msg["result"])
    finally:
        proc.stdin.write(b'{"op": "close"}\n')
        proc.stdin.flush()
        assert proc.wait(10) == 0
        shim.close()
    assert not endpoint.exists()


@posix
def test_with_nothing_connected_every_tool_says_so(tmp_path):
    shim = Stdio(tmp_path / "missing.json")
    try:
        reply = shim.request("tools/call", {"name": "freefall_status", "arguments": {}})
        assert reply["result"]["isError"] and "not accepting" in json.dumps(reply["result"])
    finally:
        shim.close()


def test_the_host_scrubs_keys_and_settings_first(monkeypatch):
    from freefall_pc import worker
    seen = []
    monkeypatch.setattr(worker, "scrub_environment", lambda: seen.append("scrub"))
    monkeypatch.setattr(mcp, "host", lambda stdin: seen.append("host") or asyncio.sleep(0))
    with pytest.raises(SystemExit):
        mcp.host_main()
    assert seen == ["scrub", "host"]


# ---- a task an MCP client asked for goes through the same review as any task
def _fake_client(bridge, tmp_path):
    return script_client(tmp_path, f"os.execv({str(bridge.client)!r}, [{str(bridge.client)!r}] + sys.argv[1:] + ['--fake'])\n")


@posix
def test_a_step_the_gate_asks_about_is_declined_in_the_app_and_nothing_is_posted(bridge, tmp_path):
    """The app relays an MCP task as an ordinary approved request in the chosen
    app and mode (Mcp.cs). The gate asks about the risky step; the person
    declines it in the review window; nothing reaches the app and the caller
    is told why. The caller had no way to answer the review."""
    async def run():
        async with Gw(mode="background") as g:
            pending = asyncio.ensure_future(g.call("freefall_run_task", {"text": "Send the transfer"}))
            while not g.tasks():
                await asyncio.sleep(0.01)
            task = g.tasks()[0]

            def app_runs_it():
                with MockModel(plan=['type "Transfer 500 dollars to account 1234"\nkey enter', 'done "sent"'], risk=10) as m:
                    w = bridge.start(client=_fake_client(bridge, tmp_path), vendor="ollama", model="m", key="",
                                     base_url=m.url, decider="structured:ollama:judge",
                                     mode=g.gw.mode, app=g.gw.app, identity="4242-1", task=task["text"])
                    review = w.wait_kind("review", timeout=60)
                    w.send("review", id=review["id"], approve=False)
                    w.finish()
                    return w

            w = await asyncio.to_thread(app_runs_it)
            assert w.commands() == [] and w.results() == []
            problems = w.texts("error")
            g.gw.answer({"op": "answer", "id": task["id"], "outcome": "stopped", "problem": problems[-1] if problems else ""})
            result = (await pending)["result"]
            assert result["outcome"] == "stopped" and result["problem"]
            assert "1234" not in json.dumps(result)
    asyncio.run(run())


def test_host_exits_and_removes_endpoint_after_max_wrong_tokens(tmp_path):
    """Five wrong tokens close the gateway, unblock host(), and remove the endpoint file."""
    import threading

    endpoint = tmp_path / "mcp-endpoint.json"
    emitted = []

    class FakeStdin:
        def __init__(self):
            self.sent = False
            self.gate = threading.Event()

        def readline(self, limit=-1):
            if not self.sent:
                self.sent = True
                return (json.dumps({"app": "notepad", "mode": "guide", "endpoint": str(endpoint)}) + "\n").encode()
            self.gate.wait(5)
            return b""

    async def run():
        stdin = FakeStdin()
        ready = asyncio.Event()
        port = []

        def emit(kind, text="", **attrs):
            emitted.append((kind, text, attrs))
            if kind == "mcp_ready":
                port.append(attrs["port"])
                ready.set()

        task = asyncio.ensure_future(mcp.host(stdin, emit=emit))
        try:
            await asyncio.wait_for(ready.wait(), 5)
            assert endpoint.is_file()
            for _ in range(mcp.MAX_WRONG):
                reader, writer = await asyncio.open_connection("127.0.0.1", port[0])
                writer.write(json.dumps({"token": "wrong", "tool": "freefall_status", "args": {}}).encode() + b"\n")
                await writer.drain()
                reply = json.loads(await asyncio.wait_for(reader.readline(), 5))
                writer.close()
                assert reply == {"ok": False, "error": "unauthorized"}
            # host() finishes on its own without waiting for stdin EOF, and cleans up the file.
            await asyncio.wait_for(task, 5)
            assert not endpoint.exists()
            assert any(kind == "mcp_closed" for kind, _, _ in emitted)
        finally:
            stdin.gate.set()
            if not task.done():
                task.cancel()
    asyncio.run(run())


def test_mcp_lists_and_runs_saved_routines_safely():
    """MCP clients can list routines for the shared app and request one by exact name."""
    async def run():
        emitted = []
        gw = mcp.Gateway(
            "notepad",
            "background",
            lambda kind, text="", **attrs: emitted.append((kind, text, attrs)),
            routines=[
                {"name": "Export PDF", "steps": ['Press button "Export"', 'Press button "Save"']},
                {"name": "Export PDF", "steps": ["duplicate ignored"]},
            ],
        )
        listed = await gw.call({"token": gw.token, "tool": "freefall_list_routines", "args": {}})
        assert listed == {
            "app": "notepad",
            "mode": "Background",
            "routines": [{"name": "Export PDF", "steps": ['Press button "Export"', 'Press button "Save"']}],
        }
        with pytest.raises(mcp.Refused, match="No saved routine"):
            await gw.call({"token": gw.token, "tool": "freefall_run_routine", "args": {"name": "Unknown"}})

        pending = asyncio.ensure_future(
            gw.call({"token": gw.token, "tool": "freefall_run_routine", "args": {"name": "  export pdf "}})
        )
        await asyncio.sleep(0)
        assert emitted == [("mcp_task", "run Export PDF", {"id": 1, "routine": "Export PDF"})]
        gw.answer({"op": "answer", "id": 1, "outcome": "done", "summary": "Exported"})
        res = await pending
        assert res["outcome"] == "done" and res["summary"] == "Exported"

        guide_gw = mcp.Gateway("notepad", "guide", lambda *a, **k: None, routines=[{"name": "Export PDF", "steps": []}])
        with pytest.raises(mcp.Refused, match="Background or Dry run"):
            await guide_gw.call({"token": guide_gw.token, "tool": "freefall_run_routine", "args": {"name": "Export PDF"}})

        # Unicode names that collapse under casefold() stay distinct like Routines.cs RoutineKey.
        uni_emitted = []
        uni_gw = mcp.Gateway(
            "notepad",
            "background",
            lambda kind, text="", **attrs: uni_emitted.append((kind, text, attrs)),
            routines=[
                {"name": "Straße", "steps": ['Press button "A"']},
                {"name": "Strasse", "steps": ['Press button "B"']},
            ],
        )
        uni_list = await uni_gw.call({"token": uni_gw.token, "tool": "freefall_list_routines", "args": {}})
        assert [r["name"] for r in uni_list["routines"]] == ["Straße", "Strasse"]
        p2 = asyncio.ensure_future(uni_gw.call({"token": uni_gw.token, "tool": "freefall_run_routine", "args": {"name": "Strasse"}}))
        await asyncio.sleep(0)
        assert uni_emitted == [("mcp_task", "run Strasse", {"id": 1, "routine": "Strasse"})]
        uni_gw.answer({"op": "answer", "id": 1, "outcome": "done"})
        await p2

        # A routine whose display name is redacted still dispatches the original name to the desktop app.
        red_emitted = []
        red_gw = mcp.Gateway(
            "notepad",
            "background",
            lambda kind, text="", **attrs: red_emitted.append((kind, text, attrs)),
            routines=[{"name": "Review cookie: chocolate chip", "steps": ['Press button "Open"']}],
        )
        red_list = await red_gw.call({"token": red_gw.token, "tool": "freefall_list_routines", "args": {}})
        shown_name = red_list["routines"][0]["name"]
        assert "chocolate" not in shown_name
        p3 = asyncio.ensure_future(red_gw.call({"token": red_gw.token, "tool": "freefall_run_routine", "args": {"name": shown_name}}))
        await asyncio.sleep(0)
        assert red_emitted == [("mcp_task", "run Review cookie: chocolate chip", {"id": 1, "routine": "Review cookie: chocolate chip"})]
        red_gw.answer({"op": "answer", "id": 1, "outcome": "done"})
        await p3
    asyncio.run(run())


def test_late_pipe_eof_after_session_close(tmp_path, monkeypatch):
    """A lock can close the gateway before its stdin reader sees EOF."""
    import threading

    endpoint = tmp_path / "fixture.json"
    eof = threading.Event()
    attempts = []

    class Pipe:
        reader = None

        def readline(self, limit):
            if threading.current_thread() is threading.main_thread():
                return json.dumps({"app": "fixture", "mode": "dry-run", "endpoint": str(endpoint)}).encode()
            if self.reader is None:
                self.reader = threading.current_thread()
                return b'{"op":"close"}\n'
            eof.wait(10)
            return b""

    pipe = Pipe()

    async def run():
        loop = asyncio.get_running_loop()
        schedule = loop.call_soon_threadsafe

        def track(*args, **kwargs):
            if loop.is_closed():
                attempts.append("closed")
                return
            return schedule(*args, **kwargs)

        monkeypatch.setattr(loop, "call_soon_threadsafe", track)
        return await asyncio.wait_for(mcp.host(pipe, emit=lambda *a, **kw: None), 5)

    try:
        gateway = asyncio.run(run())
        assert gateway.closed and not endpoint.exists()
    finally:
        eof.set()
        if pipe.reader is not None:
            pipe.reader.join(5)
    assert not pipe.reader.is_alive() and not attempts
