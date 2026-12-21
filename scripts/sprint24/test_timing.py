"""The extra observation is optional. The original useful window stays fixed."""

import unittest
from unittest.mock import Mock

import numpy as np

from .timing import TIMES, compare, decide, delta, evaluate, median_time, report, saved, targets, value


class TimingTests(unittest.TestCase):
    def test_arrival_boundaries_failure_and_nonterminal_events(self):
        rows = [
            ((), e, d)
            for e, d in (
                ("ready", 100),
                ("failed", 150),
                ("failed", 151),
                ("ready", 500),
                ("failed", 501),
                ("revised", 200),
                ("interrupted", 300),
                ("quiet", 2001),
            )
        ]
        y = targets(rows)
        np.testing.assert_array_equal(y[:, 0], [0, 1, 1, 1, 0, 0, 0, 0])
        np.testing.assert_array_equal(y[:, 1:].sum(1), [0, 7, 6, 0, 0, 0, 0, 0])

    def test_crossing_probabilities_and_censoring(self):
        p = np.array([[0.5, 0.4, 0.3, 0.8, 0.5, 0.5, 0.5, 0.5]])
        np.testing.assert_allclose(value(p), np.array([[0.3, 0.4, 0.5, 0.5, 0.5, 0.5, 0.5]]) * (500 - TIMES))
        for bad in (p[:, :-1], p * np.nan, p * 2):
            with self.assertRaises(ValueError):
                value(bad)

    def test_conditional_arrival_uses_bin_midpoints_including_final_bin(self):
        p = np.array([[0.8, 0.1, 0.2, 0.4, 0.5, 0.6, 0.7, 0.7], [0.2, 0, 0, 0, 0, 0, 0, 0]])
        np.testing.assert_array_equal(median_time(p), [225, 475])

    def test_one_slot_and_adaptive_times_do_not_change_the_fixed_rankings(self):
        net = Mock()
        net.predict_proba.return_value = np.array(
            [
                [0.9, 0, 0, 0, 0, 0, 0, 0.9],
                [0.4, 0.4, 0.4, 0.4, 0.4, 0.4, 0.4, 0.4],
                [0.1] * 8,
                [0.2] * 8,
            ]
        )
        tree = Mock()
        tree.probability.return_value = 0.8
        models = net, 0, 1, [250, 300, 350, 400], tree, tree
        picks, times, _ = decide([()] * 4, np.zeros((4, 1)), models)
        np.testing.assert_array_equal(picks, [[0, 0, 0, 0, 1, 0, 0, 0, 0]])
        np.testing.assert_array_equal(times, [[250, 300, 350, 400, 150, 300, 300, 450, 450]])

    def test_only_a_read_before_independent_detection_can_help(self):
        delays = np.array([149, 150, 151, 100, 449])
        times = np.array([150, 150, 150, 150, 450])
        hit = delays > 100
        np.testing.assert_array_equal(saved(hit, delays, times, 500), [350, 350, 0, 0, 50])
        np.testing.assert_array_equal(saved(hit, delays, times, 50), [49, 50, 0, 0, 49])
        np.testing.assert_array_equal(saved(hit, delays, times, 0), np.zeros(5))
        self.assertEqual(delta(np.array([10, -10, 10, -10])), [0, 0, 0])

    def test_hits_and_earlier_evidence_have_separate_denominators(self):
        tree = Mock()
        tree.probability.return_value = 0.1
        net = Mock()
        net.predict_proba.return_value = np.full((16, 8), 0.1)
        models = net, 0, 1, [300] * 4, tree, tree
        rows = [(((0, 0.0, True, False, 0, False),), "failed", 500)] * 16
        block = evaluate(rows, models)
        result = report([block])
        self.assertEqual(result["opportunities"], 4)
        self.assertEqual(result["joint"]["failed_hits"], 4)
        self.assertEqual(result["joint"]["earlier_failed"], 0)
        paired = compare([block], [block])
        self.assertEqual(paired["joint"]["fallback_delta"], [0, 0, 0])
        changed = list(block)
        changed[1] = changed[1].copy()
        changed[1][0, 1] += 1
        with self.assertRaises(AssertionError):
            compare([block], [changed])
