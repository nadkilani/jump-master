"""Lock the historical fit, complementary assignments and paired accounting."""

import unittest
from unittest.mock import Mock, patch

import numpy as np

from . import meter
from . import source_mix as mix


def rows():
    return [
        (
            [(0, -1, False, False, 0, True), (100 + i, (i + 1) / 17, True, False, 0, False)],
            "failed" if i % 2 else "ready",
            200 if i % 4 in (0, 3) else 501,
        )
        for i in range(8)
    ]


class MeterTests(unittest.TestCase):
    def test_unseen_widths_leave_labels_and_missing_readings_intact(self):
        original = rows()
        fixed = list(meter.views(original, 100000, False))
        self.assertEqual([(n == 0, r) for n, r in fixed], list(mix.assignments(original, 100000)))
        varied = list(meter.views(original, 100000, True))
        self.assertEqual(len(varied), 16)
        for i, (n, (prefix, event, delay)) in enumerate(varied):
            self.assertEqual(n == 0, fixed[i][0] == 0)
            source, e, d = original[4 * (i // 8) + i % 4]
            self.assertEqual((prefix[0], event, delay), (source[0], e, d))
            if n:
                self.assertNotIn(n, meter.TRAIN_BINS)
                self.assertLessEqual(prefix[-1][1], source[-1][1])
                self.assertLess(source[-1][1] - prefix[-1][1], 1 / n)
                self.assertAlmostEqual(prefix[-1][1] * n, round(prefix[-1][1] * n))
            else:
                self.assertEqual(prefix, source)

    def test_precision_interactions_use_visible_remaining_work(self):
        p = [[(0, level)] for level in (-1, 0.5, 0.5, 0.9, 1)]
        x = meter.features(p, [10, 0, 10, 10, 10], [0.5] * 5)
        np.testing.assert_allclose(x[:, 1], [0, 0, 1, 1, 0])
        np.testing.assert_allclose(x[:, 3], [0, 0, 0.2, 1, 0])

    def test_historical_fit_and_controls_agree_with_swap(self):
        mixed, rank, boosted = Mock(), Mock(), Mock()
        mixed.probability.side_effect = lambda p: 0.1 + p[-1][1]
        rank.useful.probability.return_value = 0.55
        rank.score.return_value = 0.5
        boosted.probability.return_value = 0.2
        with patch.object(meter, "batches", return_value=[rows()]) as history:
            with patch.object(mix, "batches", return_value=[rows()]) as exact_history:
                models = (boosted, rank, mixed, *meter.fit("lab", mixed))
        for calls in (history, exact_history):
            self.assertEqual([c.args for c in calls.call_args_list], [("lab", "stable"), ("lab", "variable")])
        control = mix.summarize([mix.evaluate(rows(), 100000, models[:5], swap=True)])
        report = meter.summarize([meter.evaluate(rows(), 100000, models, varied=False)])
        self.assertEqual((report["slots"], report["unique_transfers"]), (4, 8))
        for name in mix.NAMES:
            for key in ("hits", "failed_hits", "points_vs_mixed"):
                self.assertEqual(report[name][key], control[name][key])
        for name in meter.NAMES:
            both = [report[name][s] for s in ("byte", "coarse")]
            self.assertEqual(sum(r["picks"] for r in both), 4)
            self.assertEqual(sum(r["ready_hits"] + r["failed_hits"] for r in both), report[name]["hits"])
            for source in ("byte", "coarse"):
                r = report[name][source]
                if name in ("dual", "precision"):
                    self.assertTrue(0 <= r["brier"] <= 1)
                for kind in ("ready", "failed"):
                    delta = r[kind + "_hits"] - report["mixed"][source][kind + "_hits"]
                    self.assertEqual(delta, r[kind + "_gains_vs_mixed"] - r[kind + "_losses_vs_mixed"])
