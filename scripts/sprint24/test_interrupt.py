"""Inert checks for late results, ID loss and terminal barriers."""

import unittest

from .interrupt import Trial, Watch, replay, trials


class InterruptionTests(unittest.TestCase):
    def test_stop_survives_empty_voice_and_even_an_explicit_continue(self):
        w = Watch()
        pending = w.submit()
        w.resolve(w.onset(), "stop")
        next_turn = w.onset()
        w.resolve(next_turn, "continue")
        self.assertIsNone(w.submit())
        self.assertFalse(w.consume(pending))

    def test_scope_takeover_and_disconnect_while_waiting(self):
        for reason in ("takeover", "disconnect"):
            w = Watch()
            first = w.onset()
            w.resolve(first, reason)
            w.resolve(first, "replace")
            self.assertIsNone(w.submit())

    def test_ambiguous_or_stale_resolution_never_releases_a_hold(self):
        w = Watch()
        first, second = w.onset(), w.onset()
        for verdict in ("backchannel", "timed_out", "", "partial"):
            w.resolve(second, verdict)
            self.assertIsNone(w.submit())
        w.resolve(first, "continue")
        self.assertIsNone(w.submit())
        w.resolve(second, "continue")
        self.assertIsNotNone(w.submit())

    def test_once_only_same_scope_and_no_false_revival(self):
        w = Watch()
        old = w.submit()
        w.resolve(w.onset(), "replace")
        current = w.submit()
        for bad in (old, None, Watch().submit()):
            self.assertFalse(w.consume(bad))
        self.assertTrue(w.consume(current))
        self.assertFalse(w.consume(current))
        self.assertFalse(w.consume(old))

    def test_onset_cancels_running_work_but_cannot_recall_an_earlier_result(self):
        before = replay(Trial("replace", -50, 49, 60, 10, False))
        self.assertTrue(all(v["exact"] for v in before.values()))
        tied = replay(Trial("replace", -50, 50, 60, 10, False))
        self.assertEqual(tied["transcript"]["stale"], 1)
        self.assertEqual(tied["onset"]["stale"], 0)
        self.assertEqual(tied["origin"]["exact"], 1)

    def test_issuance_and_arrival_are_distinct(self):
        late = replay(Trial("replace", 150, 200, 60, 10, False))
        self.assertEqual(late["onset"]["revival"], 1)
        self.assertEqual(late["arrival"]["revival"], 1)
        self.assertEqual(late["origin"]["exact"], 1)
        empty = replay(Trial("stop_then_empty", 150, 200, 60, 10, False))
        self.assertEqual(empty["onset"]["stale"], 1)
        self.assertEqual(empty["origin"]["stale"], 0)

    def test_transcript_cancels_only_known_work_and_ties_are_not_revivals(self):
        known = replay(Trial("continue", 10, 100, 60, 10, False))
        self.assertEqual(known["transcript"]["exact"], 1)
        self.assertEqual(known["onset"]["stale"], 1)
        self.assertEqual(known["arrival"]["stale"], 0)
        tied = replay(Trial("continue", 65, 5, 60, 10, False))
        self.assertEqual(tied["transcript"]["stale"], 1)
        self.assertEqual(tied["transcript"]["revival"], 0)
        self.assertEqual(tied["origin"]["exact"], 1)

    def test_missing_ticket_counts_as_a_miss_and_never_restores_an_old_result(self):
        for trial in trials(1908, 1000):
            record = replay(trial)["origin"]
            self.assertFalse(record["stale"])
            self.assertFalse(record["revival"])
            expected_miss = trial.missing and trial.kind in ("replace", "continue")
            self.assertEqual(record["missed"], expected_miss)
            self.assertEqual(record["exact"], not expected_miss)
