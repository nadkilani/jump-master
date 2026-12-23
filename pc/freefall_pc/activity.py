"""The WebSocket wrapper the brain (Hub) talks through. It passes the normal
protocol between the brain and the native client, runs the feature message
hooks in both directions, and projects UI-safe events onto stdout."""
import asyncio
import json
import re

from freefall.providers import fake
from freefall.commands import VERB_ALIASES, parse_line

from . import events, hooks
from .request import control_plan
from .discovery import LIMIT, PICKER_LIMIT

_END = object()
# Drive: the pointer verbs the UI's cursor follows (`cursor` lines).
POINTER_VERBS = frozenset({"move", "click", "double", "drag", "scroll"})


def pointer_verb(line):
    word = re.match(r"\s*([a-zA-Z_]+)", line)
    verb = word[1].lower() if word else ""
    return VERB_ALIASES.get(verb, verb)


def say_problem(ctx):
    """Report the brain's error that waits in ctx.state["brain_problem"], once. The UI's heading
    is the last error and the client lists its refused steps only as it ends, so the reason a
    task ended waits for them (worker.py, session)."""
    text = ctx.state.pop("brain_problem", None)
    if text is not None:
        ctx.state["brain_said"] = True
        events.report("error", text)


class Activity:
    """Pass through the normal protocol. Project only UI-safe events onto stdout."""
    def __init__(self, ws, ctx, memory="", controls=None):
        self.controls = controls
        self.discovery_sent = False
        self.memory = memory
        self.ctx = ctx
        self.ws = ws
        self.frames = {}
        self.pointer_maps = {}
        # A step refused as stale_target: the screen changed, so no summary is shown, until
        # the planner has looked again. False, or the number of the first picture taken
        # after the refusal: steps written from that picture or a later one come from a
        # turn that had the new screen and was told of the refusal.
        self.stale = False
        self.request = ws.request
        self.close = ws.close
        self._queue = asyncio.Queue()

    def _adopt(self):
        """The brain accepted this connection (owner proof checked): it is the task's client now."""
        self.ctx.activity = self
        pending, self.ctx._pending = self.ctx._pending, []
        for msg in pending:
            self.inject(msg)

    async def recv(self):
        # The first message (session.create) carries the owner proof: never hooked.
        return await self.ws.recv()

    def inject(self, msg):
        """A client-to-brain message from a feature: goes to the brain as is
        (a JSON text, or bytes for a binary media frame)."""
        # Tag only injected microphone frames. An unmute before the Hub reads
        # the queue must not revive speech from before the mute.
        if isinstance(msg, bytes) and msg[:1] == b"\x02":
            generation = self.ctx.state.get("live", {}).get("mic_generation", 0)
            self._queue.put_nowait(("microphone", (generation, msg)))
            return
        self._queue.put_nowait(("inject", msg))

    def stop_task(self):
        """Ask the brain to stop the running task, as the user would from a task list."""
        if self.ctx.task_id is not None:
            self.inject(json.dumps({"type": "task.dismiss", "data": {"task_id": self.ctx.task_id}}))

    async def _pump(self):
        try:
            async for msg in self.ws:
                await self._queue.put(("client", msg))
        except Exception as exc:  # noqa: BLE001 - handed to the reader below
            await self._queue.put((_END, exc))
        else:
            await self._queue.put((_END, None))

    async def __aiter__(self):
        # The Hub reads on past session.create only once the owner proof is good.
        self._adopt()
        if self.memory:
            yield json.dumps({"type":"memory.set", "data":{"text":self.memory}})
        pump = asyncio.ensure_future(self._pump())
        try:
            while True:
                origin, msg = await self._queue.get()
                if origin is _END:
                    if msg is not None:
                        raise msg
                    return
                if origin == "inject":
                    yield msg
                    continue
                if origin == "microphone":
                    generation, frame = msg
                    live = self.ctx.state.get("live", {})
                    if (self.ctx.stopping or live.get("input_closed") or live.get("muted")
                            or generation != live.get("mic_generation", 0)):
                        continue
                    yield frame
                    continue
                for out in await self._from_client(msg):
                    yield out
        finally:
            pump.cancel()

    async def _from_client(self, msg):
        if not isinstance(msg, str):
            return [msg]
        try:
            event = json.loads(msg)
        except ValueError:
            return [msg]  # the brain answers a bad event itself
        if not isinstance(event, dict):
            return [msg]
        out, changed = await run_hooks(hooks.registry().client_messages, self.ctx, event)
        for item in out:
            self.observe_client(item)
        return [json.dumps(item) for item in out] if changed else [msg]

    def observe_client(self, event):
        data = event.get("data")
        if not isinstance(data, dict):
            return
        if self.controls and event.get("type")=="ax.elements" and "elements" in data:
            # A worker owns a single authenticated task. This script is
            # generated only from the trusted UI command and table IDs.
            task, mode = self.controls["task"], self.controls["mode"]
            if self.discovery_sent:
                return
            script, matches = control_plan(task, data["elements"], mode)
            if "playbook_role" in self.controls:
                from .features.playbooks import match
                taught = match(task, self.controls["playbook_role"], data["elements"])
                if not taught or not script.startswith(("press #", "point #")):
                    script, matches = 'done "Control changed or ambiguous. Nothing pressed."\n', None
                else:
                    self.ctx.emit("playbook_match", taught[0], role=taught[1])
                self.discovery_sent = True
            if matches is not None:
                self.discovery_sent = True
                # Only an explicit search preloads additional pages, never a guessed match.
                browse = task.strip().lower().startswith(("list controls", "find controls "))
                rows = [dict(name=name, role=role) for _, name, role in matches[:PICKER_LIMIT if browse else LIMIT]]
                events.report("control_list", items=rows[:LIMIT], more=rows[LIMIT:], total=len(matches))
            # A planner may request a fresh turn to check the screen after pressing.
            # Never replay a local action on that verification turn.
            fake.SCRIPTS["controls"] = [script, 'done "Local command completed"\n']
        if event.get("type") == "computer.command.results":
            if any(isinstance(r, dict) and r.get("error") == "stale_target" for r in data.get("results") or []):
                self.stale = max(self.frames, default=0) + 1
        if event.get("type") == "media.frame.meta":
            self.frames[data["seq"]] = data
            # A review of up to 10 minutes can outlive the client's normal 64-frame history.
            # Preserve just geometry (no image, app name or control table).
            if self.ctx.request.get("avoid_toolbar"):
                self.pointer_maps[data["seq"]] = {k: data.get(k) for k in
                                                   ("width", "height", "region", "display", "scale")}
                if len(self.pointer_maps) > 8192:
                    del self.pointer_maps[next(iter(self.pointer_maps))]
            if len(self.frames) > 16:
                del self.frames[next(iter(self.frames))]

    async def send(self, msg):
        if not isinstance(msg, str):
            for fn in hooks.registry().brain_media:
                try:
                    result = await hooks.call(fn, self.ctx, msg)
                except Exception as exc:  # noqa: BLE001 - a feature never ends the session
                    events.log("media hook " + getattr(fn, "__qualname__", "?") + " failed: " + repr(exc)[:300])
                    continue
                if result is hooks.DROP:
                    return
            await self.ws.send(msg)
            return
        event = json.loads(msg)
        # Hooks track sent IDs for future correction and confirmation.
        # A Stop already in the pipe must not add a phantom history entry.
        if event.get("type") == "computer.commands":
            channel = self.ctx.control_channel
            if self.ctx.stopping or (channel is not None and not await channel.before_commands(self.ctx)):
                return
        out, changed = await run_hooks(hooks.registry().brain_messages, self.ctx, event)
        for item in out:
            if not await self.dispatch_ready(item):
                return
            self.cursor(item)
            await self.ws.send(json.dumps(item) if changed else msg)
            self.project(item)

    async def deliver(self, msg):
        """A brain-to-client message from a feature: sent as is and projected."""
        event = json.loads(msg)
        if not await self.dispatch_ready(event):
            return
        await self.ws.send(msg)
        self.project(event)

    async def commands_enabled(self):
        channel = self.ctx.control_channel
        if channel is None:
            await asyncio.sleep(0)  # allow already queued callbacks without a pipe
        elif not await channel.before_commands(self.ctx):
            return False
        return not self.ctx.stopping

    async def dispatch_ready(self, event):
        if event.get("type") != "computer.commands":
            return True
        if await self.batch_current(event):
            return True
        from .features.correction import withdrawn

        withdrawn(self.ctx, event)
        return False

    async def batch_current(self, event):
        """Check both command routes after any asynchronous toolbar work."""
        if self.ctx.stopping or not await self.toolbar_ready(event):
            return False
        if not await self.commands_enabled():
            return False
        correction = self.ctx.state.get("correction", {})
        if correction.get("frozen"):
            return False
        retired = correction.get("superseded_ids")
        return not retired or not any(
            isinstance(cmd, dict) and isinstance(cmd.get("cmd_id"), str) and cmd["cmd_id"] in retired
            for cmd in (event.get("data") or {}).get("cmds", ())
        )

    async def toolbar_ready(self, event):
        if (not self.ctx.request.get("avoid_toolbar") or self.ctx.request.get("mode") != "drive"
                or event.get("type") != "computer.commands"):
            return True
        from .features.toolbar import clear
        points = []
        for cmd in (event.get("data") or {}).get("cmds", ()):
            if not isinstance(cmd, dict) or not isinstance(cmd.get("line"), str):
                continue
            verb = pointer_verb(cmd["line"])
            if verb not in POINTER_VERBS:
                continue
            points.append(self.screen_point(cmd))
            if verb == "drag":
                parsed = parse_line(cmd["line"])
                args = getattr(parsed, "args", {})
                points.append(self.screen_point(dict(cmd, target={"x": args.get("x2"), "y": args.get("y2")})))
        if self.ctx.stopping:
            return False
        # Moving the bar is a courtesy to the click, never a reason to end
        # the task: a point that cannot be mapped is left out, and a bar that
        # did not move (the person is using it, or the UI was slow to answer)
        # lets the commands go as they did before this check existed.
        points = [p for p in points if p is not None]
        if points:
            await clear(self.ctx, points)
        return not self.ctx.stopping

    def screen_point(self, cmd):
        """A command's target in physical screen pixels, as the client will use
        it (frame pixel centre mapped into the frame's region), or None."""
        point, frame = cmd.get("target"), self.frames.get(cmd.get("frame_seq"))
        if frame is None:
            frame = self.pointer_maps.get(cmd.get("frame_seq"))
        if not isinstance(point, dict) or not isinstance(frame, dict):
            return None
        x, y = point.get("x"), point.get("y")
        w, h, region = frame.get("width"), frame.get("height"), frame.get("region")
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (x, y, w, h)) or w <= 0 or h <= 0:
            return None
        if region is None:
            scale = frame.get("scale")
            if frame.get("display") != 1 or not isinstance(scale, (int, float)) or scale <= 0:
                return None
            region = [0, 0, w / scale, h / scale]
        if not (isinstance(region, list) and len(region) == 4
                and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in region)):
            return None
        return (round(region[0] + (x + 0.5) * region[2] / w), round(region[1] + (y + 0.5) * region[3] / h))

    def cursor(self, event):
        """Drive: tell the UI where the real pointer goes, just before the client moves it."""
        if self.ctx.request.get("mode") != "drive" or event.get("type") != "computer.commands":
            return
        for cmd in (event.get("data") or {}).get("cmds") or []:
            if not isinstance(cmd, dict) or not isinstance(cmd.get("line"), str):
                continue
            verb = pointer_verb(cmd["line"])
            if verb not in POINTER_VERBS:
                continue
            at = self.screen_point(cmd)
            if at is not None:
                events.report("cursor", "", x=at[0], y=at[1], state=verb)

    def project(self, event):
        kind, data = event["type"], event["data"]
        if isinstance(event.get("session"), str):
            self.ctx.session = event["session"]
        if kind == "task.updated" and "task_id" in data:
            self.ctx.task_id = data["task_id"]
        if kind in ("say", "computer.commands"):
            say_problem(self.ctx)  # the task went on after it
        if kind == "say":
            events.report("reply", data["text"])
        elif kind == "task.updated" and not self.stale and data.get("state") == "done" and data.get("notes"):
            events.report("summary", data["notes"][-1])
        elif kind == "error":
            if not self.ctx.stopping:  # stopping a task can race the brain's last answer
                from .features.setup_check import task_problem
                say_problem(self.ctx)
                self.ctx.state["brain_problem"] = task_problem(
                    str(data.get("message", "The task failed.")), self.ctx.request.get("key"))
                if self.ctx.request.get("live"):
                    say_problem(self.ctx)  # a Live session goes on after it
        elif kind == "computer.commands":
            for cmd in data["cmds"]:
                line = cmd["line"]
                seen = cmd.get("frame_seq")
                if self.stale and type(seen) is int and seen >= self.stale:
                    self.stale = False
                if line.split(" ", 1)[0] not in ("say", "done", "wait", "answer"):
                    events.report("step", line)
                point, frame = cmd.get("target"), self.frames.get(cmd.get("frame_seq"))
                # Verbs a feature draws in the UI itself (ctx.state["ui_draws"]) get no pointer too.
                # A frame with a region (an app, a chosen display) is on any display (issue 23).
                if (point and frame and frame.get("width") and frame.get("height") and frame.get("scale")
                        and (frame.get("region") or frame.get("display") == 1)
                        and line.split(" ", 1)[0] not in self.ctx.state.get("ui_draws", ())):
                    x, y = point.get("x"), point.get("y")
                    if isinstance(x, (int, float)) and isinstance(y, (int, float)):
                        region = frame.get("region") or [0, 0, frame["width"]/frame["scale"], frame["height"]/frame["scale"]]
                        label = re.search(r'^point (?:#\d+|\d+ \d+) "(.+)"$', line)
                        events.report("point", label[1][:76] if label else "", x=round(region[0]+x*region[2]/frame["width"]),
                                      y=round(region[1]+y*region[3]/frame["height"]))


async def run_hooks(registered, ctx, event):
    """Run message hooks over one event. Returns (events, changed). A hook that
    raises is logged and skipped: the event goes on as it was."""
    current, changed = [event], False
    for types, fn in registered:
        following = []
        for item in current:
            if types is not None and (not isinstance(item, dict) or item.get("type") not in types):
                following.append(item)
                continue
            changed = True  # a hook may have changed the dict in place
            try:
                result = await hooks.call(fn, ctx, item)
            except Exception as exc:  # noqa: BLE001 - a feature never ends the session
                events.log("message hook " + getattr(fn, "__qualname__", "?") + " failed: " + repr(exc)[:300])
                following.append(item)
                continue
            if result is None:
                following.append(item)
            elif result is hooks.DROP:
                pass
            elif isinstance(result, dict):
                following.append(result)
            elif isinstance(result, list) and all(isinstance(r, dict) for r in result):
                following.extend(result)
            else:
                events.log("message hook " + getattr(fn, "__qualname__", "?") + " returned an invalid value")
                following.append(item)
        current = following
    return current, changed
