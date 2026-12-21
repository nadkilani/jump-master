"""Verify source separation and identical replay across observation times."""

import unittest
from unittest.mock import Mock, patch

import numpy as np

from . import competition as study
from .test_source_mix import row


def fixed(p):
    mapping = Mock()
    mapping.predict_proba.side_effect = lambda x: np.tile([1 - p, p], (len(x), 1))
    return mapping


class CompetitionTests(unittest.TestCase):
    def setUp(self):
        self.readers = [Mock() for _ in range(4)]
        for reader, value in zip(self.readers, (0.1, 0.5, 0.3, 0.6), strict=True):
            reader.probability.return_value = value
        self.models = (*self.readers, [fixed(p) for p in (0.4, 0.8, 0.3, 0.7)])

    def test_specialist_only_sees_measured_jobs(self):
        sensor = np.array([True, False, False, True])
        ps = [row(i)[0] for i in range(4)]
        values = study.scores(ps, sensor, *self.models)
        self.assertEqual([a.args[0] for a in self.readers[-1].probability.call_args_list], [ps[0], ps[3]])
        np.testing.assert_allclose(values[~sensor, 4:], 0.5)
        np.testing.assert_allclose(values[0, 4:], [0.3, 0.4, 0.6, 0.8, 0.3, 0.7])

    def test_preserve_parent_sensor_and_first_index_ties(self):
        values = np.zeros((8, len(study.NAMES)))
        sensor = np.array([True, False, False, True] * 2)
        values[:, study.NAMES.index("byte")] = [0.1, 0.7, 0.7, 0.2] * 2
        values[6, study.NAMES.index("eta")] = 1
        ranked = study.within_sensor(values, sensor)
        self.assertEqual(ranked[:, len(study.NAMES)].reshape(-1, 4).argmax(1).tolist(), [3, 1])
        self.assertEqual(ranked[:, -1].reshape(-1, 4).argmax(1).tolist(), [3, 3])
        with self.assertRaises(ValueError):
            study.within_sensor(values, ~np.ones(8, dtype=bool))

    def test_paired_views_preserve_opportunities_failures_and_clusters(self):
        pairs = [(row(i), row(i)) for i in range(12)]
        with patch.object(study.source_mix, "_jobs", return_value=[(row(0)[0], "quiet", 200)] * 8):
            report = study.compare(pairs, 2462, self.models)
        self.assertEqual((report["slots"], report["unpaired_waves"], report["opportunities"]), (4, 1, 4))
        self.assertEqual(report["prior"]["byte"]["hits"], 4)
        self.assertEqual(report["routed"]["visual"]["picks"], 4)
        self.assertEqual(report["local_byte"]["points_vs_routed"], [100, 100])
        self.assertEqual(report["fresh_byte"]["points_vs_byte"], [0, 0])
        self.assertEqual(report["fresh_byte"]["failed_hits"], report["byte"]["failed_hits"])
        with self.assertRaises(ValueError):
            study.compare(pairs[:-1], 2462, self.models)
        pairs[0] = row(0), row(1)
        with self.assertRaises(ValueError):
            study.compare(pairs, 2462, self.models)
