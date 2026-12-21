"""Regression cases for auxiliary outcomes and the web-only epoch selector."""

import unittest

import numpy as np
from threadpoolctl import threadpool_limits

from .temporal import primary, targets, temporal, train_net


class TemporalTests(unittest.TestCase):
    def test_prefix_truncation_padding_and_missing_are_distinct(self):
        row = [(i * 100, i / 10, True, False, 0, False) for i in range(10)]
        row[8] = (800, -1, False, True, 0, False)
        np.testing.assert_allclose(temporal(row), temporal(row[-8:]))
        recent = np.array(temporal(row[-3:])).reshape(8, 9)
        np.testing.assert_equal(recent[:5], 0)
        np.testing.assert_allclose(recent[-2], [1, 0.1, 0, 0, 0, 0, 1, 0, 0])
        self.assertAlmostEqual(recent[-1, 4], 0.2)
        self.assertEqual(recent[-3, 4], 0)

    def test_primary_label_is_unaffected_by_auxiliary_windows(self):
        rows = [
            ([], "ready", 100),
            ([], "failed", 101),
            ([], "ready", 500),
            ([], "failed", 501),
            ([], "interrupted", 200),
            ([], "revised", 500),
            ([], "quiet", 2001),
        ]
        np.testing.assert_equal(
            targets(rows),
            [
                [0, 1, 1, 0, 0],
                [1, 0, 1, 1, 0],
                [1, 0, 1, 0, 0],
                [0, 0, 1, 1, 0],
                [0, 0, 0, 0, 1],
                [0, 0, 0, 0, 1],
                [0, 0, 0, 0, 0],
            ],
        )

    def test_restored_primary_score_is_the_reported_validation_score(self):
        rng = np.random.default_rng(17)
        x = rng.normal(size=(640, 3))
        y = rng.random((640, 5)) < 0.3
        with threadpool_limits(limits=1):
            for labels, column in ((y[:, 0], 1), (y, 0)):
                model, stats = train_net(x[:512], labels[:512], x[512:], y[512:, 0], 23, epochs=4)
                p = primary(model, x[512:])
                np.testing.assert_allclose(p, model.predict_proba(x[512:])[:, column])
                self.assertAlmostEqual(np.mean((p - y[512:, 0]) ** 2), stats["brier"])
