"""Starting a watch late can remove history but never change the target event."""

import unittest

from .late import shorten


def job(n):
    prefix = [(i * 80, i / 20, True, False, i, False) for i in range(n)]
    return prefix, "failed", 500


class LateTests(unittest.TestCase):
    def test_random_start_preserves_suffix_and_outcomes(self):
        original = [job(12)] * 64
        altered = list(shorten(original, 260))
        self.assertEqual(altered, list(shorten(original, 260)))
        lengths = {len(p) for p, _, _ in altered}
        self.assertIn(12, lengths)
        self.assertTrue(any(n < 8 for n in lengths))
        for p, e, d in altered:
            self.assertEqual((e, d), original[0][1:])
            self.assertEqual(p[0][0], 0)
            self.assertEqual([tuple(r[1:]) for r in p], [r[1:] for r in original[0][0][-len(p) :]])
            self.assertEqual(p[-1][0], 80 * (len(p) - 1))
        self.assertTrue(all(len(p) == 1 for p, _, _ in shorten([job(1)] * 16, 260)))

    def test_time_limited_view_has_same_cut(self):
        from .late_audit import join

        jobs = [job(20)] * 40
        results = list(join(jobs, 2561))
        self.assertGreater(len({len(p) for p, _, _ in results}), 1)
        for p, event, delay in results:
            self.assertEqual((p[0][0], p[-1][4], event, delay), (0, 19, "failed", 500))
            self.assertLessEqual(p[-1][0], 640)
            self.assertLessEqual(len(p), 8)

    def test_credit_only_for_verified_hits_and_first_ties(self):
        import numpy as np
        from .late_audit import credit

        scores = np.array([[1, 0], [1, 1], [0, 0], [0, 0]] * 2)
        valid = [True, False, False, False, False, True, False, True]
        result = credit([job(1)] * 8, valid, scores, list("abcdefgh"))
        self.assertEqual(result, [{"a_failed": 1}, {"f_failed": 1}])
        with self.assertRaises(ValueError):
            credit([job(1)] * 8, valid, scores, [])
