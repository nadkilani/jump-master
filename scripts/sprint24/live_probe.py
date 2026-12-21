"""Offline intake probe with the repository's fake Live session. No tool execution."""

import asyncio
import json
from unittest.mock import AsyncMock

from freefall.live.base import LiveEvent
from test_live_stop_any_model import agent


async def probe(case):
    live, _, stop = agent()
    # Observe the decision to start handling only. The fake session's action
    # implementation, executor and client are never invoked.
    live._tool = AsyncMock()

    async def offer(key):
        await live._on_event(LiveEvent("tool_call", call_id=key, name="check"))
        if task := live._tool_tasks.get(key):
            await task
            await asyncio.sleep(0)  # Let the done callback record the ID.

    await offer("seen")
    if live._tool.await_count != 1:
        raise RuntimeError("missing control")
    await live._on_event(LiveEvent("activity", active=True))
    if case.startswith("stop"):
        await live._on_event(LiveEvent("transcript_in", text="stop", final=True))
        stop.assert_awaited_once()
    elif case == "correction":
        await live._on_event(LiveEvent("transcript_in", text="Use the second item instead", final=True))
    await live._on_event(LiveEvent("activity", active=False))
    if case == "stop_then_empty":
        await live._on_event(LiveEvent("activity", active=True))
        await live._on_event(LiveEvent("activity", active=False))
    await offer("seen")
    if live._tool.await_count != 1:
        raise RuntimeError("replayed ID started again")
    await offer("unseen")
    await live.close()
    return {"stop_latched": live.heard_stop, "unseen_started": live._tool.await_count == 2}


if __name__ == "__main__":
    for scenario in ("empty", "correction", "stop", "stop_then_empty"):
        print(json.dumps({scenario: asyncio.run(probe(scenario))}))
