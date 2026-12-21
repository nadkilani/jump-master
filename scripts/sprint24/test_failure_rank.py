"""Check the conditional training set, one-slot ranking and paired accounting."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import numpy as np
from threadpoolctl import threadpool_limits

from . import failure_rank as rank


def prefix(progress):
    return [(0, 0, True, False, 0, False), (100, progress, True, False, 0, False)]


class FailureRankTests(unittest.TestCase):
    def test_fit_sees_only_useful_web_rows(self):
        events = [("failed", 100), ("ready", 101), ("failed", 500), ("ready", 501), ("revised", 200)]
        rows = [(prefix(i / 10), event, delay) for i, (event, delay) in enumerate(events)]
        with (
            patch.object(rank, "training_rows", return_value=rows) as source,
            patch.object(rank, "HistGradientBoostingClassifier") as classifier,
        ):
            _, sizes = rank.train()
        source.assert_called_once_with(32000, 201)
        self.assertEqual(sizes, {"web": 5, "useful": 2, "failed": 1})
        x, y = classifier.return_value.fit.call_args.args
        self.assertEqual(x.shape, (2, 29))
        self.assertEqual(sorted(zip(x[:, 1], y)), [(0.1, False), (0.2, True)])

    def test_weighted_score_is_not_clipped_and_uses_one_slot(self):
        # Both leading scores exceed one. The second wins only without clipping.
        rows = [(prefix(p), e, d) for p, e, d in [(0.9, "ready", 300), (0.8, "failed", 500)]]
        rows.extend([(prefix(0.1), "failed", 100)] * 6)
        shadow = Mock()
        shadow.probability.side_effect = lambda p: p[-1][1]
        conditional = Mock()
        q = np.array([0.5, 1, 0, 0, 0, 0, 0, 0])
        conditional.predict_proba.return_value = np.column_stack([1 - q, q])
        models = shadow, shadow, conditional
        stats = rank.paired_report([rank.evaluate(rows, models)], rank.NAMES)
        self.assertEqual((stats["slots"], stats["opportunities"]), (2, 1))
        self.assertEqual(stats["direct"]["failed_hits"], 0)
        record = stats["failure_rank"]
        self.assertEqual((record["hits"], record["failed_hits"], record["different_from_direct"]), (1, 1, 1))
        self.assertEqual(record["failed_per_1000_vs_direct"], [500, 500])
        self.assertEqual(record["points_vs_direct"], [0, 0])

    def test_apply_same_failure_weight_to_mixed_probability(self):
        rows = [prefix(p) for p in (0.7, 0.6, 0.1, 0.2)]
        direct = Mock()
        direct.probability.side_effect = lambda p: p[-1][1]
        mixed = Mock()
        mixed.probability.side_effect = [0.9, 0.1, 0.8, 0.1]
        q = np.array([0.0, 1, 1, 0])
        conditional = Mock()
        conditional.predict_proba.return_value = np.column_stack([1 - q, q])
        picks = rank.choices(rows, direct, direct, conditional, mixed)
        self.assertEqual(picks.tolist(), [[0, 0, 0, 1, 0, 2]])

    def test_packed_model_matches_the_fitted_pair(self):
        prefixes = [prefix(p) for p in (0, 0.25, 0.5, 0.75)] * 16
        x = np.array([rank.encode(p, rank.ROBUST) for p in prefixes])
        with TemporaryDirectory() as folder, threadpool_limits(limits=1):

            def fit(y):
                return rank.HistGradientBoostingClassifier(max_iter=3, min_samples_leaf=2, random_state=17).fit(x, y)

            useful = fit(x[:, 1] >= 0.25)
            conditional = fit(x[:, 1] == 0.5)
            path = Path(folder) / "direct.json"
            path.write_bytes(rank.export(useful, rank.ROBUST))
            payload = rank.pack(path, conditional)
            packed = rank.FailureRank.load(payload)
            p = useful.predict_proba(x)[:, 1]
            q = conditional.predict_proba(x)[:, 1]
            np.testing.assert_allclose([packed.score(row) for row in prefixes], p * (1 + 0.5 * q))
            self.assertEqual(packed.pick(prefixes[:4]), 2)
            with self.assertRaises(ValueError):
                packed.pick(prefixes[:3])
            with self.assertRaises(ValueError):
                rank.FailureRank.load(path.read_bytes())
            data = json.loads(payload)
            del data["conditional"]
            with self.assertRaises(ValueError):
                rank.FailureRank.load(json.dumps(data).encode())

    def test_incomplete_pair_cannot_be_scored(self):
        with self.assertRaises(ValueError):
            rank.evaluate([(prefix(0.5), "ready", 250)] * 4, ())
