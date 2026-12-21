"""Development scheduler tests. Never touch the sealed evaluation split."""

import unittest
from unittest.mock import patch

import numpy as np

from .window import compare, labels, report


class WindowTests(unittest.TestCase):
    def test_boundaries_and_competing_events(self):
        data = [
            ("ready", 100),
            ("failed", 101),
            ("ready", 500),
            ("failed", 501),
            ("revised", 250),
            ("interrupted", 300),
            ("quiet", 2001),
        ]
        by_end, useful = labels([((), e, d) for e, d in data])
        self.assertEqual(by_end.tolist(), [True, True, True, False, False, False, False])
        self.assertEqual(useful.tolist(), [False, True, True, False, False, False, False])

    def test_one_slot_per_group_and_no_future_feature(self):
        class Predictor:
            def __init__(self, scores):
                self.scores = np.tile(scores, 2)

            def predict_proba(self, x):
                np.testing.assert_array_equal(x, np.tile(x[0], (8, 1)))
                return np.stack([1 - self.scores, self.scores], axis=1)

        prefix = ((0, 0.5, True, False, 0, False),)
        rows = [(prefix, event, 250) for event in ["revised", "failed", "ready", "interrupted"] + ["revised"] * 4]
        direct = Predictor([0.9, 0.1, 0.2, 0.2])
        deadline = Predictor([0.9, 0.8, 0.2, 0.1])
        lead = Predictor([0.1, 0.9, 0.4, 0.9])
        with patch("scripts.sprint24.window.fit", return_value=direct):
            blocks = [compare(rows, [direct, deadline, lead])]
            with self.assertRaises(ValueError):
                compare(rows[:4], [direct, deadline, lead])
        results = report(blocks)
        self.assertEqual(results["groups"], 2)
        self.assertEqual(results["opportunities"], 1)
        self.assertEqual(results["direct"]["hits"], 0)
        self.assertEqual(results["factored"]["hits"], 1)
        self.assertEqual(results["factored"]["points_vs_direct"], [100, 100])

    def test_stress_server_preserves_size_and_varies_completion(self):
        from .transfer_stress import CHUNKS, schedule

        samples = [schedule(f"/{i}") for i in range(500)]
        self.assertEqual(samples[0], schedule("/0"))
        self.assertEqual({corrupt for corrupt, _ in samples}, {True, False})
        self.assertTrue(all(len(times) == CHUNKS and min(times) > 0 for _, times in samples))
        self.assertTrue(any(0.63 < sum(times) < 0.73 for _, times in samples))
        self.assertTrue(any(times[-1] > 0.3 for _, times in samples))
