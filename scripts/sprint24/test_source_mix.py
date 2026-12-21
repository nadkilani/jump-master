"""Check source metadata, matched groups, and resampling across the same eight transfers."""

import unittest
from unittest.mock import Mock, patch

import numpy as np

from . import source_mix as mix


def row(i):
    return ([(0, i / 20, True, False, 0, False)], "failed" if i % 2 else "ready", 200)


class SourceMixTests(unittest.TestCase):
    def test_one_copy_per_job_and_source_balance(self):
        transfers = [row(i) for i in range(8)]
        with patch.object(mix, "_jobs", return_value=[row(i) for i in range(8, 16)]) as jobs:
            result = list(mix.interleave(transfers, 1924))
        jobs.assert_called_once_with(1924, 2)
        for i in range(0, 16, 4):
            group = result[i : i + 4]
            start = i // 2
            self.assertCountEqual([r for byte, r in group if byte], transfers[start : start + 2])
            self.assertCountEqual([r for byte, r in group if not byte], [row(start + 8), row(start + 9)])
        with self.assertRaises(ValueError):
            list(mix.interleave(transfers[:4], 1924))

    def test_calibration_reads_only_previous_transfers(self):
        mixed = Mock()
        mixed.probability.side_effect = lambda p: p[0][1]
        negative = row(1)[:2] + (501,)
        with patch.object(mix, "batches", side_effect=[[[negative]], [[row(8)]]]) as batches:
            mapping = mix.calibrate("lab", mixed)
        self.assertEqual([c.args for c in batches.call_args_list], [("lab", "stable"), ("lab", "variable")])
        self.assertGreater(mapping.coef_.item(), 0)

    def test_adjustment_only_on_byte_counter_and_whole_block_interval(self):
        base, rank, mixed, mapping = Mock(), Mock(), Mock(), Mock()
        base.probability.return_value = 0.1
        mixed.probability.return_value = 0.4
        rank.useful.probability.return_value = 0.6
        rank.score.return_value = 0.7
        mapping.predict_proba.return_value = np.tile([0.2, 0.8], (8, 1))
        transfers = [row(i) for i in range(8)]
        visual = [row(i) for i in range(4)] + [(row(i)[0], "quiet", 2001) for i in range(4)]
        with patch.object(mix, "_jobs", return_value=visual):
            report = mix.summarize([mix.evaluate(transfers, 1924, (base, rank, mixed, mapping))])
        self.assertEqual((report["slots"], report["opportunities"]), (4, 4))
        self.assertEqual(report["routed"]["byte_picks"], 0)
        self.assertEqual(report["routed"]["hits"], 2)
        self.assertEqual(report["calibrated"]["byte_hits"], 4)
        self.assertEqual(report["calibrated"]["points_vs_routed"], [50.0, 50.0])
