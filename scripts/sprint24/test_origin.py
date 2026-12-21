"""No change of event label, progress or time between readings."""

import unittest

import numpy as np
from threadpoolctl import threadpool_limits

from .adapt import rebase
from .budget import train
from .origin import shifted
from .shadow import Shadow
from .uncertainty import matrix, useful
from .window import training_rows


class ClockTests(unittest.TestCase):
    def test_only_the_clock_changes(self):
        rows = training_rows(128, 244)
        original = matrix(rows, "base")
        for partial in (True, False):
            changed = list(shifted(rows, 244, partial))
            self.assertEqual([r[1:] for r in rows], [r[1:] for r in changed])
            x = matrix(changed, "base")
            np.testing.assert_array_equal(x[:, 1:], original[:, 1:])
            self.assertTrue((x[:, 0] <= original[:, 0]).all())
            self.assertTrue((x[:, 0] < original[:, 0]).any())

    def test_omitted_start_does_not_enter_export(self):
        rows = training_rows(128, 244)
        with threadpool_limits(limits=1):
            model = Shadow.load(train(rows, 7, 244, targets=useful(rows), omit_start=True))
        self.assertFalse(any(node[0] == 0 for tree in model.trees for node in tree))
        for a, b in zip(rows, rebase(rows), strict=True):
            self.assertEqual(model.probability(a[0]), model.probability(b[0]))
