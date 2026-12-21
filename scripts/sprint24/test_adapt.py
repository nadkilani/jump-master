"""Keep history separate from the next transfer diagnostic."""

import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from scripts.forecast.downloads import CHUNKS, EXPECTED

from .adapt import batches
from .burst_link import BurstLink, schedule


class AdaptTests(unittest.TestCase):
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
            for folder in ("pipeline", "shift", "refine", "burst"):
                (root / folder).mkdir()
            for i in range(12):
                for folder, name in (
                    ("pipeline", f"batch{i}"),
                    ("shift", str(46000 + i * 256)),
                    ("refine", str(60000 + i * 256)),
                    ("refine", str(70000 + i * 256)),
                    ("burst", str(80000 + i * 256)),
                ):
                    path = root / folder / f"{name}.jsonl"
                    count = 256 if folder == "pipeline" else 8
                    path.write_text((json.dumps(str(path)) + "\n") * count)
            paths = []
            for name in ("prior_stable", "prior_variable", "stable", "variable", "burst"):
                paths.extend(rows[0] for rows in batches(root, name))
            self.assertEqual(len(set(paths)), 48)
            (root / "burst" / "80000.jsonl").write_text("[]\n")
            with self.assertRaises(ValueError):
                list(batches(root, "burst"))
