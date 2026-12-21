"""A serial queue must preserve commitments during speculation and cancellation."""

from dataclasses import replace
import unittest

from .dispatch import POLICIES, interval, replay
from .manifest import Job

QUIET = Job("quiet", 2001, None, False, 1000, (10, 8), (), (), ())
READY = replace(QUIET, event="ready", delay=150, plain=(12, 12), demand=(10, 9), planned=(1, 1))
FAILED = replace(READY, event="corrupt")


def group(*jobs, rank=0):
    return dict.fromkeys(("boosted", "hard", "eta"), (0, rank, rank)), [*jobs, *[QUIET] * (4 - len(jobs))]


class DispatchTests(unittest.TestCase):
    def test_one_worker_carries_over_a_burst(self):
        first = group(QUIET, replace(FAILED, delay=4))
        groups = [first, group(QUIET), group(QUIET)]
        fifo = replay(groups, "boosted", 1, 1)
        urgent = replay(groups, "priority", 1, 1)
        self.assertEqual(fifo.failures, [36])
        self.assertEqual(urgent.failures, [16])
        self.assertEqual(fifo.outcomes, urgent.outcomes)
        self.assertEqual(fifo.cpu, urgent.cpu)

    def test_commit_during_rank_and_before_submission(self):
        groups = [group(READY, replace(FAILED, delay=2), rank=3)]
        r = replay(groups, "priority", 0, 1)
        self.assertEqual((r.blocked, r.built, r.failures), (1, 0, [11]))
        self.assertEqual(r.cpu, 21)
        self.assertEqual(replay(groups, "boosted", 0, 1).failures, [21])
        for job in (replace(READY, stop=3), replace(READY, delay=3)):
            self.assertEqual(replay([group(job, rank=3)], "boosted", 0, 1).built, 0)

    def test_revocation_ties_and_drain(self):
        for stop, used, omitted in ((2, 0, 1), (150, 0, 1), (151, 1, 1), (152, 1, 0)):
            r = replay([group(replace(FAILED, stop=stop))], "priority", 0, 1)
            self.assertEqual((r.reuse, r.suppressed), (used, omitted))
            self.assertEqual(r.drain, [8] if stop == 2 else [])
            self.assertEqual(r.outcomes, {(0, 0): "corrupt"})

    def test_expired_work_is_charged_and_never_used(self):
        r = replay([group(READY)], "boosted", 0, 11)
        self.assertEqual((r.expired, r.built, r.reuse, r.cpu), (1, 1, 0, 17))
        r = replay(
            [group(replace(READY, delay=100)), group(replace(READY, delay=500)), group(replace(READY, delay=501))],
            "boosted",
            0,
            1,
        )
        self.assertEqual(r.reuse, 1)
        first = replace(READY, delay=490, demand=(20, 20))
        r = replay([group(replace(READY, delay=500), first)], "priority", 0, 1)
        self.assertEqual(r.latencies, [20, 20])
        self.assertEqual(r.reuse, 0)

    def test_evidence_survives_all_policies(self):
        groups = [group(READY, FAILED, replace(FAILED, stop=1), replace(QUIET, event="revised"))]
        for policy in POLICIES:
            r = replay(groups, policy, 0, 1)
            self.assertEqual((len(r.outcomes), len(r.failures), r.suppressed), (3, 2, 1))
        self.assertEqual(interval([5] * 10), [5, 5, 5])
        with self.assertRaises(ValueError):
            replay([({}, [READY])], "demand", 0, 1)
