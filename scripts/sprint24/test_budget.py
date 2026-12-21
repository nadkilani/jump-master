"""Keep calibration cohorts out of training and bound exported complexity."""

import unittest

from threadpoolctl import threadpool_limits

from .budget import replace, train
from .shadow import Shadow
from .slots import sim


class BudgetTests(unittest.TestCase):
    def test_historical_substitution_is_fixed_size_and_without_replacement(self):
        rows = list(range(100))
        prior = list(range(100, 117))
        replaced = replace(rows, prior, 5)
        self.assertEqual(rows, list(range(100)))
        self.assertEqual(len(replaced), len(rows))
        self.assertEqual(replaced, replace(rows, prior, 5))
        self.assertCountEqual([r for r in replaced if r >= 100], prior)
        self.assertEqual(len(set(replaced)), 100)
        for bad in ([], rows):
            with self.assertRaises(ValueError):
                replace(rows, bad, 5)

    def test_matched_tree_budget_and_encoder(self):
        rows = list(sim.generate("gmail", 768, 57))
        with threadpool_limits(limits=1):
            trial = Shadow.load(train(rows, 7, 5))
        self.assertEqual(trial.encoder, "base")
        self.assertEqual(len(trial.trees), 7)
        self.assertTrue(all(len(nodes) <= 29 for nodes in trial.trees))
