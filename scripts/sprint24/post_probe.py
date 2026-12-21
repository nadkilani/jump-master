"""Measure Live interruption at the last label wait and after mock receipt.

Use the real dry-run Session, safety gate and WireSink. Its entire transport
is an in-memory recorder. Neither shadow ticket can affect a tool result.
"""

import argparse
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


async def probe(cue: str, after_receipt: bool, *, lost=False) -> dict:
    if lost and not after_receipt:
        raise ValueError("lost acknowledgement requires a received request")
    if os.environ.get("FREEFALL_FAKE_SCRIPT_FILE"):
        raise RuntimeError("unset external fake script for the isolated probe")
    entered, release = asyncio.Event(), asyncio.Event()
    admission, attribution = Watch(), Watch()
    posts = []
    received_ids = []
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
            received_ids.append(item["cmd_id"])
            posts.append(admission.consume(post_ticket))
            if after_receipt:
                # Return to the actual Session.request pending-future wait.
                entered.set()
                if lost:
                    # Hold the fake send until the cue. The receipt has
                    # already happened but the reply will miss its deadline.
                    await release.wait()
            else:
                session.resolve(item["cmd_id"], {"ok": True})

    cfg = Config(provider="fake:scripted", decider="local", grounder="", live_provider="fake:fixture", app_notes=False)
    session = Session(cfg, ws=SimpleNamespace(send=record))
    if lost:
        original_request = session.request

        async def short_wait(key, kind, timeout, **data):
            if kind == "computer.commands":
                timeout = 0
            return await original_request(key, kind, timeout, **data)

        session.request = short_wait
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
            if after_receipt and not lost:
                # Late replies may find the pending request already cancelled.
                session.resolve(session.cmd_id, {"ok": True})
            (result,) = await asyncio.gather(task, return_exceptions=True)
            if isinstance(result, BaseException) and not isinstance(result, asyncio.CancelledError):
                raise result
        if lost:
            if session.pending or len(posts) != 1:
                raise RuntimeError("receipt or request cleanup missing")
            session.resolve(received_ids[0], {"ok": True})
            await asyncio.sleep(0)
            if not task.cancelled() and not any(
                "may have run" in reply.get("error", "") for _, reply in live.backend.results
            ):
                raise RuntimeError("missing uncertain outcome after lost acknowledgement")
            if any(reply.get("ok") for _, reply in live.backend.results) or len(posts) != 1:
                raise RuntimeError("late reply produced success or a duplicate receipt")
        elif not task.cancelled() and not any(reply.get("ok") for _, reply in live.backend.results):
            raise RuntimeError(f"unexpected synthetic refusal {live.backend.results!r}")
        reported = any(reply["ok"] for _, reply in live.backend.results)
        credited = reported and attribution.consume(result_ticket)
        control = cue in ("none", "other")
        if len(posts) > 1 or sum(posts) != int(after_receipt or control) or credited != (control and not lost):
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
            boundary="lost_ack" if lost else "pending_ack" if after_receipt else "working",
            **({"uncertain": not task.cancelled()} if lost else {}),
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lost", action="store_true")
    args = parser.parse_args()
    for name in EVENTS:
        for received in (True,) if args.lost else (False, True):
            print(json.dumps(asyncio.run(probe(name, received, lost=args.lost))))
