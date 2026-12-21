"""Measure stale replies only on immutable synthetic sensor inputs."""

import unittest

from .board import Rank
from .handoff import choose, prepare, repair, experiment
from .test_shadow import reading


class Meter:
    def probability(self, p):
        return p[-1][1]

    def pick(self, prefixes):
        return max(range(4), key=lambda i: self.probability(prefixes[i]))


class HandoffTests(unittest.TestCase):
    def test_all_reply_orders_equal_current_rebuild(self):
        initial = [Rank(True, 1, 0.3), Rank(True, 30, 0.8), Rank(False, 4, 0.7), Rank(False, 50, 0.95)]
        for i in range(4):
            final = list(initial)
            final[i] = Rank(not initial[i].byte, 5, 0.5)
            for order in range(4):
                board, ticket = prepare(initial, [r.byte for r in initial], i, order)
                self.assertEqual(
                    repair(board, ticket, initial[i], i, order, final[i].byte, lambda value=final[i]: value),
                    choose(final),
                )

    def test_verified_failure_kept_if_old_sensor_is_stale(self):
        rows = []
        for i in range(16):
            p = (reading(0, 0), reading(0.9 if i % 4 == 1 else 0.1, 100))
            rows.append((i % 4 < 2, (p, "failed" if i % 4 == 1 else "quiet", 400)))
        result = experiment(rows, 2669, [Meter()] * 4, 4)
        for name in ("repaired", "specialist", "unbound", "quarantine"):
            self.assertEqual(result["report"][name]["failed_hits"], 4)
        with self.assertRaises(ValueError):
            experiment(rows[:12], 2669, [Meter()] * 4, 4)

    def test_burst_drops_all_affected_scores_before_first_rescore(self):
        from .repair_time import burst

        class CheckedMeter(Meter):
            trees = (None,) * 32

            def __init__(self, board, lanes):
                self.board = board
                self.lanes = lanes
                self.calls = 0

            def probability(self, p):
                if self.calls == 0 and any(self.board._ranks[i] is not None for i in self.lanes):
                    raise AssertionError("retired score survived")
                self.calls += 1
                if self.board.take() is not None:
                    raise AssertionError("published before repair completed")
                return super().probability(p)

        scores = [Rank(False, 1, value) for value in (1, 0.9, 0.8, 0.1)]
        for count in range(5):
            board, _ = prepare(scores, [False] * 4, 0, 0)
            changes = {i: [reading(0)] for i in range(count)}
            model = CheckedMeter(board, changes)
            self.assertEqual(burst(board, changes, model), count if count < 4 else None)
            self.assertEqual(model.calls, count if count < 4 else 0)
            self.assertIsNone(board.take())
            self.assertIsNone(board.submit(0, False))

    def test_reserve_model_can_replace_all_four(self):
        from .repair_time import burst

        model = Meter()
        model.trees = (None,) * 28
        scores = [Rank(False, 1, 1)] * 4
        board, _ = prepare(scores, [False] * 4, 0, 0)
        changes = {i: [reading(i / 4)] for i in range(4)}
        self.assertEqual(burst(board, changes, model), 3)
        self.assertIsNone(board.take())
