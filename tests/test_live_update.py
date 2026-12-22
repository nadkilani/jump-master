"""Offline Live tool dispatch into the PC worker. No model request or file writes."""

import asyncio
import sys
from pathlib import Path
from unittest.mock import Mock

from freefall.config import Config
from freefall.live.agent import LiveAgent
from freefall.live.base import LiveEvent
from freefall.live.fake import FakeLiveBackend
from freefall.server.session import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
try:
    from freefall_pc.context import TaskContext
    from freefall_pc.features import live
finally:
    sys.path.pop(0)


async def propose_table(columns, rows):
    ctx = TaskContext({"vendor": "fake", "live": {"provider": "fake"}}, Config())
    ctx.emit = Mock()
    live.start(ctx)
    session = Session(ctx.config)
    session.platform = "windows"
    session.host_live_tools = ctx.state["live_tools"]
    for unverified in (False, None, "true", 1, Mock()):
        session.owner = unverified
        assert not LiveAgent(session, FakeLiveBackend(), None, None).host_tools
    session.owner = True
    agent = LiveAgent(session, FakeLiveBackend(), None, None)
    state = ctx.state["live"]
    state.update(on=True, agent=agent)
    await agent.start()
    try:
        assert "draft_update" in agent.backend.tools
        ctx.emit.reset_mock()
        await agent.request_text("Make an update package from my notes.")
        args = {"columns": columns, "rows": [{"cells": row} for row in rows]}

        async def call(cid):
            await agent._on_event(LiveEvent("tool_call", name="draft_update", args=args, call_id=cid))
            await asyncio.gather(*agent.tasks)

        state["muted"] = True
        await call("muted")
        ctx.emit.assert_not_called()
        state["muted"] = False
        await call("proposal")
        await call("proposal")
        assert agent.backend.results[-1][1]["ok"]
        assert all(t["args"] == {} for t in agent.metrics.tool_calls)
        assert all(t["args"] == {} for t in agent.trace if t.get("tool") == "draft_update")
        ctx.stopping = True
        await call("late")
        ctx.emit.assert_called_once()
        kind, text = ctx.emit.call_args.args
        assert kind == "live_draft"
        return text
    finally:
        await agent.close()


def test_live_proposal():
    text = asyncio.run(propose_table(["Project", "Progress"], [['Website "beta"', "85%"]]))
    assert text == 'Project\tProgress\n"Website ""beta"""\t85%'


def test_reject_partial_hidden_or_truncated_drafts():
    for columns, cells in [
        (["Item", "Owner"], ["A"]),
        (["Item", "Notes"], ["A", "B"]),
        (["Item", "item "], ["A", "B"]),
        (["Item", "Owner"], ["A", "B\nC"]),
        (["Item", "Owner"], ["A", "x" * 210]),
    ]:
        assert live._draft_table({"columns": columns, "rows": [{"cells": cells}] * 20}) is None
