"""Offline invariants. Run explicitly inside the research environment."""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from . import challenge, sim
from .evaluate import calibration, hits, picks
from .predict import SCHEMA, Forecast, features, rank
from .train import OFFICE, WEB, label


class ForecastTests(unittest.TestCase):
    def test_generators(self):
        for generate in [
            challenge.generate,
            *(lambda n, seed, app=a: sim.generate(app, n, seed) for a in WEB + OFFICE),
        ]:
            rows = list(generate(100, 7))
            self.assertEqual(rows, list(generate(100, 7)))
            for prefix, event, delay in rows:
                self.assertEqual(len(features(prefix)), 16)
                times = [row[0] for row in prefix]
                self.assertEqual(times, sorted(set(times)))
                self.assertTrue(all(p == -1 or 0 <= p <= 1 for _, p, *_ in prefix))
                self.assertTrue(0 < delay <= 2001)
                self.assertEqual(event == "quiet", delay == 2001)

    def test_deadlines(self):
        self.assertEqual([label("failed", d) for d in (100, 101, 500, 501, 1000, 1001, 2000)], [4, 5, 5, 6, 6, 7, 7])
        self.assertEqual(label("quiet", 2001), 16)

    def test_one_slot_per_group_and_no_revisions(self):
        p = np.zeros((8, 17))
        p[:, 13] = 0.7
        p[3, 5] = 0.2
        p[4, 9] = 0.15
        p[:, 16] = 1 - p.sum(axis=1)
        self.assertEqual(rank(p[3]), ("failed", 0.2))
        self.assertEqual(picks(p).tolist(), [10, 2])
        y = np.array([1, 1, 1, 5, 8, 9, 9, 9])
        self.assertEqual(hits(y, picks(p)).tolist(), [True, False])

    def test_calibration(self):
        self.assertAlmostEqual(calibration(np.array([0.5, 0.5, 1]), np.array([True, False, True])), 0)

    def test_portable_softmax_and_schema(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "weights.json"
            path.write_text(json.dumps(dict(schema=SCHEMA, layers=[([[0] * 16] * 17, [1000] * 17)])))
            self.assertAlmostEqual(sum(Forecast(path).predict([(0, -1, True, False, 0, False)])), 1)
            path.write_text('{"schema":"old"}')
            with self.assertRaises(ValueError):
                Forecast(path)
