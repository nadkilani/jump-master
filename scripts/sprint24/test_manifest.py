"""The prepared representation cannot decide a verdict before commitment."""

from random import Random
import unittest
from unittest.mock import patch

from . import manifest
from .manifest import OUTCOMES, Plan, check, measure, ordinary, produce


class ManifestTests(unittest.TestCase):
    def test_all_outcomes_with_both_serializers_and_without_reference(self):
        expected = (b"test", (123, 456, 789))
        for event in OUTCOMES:
            for rewrite in (False, True):
                data = produce(expected, event, rewrite)
                self.assertEqual(ordinary(data, expected), event)
                self.assertEqual(check(data, expected), event)
                self.assertEqual(check(data, expected, Plan.build(expected)), event)

    def test_reference_bound_to_manifest_even_when_token_repeats(self):
        old = (b"id", (11, 20, 31))
        current = (b"id", (11, 20, 32))
        previous = Plan.build(old)
        self.assertEqual(check(produce(old, "ready", False), current, previous), "corrupt")
        self.assertEqual(check(produce(current, "ready", True), current, previous), "ready")
        with self.assertRaises(ValueError):
            Plan.build((b"id", [1, 2, 3]))

    def test_changed_bytes_require_a_semantic_check(self):
        expected = (b"test", (100001, 222222))
        plan = Plan.build(expected)
        with patch.object(manifest, "ordinary", wraps=ordinary) as fallback:
            check(produce(expected, "ready", False), expected, plan)
            fallback.assert_not_called()
            check(produce(expected, "ready", True), expected, plan)
            check(produce(expected, "corrupt", False), expected, plan)
            self.assertEqual(fallback.call_count, 2)

    def test_cost_trace_preserves_events_and_stops(self):
        with patch.object(manifest, "SIZES", (5,)):
            for event in ("ready", "failed", "quiet", "interrupted", "revised"):
                a = measure(([], event, 101), Random(8), 0)
                b = measure(([], event, 101), Random(8), 1)
                self.assertEqual((a.event, a.delay, a.stop), (b.event, b.delay, b.stop))
                self.assertEqual(a.useful, event in ("ready", "failed"))
                self.assertTrue(a.build)
                self.assertEqual(bool(a.plain and a.demand and a.planned), a.commits)
