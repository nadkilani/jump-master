"""Local MCP control (#27): a coding agent on this PC asks Jump Master for tasks
in the one app the person shares, and the person approves each one in the app.

Off by default (Settings, "Allow a local MCP client"). Two processes, neither
of them a worker:

    bridge.py --mcp-host   the gateway. JumpMaster.exe starts it when the person
                           connects an MCP client from the companion, and ends it
                           on Disconnect, Stop, Esc twice, hiding the companion,
                           a change of app or mode, locking the PC or exiting.
    bridge.py --mcp        the MCP server an MCP host (Claude Code, Codex,
                           Cursor) starts over stdio. It holds nothing: it reads
                           the gateway's endpoint file and forwards each tool call.

The gateway listens on 127.0.0.1 only, on a random port, and takes one JSON line
per connection: {"token", "tool", "args"}. The token is 43 random characters,
new for every connection the person makes, compared in constant time and kept
in the endpoint file in the app's own data folder (owner-only on POSIX; under
%LOCALAPPDATA% on Windows). No outbound network call is made.

What a caller can do: read a text status, ask for one task, or stop the task it
asked for. Nothing else. The gateway never sees a key, a setting, a screenshot
or a step: a task becomes `mcp_task` for the app, which runs it through the
same path as a typed task (pc/features/Mcp.cs): the person's approval dialog,
the app and mode the person chose when connecting, the safety gate, single-use
review, Guide and Dry run posting nothing, Stop and Esc twice. A caller cannot
approve anything, name an app or a mode, widen what is shared or change a
setting: any field but the ones below is refused. Results are the task's
outcome, the reply and the last problem, scrubbed of key-like text and
bounded; never the typed text of a step, field values or the screen.

Fail closed: a missing or wrong token, a malformed line (an HTTP request is
one), an unknown tool, an unexpected argument, a second task while one is
waiting, or a call after the person disconnected is refused and does nothing.
Five wrong tokens end the connection for good.

App to gateway (stdin, JSON lines): the first line {"app", "mode", "endpoint"};
then {"op": "answer", "id", "outcome", "reply", "summary", "problem"} and
{"op": "close"}. End of stdin closes the gateway.
Gateway to app (stdout): mcp_ready, mcp_task {id, text}, mcp_stop {id},
mcp_closed {text}.
"""
import asyncio
import hmac
import json
import os
import re
import secrets
import sys
import threading

from freefall.redact import redact
from freefall_pc import request

LIMIT = 64 * 1024              # longest request line, bytes
READ_TIMEOUT = 10              # seconds to send the request line
RUN_TIMEOUT = 15 * 60          # approval plus the task (the worker's own limit is 140 s)
MAX_TASK = request.MAX_TASK    # as request.core_config: what the wire to the client carries
MAX_WRONG = 5
MODES = {"dry-run": "Dry run", "guide": "Guide", "background": "Background"}
OUTCOMES = ("done", "stopped", "failed", "declined", "refused")
APP_NAME = re.compile(r'[^\\/:*?"<>|\x00-\x1f]{1,200}')
MAX_ROUTINES = 50
MAX_ROUTINE_NAME = 80
TOOLS = {
    "freefall_status": set(),
    "freefall_run_task": {"text"},
    "freefall_stop": set(),
    "freefall_list_routines": set(),
    "freefall_run_routine": {"name"},
}
NOT_CONNECTED = "Jump Master is not accepting MCP tasks. Connect your MCP client from the Jump Master companion."


class Refused(Exception):
    pass


def clean(text, limit):
    """Text for a caller: one string, key-like text scrubbed, bounded."""
    if not isinstance(text, str):
        return ""
    return redact(text)[:limit]


def _clean_routines(items):
    """Sanitized, bounded routine descriptors for the shared app only."""
    if not isinstance(items, list):
        return []
    out, seen = [], set()
    for item in items:
        if len(out) >= MAX_ROUTINES or not isinstance(item, dict):
            continue
        raw = item.get("name")
        if not isinstance(raw, str):
            continue
        raw_name = " ".join(raw.split())[:MAX_ROUTINE_NAME]
        name = clean(raw_name, MAX_ROUTINE_NAME).strip()
        if not raw_name or not name or raw_name.lower() in seen:
            continue
        raw_steps = item.get("steps")
        steps = [clean(s, 120).strip() for s in raw_steps[:20] if isinstance(s, str) and s.strip()] if isinstance(raw_steps, list) else []
        seen.add(raw_name.lower())
        out.append({"name": name, "raw_name": raw_name, "steps": steps})
    return out


def write_endpoint(path, port, token):
    """The endpoint file: owner read and write only where the OS has modes."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"port": port, "token": token, "pid": os.getpid()}, f)
    os.replace(tmp, path)


def remove_endpoint(path):
    try:
        os.remove(path)
    except OSError:
        pass


class Gateway:
    """One connection the person made: one app, one mode, one token."""

    def __init__(self, app, mode, emit, token=None, on_close=None, routines=None):
        if not isinstance(app, str) or not APP_NAME.fullmatch(app) or mode not in MODES:
            raise ValueError("Choose one app and a mode first.")
        self.app, self.mode, self.emit = app, mode, emit
        self.on_close = on_close
        self.routines = _clean_routines(routines)
        self.token = token or secrets.token_urlsafe(32)
        if len(self.token) < 32:
            raise ValueError("token too short")
        self.closed = False
        self.wrong = 0
        self.next_id = 0
        self.waiting = {}      # id -> future of the app's answer
        self.last = None       # the last finished task, for status
        self.server = None
        self.port = None

    async def start(self):
        self.server = await asyncio.start_server(self.connection, "127.0.0.1", 0, limit=LIMIT)
        self.port = self.server.sockets[0].getsockname()[1]
        return self.port

    def close(self, why=""):
        if self.closed:
            return
        self.closed = True
        for fut in self.waiting.values():
            if not fut.done():
                fut.set_result({"outcome": "refused", "problem": "The person disconnected the MCP client."})
        if self.server is not None:
            self.server.close()
        if why:
            self.emit("mcp_closed", why)
        if self.on_close is not None:
            self.on_close()

    # ---- the loopback socket
    async def connection(self, reader, writer):
        try:
            try:
                line = await asyncio.wait_for(reader.readline(), READ_TIMEOUT)
            except (asyncio.TimeoutError, ValueError, ConnectionError):
                line = b""
            try:
                result = {"ok": True, "result": await self.call(self.parse(line), reader)}
            except Refused as exc:
                result = {"ok": False, "error": str(exc)}
            writer.write(json.dumps(result).encode() + b"\n")
            await writer.drain()
        except (ConnectionError, OSError):
            pass
        finally:
            writer.close()

    @staticmethod
    def parse(line):
        if not line.endswith(b"\n") or len(line) > LIMIT:
            raise Refused("malformed request")
        try:
            msg = json.loads(line.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise Refused("malformed request") from None
        return msg

    def authorized(self, token):
        if not isinstance(token, str) or not token.isascii():
            return False
        return hmac.compare_digest(token.encode(), self.token.encode())

    async def call(self, msg, reader=None):
        """One tool call. Refused (raises Refused) unless every check passes."""
        if self.closed:
            raise Refused(NOT_CONNECTED)
        if not isinstance(msg, dict) or set(msg) != {"token", "tool", "args"}:
            raise Refused("malformed request")
        if not self.authorized(msg["token"]):
            self.wrong += 1
            if self.wrong >= MAX_WRONG:
                self.close("A program on this PC used a wrong MCP key " + str(MAX_WRONG) + " times, so Jump Master disconnected the MCP client.")
            raise Refused("unauthorized")
        tool, args = msg["tool"], msg["args"]
        if not isinstance(tool, str) or tool not in TOOLS:
            raise Refused("unknown tool")
        if not isinstance(args, dict) or set(args) != TOOLS[tool]:
            raise Refused("unexpected arguments: this tool takes " + (", ".join(sorted(TOOLS[tool])) or "none"))
        if tool == "freefall_status":
            return self.status()
        if tool == "freefall_stop":
            return self.stop()
        if tool == "freefall_list_routines":
            return self.list_routines()
        if tool == "freefall_run_routine":
            return await self.run_routine(args["name"], reader)
        return await self.run_task(args["text"], reader)

    def status(self):
        return {"app": self.app, "mode": MODES[self.mode],
                "task": "waiting or running" if self.waiting else "none",
                "last": self.last,
                "note": "Each task needs the person's approval in Jump Master. Steps that need a separate "
                        "approval are asked there too. Jump Master works only in this app and mode."}

    def list_routines(self):
        return {"app": self.app, "mode": MODES[self.mode],
                "routines": [{"name": r["name"], "steps": list(r["steps"])} for r in self.routines]}

    def stop(self):
        ids = list(self.waiting)
        for n in ids:
            self.emit("mcp_stop", "", id=n)
        return {"stopping": bool(ids)}

    async def run_routine(self, name, reader=None):
        if not isinstance(name, str) or not name.strip() or len(name) > MAX_ROUTINE_NAME or "\0" in name:
            raise Refused("Give the exact name of a saved routine for this app.")
        if self.mode == "guide":
            raise Refused("Routines run only in Background or Dry run.")
        want = " ".join(name.split())
        exact = [r for r in self.routines if r["name"] == want]
        matches = exact if exact else [r for r in self.routines if r["name"].lower() == want.lower()]
        if not matches:
            raise Refused("No saved routine with that name for " + self.app + ".")
        if len(matches) > 1:
            raise Refused("More than one saved routine matches that name for " + self.app + ".")
        found = matches[0]
        return await self._dispatch("run " + found["raw_name"], reader, routine=found["raw_name"])

    async def run_task(self, text, reader=None):
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TASK or "\0" in text:
            raise Refused("Give a task in plain text, at most " + format(MAX_TASK, ",") + " characters.")
        return await self._dispatch(text.strip(), reader)

    async def _dispatch(self, text, reader=None, routine=None):
        if self.waiting:
            raise Refused("A task is already waiting or running. Wait for its result or call freefall_stop.")
        self.next_id += 1
        n = self.next_id
        fut = asyncio.get_running_loop().create_future()
        self.waiting[n] = fut
        watch = asyncio.ensure_future(self._caller_gone(reader, n)) if reader is not None else None
        try:
            extra = {"routine": routine} if routine is not None else {}
            self.emit("mcp_task", text, id=n, **extra)
            try:
                answer = await asyncio.wait_for(asyncio.shield(fut), RUN_TIMEOUT)
            except asyncio.TimeoutError:
                self.emit("mcp_stop", "", id=n)
                answer = {"outcome": "stopped", "problem": "No result in 15 minutes, so Jump Master stopped waiting."}
        finally:
            self.waiting.pop(n, None)
            if watch is not None:
                watch.cancel()
        result = {"outcome": answer.get("outcome") if answer.get("outcome") in OUTCOMES else "failed",
                  "reply": clean(answer.get("reply"), 2000), "summary": clean(answer.get("summary"), 500),
                  "problem": clean(answer.get("problem"), 500), "app": self.app, "mode": MODES[self.mode]}
        self.last = {k: result[k] for k in ("outcome", "summary", "problem")}
        return result

    async def _caller_gone(self, reader, n):
        """The caller closed its connection while waiting: stop what it asked for."""
        try:
            while await reader.read(4096):
                pass
        except (ConnectionError, OSError, ValueError):
            pass
        if n in self.waiting:
            self.emit("mcp_stop", "", id=n)

    def answer(self, msg):
        """The app's result of task `id` (from the trusted UI pipe)."""
        fut = self.waiting.get(msg.get("id"))
        if fut is not None and not fut.done():
            fut.set_result({k: msg.get(k) for k in ("outcome", "reply", "summary", "problem")})


# ---- bridge.py --mcp-host: the gateway, a child of JumpMaster.exe
def _emit(kind, text="", **attrs):
    from freefall_pc import events
    events.report(kind, text, **attrs)


async def host(stdin, emit=_emit):
    loop = asyncio.get_running_loop()
    first = stdin.readline(LIMIT)
    setup = json.loads(first.decode("utf-8-sig")) if first.strip() else None
    if not isinstance(setup, dict) or not isinstance(setup.get("endpoint"), str) or not setup["endpoint"]:
        raise ValueError("Connect the MCP client from Jump Master.")
    done = asyncio.Event()
    gw = Gateway(setup.get("app"), setup.get("mode"), emit, on_close=done.set, routines=setup.get("routines"))
    await gw.start()
    write_endpoint(setup["endpoint"], gw.port, gw.token)

    def on_line(line):
        try:
            msg = json.loads(line.decode("utf-8", errors="replace"))
        except ValueError:
            return
        if not isinstance(msg, dict):
            return
        if msg.get("op") == "answer":
            gw.answer(msg)
        elif msg.get("op") == "close":
            gw.close()
            done.set()

    # The app may send close long before the pipe yields EOF. Serialize
    # scheduling against host teardown so the reader cannot post to a
    # closed event loop, even if it wakes as asyncio.run is returning.
    dispatch = threading.Lock()

    def read():
        while True:
            try:
                line = stdin.readline(LIMIT + 1)
            except (OSError, ValueError):
                line = b""
            with dispatch:
                if gw.closed:
                    return
                if not line:
                    loop.call_soon_threadsafe(gw.close)
                    return
                loop.call_soon_threadsafe(on_line, line)

    threading.Thread(target=read, name="freefall-mcp-app", daemon=True).start()
    emit("mcp_ready", "", port=gw.port)
    try:
        await done.wait()
    finally:
        with dispatch:
            gw.close()
        remove_endpoint(setup["endpoint"])
    return gw


def host_main():
    from freefall_pc.control import LineReader
    from freefall_pc.worker import scrub_environment
    scrub_environment()  # no FREEFALL_* setting and no key in this process
    try:
        asyncio.run(host(LineReader(0)))
    except (ValueError, KeyError) as exc:
        _emit("mcp_closed", str(exc)[:300])
        sys.exit(1)
    sys.exit(0)


# ---- bridge.py --mcp: the stdio MCP server an MCP host starts
def endpoint_path():
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "FreefallPC", "mcp-endpoint.json")


async def forward(path, tool, args, timeout):
    """One tool call to the gateway. Raises ValueError with the gateway's refusal."""
    try:
        with open(path, encoding="utf-8") as f:
            endpoint = json.load(f)
        port, token = endpoint["port"], endpoint["token"]
        if type(port) is not int or not 0 < port < 65536 or not isinstance(token, str):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError(NOT_CONNECTED) from None
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", port, limit=LIMIT), 5)
    except (OSError, asyncio.TimeoutError):
        raise ValueError(NOT_CONNECTED) from None
    try:
        writer.write(json.dumps({"token": token, "tool": tool, "args": args}).encode() + b"\n")
        await writer.drain()
        line = await asyncio.wait_for(reader.readline(), timeout)
        reply = json.loads(line) if line else None
    except (OSError, ValueError, asyncio.TimeoutError):
        raise ValueError("Jump Master did not answer.") from None
    finally:
        writer.close()
    if not isinstance(reply, dict) or not isinstance(reply.get("ok"), bool):
        raise ValueError("Jump Master did not answer.")
    if not reply["ok"]:
        raise ValueError(str(reply.get("error") or "refused")[:300])
    return reply.get("result")


def build(path=None):
    from mcp.server.fastmcp import FastMCP

    path = path or endpoint_path()
    m = FastMCP("freefall-pc")

    @m.tool()
    async def freefall_status() -> dict:
        """The app and mode the person shares with this MCP client in Jump Master, whether a task is
        waiting or running, and the last result. Text only: no screenshot."""
        return await forward(path, "freefall_status", {}, 10)

    @m.tool()
    async def freefall_list_routines() -> dict:
        """List saved routines available for the app currently shared with this MCP client.
        Names and step descriptions only: no keys, screenshots or other apps."""
        return await forward(path, "freefall_list_routines", {}, 10)

    @m.tool()
    async def freefall_run_task(text: str) -> dict:
        """Ask Jump Master to do one task in the app the person shares, in the mode they chose.
        The person approves it in Jump Master first; steps that need a separate approval are asked
        there too. Returns when the task ends: outcome, reply, summary and problem."""
        return await forward(path, "freefall_run_task", {"text": text}, RUN_TIMEOUT + 30)

    @m.tool()
    async def freefall_run_routine(name: str) -> dict:
        """Ask Jump Master to run one saved routine by exact name in the shared app (Background or
        Dry run). The person approves it in Jump Master first, and each step goes through the same
        safety gate."""
        return await forward(path, "freefall_run_routine", {"name": name}, RUN_TIMEOUT + 30)

    @m.tool()
    async def freefall_stop() -> dict:
        """Stop the task this MCP client asked for."""
        return await forward(path, "freefall_stop", {}, 10)

    return m


def stdio_main(argv):
    path = argv[0] if argv else None
    build(path).run()
