"""Probe one in-flight Live call at a mocked session boundary.

The synthetic resolver can deliberately return after a cancellation request.
This tests a contract for future workers, not a claim about current resolvers.
Only an inert list sees the resolved line. No provider or client is started.
"""

import asyncio
import json

from freefall.live.agent import BARGED_IN, HEARD_STOP
from freefall.live.base import LiveEvent
from freefall.live.resolve import Found
from test_live_stop_any_model import agent

from .interrupt import Watch

CALL = "preview"
CUES = {
    "none": None,
    "other": LiveEvent("tool_cancel", args={"ids": ["different"]}),
    "cancel": LiveEvent("tool_cancel", args={"ids": [CALL]}),
    "activity": LiveEvent("activity", active=True),
    "server": LiveEvent("interrupted"),
    "continued": LiveEvent("transcript_in", text="Actually use the other preview", final=True),
    "courtesy": LiveEvent("transcript_in", text="please", final=True),
    "correction": LiveEvent("transcript_in", text="Use the other preview", final=True),
}


def hold(watch, event):
    """Conservative shadow policy for a single pending call, including voice interruption."""
    if event.kind == "tool_cancel" and CALL in event.args.get("ids", ()):
        watch.onset()
    elif event.kind == "interrupted" or (event.kind == "activity" and event.active):
        watch.onset()
    elif event.kind == "transcript_in" and event.text.strip():
        watch.onset()


async def probe(cue, suppress):
    live, _, _ = agent()
    entered, release = asyncio.Event(), asyncio.Event()
    watch = Watch()
    caught = False
    records = []

    async def resolve(description, reveal, wait_s):
        nonlocal caught
        entered.set()
        try:
            await release.wait()
        except asyncio.CancelledError:
            caught = True
            if not suppress:
                raise
            await release.wait()
        return Found(30, 30, description, "ax", 1.0), None

    async def record(lines):
        # The shadow check cannot change Live's response, even when it rejects.
        if lines != ["click 30 30"]:
            raise RuntimeError("unexpected synthetic target")
        records.append(watch.consume(ticket))
        return [f"{lines[0]} (ok)"]

    # Restore the actual parser, references, target conversion and checks.
    # Only the lookup of a described element is replaced with a barrier.
    del live._resolve_line
    live._described = resolve
    live.s.live_act = record
    call = LiveEvent("tool_call", name="act", call_id=CALL, args={"lines": ['click @"Preview"']})
    try:
        async with asyncio.timeout(5):
            if cue in ("continued", "courtesy"):
                await live._on_event(LiveEvent("transcript_in", text="Select Preview ", final=False))
            before = live.user_inputs
            ticket = watch.submit()
            await live._on_event(call)
            task = live._tool_tasks[CALL]
            await entered.wait()
            if (event := CUES[cue]) is not None:
                hold(watch, event)
                await live._on_event(event)
            release.set()
            (result,) = await asyncio.gather(task, return_exceptions=True)
            if isinstance(result, BaseException) and not isinstance(result, asyncio.CancelledError):
                raise result
        # Don't count a broken harness as a successful hold. A matching tool
        # cancellation may intentionally leave the call without a reply.
        reply = live._reply.await_args
        if not task.cancelled() and (not reply or bool(reply.args[1]["ok"]) != bool(records)):
            raise RuntimeError("unexpected tool reply")
        if not task.cancelled() and not records and reply.args[1].get("error") not in (BARGED_IN, HEARD_STOP):
            raise RuntimeError("unexpected refusal")
        if cue in ("continued", "courtesy") and live.user_inputs != before:
            raise RuntimeError("test crossed the utterance gap")
        if len(records) > 1 or sum(records) != int(cue in ("none", "other")):
            raise RuntimeError("lost a control or admitted a revoked record")
        return dict(
            cue=cue,
            suppress=suppress,
            caught=caught,
            task_cancelled=task.cancelled(),
            epoch_changed=live.user_inputs != before,
            mock_calls=len(records),
            shadow_records=sum(records),
        )
    finally:
        release.set()
        await live.close()


if __name__ == "__main__":
    for name in CUES:
        for suppress_cancel in (False, True):
            print(json.dumps(asyncio.run(probe(name, suppress_cancel))))
