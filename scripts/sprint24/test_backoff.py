"""Check sparse meter calibration without needing a fitted export."""

import json
import unittest

from .backoff import SCHEMA, Table, key

START = [(0, 0, True, False, 0, False)]
MID = [*START, (250, 0.5, True, False, 0, False)]
END = [*START, (400, 1, True, False, 0, False)]


class BackoffTests(unittest.TestCase):
    def test_boundaries_and_unknown_events(self):
        rows = [(START, "failed", 100), (MID, "failed", 500), (END, "ready", 101), (MID, "revised", 200)]
        rows += [(MID, "quiet", 400), (MID, "interrupted", 400)]
        table = Table.fit(rows)
        self.assertEqual(table.cells[()], 3 / 8)
        self.assertEqual(table.lookup(key(MID)[:1]), (1 + 16 * 3 / 8) / 20)
        self.assertGreater(table.probability(END), table.probability(START))
        self.assertEqual(Table.load(table.pack()), table)

    def test_falls_back_to_deepest_available_estimate(self):
        model = Table.fit([(MID, "failed", 123)])
        altered = [*START, (250, 0.5, True, True, 1, False)]
        self.assertEqual(model.probability(altered), model.cells[key(MID)[:1]])
        self.assertEqual(model.probability(END), model.cells[()])
        self.assertEqual(model.pick([START, MID, MID, START]), 1)
        with self.assertRaises(ValueError):
            model.pick([MID])

    def test_short_history_and_invalid_signal(self):
        recent = [(k, -1, True, False, 0, False) for k in range(1, 9)]
        self.assertEqual(key(recent), key(START + recent))
        for bad in ([], START + START, [(5, float("nan"), True, False, 0, False)]):
            with self.assertRaises(ValueError):
                key(bad)

    def test_reject_bad_artifacts(self):
        for bad in ([], [[1, 0.4]], [[0.1], [0.2]], [[0.1], [12, 0.1]], [[True]], [[1.2]], [[float("nan")]]):
            with self.assertRaises(ValueError):
                Table.load(json.dumps([SCHEMA, bad]).encode())
