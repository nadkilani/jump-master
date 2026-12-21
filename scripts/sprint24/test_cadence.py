"""Independent cohorts keep short waves and validate each file."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import cadence


class CadenceTests(unittest.TestCase):
    def test_plan_is_fixed_before_inputs(self):
        for i in range(16):
            start = cadence.FIRST + i * 8
            order, delay, intervals = cadence.plan(start)
            self.assertEqual((order, delay, intervals), cadence.plan(start))
            self.assertEqual(sorted(order), list(range(8)))
            self.assertTrue(0.38 <= delay <= 0.78)
            self.assertTrue(all(0 < t <= 0.36 for t in intervals))

    def test_each_verdict_checked_even_for_unsampled_jobs(self):
        start = cadence.FIRST
        events = ["failed" if cadence.schedule(start + i)[0] else "ready" for i in range(8)]
        cadence.verify_wave(start, events)
        with self.assertRaises(ValueError):
            cadence.verify_wave(start, events[:-1])
        events[-1] = "failed" if events[-1] == "ready" else "ready"
        with self.assertRaises(ValueError):
            cadence.verify_wave(start, events)

    def test_reject_gaps_and_partial_groups(self):
        with TemporaryDirectory() as folder, patch.object(cadence, "BATCHES", 1), patch.object(cadence, "WAVES", 2):
            root = Path(folder)
            (root / "cadence").mkdir()
            output = root / "cadence" / f"{cadence.FIRST}.jsonl"
            waves = []
            for i, pending in enumerate((3, 6)):
                start = cadence.FIRST + 8 * i
                failed = sum(cadence.schedule(start + j)[0] for j in range(8))
                waves.append(dict(start=start, pending=pending, failed=failed, rows=[1] * (4 * i)))
            output.write_text("\n".join(map(json.dumps, waves)))
            counts, rows = cadence.load(root)
            self.assertEqual(counts["pending"], 9)
            self.assertEqual(len(rows), 4)
            for broken in (waves[:1], waves[::-1], [waves[0], dict(waves[1], rows=[1, 2])]):
                output.write_text("\n".join(map(json.dumps, broken)))
                with self.assertRaises(ValueError):
                    cadence.load(root)
