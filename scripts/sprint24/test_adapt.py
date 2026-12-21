"""Keep history separate from the next transfer diagnostic."""

import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import numpy as np

from scripts.forecast.downloads import CHUNKS, EXPECTED

from .adapt import batches, rebase, train
from .burst_link import BurstLink, schedule
from .observations import encode, projections


class AdaptTests(unittest.TestCase):
    def test_clock_ablation_uses_the_same_rows_in_the_same_order(self):
        def row(i, event):
            return ([(10, i / 100, True, False, 0, False)], event, 150)

        web = [row(i, "quiet") for i in range(32)]
        old = [[row(i, "failed") for i in range(40, 48)]]
        variable = [[row(i, "ready") for i in range(48, 56)]]
        with (
            patch("scripts.sprint24.adapt.training_rows", return_value=web),
            patch("scripts.sprint24.adapt.batches", side_effect=[old, variable]),
            patch("scripts.sprint24.adapt.fit"),
            patch("scripts.sprint24.adapt.HistGradientBoostingClassifier") as classifier,
        ):
            classifier.return_value.fit.side_effect = lambda x, y: (x.copy(), y.copy())
            models, count = train(Path("."), clocks=True)
        self.assertEqual(count, 16)
        self.assertFalse(models["direct"][1].any())
        x, y = models["mixed"]
        self.assertEqual((len(y), y.sum()), (32, 16))
        np.testing.assert_array_equal(y, x[:, 1] >= 0.4)
        np.testing.assert_array_equal(models["anchored"][0][:, :29], x)
        np.testing.assert_array_equal(models["relative"][0][:, :28], x[:, 1:])
        for key in ("anchored", "relative"):
            np.testing.assert_array_equal(models[key][1], y)

    def test_interval_votes_exclude_nonpositive_progress(self):
        self.assertEqual(projections([(0, 0.5), (10, 0.5), (200, 0)], 220), [-1] * 5)
        # Each pair predicts the same finish at t=1000. The lead depends on
        # elapsed time since the last observed meter, including missing samples.
        line = [(0, 0), (250, 0.25), (500, 0.5)]
        self.assertEqual(projections(line, 500), [500, 500, 500, 0, 1])
        self.assertEqual(projections(line, 900), [100, 100, 100, 1, 0])
        self.assertEqual(projections(line, 1100), [-100, -100, -100, 1, 0])

    def test_late_watch_preserves_intervals_labels_and_relative_features(self):
        prefix = [(100 * i, i / 16, True, False, 0, False) for i in range(12)]
        prefix.append((1200, -1, True, False, 0, False))
        rows = [(prefix, "failed", 440)]
        [(late, event, delay)] = rebase(rows)
        self.assertEqual((event, delay), ("failed", 440))
        self.assertEqual([p[0] for p in late], list(range(0, 800, 100)))
        self.assertEqual(encode(prefix, "relative"), encode(late, "relative"))
        self.assertEqual(encode(prefix, "anchored")[-1], 400)
        self.assertNotEqual(encode(late, "anchored")[-1], 400)
        self.assertEqual(encode(prefix[-1:], "anchored")[-1], -1)

    def test_variable_flushes_and_late_corruption(self):
        seen = set()
        for index in range(50):
            path = f"/{index}"
            corrupt, packets = schedule(path)
            self.assertEqual((corrupt, packets), schedule(path))
            self.assertEqual(sum(count for _, count in packets), CHUNKS)
            self.assertTrue(all(delay > 0 and 1 <= count <= 8 for delay, count in packets))
            if corrupt in seen:
                continue
            seen.add(corrupt)
            handler = Mock(path=path, wfile=io.BytesIO())
            with patch("scripts.sprint24.burst_link.time.sleep") as sleep:
                BurstLink.do_GET(handler)
            self.assertEqual(sleep.call_count, len(packets))
            data = handler.wfile.getvalue()
            self.assertEqual(len(data), len(EXPECTED))
            self.assertEqual(data[:-1], EXPECTED[:-1])
            self.assertEqual(data != EXPECTED, corrupt)
        self.assertEqual(seen, {True, False})

    def test_disjoint_paths_and_whole_block_filter(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            for folder in ("pipeline", "shift", "refine", "burst", "replication"):
                (root / folder).mkdir()
            for i in range(12):
                for folder, name in (
                    ("pipeline", f"batch{i}"),
                    ("shift", str(46000 + i * 256)),
                    ("refine", str(60000 + i * 256)),
                    ("refine", str(70000 + i * 256)),
                    ("burst", str(80000 + i * 256)),
                    ("replication", str(90000 + i * 256)),
                ):
                    path = root / folder / f"{name}.jsonl"
                    count = 256 if folder == "pipeline" else 8
                    path.write_text((json.dumps(str(path)) + "\n") * count)
            paths = []
            for name in ("prior_stable", "prior_variable", "stable", "variable", "burst", "replication"):
                paths.extend(rows[0] for rows in batches(root, name))
            self.assertEqual(len(set(paths)), 60)
            (root / "burst" / "80000.jsonl").write_text("[]\n")
            with self.assertRaises(ValueError):
                list(batches(root, "burst"))
