"""Scripted live backend for tests and offline benches (no network).

It behaves like a realtime model from the outside: it listens to the audio
it is sent (energy VAD), and when an utterance ends (`silence_ms` of quiet
after speech) it waits `think_s` and calls the next scripted tool. Everything
around it is real: audio path, frame pacing, tools, AX resolver, safety gate,
client execution. Use it to measure Freefall's own overhead; model latency
must come from a real backend.

Spec: `fake:fixture` (the FixtureApp request: search for Jev, then open the
second result), `fake:<name>` for a script in SCRIPTS, or `fake:<anything>`
with a script passed in code.

A script step is `(tool name, args)`, a tool call, or one of the model's own
outputs, so tests reach every path without a microphone or a key:
`("audio_out", {"seconds": 0.2})` speaks a tone (PCM16 24 kHz mono),
`("transcript_out", {"text": ...})` is the agent's words, `("interrupted", {})`
is the server's barge-in (the client drops queued voice).

A turn may also be an async callable `turn(backend) -> steps`, called when
the utterance ends: a script that reacts to what it was sent, as a model
does (`await backend.wait_context(test)` for a screen list, then `click #N`).
"""

from __future__ import annotations

import asyncio
import math
import struct
from typing import AsyncIterator, Sequence

from ..types import Frame, ToolSpec
from .agent import voiced
from .base import LiveEvent, Usage

FIXTURE_SCRIPT: list[list[tuple[str, dict]]] = [
    [("act", {"lines": ['click @"search field"', 'type "Jev"', "press enter"]})],
    [("act", {"lines": ['click @"second result"']}), ("check", {"question": "Is the second result opened?"})],
]

# Named scripts for `fake:<name>` (tests set more by import, never from a request).
SCRIPTS: dict[str, list[list[tuple[str, dict]]]] = {"fixture": FIXTURE_SCRIPT}
# Script steps that are model output, not tool calls.
OUTPUTS = frozenset({"audio_out", "transcript_out", "interrupted"})


def tone(seconds: float, rate: int = 24_000, hz: float = 440.0, amp: float = 0.3) -> bytes:
    """A sine tone as PCM16 LE mono: the fake model's voice."""
    n = max(0, int(seconds * rate))
    return struct.pack(f"<{n}h", *(int(amp * 32767 * math.sin(2 * math.pi * hz * i / rate)) for i in range(n)))


class FakeLiveBackend:
    max_fps = 1.0
    burst_fps = 2.5
    audio_rate = 24_000
    prefers_crops = False
    frames_by_list = True  # as GeminiLiveBackend; False: a backend that gets every frame

    def __init__(self, model: str = "fixture", *, script=None, silence_ms: int = 300, think_s: float = 0.0):
        self.model = model or "fixture"
        self.name = f"fake:{self.model}"
        self.script = list(script if script is not None else FIXTURE_SCRIPT)
        self.silence_s = silence_ms / 1000
        self.think_s = think_s
        self.q: asyncio.Queue[LiveEvent] = asyncio.Queue()
        self.frames_sent = 0
        self.reconnects = 0
        self.results: list[tuple[str, dict]] = []
        self.contexts: list[str] = []  # send_context texts, in order
        self._context_added = asyncio.Event()
        self.takes_context = True  # False: a backend with no context input
        self.system = ""
        self.tools: list[str] = []
        self._speaking = False
        self._quiet_s = 0.0
        self._utterance = 0
        self._calls = 0

    async def connect(self, system: str, tools: Sequence[ToolSpec]) -> None:
        self.system = system
        self.tools = [t.name for t in tools]

    async def send_audio(self, pcm: bytes, rate: int) -> None:
        dur = len(pcm) / 2 / rate
        if voiced(pcm):
            if not self._speaking:
                self._speaking = True
                await self.q.put(LiveEvent("activity", active=True))
            self._quiet_s = 0.0
            return
        if not self._speaking:
            return
        self._quiet_s += dur
        if self._quiet_s >= self.silence_s:
            self._speaking = False
            await self.q.put(LiveEvent("activity", active=False))
            await self.q.put(LiveEvent("transcript_in", text=f"(utterance {self._utterance + 1})", final=True))
            if self._utterance < len(self.script):
                asyncio.get_running_loop().create_task(self._respond(self.script[self._utterance]))
            self._utterance += 1

    async def _respond(self, calls) -> None:
        if self.think_s:
            await asyncio.sleep(self.think_s)
        if callable(calls):
            calls = await calls(self)
        for name, args in calls:
            if name in OUTPUTS:
                await self.q.put(self._output(name, args))
                continue
            self._calls += 1
            await self.q.put(LiveEvent("tool_call", call_id=f"call_{self._calls}", name=name, args=dict(args)))
        await self.q.put(LiveEvent("turn_complete"))

    def _output(self, kind: str, args: dict) -> LiveEvent:
        if kind == "audio_out":
            return LiveEvent("audio_out", audio=tone(float(args.get("seconds", 0.2)), self.audio_rate))
        if kind == "transcript_out":
            return LiveEvent("transcript_out", text=str(args.get("text", "")), final=bool(args.get("final", True)))
        return LiveEvent("interrupted")

    async def send_frame(self, frame: Frame, note: str = "") -> bool:
        self.frames_sent += 1
        return True

    async def send_text(self, text: str) -> None:
        await self.q.put(LiveEvent("transcript_out", text="ok"))
        await self.q.put(LiveEvent("turn_complete"))

    async def send_context(self, text: str) -> bool:
        """Recorded; the fake model never answers context."""
        if not self.takes_context:
            return False
        self.contexts.append(text)
        self._context_added.set()
        return True

    async def wait_context(self, test=None, timeout: float = 10.0) -> str | None:
        """The newest context text sent that passes `test` (any, without one),
        waiting up to `timeout` seconds for one; None when none came."""
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while True:
            self._context_added.clear()
            for text in reversed(self.contexts):
                if test is None or test(text):
                    return text
            left = end - loop.time()
            if left <= 0:
                return None
            try:
                async with asyncio.timeout(left):
                    await self._context_added.wait()
            except TimeoutError:
                pass

    async def send_tool_result(self, call_id: str, name: str, result: dict) -> None:
        self.results.append((name, result))
        await self.q.put(LiveEvent("usage", usage=Usage()))

    async def events(self) -> AsyncIterator[LiveEvent]:
        while True:
            ev = await self.q.get()
            yield ev
            if ev.kind == "closed":
                return

    async def close(self) -> None:
        await self.q.put(LiveEvent("closed"))


def create(model: str, config, silence_ms: int = 300, **kw) -> FakeLiveBackend:
    model = model or "fixture"
    if "script" not in kw and model in SCRIPTS:
        kw["script"] = SCRIPTS[model]
    return FakeLiveBackend(model, silence_ms=silence_ms, **kw)
