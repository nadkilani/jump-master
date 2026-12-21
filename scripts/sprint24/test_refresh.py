"""Hold application evidence and visible read counts fixed."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import cadence, refresh


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.wave = dict(
            rows=[([[0, 0], [25, 0.6]], "failed", 101, 10)],
            latest=[[34, -1]],
            read_us=140,
        )

    def test_replaces_even_when_missing_or_tied(self):
        ((old, new),) = refresh.pair(self.wave)
        self.assertEqual(old, ([[0, 0], [25, 0.6]], "failed", 101, 10))
        self.assertEqual(new, ([[0, 0], [34, -1]], "failed", 101, 1))
        self.wave.update(latest=[[25, 0.7]])
        ((_, new),) = refresh.pair(self.wave)
        self.assertEqual(new, ([[0, 0], [25, 0.7]], "failed", 101, 10))

    def test_reject_missing_extra_late_or_invalid_samples(self):
        for override in (dict(latest=[]), dict(latest=[[20, 0]]), dict(latest=[[36, 0]]), dict(read_us=-1)):
            with self.assertRaises(ValueError):
                list(refresh.pair({**self.wave, **override}))

    def test_different_offsets_and_ineligible_waves(self):
        with TemporaryDirectory() as folder, patch.object(cadence, "BATCHES", 2), patch.object(cadence, "WAVES", 1):
            root = Path(folder)
            (root / "refresh").mkdir()
            for i, n in enumerate((0, 4)):
                start = refresh.FIRST + i * 8
                d = dict(
                    self.wave, start=start, pending=n, failed=sum(cadence.schedule(start + j)[0] for j in range(8))
                )
                d.update(rows=d["rows"] * n, latest=d["latest"] * n)
                (root / "refresh" / f"{start}.jsonl").write_text(json.dumps(d))
            counts, pairs = cadence.load(root, first=refresh.FIRST, folder="refresh", transform=refresh.pair)
            self.assertEqual((counts["waves"], len(pairs)), (2, 4))
