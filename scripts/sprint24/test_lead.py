"""No policy gets an extension of the deadline for observing later."""

import unittest

from .lead import credit, decisions


class Meter:
    def probability(self, p):
        return p[0]

    def pick(self, prefixes):
        return max(range(4), key=lambda i: prefixes[i][0])


class LeadTests(unittest.TestCase):
    def test_refresh_consumes_lead_and_never_extends_expiry(self):
        self.assertEqual(credit(100, 20), (True, False))
        self.assertEqual(credit(100, 20, 0), (False, True))
        self.assertEqual(credit(101, 20, 0), (True, False))
        self.assertEqual(credit(101, 20, 25), (False, False))
        self.assertEqual(credit(480, 20, 0), (True, True))
        self.assertEqual(credit(480, 20.25, 0), (False, True))
        self.assertEqual(credit(481, 20, 0), (False, False))
        with self.assertRaises(ValueError):
            credit(-1, 20, 0)

    def test_selective_policy_commits_before_read_and_preserves_ties(self):
        def choices(best, last):
            old = (best, best, 0, 0)
            fresh = (0, 0, 0.75, last)
            return decisions(Meter(), [(([a],), ([b],)) for a, b in zip(old, fresh, strict=True)])

        self.assertEqual(choices(0.5, 1), ((0, False), (0, False), (3, True)))
        self.assertEqual(choices(0.5, 0)[1], (0, False))
        self.assertEqual(choices(0.49, 0), ((0, False), (2, True), (2, True)))
        with self.assertRaises(ValueError):
            decisions(Meter(), [])
