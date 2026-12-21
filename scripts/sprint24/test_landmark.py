"""Moving the training clock must preserve censoring, evidence and slot semantics."""

import unittest

import numpy as np

from .cadence import wave_report
from .landmark import advance, downsample, matched_sets, sparse, training_sets
from .uncertainty import useful


def prefix():
    return tuple((t, t / 1000, True, False, 0, False) for t in (5, 45, 104, 105, 145, 222, 280))


class LandmarkTests(unittest.TestCase):
    def test_only_unfinished_watches_survive_at_the_new_origin(self):
        p = prefix()
        events = ("ready", "failed", "revised", "interrupted", "quiet")
        jobs = [(p, e, t) for e in events[:-1] for t in (40, 50, 150, 151, 550, 551)]
        shifted = advance(jobs, [50] * len(jobs))
        self.assertEqual(len(shifted), 16)
        self.assertTrue(all(row[0] is p and row[3] == 50 for row in shifted))
        y = useful([row[:3] for row in shifted])
        np.testing.assert_array_equal(y, [0, 1, 1, 0] * 2 + [0] * 8)
        self.assertEqual(jobs[0][2], 40)
        self.assertEqual(advance([(p, "quiet", 2001)], [1500]), [(p, "quiet", 501, 1500)])
        for invalid in ([], [-1], [1501], [0, 0]):
            with self.assertRaises(ValueError):
                advance([(p, "quiet", 2001)], invalid)

    def test_delivery_preserves_observed_values_and_decision_time(self):
        p = prefix()
        self.assertEqual(sparse(p, 100), [p[0], p[3], p[5]])
        self.assertEqual(sparse(p, 1000), [p[0]])
        with self.assertRaises(ValueError):
            sparse(p, 0)
        ages = np.arange(128)
        shown, shifted = downsample([p] * 128, ages, 235)
        self.assertTrue((shifted > ages).any())
        for i, history in enumerate(shown):
            self.assertEqual(history[-1][0] + shifted[i], p[-1][0] + ages[i])
            self.assertTrue(all(r in p for r in history))

    def test_odd_wave_and_first_tie(self):
        names = ("eta", "boosted", "direct")
        data = [
            (prefix(), event, delay, 25)
            for event, delay in [("ready", 100), ("failed", 101), ("ready", 500), ("ready", 501)]
        ] * 3
        scores = np.tile([[1, 0, 0], [1, 1, 0], [1, 0, 1], [1, 0, 0]], (3, 1))
        result = wave_report(data, scores, names, names)
        self.assertEqual((result["slots"], result["opportunities"]), (3, 3))
        self.assertEqual([result[n]["hits"] for n in names], [0, 3, 3])
        self.assertEqual([result[n]["failed_hits"] for n in names], [0, 3, 0])
        for bad in (scores[:-1], scores[:, :2]):
            with self.assertRaises(ValueError):
                wave_report(data, bad, names, names)

    def test_forward_label_uses_a_surviving_example_only(self):
        p = prefix()
        rows = [(p, "ready", 1)] * 500 + [(p, "failed", 600)] * 500
        hidden, forward = training_sets(rows, 235)
        self.assertEqual(len(hidden[0]), len(forward[0]))
        self.assertLess(len(forward[0]), len(rows))
        self.assertFalse(hidden[2].any())
        self.assertTrue(forward[2].any())
        self.assertTrue(all(row is p for row in forward[0]))

    def test_matched_ages_and_distinct_source_jobs(self):
        # Unique starting times identify jobs only to this test.
        rows = [(tuple((t + i, *x) for t, *x in prefix()), "ready", 450) for i in range(200)]
        narrow, broad, later = matched_sets(rows, 241)
        np.testing.assert_array_equal(narrow[2], broad[2])
        np.testing.assert_array_equal(broad[1], later[1])
        self.assertTrue(np.any(narrow[1] != broad[1]))
        self.assertEqual(len(set(p[0][0] for p in later[0])), len(later[0]))
        for a, b, c, age in zip(narrow[0], broad[0], later[0], broad[1], strict=True):
            self.assertEqual(a[0], b[0])
            self.assertNotEqual(b[0], c[0])
            self.assertEqual(b[-1][0] + age, b[0][0] + 275)
            self.assertLess(age, 450)
        np.testing.assert_array_equal(later[2], later[1] < 350)
        with self.assertRaises(ValueError):
            next(matched_sets(rows[:1], 241))
