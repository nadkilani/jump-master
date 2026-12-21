"""Learning weights apply only at fit time and only to the intended rows."""

import unittest

from .partial import importance, observe
from .test_late import job


class PartialTests(unittest.TestCase):
    def test_weights_follow_observable_length_and_verified_label(self):
        rows = [job(8), job(7), job(1)]
        rows.extend((job(2)[0], "failed", delay) for delay in (100, 101, 501))
        rows.extend((job(1)[0], event, 500) for event in ("ready", "interrupted", "revised", "quiet"))
        self.assertEqual(importance(rows, False).tolist(), [1.5, 1.5, 1.5, 1, 1.5, 1, 1, 1, 1, 1])
        self.assertEqual(importance(rows, True).tolist(), [1, 1.5, 1.5, 1, 1.5, 1, 1, 1, 1, 1])

    def test_thinning_never_uses_the_outcome_or_moves_the_cut(self):
        original = [job(12)] * 80
        changed = [(p, "quiet", 9000) for p, _, _ in original]
        samples = list(observe(original, 263))
        self.assertEqual({len(p) for p, *_ in samples}.intersection({1, 8}), {1, 8})
        for (p, e, d), (q, f, t) in zip(samples, observe(changed, 263), strict=True):
            self.assertEqual((p, e, d), (q, "failed", 500))
            self.assertEqual((q, f, t), (original[0][0][-len(p) :], "quiet", 9000))
