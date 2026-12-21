"""The slot experiment may save work, never omit a verification."""

from dataclasses import replace
from random import Random
import unittest
from unittest.mock import Mock

from .payoff import POLICIES, Service, choose, measure, replay, report

GOOD = Service("ready", 200, None, False, (4, 3), (10, 8), (1, 1))
QUIET = replace(GOOD, event="quiet", delay=2001, plain=(), cached=())


class PayoffTests(unittest.TestCase):
    def test_early_commit_queues_and_unselected_failure_survives(self):
        failure = replace(GOOD, event="corrupt", delay=2, stop=3)
        result = replay([GOOD, failure, QUIET, QUIET], 0, 1, 1)
        self.assertEqual(result["latencies"], [13, 1])
        self.assertEqual(result["cpu"], 13)
        self.assertEqual((result["hit"], result["reuse"], result["failures"], result["stopped"]), (1, 1, 1, 1))

    def test_no_reuse_on_stop_or_expiry_including_a_queued_commit(self):
        for job in [replace(GOOD, stop=200), replace(GOOD, delay=100), replace(GOOD, delay=501)]:
            result = replay([job, QUIET, QUIET, QUIET], 0)
            self.assertEqual(result["reuse"], 0)
            self.assertEqual(result["latencies"], [10])
        tied = replace(GOOD, delay=500)
        result = replay([tied, tied, QUIET, QUIET], 1)
        self.assertEqual(result["latencies"], [10, 20])
        self.assertEqual(result["hit"], 1)
        result = replay([tied, QUIET, QUIET, QUIET], 0, 97)
        self.assertEqual((result["hit"], result["reuse"], result["overrun"]), (1, 0, 1))

    def test_stop_during_final_parse_and_replaced_failure(self):
        late = replace(GOOD, event="truncated", stop=201)
        result = replay([late, QUIET, QUIET, QUIET], 0)
        self.assertEqual((result["stopped"], result["failed_reuse"], result["failures"]), (1, 1, 1))
        changed = replace(late, changed=True, cached=(11, 9))
        result = replay([changed, QUIET, QUIET, QUIET], 0)
        self.assertEqual((result["stopped"], result["reuse"], result["failures"]), (1, 0, 1))
        self.assertEqual(result["latencies"], [11])

    def test_manifest_weight_changes_the_choice_without_observing_results(self):
        model = Mock()
        model.probability.side_effect = [0.7, 0.3, 0.2, 0.2]
        self.assertEqual(choose("value", ["a", "b", "c", "d"], [1000, 3000, 1000, 1000], {"boosted": model}), 1)

    def test_discount_limits_cost_but_always_spends_the_slot(self):
        model = Mock()
        model.probability.return_value = 0.1
        args = (["a", "b", "c", "d"], [1000, 3000, 12000, 1000], {"boosted": model})
        self.assertEqual(choose("value", *args), 2)
        self.assertEqual(choose("discounted", *args), 0)

    def test_service_checks_and_paired_report(self):
        rows = []
        for changed in (False, True):
            job = measure(([], "failed", 250), 10, Random(53), float(changed), changed)
            self.assertEqual(job.changed, changed)
            jobs = [job, QUIET, QUIET, QUIET]
            rows.append({p: replay(jobs, None if p == "none" else 0) for p in POLICIES})
        scores = report(rows, 2)
        self.assertEqual(scores["none"]["failures"], 2)
        self.assertEqual(scores["boosted"]["commits"], 2)
        self.assertEqual(scores["none"]["saving_vs_none"], [0, 0, 0])
        rows[0]["eta"]["failures"] = 0
        with self.assertRaises(RuntimeError):
            report(rows, 2)
