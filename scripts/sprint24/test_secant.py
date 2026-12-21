"""The two slim encoders use elapsed time, including gaps in delivered progress."""

import unittest

from .observations import encode
from .test_shadow import reading


class SecantTests(unittest.TestCase):
    def test_all_pairs_reproduces_robust_rate(self):
        prefix = [reading(v, i * 90) for i, v in enumerate((-1, 0, 0.5, 0, 0.9, -1, 1, 1, 0.5, -1))]
        for i in range(1, len(prefix) + 1):
            full = encode(prefix[:i], "robust_masked")
            self.assertEqual(encode(prefix[:i], "secant"), full[:16] + full[26:28])

    def test_sparse_pairs_cross_missing_readings_and_ignore_middle(self):
        prefix = [reading(v, i * 100) for i, v in enumerate((0, 0.2, 1, -1, 0.4, 0.6, -1))]
        speed, eta = encode(prefix, "sparse_secant")[-2:]
        self.assertAlmostEqual(speed, 1)
        self.assertAlmostEqual(eta, 300)
        self.assertEqual(encode(prefix[:1], "sparse_secant")[-2:], [0, -1])
        self.assertEqual(encode(prefix[2:5], "sparse_secant")[-1], -1)
