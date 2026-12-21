"""Unit tests for OOD timing transfer benchmark."""
from __future__ import annotations

import unittest

from bench import FAMILIES, evaluate, generate_ood


class TimingTransferTests(unittest.TestCase):
    def test_generate_ood_is_deterministic_and_positive(self) -> None:
        f1, x1, y1 = generate_ood(seed=41203, per_family=10)
        f2, x2, y2 = generate_ood(seed=41203, per_family=10)
        self.assertEqual(f1, f2)
        self.assertEqual(len(f1), 10 * len(FAMILIES))
        self.assertTrue((x1 > 0).all() and (y1 > 0).all())
        self.assertTrue((x1 == x2).all() and (y1 == y2).all())

    def test_evaluate_runs_cleanly_on_published_blocks(self) -> None:
        res = evaluate()
        self.assertEqual(res["train_jobs"], 1920)
        self.assertEqual(res["ood_jobs"], 360)
        self.assertIn("recent_speed", res["overall"])


if __name__ == "__main__":
    unittest.main()
