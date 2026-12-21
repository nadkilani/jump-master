"""The teacher may see a cleaner version of exactly the same observations."""

import unittest

import numpy as np
from threadpoolctl import threadpool_limits

from .budget import binary_examples, train
from .privileged import views
from .shadow import Shadow
from .window import training_rows


class PrivilegedTests(unittest.TestCase):
    def test_matches_standard_masks_and_preserves_the_clock(self):
        original, shown = zip(*views(128, 231))
        self.assertEqual(list(shown), training_rows(128, 231))
        self.assertTrue(any(p != q for p, (q, _, _) in zip(original, shown, strict=True)))
        for p, (q, _, _) in zip(original, shown, strict=True):
            for a, b in zip(p, q, strict=True):
                self.assertEqual((a[0], *a[2:]), (b[0], *b[2:]))

    def test_fractional_log_loss_and_weight_mass(self):
        x = np.array([[-3], [0], [1], [8]])
        target = np.array([0, 0.3, 0.7, 1])
        design, labels, weights = binary_examples(x, target)
        z = design[:, 0]
        actual = (weights * (np.logaddexp(0, z) - z * labels)).reshape(-1, 2).sum(1)
        np.testing.assert_allclose(actual, np.logaddexp(0, x[:, 0]) - x[:, 0] * target)
        np.testing.assert_allclose(weights.reshape(-1, 2).sum(1), 1)
        for bad in ([0], [-1, 0, 1, 2], [0, 0, 1, np.nan]):
            with self.assertRaises(ValueError):
                binary_examples(x, bad)

    def test_constant_soft_targets_survive_export(self):
        rows = training_rows(128, 231)
        with threadpool_limits(limits=1):
            model = Shadow.load(train(rows, 7, 231, targets=np.full(len(rows), 0.375)))
        self.assertEqual(len(model.trees), 7)
        self.assertEqual(model.encoder, "base")
        for prefix, _, _ in rows[:20]:
            self.assertAlmostEqual(model.probability(prefix), 0.375)
