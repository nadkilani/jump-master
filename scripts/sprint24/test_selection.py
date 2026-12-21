"""Check the four-way selection distribution and matching export costs."""

from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

import numpy as np
from threadpoolctl import threadpool_limits

from .selection import fit_pair, weights
from .shadow import Shadow
from .slots import sim


class SelectionTests(unittest.TestCase):
    def test_against_exhaustive_draws_with_ties(self):
        scores = np.array([0.8, 0.3, 0.8, 0.1, 0.6])
        counts = np.zeros(len(scores))
        for group in product(range(len(scores)), repeat=4):
            # First maximum with random draw order assigns exchangeable ties equal mass.
            counts[group[np.argmax(scores[list(group)])]] += 1
        np.testing.assert_allclose(weights(scores), 0.25 + 0.75 * counts / counts.mean())
        np.testing.assert_allclose(weights([0, 0, 0]), 1)
        for bad in ([], [[1]], [np.nan], [np.inf]):
            with self.assertRaises(ValueError):
                weights(bad)

    def test_prefix_only_pilot_and_paired_export(self):
        rows = list(sim.generate("gmail", 768, 91))
        pilot = Mock(trees=range(6))
        pilot.probability.side_effect = lambda p: len(p) / 100
        with TemporaryDirectory() as folder, threadpool_limits(limits=1):
            out = Path(folder)
            stats = fit_pair(rows, pilot, 11, out, "test")
            self.assertAlmostEqual(stats["mean"], 1)
            self.assertLess(stats["effective"], len(rows))
            self.assertEqual([call.args for call in pilot.probability.call_args_list], [(p,) for p, _, _ in rows])
            for filename in ("test.json", "test_weighted.json"):
                model = Shadow.load((out / filename).read_bytes())
                self.assertEqual(len(model.trees), 6)
                self.assertEqual(model.encoder, "base")
