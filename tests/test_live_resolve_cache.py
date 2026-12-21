"""Tests for frame-aware grounding cache and UI synonym AX matching in live.resolve."""

from __future__ import annotations

import asyncio

from freefall.capture.ring import FrameRing
from freefall.live.resolve import Resolver, match_ax
from freefall.types import Frame


def _frame(tag: bytes, seq: int = 1) -> Frame:
    return Frame(jpeg=tag, width=1000, height=600, seq=seq, t=float(seq))


class _CountingGrounder:
    name = "stub"

    def __init__(self, points: dict[bytes, tuple[int, int] | None]):
        self.points = points
        self.calls = 0

    async def locate(self, target: str, frame: Frame) -> tuple[int, int] | None:
        self.calls += 1
        return self.points.get(frame.jpeg)


def test_ax_synonym_matching_resolves_common_ui_aliases():
    cands = [
        {"role": "button", "title": "Preferences", "x": 10, "y": 10, "w": 80, "h": 30},
        {"role": "button", "title": "Close", "x": 100, "y": 10, "w": 80, "h": 30},
        {"role": "field", "placeholder": "Search", "x": 200, "y": 10, "w": 120, "h": 30},
        {"role": "button", "title": "Reload", "x": 340, "y": 10, "w": 80, "h": 30},
    ]
    assert match_ax("settings button", cands)[0]["title"] == "Preferences"
    assert match_ax("dismiss button", cands)[0]["title"] == "Close"
    assert match_ax("find field", cands)[0]["placeholder"] == "Search"
    assert match_ax("refresh", cands)[0]["title"] == "Reload"


def test_ax_exact_match_always_outranks_synonym():
    cands = [
        {"role": "button", "title": "Dismiss", "x": 10, "y": 10, "w": 80, "h": 30},
        {"role": "button", "title": "Close", "x": 100, "y": 10, "w": 80, "h": 30},
    ]
    assert match_ax("Close", cands)[0]["title"] == "Close"
    assert match_ax("Dismiss", cands)[0]["title"] == "Dismiss"


def test_grounding_cache_hits_on_identical_frame_and_invalidates_on_change():
    f1 = _frame(b"frame-1", seq=1)
    f2 = _frame(b"frame-2", seq=2)
    current = [f1]
    grounder = _CountingGrounder({b"frame-1": (120, 240), b"frame-2": (300, 400)})
    resolver = Resolver(ax_query=None, grounder=grounder, frame=lambda: current[0])

    async def go():
        first = await resolver.find("blue Save button")
        assert first is not None and (first.x, first.y) == (120, 240)
        assert first.via == "grounder:stub" and grounder.calls == 1

        # Same frame, different whitespace/case -> 0-ms cache hit, no extra model call.
        second = await resolver.find("  Blue   save  BUTTON ")
        assert second is not None and (second.x, second.y) == (120, 240)
        assert second.via == "grounder-cache:stub" and grounder.calls == 1
        assert resolver.stats["grounder_cache"] == 1

        # Screen changed -> cache invalidated immediately, never returns stale coordinates.
        current[0] = f2
        third = await resolver.find("blue Save button")
        assert third is not None and (third.x, third.y) == (300, 400)
        assert third.via == "grounder:stub" and grounder.calls == 2

    asyncio.run(go())


def test_grounding_cache_never_caches_misses():
    f1 = _frame(b"frame-miss", seq=1)
    grounder = _CountingGrounder({b"frame-miss": None})
    resolver = Resolver(ax_query=None, grounder=grounder, frame=lambda: f1)

    async def go():
        assert await resolver.find("missing icon") is None
        assert await resolver.find("missing icon") is None
        assert grounder.calls == 2 and resolver.stats["grounder_cache"] == 0

    asyncio.run(go())


def test_ax_exact_name_wins_over_synonym_even_with_a_role_word():
    cands = [
        {"role": "button", "title": "Exit", "x": 10, "y": 10, "w": 80, "h": 30},
        {"role": "button", "title": "Close", "x": 100, "y": 50, "w": 80, "h": 30},
    ]
    assert match_ax("close button", cands)[0]["title"] == "Close"
    assert match_ax("exit button", cands)[0]["title"] == "Exit"


def test_ax_synonym_never_picks_between_two_that_fit():
    cands = [
        {"role": "button", "title": "Preferences", "x": 10, "y": 10, "w": 80, "h": 30},
        {"role": "button", "title": "Options", "x": 100, "y": 50, "w": 80, "h": 30},
    ]
    assert match_ax("settings", cands) is None
    assert match_ax("settings button", cands) is None
    assert match_ax("second settings button", cands) is None
    assert match_ax("settings", cands[:1])[0]["title"] == "Preferences"


def test_known_ax_elements_invalidate_on_changed_frame_and_survive_unchanged_frame():
    ring = FrameRing()
    ring.push(Frame(jpeg=b"f1", width=1000, height=600, t=1.0, changed=True))
    first_table = [
        {"role": "button", "title": "Preview", "x": 100, "y": 50, "w": 80, "h": 30},
        {"role": "button", "title": "Cancel", "x": 200, "y": 50, "w": 80, "h": 30},
    ]
    reordered_table = [
        {"role": "button", "title": "Cancel", "x": 100, "y": 50, "w": 80, "h": 30},
        {"role": "button", "title": "Preview", "x": 360, "y": 50, "w": 80, "h": 30},
    ]
    current_table = [first_table]
    queries = [0]

    async def ax_query():
        queries[0] += 1
        return list(current_table[0])

    resolver = Resolver(ax_query=ax_query, grounder=None, frame=ring.newest, ring=ring)

    async def go():
        seen = await resolver.refresh()
        text, entries = resolver.screen.build(seen)
        resolver.screen.record(text, entries, 1.0)
        assert queries[0] == 1

        # Unchanged frame keeps the cached AX list warm (0 extra round trips).
        ring.push(Frame(jpeg=b"f1", width=1000, height=600, t=1.1, changed=False))
        hit = await resolver.find("Preview button")
        assert hit is not None and hit.x == 140
        assert queries[0] == 1 and resolver.stats["ax_known"] == 1

        # A changed frame immediately invalidates known() so reordered controls are re-queried.
        current_table[0] = reordered_table
        ring.push(Frame(jpeg=b"f2", width=1000, height=600, t=1.2, changed=True))
        assert resolver.known() is None
        assert resolver.known(fresh_s=None) == first_table

        fresh_hit = await resolver.find("Preview button")
        assert fresh_hit is not None and fresh_hit.x == 400
        assert queries[0] == 2 and resolver.stats["ax"] == 1

    asyncio.run(go())


def test_weak_row_is_discarded_if_frame_changes_during_virtual_lookup():
    ring = FrameRing()
    ring.push(_frame(b"before"))
    row = {"role": "row", "title": "beta notes", "x": 40, "y": 100, "w": 300, "h": 24}

    async def ax_query():
        return [row]

    async def lookup(target, weak):
        assert weak == row
        ring.push(_frame(b"after", seq=2))
        return None

    resolver = Resolver(ax_query=ax_query, grounder=None, frame=ring.newest, ring=ring)

    async def go():
        text, entries = resolver.screen.build(await resolver.refresh())
        resolver.screen.record(text, entries, 1.0)
        for fresh in (False, True):
            assert await resolver.find("beta notes file", fresh=fresh, virtual=lookup) is None

    asyncio.run(go())


def test_weak_row_is_discarded_if_virtual_lookup_replaces_the_table():
    old = {"role": "row", "title": "beta notes", "x": 40, "y": 100, "w": 300, "h": 24}
    rows = [old]

    async def ax_query():
        return list(rows)

    async def lookup(target, weak):
        assert weak == old
        rows[0] = dict(old, y=200)
        await resolver.refresh()
        return None

    resolver = Resolver(ax_query=ax_query, grounder=None, frame=lambda: None)

    async def go():
        text, entries = resolver.screen.build(await resolver.refresh())
        resolver.screen.record(text, entries, 1.0)
        for fresh in (False, True):
            rows[0] = old
            await resolver.refresh()
            assert await resolver.find("beta notes file", fresh=fresh, virtual=lookup) is None
            hit = await resolver.find("beta notes")
            assert hit is not None and hit.y == 212

    asyncio.run(go())
