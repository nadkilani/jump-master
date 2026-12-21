"""Fail closed on unreliable meters and preserve paired slot accounting."""

import unittest
from unittest.mock import patch

import numpy as np

from .reliability import POLICIES, blend, evaluate, meter, override, paired_report, report


def linear(end):
    return [(t, (t + 100) / (end + 700), True, False, 0, False) for t in range(0, 700, 100)]


class ReliabilityTests(unittest.TestCase):
    def test_failure_gains_and_losses_are_paired_per_group(self):
        counts = np.zeros((2, 4, 3), dtype=bool)
        counts[0, 2, :2] = True
        counts[1, 3, :2] = True
        stats = paired_report([(np.ones(2, dtype=bool), counts)], POLICIES[:4])
        self.assertEqual(stats["local"]["failed_gains"], 1)
        self.assertEqual(stats["local"]["failed_losses"], 1)
        self.assertEqual(stats["local"]["failed_per_1000_vs_direct"], [0, 0])
        self.assertEqual(stats["eta"]["failed_per_1000_vs_direct"], [-500, -500])
        self.assertEqual(stats["eta"]["points_vs_direct"], [-50, -50])

    def test_window_has_two_edges(self):
        early, useful, late = [meter(linear(end))[0] for end in (25, 300, 900)]
        self.assertGreater(useful, early)
        self.assertGreater(useful, late)
        self.assertAlmostEqual(meter(linear(300))[1], 1.0)

    def test_distraction_stall_reset_missing_and_retry(self):
        for row in [
            (600, 0.7, False, False, 0, False),
            (600, 0.7, True, True, 0, False),
            (600, 0.7, True, False, 1, False),
            (600, 0.7, True, False, 0, True),
            (600, 0.6, True, False, 0, False),
            (600, 0.4, True, False, 0, False),
            (600, -1, True, False, 0, False),
            (600, 1, True, False, 0, False),
        ]:
            self.assertEqual(meter(linear(300)[:-1] + [row]), (0, 0))

    def test_no_blending_across_groups(self):
        group = [linear(end) for end in (300, 20, 700, 900)]
        jobs = [*group, group[0][:2], *group[1:]]
        direct = np.array([0.2, 0.1, 0.6, 0.1] * 2)
        eta = np.array([-300, -20, -700, -900] * 2)
        local, routed, fastest = blend(jobs, direct, eta)
        self.assertEqual(local[4], direct[4])
        self.assertEqual(routed[:4].argmax(), 0)
        self.assertEqual(fastest[:4].argmax(), 1)
        np.testing.assert_array_equal(routed[4:], direct[4:])
        np.testing.assert_array_equal(fastest[4:], direct[4:])

    def test_known_outcomes_and_no_opportunities(self):
        class Model:
            def predict_proba(self, x):
                return np.tile([0.5, 0.5], (len(x), 1))

        rows = [(linear(300), e, 300) for e in ["failed", "ready", "ready", "ready"] + ["revised"] * 4]
        with patch("scripts.sprint24.reliability.fit", return_value=Model()):
            with self.assertRaises(ValueError):
                evaluate(rows[:4], Model())
            result = report([evaluate(rows, Model())])
            empty = report([evaluate(rows[4:] * 2, Model())])
        self.assertEqual((result["slots"], result["opportunities"]), (2, 1))
        for policy in POLICIES:
            self.assertEqual((result[policy]["hits"], result[policy]["failed_hits"]), (1, 1))
            self.assertEqual(result[policy]["points_vs_direct"], [0, 0])
            self.assertNotIn("points_vs_direct", empty[policy])

    def test_override_requires_short_lead_on_the_selected_job(self):
        group = [linear(end) for end in (20, 300, 700, 900)]
        jobs = [*group, *group, group[0][:2], *group[1:]]
        direct = np.array([0.9, 0.2, 0.1, 0.1, 0.2, 0.1, 0.7, 0.1, 0.9, 0.2, 0.1, 0.1])
        eta = np.array([-20, -300, -700, -900] * 3)
        local, routed, _ = blend(jobs, direct, eta)
        for result in override(jobs, direct, eta, local, routed):
            self.assertEqual(result[:4].argmax(), 1)
            np.testing.assert_array_equal(result[4:], direct[4:])
