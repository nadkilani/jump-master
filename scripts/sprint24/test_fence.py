"""Check both sides of the last queue boundary, including duplicate replies."""

import unittest

from .fence import AFTER, POLICIES, READ, REASONS, RECORD, SEND, Case, cases, replay, worker


class FenceTests(unittest.TestCase):
    def test_cached_and_prequeue_controls_can_both_fail(self):
        with worker() as pipe:
            for phase in (READ, SEND, RECORD):
                case = Case("stop", phase, AFTER, False, True)
                results = [replay(pipe, case, p)["stale_pending"] for p in POLICIES]
                self.assertEqual(results, [1, int(phase != READ), 0])
            delivered = Case("replace", RECORD, RECORD, False, False)
            self.assertEqual([replay(pipe, delivered, p)["stale_delivered"] for p in POLICIES], [1, 1, 0])
            early = Case("takeover", READ, SEND, False, True)
            self.assertFalse(any(replay(pipe, early, p)["stale_delivered"] for p in POLICIES))

    def test_owner_matches_schedule_with_or_without_an_intervening_notice(self):
        with worker() as pipe:
            for reason in REASONS:
                for phase in range(4):
                    for notice in range(phase, 4):
                        for duplicate in (False, True):
                            case = Case(reason, phase, notice, duplicate, True)
                            result = replay(pipe, case, "owner")
                            self.assertEqual(result["prior"], phase == AFTER and not duplicate)
                            self.assertEqual(result["fresh"], reason in {"replace", "continue"})
                            for key in (
                                "prior_missed",
                                "stale_pending",
                                "stale_delivered",
                                "failures_lost",
                                "fresh_missed",
                                "ambiguous_match",
                                "duplicate",
                                "revival",
                            ):
                                self.assertEqual(result[key], 0, (case, key))

    def test_generation_is_paired_and_notifications_follow_revocation(self):
        first = list(cases(7, 100))
        self.assertEqual(first, list(cases(7, 100)))
        self.assertNotEqual(first, list(cases(8, 100)))
        self.assertTrue(all(case.revoke <= case.notice for case in first))
