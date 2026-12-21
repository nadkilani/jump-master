"""A delayed meter cannot reveal future observations or change outcomes."""

import unittest
from unittest.mock import Mock

import numpy as np

from .freshness import delivered, inputs, observations, predict


def prefix(last):
    return tuple((t, v, True, False, 0, False) for t, v in ((10, 0.1), (90, 0.2), (130, 0.3), (240, last)))


class FreshnessTests(unittest.TestCase):
    def test_anchor_and_exact_cutoff(self):
        p = prefix(0.9)
        self.assertEqual(delivered(p, 0), (p, 0))
        self.assertEqual(delivered(p, 110), (p[:3], 110))
        self.assertEqual(delivered(p, 111), (p[:2], 150))
        self.assertEqual(delivered(p, 400), (p[:1], 230))
        self.assertEqual(delivered(p, 50), delivered(prefix(0.1), 50))
        with self.assertRaises(ValueError):
            delivered(p, -1)

    def test_label_changes_cannot_affect_delivery(self):
        rows = [(prefix(0.4), "ready", 300)] * 32
        a, age = observations(rows, 2216, "jitter")
        b, other = observations([(p, "revised", 1) for p, _, _ in rows], 2216, "jitter")
        self.assertEqual(a, b)
        np.testing.assert_array_equal(age, other)
        self.assertTrue(age.any())
        self.assertEqual(rows[0][0], prefix(0.4))

    def test_newest_age_is_local_to_each_four(self):
        ages = np.array([200, 75, 120, 400, 0, 90, 25, 10])
        zero, batch, one = inputs(np.ones((8, 2)), ages)
        np.testing.assert_array_equal(zero[:, -1], np.zeros(8))
        np.testing.assert_array_equal(batch[:, -1], [75] * 4 + [0] * 4)
        np.testing.assert_array_equal(one[:, -1], ages)
        for bad in ([1] * 3, [1, 2, 3, -1], [0, 0, np.nan, 1]):
            with self.assertRaises(ValueError):
                inputs(np.ones((len(bad), 2)), np.array(bad))

    def test_wrong_age_reuses_the_individual_model(self):
        tree = Mock()
        tree.probability.return_value = 0.3
        model = Mock()
        model.predict_proba.side_effect = lambda x: np.column_stack([1 - x[:, -1] / 500, x[:, -1] / 500])
        scores = predict([prefix(0.5)] * 4, np.array([0, 100, 200, 300]), [tree, tree], [model] * 3)
        np.testing.assert_allclose(scores[:, 5], [0, 0.2, 0.4, 0.6])
        np.testing.assert_allclose(scores[:, 6], 0)
        np.testing.assert_allclose(scores[:, 7], np.minimum(0, scores[:, 0] + [0, 100, 200, 300]))
