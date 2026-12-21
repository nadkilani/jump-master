"""A fixed tree budget per group, including watches dropped after the pilot."""

import unittest
from unittest.mock import patch

from .progressive import BUDGET, PILOT, Race, allocate, compare
from .shadow import Shadow
from .test_shadow import load, reading


class ProgressiveTests(unittest.TestCase):
    def test_budget_and_ties(self):
        for n, depth in enumerate((14, 100, 71, 57), 1):
            keep, stop = allocate([0.8] * n + [0.2] * (4 - n), 0.1)
            self.assertEqual((keep, stop), (list(range(n)), depth))
            self.assertLessEqual(PILOT * 4 + (stop - PILOT) * n, BUDGET)
        self.assertEqual(allocate([0.5] * 4, None), ([0, 1], 100))

    def test_continuation_reuses_logits_and_agrees_with_replay(self):
        head = [[1, 0.5, 1, 2], [0], [0.05]]
        tail = [[1, 0.8, 1, 2], [0], [0.1]]
        model = load([], trees=[head] * 14 + [tail] * 86)
        ps = [[reading(v)] for v in (0.4, 0.7, 0.9, 0.1)]
        for margin in (0.0, 1.0, None):
            with patch.object(Shadow, "_accumulate", wraps=Shadow._accumulate) as run:
                self.assertEqual(Race(model, margin).pick(ps), 2)
                self.assertEqual(sum(len(c.args[1]) for c in run.call_args_list), BUDGET)
        rows = [(p, "failed", 200 if i == 2 else 100) for i, p in enumerate(ps)]
        (_, counts), widths = compare(rows * 2, model, model, 0.0)
        self.assertEqual(counts[:, -1, :].tolist(), [[True, True, False]] * 2)
        self.assertEqual(widths.tolist(), [0, 2, 0, 0])

    def test_invalid_history_cannot_hide_behind_early_exit(self):
        with self.assertRaises(ValueError):
            Race(load([[1]]), None)
        rule = Race(load([], trees=[[[1]]] * 100), 0)
        with self.assertRaises(ValueError):
            rule.pick([[reading(0.1)]] * 3)
        with self.assertRaises(ValueError):
            rule.pick([[reading(0.1)]] * 3 + [[]])
