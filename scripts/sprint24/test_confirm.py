"""Keep reading under insufficient evidence or missing history."""

import unittest

from .acquire import Example, fit
from .confirm import confirm, requests, skip


class ConfirmTests(unittest.TestCase):
    def test_sign_test_needs_enough_disagreements(self):
        self.assertFalse(skip(0, 0))
        self.assertFalse(skip(0, 4))
        self.assertFalse(skip(6, 2))
        self.assertTrue(skip(0, 5))

    def test_default_read_until_held_examples_support_skipping(self):
        loss = Example((1,), 0, 1, (("failed", 350), ("quiet", 800)), 0)
        win = Example((1,), 1, 0, loss.outcomes, 0)
        tree = fit([loss] * 60)
        inputs = [None, loss.inputs]
        for held in ([], [loss] * 4, [win] * 20):
            self.assertTrue(requests(tree, confirm(tree, held), inputs, 0).all())
        supported = confirm(tree, [loss] * 6)
        self.assertEqual(requests(tree, supported, inputs, 0).tolist(), [True, False])
        self.assertEqual(requests(tree, supported, inputs, 100).tolist(), [True, False])
        with self.assertRaises(ValueError):
            requests(tree, supported, inputs, 1)
