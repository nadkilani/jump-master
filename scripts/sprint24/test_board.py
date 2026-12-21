"""Superseded scores must not survive an asynchronous correction."""

import unittest

from .board import Board, Rank


def fill(board, index, rank):
    return board.accept(index, board.submit(index, rank.byte), rank)


def prepared():
    board = Board()
    for i in range(1, 4):
        fill(board, i, Rank(i == 1, i, i / 4))
    return board


class BoardTests(unittest.TestCase):
    def test_old_score_before_during_and_after_replacement(self):
        for order in ("before", "held", "pending", "after"):
            board = prepared()
            old = board.submit(0, False)
            rank = Rank(False, 0, 0)
            if order == "before":
                self.assertTrue(board.accept(0, old, rank))
            turn = board.hold(0)
            if order == "held":
                self.assertFalse(board.accept(0, old, rank))
            self.assertIsNone(board.take())
            board.resolve(0, turn, "replace")
            new = board.submit(0, False)
            self.assertIsNot(new, old)
            if order == "pending":
                self.assertFalse(board.accept(0, old, rank))
            self.assertTrue(board.accept(0, new, Rank(False, 10, 1)))
            if order == "after":
                self.assertFalse(board.accept(0, old, rank))
            # ETA now prefers bytes. A stale score would prefer the visual source.
            self.assertEqual(board.take(), 1)
            self.assertIsNone(board.take())
            self.assertIsNone(board.submit(0, False))

    def test_tie_order_and_source_fallback_after_terminal(self):
        b = prepared()
        turn = b.hold(1)
        b.resolve(1, turn, "finished")
        self.assertTrue(fill(b, 0, Rank(False, float("inf"), 0.75)))
        self.assertEqual(b.take(), 0)

    def test_two_holds_same_reading_wrong_owner_and_duplicate_reply(self):
        b = prepared()
        rank = Rank(False, 0, 1)
        old = b.submit(0, False)
        previous, current = b.hold(0), b.hold(0)
        b.resolve(0, previous, "finished")
        b.resolve(0, previous, "continue")
        self.assertIsNone(b.submit(0, False))
        self.assertIsNone(b.take())
        b.resolve(0, current, "continue")
        ticket = b.submit(0, False)
        self.assertFalse(b.accept(0, Board().submit(0, False), rank))
        self.assertFalse(b.accept(0, old, rank))
        self.assertTrue(b.accept(0, ticket, rank))
        self.assertFalse(b.accept(0, ticket, rank))
        self.assertEqual(b.take(), 0)

    def test_stop_dominates_every_lane_and_resolution(self):
        for cue in ("stop", "takeover", "disconnect"):
            b = prepared()
            pending = b.submit(0, False)
            turn = b.hold(1)
            b.resolve(1, turn, cue)
            b.resolve(1, turn, "replace")
            self.assertFalse(b.accept(0, pending, Rank(True, 0, 1)))
            self.assertIsNone(b.submit(1, True))
            self.assertIsNone(b.take())

    def test_sensor_flip_does_not_consume_current_ticket(self):
        b = prepared()
        pending = b.submit(0, True)
        turn = b.hold(0)
        b.resolve(0, turn, "replace")
        new = b.submit(0, False)
        self.assertFalse(b.accept(0, pending, Rank(True, 1, 1)))
        self.assertFalse(b.accept(0, new, Rank(True, 1, 1)))
        self.assertTrue(b.accept(0, new, Rank(False, 1, 1)))
        self.assertEqual(b.take(), 0)

    def test_reject_invalid_fields(self):
        for args in [(1, 0, 1), (False, -1, 1), (False, float("nan"), 0), (True, 1, float("nan"))]:
            with self.assertRaises(ValueError):
                Rank(*args)
        for i in (-1, True, 4):
            with self.assertRaises(ValueError):
                Board().submit(i, False)
