"""Test the stress adapters without training or accessing a desktop."""

import unittest
from random import Random

import numpy as np

from .uncertainty import CANDIDATES, encode, measure, perturb, useful


class ObservationTests(unittest.TestCase):
    def test_features_are_bounded_to_last_eight_readings(self):
        prefix = tuple((t, -1, True, False, 0, False) for t in range(10))
        for name in CANDIDATES:
            self.assertEqual(encode(prefix, name), encode(prefix[-8:], name))
            self.assertEqual(len(encode(prefix, name)), len(encode(prefix[:1], name)))
            self.assertTrue(np.isfinite(encode(prefix, name)).all())

    def test_degraded_readings_preserve_clock_and_cannot_use_future(self):
        prefix = tuple((t, t / 20, True, False, 0, False) for t in range(20))
        for kind in ("missing", "stale"):
            out = perturb(prefix, Random(123), kind)
            self.assertNotEqual(out, prefix)
            for before, after in zip(prefix, out, strict=True):
                self.assertLessEqual(after[1], before[1])
                self.assertEqual(before[:1] + before[2:], after[:1] + after[2:])

    def test_scoring_uses_one_slot_and_includes_failures(self):
        rows = [((), e, d) for e, d in [("ready", 100), ("ready", 101), ("failed", 500), ("revised", 300)]]
        self.assertEqual(useful(rows).tolist(), [False, True, True, False])
        self.assertEqual(measure(rows, np.array([0, 0.8, 0.9, 0.2]))["hits"], 1)
