"""Measure Live interruption at the last label wait and after mock receipt.

Use the real dry-run Session, safety gate and WireSink. Its entire transport
is an in-memory recorder. Neither shadow ticket can affect a tool result.
"""

import asyncio
import json
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

from freefall.config import Config
from freefall.live.agent import LiveAgent
from freefall.live.base import LiveEvent
from freefall.live.fake import FakeLiveBackend
from freefall.live.resolve import Found
from freefall.server.session import Session
from freefall.types import Frame

from .interrupt import Watch
from .interrupted_probe import CALL, CUES, hold

EVENTS = {**CUES, "stop": LiveEvent("transcript_in", text="stop", final=True)}


async def probe(cue: str, after_receipt: bool) -> dict:
    if os.environ.get("FREEFALL_FAKE_SCRIPT_FILE"):
        raise RuntimeError("unset external fake script for the isolated probe")
    entered, release = asyncio.Event(), asyncio.Event()
    admission, attribution = Watch(), Watch()
    posts = []
    working = False

    async def record(raw):
        nonlocal working
        message = json.loads(raw)
        kind, data = message["type"], message["data"]
        if kind == "computer.label.updated" and data["label"] == "Working":
            working = True
            if not after_receipt:
                entered.set()
                await release.wait()
        elif kind == "computer.commands":
            (item,) = data["cmds"]
            if not working or item["mode"] != "dry-run" or item["line"] != "click 30 30":
                raise RuntimeError("unexpected synthetic command")
            posts.append(admission.consume(post_ticket))
            if after_receipt:
                # Return to the actual Session.request pending-future wait.
                entered.set()
            else:
                session.resolve(item["cmd_id"], {"ok": True})

    cfg = Config(provider="fake:scripted", decider="local", grounder="", live_provider="fake:fixture", app_notes=False)
    session = Session(cfg, ws=SimpleNamespace(send=record))
    session.ring.push(Frame(b"jpeg", 100, 100, session.clock.now()))
    live = session.live = LiveAgent(session, FakeLiveBackend(), None, None)
    live._described = AsyncMock(return_value=(Found(30, 30, "Preview", "ax", 1.0), None))
    call = LiveEvent("tool_call", name="act", call_id=CALL, args={"lines": ['click @"Preview"']})
    try:
        async with asyncio.timeout(5):
            if cue in ("continued", "courtesy"):
                await live._on_event(LiveEvent("transcript_in", text="Select Preview ", final=False))
            before = live.user_inputs
            post_ticket, result_ticket = admission.submit(), attribution.submit()
            await live._on_event(call)
            task = live._tool_tasks[CALL]
            await entered.wait()
            if not session.acting or len(posts) != int(after_receipt):
                raise RuntimeError("wrong interruption boundary")
            if (event := EVENTS[cue]) is not None:
                hold(admission, event)
                hold(attribution, event)
                await live._on_event(event)
            release.set()
            if after_receipt:
                # Late replies may find the pending request already cancelled.
                session.resolve(session.cmd_id, {"ok": True})
            (result,) = await asyncio.gather(task, return_exceptions=True)
            if isinstance(result, BaseException) and not isinstance(result, asyncio.CancelledError):
                raise result
        if not task.cancelled() and not any(reply.get("ok") for _, reply in live.backend.results):
            raise RuntimeError(f"unexpected synthetic refusal {live.backend.results!r}")
        reported = any(reply["ok"] for _, reply in live.backend.results)
        credited = reported and attribution.consume(result_ticket)
        control = cue in ("none", "other")
        if len(posts) > 1 or sum(posts) != int(after_receipt or control) or credited != control:
            raise RuntimeError("missing control, duplicate receipt or stale shadow result")
        if session.pending or session.acting or reported != bool(session.acted):
            raise RuntimeError("inconsistent dry-run acknowledgement")
        if cue in ("continued", "courtesy") and live.user_inputs != before:
            raise RuntimeError("test crossed the utterance gap")
        if cue in ("cancel", "stop") and (reported or (posts and not after_receipt)):
            raise RuntimeError("explicit stop or matching cancellation lost")
        if cue == "stop" and not live.heard_stop:
            raise RuntimeError("spoken stop never latched")
        return dict(
            cue=cue,
            boundary="pending_ack" if after_receipt else "working",
            epoch_changed=live.user_inputs != before,
            cancelled=task.cancelled(),
            receipts=len(posts),
            shadow_receipts=sum(posts),
            reported=reported,
            shadow_reported=credited,
        )
    finally:
        release.set()
        await session.close()


if __name__ == "__main__":
    for name in EVENTS:
        for received in (False, True):
            print(json.dumps(asyncio.run(probe(name, received))))
