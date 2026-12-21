"""Exercise the finite numeric shadow format, including exact split semantics."""

import json
import math
import unittest

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits

from .distill import calibration, compare, export, reference, summarize
from .observations import encode
from .shadow import SCHEMA, Shadow


def reading(progress, t=0):
    return t, progress, True, False, 0, False


def load(nodes, **kwargs):
    data = dict(schema=SCHEMA, encoder="base", trees=[nodes], bias=0.0)
    data.update(kwargs)
    return Shadow.load(json.dumps(data).encode())


class ShadowTests(unittest.TestCase):
    def test_threshold_and_slot_budget(self):
        model = load([[1, 0.5, 1, 2], [-1], [1]])
        low, equal, high = [[reading(v)] for v in (math.nextafter(0.5, 0), 0.5, math.nextafter(0.5, 1))]
        self.assertEqual(model.pick([low, equal, high, high]), 2)
        self.assertEqual(model.pick([equal, low, low, equal]), 0)
        with self.assertRaises(ValueError):
            model.pick([high])

    def test_extreme_finite_logits(self):
        model = load([[1, 0.5, 1, 2], [-702], [-701]])
        self.assertGreater(model.probability([reading(1)]), model.probability([reading(0)]))
        self.assertEqual(load([[-800]]).probability([reading(0)]), 0.0)

    def test_bad_model(self):
        for nodes in (
            [],
            [[math.inf]],
            [[True]],
            [[16, 1, 1, 1], [0]],
            [[1, math.nan, 1, 1], [0]],
            [[1, 0, 0, 1], [0]],
            [[1, 0, 1, 2], [0]],
        ):
            with self.assertRaises(ValueError):
                load(nodes)
        for options in ({"schema": "older"}, {"encoder": "sequence"}, {"bias": -math.inf}):
            with self.assertRaises(ValueError):
                load([[0]], **options)

    def test_invalid_observations(self):
        model = load([[1]])
        for prefix in (
            [],
            [reading(-0.1)],
            [reading(math.nan)],
            [reading(1.1)],
            [reading(0), reading(0.1)],
            [reading(0, 2), reading(0.1, 1)],
            [(0, -1, "true", False, 0, False)],
            [(0, -1, True, False, -1, False)],
        ):
            with self.assertRaises(ValueError):
                model.probability(prefix)

    def test_exact_export_on_missing_stale_reset_noise_and_ties(self):
        prefixes = [
            [reading(-1)],
            [reading(0.5, t) for t in range(12)],
            [reading(0.5), reading(0.1, 1)],
            [reading(0.2), (2, 1.0, False, True, 1, True)],
            [reading(1)],
        ]
        with threadpool_limits(limits=1):
            for encoder in ("base", "robust_masked", "relative", "anchored", "secant", "sparse_secant"):
                x = np.array([encode(p, encoder) for p in prefixes] * 12)
                y = np.tile([False, True, False, False, True], 12)
                for cls in (HistGradientBoostingClassifier, HistGradientBoostingRegressor):
                    model = cls(max_iter=5, min_samples_leaf=2, random_state=42).fit(x, y)
                    shadow = Shadow.load(export(model, encoder))
                    actual = [shadow.probability(p) for p in prefixes * 12]
                    np.testing.assert_allclose(actual, reference(model, x), rtol=0, atol=1e-12)
                    self.assertEqual(shadow.pick([prefixes[0]] * 4), 0)

    def test_paired_distillation_includes_empty_slots_and_failed_hits(self):
        prefixes = [[reading(v)] for v in (0, 1, 0, 0)]
        rows = [(p, e, 250) for p, e in zip(prefixes * 2, ["revised", "failed"] + ["quiet"] * 6)]
        x = np.array([encode(p, "base") for p in prefixes * 12])
        y = x[:, 1] > 0
        with threadpool_limits(limits=1):
            models = {
                name: HistGradientBoostingClassifier(min_samples_leaf=2, max_iter=2).fit(x, y if name == "soft" else ~y)
                for name in ("boosted", "direct", "hard", "soft")
            }
            shadows = {k: Shadow.load(export(m, "base")) for k, m in models.items()}
            result = summarize([compare(rows, models, shadows, early=True)])
        self.assertEqual(result["early_group"]["different_from_direct"], 0)
        self.assertNotIn("selected", result["early_group"])
        self.assertEqual((result["slots"], result["opportunities"]), (2, 1))
        self.assertEqual(result["soft"]["failed_hits"], 1)
        self.assertEqual(result["soft"]["points_vs_hard"], [100, 100])
        self.assertEqual(result["soft"]["different_from_direct"], 2)

    def test_calibration_includes_zero_and_one(self):
        scores = calibration(np.array([False, True, True]), np.array([0, 0.5, 1]))
        self.assertAlmostEqual(scores["brier"], 0.25 / 3)
        self.assertAlmostEqual(scores["ece10"], 0.5 / 3)
