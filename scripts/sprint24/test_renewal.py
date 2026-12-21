"""Training never moves an evaluation boundary or labels an interruption useful."""

import unittest
import numpy as np

from .renewal import BUDGETS, confidence
from .uncertainty import useful


class RenewalTests(unittest.TestCase):
    def test_weighted_training_keeps_exact_outcomes(self):
        rows = [
            ([], "failed", 100),
            ([], "failed", 125),
            ([], "failed", 150),
            ([], "ready", 500),
            ([], "ready", 525),
            ([], "interrupted", 100),
        ]
        np.testing.assert_array_equal(confidence(rows, "margin"), [0.5, 1.125, 1.5, 0.5, 0.75, 1])
        np.testing.assert_array_equal(confidence(rows, "lead"), [1, 1.125, 1.5, 1, 1, 1])
        for mode in ("weighted", "reserve"):
            np.testing.assert_array_equal(confidence(rows, mode), [1, 1.5, 1.5, 1, 1, 1])
        np.testing.assert_array_equal(useful(rows), [False, True, True, True, False, False])

    def test_eight_scores_fit(self):
        for name in ("reserve", "margin", "lead"):
            self.assertLessEqual(8 * BUDGETS[name][1], 228)
