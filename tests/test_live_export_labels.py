"""Only remember fixed export hints from current app-scoped accessibility tables."""

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from test_live_wait_for import agent, el

from freefall.elements import ElementStore
from freefall.live.changes import ChangeMemory


@asynccontextmanager
async def sharing():
    a, _, act = agent([])
    a.s.cfg = SimpleNamespace(live_visual_changes=True)
    a.s.private_capture = True
    a.s.target_app = "report"
    a.changes = ChangeMemory()
    a.resolver.elements = ElementStore()
    task = asyncio.create_task(a._tables())
    try:
        yield a
        act.assert_not_awaited()
        assert not a.backend.contexts
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def table(a, *elements, **kwargs):
    f = a.s.ring.newest()
    data = dict(
        table="test",
        frame_seq=f.seq,
        frame=[f.width, f.height],
        elements=[dict(entry, n=n) for n, entry in enumerate(elements, 1)],
    )
    a._list_wake.clear()
    a.resolver.elements.receive(data | kwargs)
    await asyncio.wait_for(a._list_wake.wait(), timeout=1)


def status(name):
    return el("text", name, 40, 60)


def test_disappearing_error_inside_one_list_gap_is_reported_once_without_sending_a_list():
    async def run():
        async with sharing() as a:
            f = a.s.ring.newest()
            f.t = 0
            a.s.clock = SimpleNamespace(now=lambda: f.t)
            await table(a, status("Export failed."))
            f.t = 0.1
            await table(a, status("Export failed."), el("button", "Retry", 140, 60))
            f.t = 0.15
            await table(a, status("Private project"))
            assert (await a.tool_recent_changes())["status_hints"] == [{"label": "export_failed", "age_ms": 150}]
            assert "Private project" not in repr(vars(a.changes))
            f.t = 30
            assert "status_hints" not in await a.tool_recent_changes()

    asyncio.run(run())


def test_ambiguous_and_repeated_labels():
    async def run():
        async with sharing() as a:
            for title in ("Exporting…", " EXPORTING... ", "Replace existing file?", "Export cancelled"):
                await table(a, status(title))
            await table(a, status("Export complete"), el("text", "Export failed", 40, 100))
            hints = (await a.tool_recent_changes())["status_hints"]
            assert [h["label"] for h in hints] == [
                "exporting",
                "overwrite_question",
                "export_cancelled",
                "conflicting_labels",
            ]

    asyncio.run(run())


def test_report_statuses_with_codes_and_ready_suffixes_are_bounded_and_deduplicated():
    async def run():
        async with sharing() as a:
            await table(
                a, status("Export failed (0x80070020) and retry"), status("Export complete — Ready to overwrite")
            )
            assert not a.changes.labels
            await table(a, status("Export failed (0x80070020)"))
            await table(a, status("Export failed (0xDEADBEEF)"))
            await table(a, status("Replace existing report?"))
            await table(a, status("Export complete — Ready"))
            await table(a, status("Export verified — Ready"), status("Export verified"))
            hints = (await a.tool_recent_changes())["status_hints"]
            assert [h["label"] for h in hints] == ["export_failed", "overwrite_question", "export_complete"]
            assert "80070020" not in repr(vars(a.changes))

    asyncio.run(run())


def test_never_classify_offscreen_labels_input_controls_panes_tooltips_or_prose():
    async def run():
        async with sharing() as a:
            await table(
                a,
                el("text", "Export complete", 0, -80),
                el("button", "Export failed", 1, 1),
                el("field", "Exporting", 1, 2),
                el("group", "Export complete", 1, 3),
                el("text", "", 1, 4, help="Export complete"),
                status("Export complete. Open the file now"),
            )
            assert not a.changes.labels

    asyncio.run(run())


@pytest.mark.parametrize(
    "reason", ["screen", "disabled", "unreadable", "hold", "stale", "size", "partial", "closed", "expired"]
)
def test_only_use_current_tables_from_one_shared_app(reason):
    async def run():
        async with sharing() as a:
            extra = {}
            if reason == "screen":
                a.s.private_capture = False
            elif reason == "disabled":
                a.s.cfg.live_visual_changes = False
            elif reason == "unreadable":
                extra["front_unread"] = "not_responding"
            elif reason == "hold":
                a.s.frames_held = ("private", 1)
            elif reason == "stale":
                extra["frame_seq"] = a.s.ring.seq + 1
            elif reason == "size":
                extra["frame"] = [1024, 768]
            elif reason == "partial":
                extra["truncated"] = True
            elif reason == "closed":
                a.closed = True
            elif reason == "expired":
                a.s.clock = SimpleNamespace(now=lambda: 100)
            await table(a, status("Export completed"), **extra)
            assert not a.changes.labels

    asyncio.run(run())


def test_read_after_app_switch_forgets_everything():
    async def run():
        async with sharing() as a:
            await table(a, status("Export completed"))
            assert (await a.tool_recent_changes())["status_hints"][0]["label"] == "export_complete"
            a.s.target_app = "other"
            assert not (await a.tool_recent_changes())["ok"]
            assert not a.changes.labels

    asyncio.run(run())


def test_unsettled_frame_cannot_read_or_replace_a_hint_and_a_new_crop_clears_it():
    async def run():
        async with sharing() as a:
            f = a.s.ring.newest()
            f.meta.update(client_ts=1, meta_received=True, region=[0, 0, f.width, f.height])
            await table(a, status("Export failed"))
            f.meta["meta_received"] = False
            await table(a, status("Export completed"))
            assert not (await a.tool_recent_changes())["ok"]
            f.meta["meta_received"] = True
            assert (await a.tool_recent_changes())["status_hints"][0]["label"] == "export_failed"
            f.meta["region"][0] = 100
            assert not (await a.tool_recent_changes())["ok"]
            assert not a.changes.labels

    asyncio.run(run())
