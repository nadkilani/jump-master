"""Only generated data and an inert synthetic result sink."""

import unittest
from random import Random

from .verifier import OUTCOMES, artifact, run, verify


class VerifierTests(unittest.TestCase):
    def test_identity_and_body_are_independent(self):
        rng = Random(81)
        for outcome in OUTCOMES:
            self.assertEqual(verify(*artifact(rng, outcome, 512)), outcome)
        body, (token, digest) = artifact(rng, "ready", 512)
        self.assertEqual(verify(body, (bytes(16), digest)), "stale")
        self.assertEqual(verify(body, (token, bytes(32))), "corrupt")

    def test_all_orders_and_late_evidence(self):
        result = run(1910, 64, 1)
        self.assertEqual(result["per_policy"], 24)
        self.assertEqual(result["late_checks"], list(OUTCOMES))
