"""A late advisory and verification of a retired task have different owners."""

import asyncio
from random import Random
import unittest

from .board import Board, Rank
from .status import overlay
from .test_shadow import reading
from .verifier import artifact, verify


class RetirementTests(unittest.IsolatedAsyncioTestCase):
    async def test_unselected_failure_survives_correction_stop_and_late_reply(self):
        # Both jobs occupy index 0 under the same display name. The
        # verifier always follows its own immutable submission identity.
        for control in ("replace", "stop", "disconnect"):
            for failure in ("stale", "corrupt", "truncated"):
                with self.subTest(control=control, failure=failure):
                    await self.exercise(control, failure)

    async def exercise(self, control, failure):
        board = Board()
        evidence = {}
        release = asyncio.Event()
        old, new = object(), object()
        rng = Random(f"retired/{control}/{failure}")

        async def check(identity, payload):
            await release.wait()
            evidence[identity] = verify(*payload)

        async def score(ticket):
            await release.wait()
            return board.accept(0, ticket, Rank(False, 0, 1))

        async with asyncio.TaskGroup() as group:
            group.create_task(check(old, artifact(rng, failure, 4096)))
            pending = group.create_task(score(board.submit(0, False)))
            for i in range(1, 4):
                self.assertTrue(board.accept(i, board.submit(i, False), Rank(False, i, 0.5)))
            await asyncio.sleep(0)
            turn = board.hold(0)
            board.resolve(0, turn, control)
            if control == "replace":
                group.create_task(check(new, artifact(rng, "ready", 4096)))
                self.assertTrue(board.accept(0, board.submit(0, True), Rank(True, 0, 0.1)))
            release.set()
        self.assertFalse(pending.result())
        self.assertEqual(board.take(), 0 if control == "replace" else None)
        self.assertEqual(evidence, {old: failure, new: "ready"} if control == "replace" else {old: failure})

    def test_a_current_ticket_cannot_detect_misattributed_warning_content(self):
        prefix = [reading(0.5)]
        expired = [(0, 0.5, True, True, 2, False)]
        choices = []
        for p in (prefix, overlay(prefix, expired)):
            board = Board()
            for i in range(4):
                current = board.submit(i, False)
                value = float(p[-1][3]) if i == 0 else 0.5
                self.assertTrue(board.accept(i, current, Rank(False, 10, value)))
            choices.append(board.take())
        self.assertEqual(choices, [1, 0])
