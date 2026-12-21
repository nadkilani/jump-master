"""Offline unit tests for ElementStore pre-warming and Resolver.find() integration."""
from __future__ import annotations

import asyncio
import unittest

from freefall.elements import ElementStore, ElementTable
from freefall.live.resolve import Resolver


class PrewarmResolverTests(unittest.TestCase):
    def test_prewarmed_element_store_resolves_without_ax_query(self) -> None:
        store = ElementStore()
        queries = [0]

        async def ax_query():
            queries[0] += 1
            return []

        resolver = Resolver(ax_query=ax_query, grounder=None, frame=lambda: None, elements=store)
        initial = [{"role": "AXButton", "title": "Action 100", "x": 10, "y": 10, "w": 100, "h": 24}]
        store.put(ElementTable("t1", 1, 1200, 760, {1: initial[0]}))
        text, entries = resolver.screen.build(initial)
        resolver.screen.record(text, entries, 0.0)

        # Simulate push update when unexpected button appears.
        updated = [
            initial[0],
            {"role": "AXButton", "title": "Confirm 999111", "x": 300, "y": 120, "w": 120, "h": 24},
        ]
        store.put(ElementTable("t2", 2, 1200, 760, {1: updated[0], 2: updated[1]}))

        found = asyncio.run(resolver.find("Confirm 999111 button", wait_s=0.1))
        self.assertIsNotNone(found)
        self.assertEqual((found.x, found.y), (360, 132))
        self.assertEqual(queries[0], 0)
        self.assertEqual(resolver.stats["ax_known"], 1)

    def test_reordered_push_update_returns_new_coordinates(self) -> None:
        store = ElementStore()

        async def ax_query():
            return []

        resolver = Resolver(ax_query=ax_query, grounder=None, frame=lambda: None, elements=store)
        first = [{"role": "AXButton", "title": "Confirm 555", "x": 10, "y": 10, "w": 100, "h": 24}]
        store.put(ElementTable("t1", 1, 1200, 760, {1: first[0]}))
        text, entries = resolver.screen.build(first)
        resolver.screen.record(text, entries, 0.0)

        # Target moves to a new position before authorization.
        moved = [{"role": "AXButton", "title": "Confirm 555", "x": 600, "y": 400, "w": 100, "h": 24}]
        store.put(ElementTable("t2", 2, 1200, 760, {1: moved[0]}))

        found = asyncio.run(resolver.find("Confirm 555 button", wait_s=0.1))
        self.assertIsNotNone(found)
        self.assertEqual((found.x, found.y), (650, 412))


if __name__ == "__main__":
    unittest.main()
