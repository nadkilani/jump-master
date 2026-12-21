"""Offline unit tests for incremental delta merging into ElementStore."""
from __future__ import annotations

import unittest

from freefall.elements import ElementStore, ElementTable
from bench import apply_delta


class DeltaMergeTests(unittest.TestCase):
    def test_apply_delta_upserts_and_removes_without_mutating_previous_table(self) -> None:
        store = ElementStore()
        initial = {
            1: {"id": 1, "role": "AXButton", "title": "Old", "x": 10, "y": 10, "w": 50, "h": 20},
            2: {"id": 2, "role": "AXButton", "title": "Keep", "x": 70, "y": 10, "w": 50, "h": 20},
        }
        t1 = ElementTable("t1", 1, 1240, 700, initial)
        store.put(t1)

        t2 = apply_delta(
            store,
            {
                "removed": [1],
                "upserts": [
                    {"id": 3, "role": "AXButton", "title": "Confirm 99", "x": 130, "y": 10, "w": 80, "h": 20}
                ],
            },
            "d2",
            2,
        )
        # Previous table stays immutable.
        self.assertIn(1, t1.elements)
        self.assertNotIn(3, t1.elements)
        # New table reflects removal and addition.
        self.assertNotIn(1, t2.elements)
        self.assertIn(2, t2.elements)
        self.assertEqual(t2.elements[3]["title"], "Confirm 99")
        self.assertIs(store.latest, t2)


if __name__ == "__main__":
    unittest.main()
