"""Exercise provisional observations without authorizing any actions."""

from random import Random
import unittest

from .interrupt import Watch
from .preparse import OUTCOMES, Prepared, finish, run, sample


class PreparseTests(unittest.TestCase):
    def test_no_verdict_before_commit_and_late_success_is_still_observed(self):
        watch = Watch()
        key = watch.submit()
        staged, committed, expected = sample(Random(83), 10, "ready", False)
        plan = Prepared.build(staged, key)
        self.assertIs(watch.pending, key)
        # A scheduler's window can expire. Drop its preparation, not the watch.
        self.assertEqual(finish(watch, key, committed, expected), ("ready", True, False))
        self.assertEqual(finish(watch, key, committed, expected, plan), ("ready", False, False))

    def test_same_bytes_require_a_fresh_manifest_check(self):
        staged, committed, expected = sample(Random(55), 40, "ready", False)
        self.assertIsNot(staged, committed)
        for other, reason in [((bytes(16), expected[1]), "stale"), ((expected[0], ()), "corrupt")]:
            watch = Watch()
            key = watch.submit()
            plan = Prepared.build(staged, key)
            self.assertEqual(finish(watch, key, committed, other, plan), (reason, True, True))

    def test_cancellation_and_correction_drop_old_work_preserve_failure_evidence(self):
        for event in OUTCOMES:
            for verdict in ("replace", "stop"):
                staged, committed, expected = sample(Random(47), 60, event, False)
                watch = Watch()
                key = watch.submit()
                plan = Prepared.build(staged, key)
                watch.resolve(watch.onset(), verdict)
                fresh = watch.submit()
                self.assertEqual(finish(watch, key, committed, expected, plan), (event, False, False))
                if verdict == "replace":
                    self.assertEqual(finish(watch, fresh, committed, expected, plan), (event, True, False))
                else:
                    self.assertIsNone(fresh)

    def test_mutable_input_and_missing_ticket(self):
        watch = Watch()
        key = watch.submit()
        with self.assertRaises(ValueError):
            Prepared.build(bytearray(b"temp"), key)
        with self.assertRaises(ValueError):
            Prepared.build(b"temp", None)
        with self.assertRaises(ValueError):
            finish(watch, key, bytearray(b"temp"), None)

    def test_both_orders_every_outcome_and_replacement(self):
        result = run(1988, 16, 1)
        self.assertEqual([v["pairs"] for v in result.values()], [8, 8])
