"""Exhaustively check the four-job likelihoods, ties and export."""

from itertools import combinations, product
import unittest

import numpy as np
from scipy.special import expit, logsumexp

from .contest import OBJECTIVES, fit, forward, gradient, pack
from .observations import encode
from .small import Tiny


def loss(z, y, objective):
    result = np.logaddexp(0, z).sum() - z @ y
    if objective == "pairs":
        for i, j in combinations(range(4), 2):
            if y[i] != y[j]:
                result += np.logaddexp(0, (z[j] - z[i]) if y[i] else (z[i] - z[j])) / 3
    if objective == "subset":
        energies = [sum(z[i] for i in choice) for choice in combinations(range(4), sum(y))]
        result += logsumexp(energies) - z @ y
    return result


class ContestTests(unittest.TestCase):
    def test_gradients_for_all_labels(self):
        z = np.array([-1.1, 0.2, 0.2, 2.5])
        for labels in product([0, 1], repeat=4):
            y = np.array(labels)
            for name in OBJECTIVES:
                steps = np.eye(4) * 1e-5
                expected = [(loss(z + h, y, name) - loss(z - h, y, name)) / 2e-5 for h in steps]
                np.testing.assert_allclose(gradient(z, y.astype(bool), name), expected, atol=1e-8, rtol=0)

    def test_permutation_equivariance_and_group_independence(self):
        z = np.array([1000.0, -1000, 2, 2])
        y = np.array([1, 0, 0, 1])
        perm = [2, 0, 3, 1]
        for name in OBJECTIVES:
            a = gradient(z, y, name)
            b = gradient(np.r_[z[perm], -z], np.r_[y[perm], 1 - y], name)
            np.testing.assert_allclose(b[:4], a[perm])
            self.assertTrue(np.isfinite(b).all())

    def test_fit_and_portable_parity(self):
        prefixes = [[(0, p, True, False, 0, False)] for p in (0.0, 0.5, 1.0, -1)]
        x = np.clip([encode(p, "robust_masked") for p in prefixes], -5, 5)
        y = np.array([False, False, True, False])
        for name in OBJECTIVES:
            weights, _ = fit(np.tile(x, (16, 1)), np.tile(y, 16), x, y, 225, name, epochs=4)
            reader = Tiny.load(pack(np.zeros(29), np.ones(29), weights))
            p = expit(forward(x, weights)[1])
            np.testing.assert_allclose([reader.probability(row) for row in prefixes], p, atol=1e-12, rtol=0)
            self.assertEqual(reader.pick(prefixes), p.argmax())
