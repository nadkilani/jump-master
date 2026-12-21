"""The acquisition gate cannot inspect new readings or unverified futures."""

import unittest

from .acquire import Example, evaluate, fit, request, simulated, visible
from .test_shadow import reading


class Meter:
    def pick(self, prefixes):
        return max(range(4), key=lambda j: prefixes[j][-1][1])


class AcquisitionTests(unittest.TestCase):
    def test_no_access_to_last_reading_or_future(self):
        previous = [(reading(i / 10), reading(0.3, 90)) for i in range(4)]
        self.assertEqual(visible(previous), visible(previous[::-1]))
        a, b = [
            next(simulated([(p + (reading(float(i == k), t),), event, t) for i, p in enumerate(previous)], Meter()))
            for k, t, event in [(1, 150, "ready"), (2, 250, "failed")]
        ]
        self.assertEqual(a.inputs, b.inputs)
        self.assertEqual((a.previous, a.latest, b.previous, b.latest), (0, 1, 0, 2))
        with self.assertRaises(ValueError):
            visible(previous[:3])

    def test_mandatory_fallback_and_unchanged_deadline(self):
        jobs = [((reading(1),), "failed", 150)] * 4
        row = next(simulated(jobs, Meter()))
        self.assertEqual(request(None, [row.inputs], 0).tolist(), [True])
        self.assertEqual(row.credit(True, 0), (1, 1))
        self.assertEqual(row.credit(True, 50), (0, 0))
        with self.assertRaises(ValueError):
            row.credit(False, 0)
        with self.assertRaises(ValueError):
            fit([row])
        with self.assertRaises(ValueError):
            evaluate([row], None, 0, 2)

    def test_gain_depends_on_latency_and_revisions_never_count(self):
        row = Example((0,), 0, 1, (("revised", 300), ("failed", 150)), 1)
        self.assertEqual(row.credit(False, 0), (0, 0))
        tree = fit([row] * 32)
        self.assertEqual([request(tree, [row.inputs], t).item() for t in (0, 25, 50, 100)], [True, True, False, False])
        summary = evaluate([row] * 8, tree, 0, 2)
        self.assertEqual(summary["learned"], dict(hits=8, failed=8, reads=8))
        self.assertEqual(summary["delta_vs_previous"], [[8, 8], [8, 8]])
