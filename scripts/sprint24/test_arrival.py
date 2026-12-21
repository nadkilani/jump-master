"""Verification stays on the event loop while the group measurement is pending."""

import asyncio
from copy import deepcopy
from pathlib import Path
from threading import Event
import time
import unittest
from unittest.mock import patch

from . import arrival, cadence


def wave():
    start = arrival.FIRST["arrival50"]
    chosen = cadence.plan(start)[0][:4]
    checked = [-1.0] * 8
    rows = []
    for i, end in zip(chosen, [40.0, 150.25, 150.5, 500.0], strict=True):
        checked[i] = end
        event = "failed" if cadence.schedule(start + i)[0] else "ready"
        rows.append(([[30, 0.5]], event, round(end), 5))
    return dict(
        rows=rows,
        start=start,
        chosen=chosen,
        pending=4,
        checked_ms=checked,
        sampled_ms=0.25,
        delivered_ms=50.25,
        done=[True, False, False, False],
        lag_ms=50,
        latest=[[35, -1]] * 4,
    )


class ArrivalTests(unittest.TestCase):
    def test_unrounded_remaining_lead_fixed_expiry_and_no_refill(self):
        data = wave()
        arrival.validate(data, 50)
        self.assertEqual(arrival.credit(data, 1, False)[0], 1)
        self.assertEqual(arrival.credit(data, 1, True)[0], 0)
        self.assertEqual(arrival.credit(data, 2, True)[0], 1)
        self.assertEqual(arrival.credit(data, 3, True)[0], 1)
        data["checked_ms"][data["chosen"][3]] += 0.01
        self.assertEqual(arrival.credit(data, 3, True)[0], 0)
        self.assertEqual(arrival.pick([9, 1, 1, 0], data["done"]), 1)
        with self.assertRaises(ValueError):
            arrival.credit(data, 0, True)
        self.assertIsNone(arrival.pick([1] * 4, [True] * 4))
        self.assertEqual(arrival.credit(data, None, True), (0, 0))

    def test_masks_membership_and_clocks_are_checked_on_replay(self):
        data = wave()
        for field, bad in (
            ("done", [False] * 4),
            ("done", [True] * 3),
            ("chosen", data["chosen"][::-1]),
            ("checked_ms", [float("nan")] * 8),
            ("sampled_ms", 51),
            ("delivered_ms", 40.5),
            ("lag_ms", 0),
            ("latest", [[36.5, -1]] * 4),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                arrival.validate(dict(data, **{field: bad}), 50)
        altered = deepcopy(data)
        altered["checked_ms"][data["chosen"][2]] += 1
        with self.assertRaises(ValueError):
            arrival.validate(altered, 50)


class WorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_verifier_can_finish_during_blocked_sample(self):
        loop = asyncio.get_running_loop()
        started, finished = asyncio.Event(), Event()
        now = time.monotonic()
        jobs = [(now, None, loop.create_future()) for _ in range(4)]

        def sample(_):
            loop.call_soon_threadsafe(started.set)
            if not finished.wait(5):
                raise TimeoutError("blocked verifier")
            return [[1, -1]] * 4, time.monotonic()

        async def verify():
            await started.wait()
            jobs[2][2].set_result((time.monotonic(), "failed"))
            finished.set()

        with patch.object(arrival, "sample_group", sample):
            result, _ = await asyncio.wait_for(
                asyncio.gather(arrival.observe([(None, Path())] * 4, jobs, range(4), now, lag=0), verify()), 8
            )
        self.assertEqual(result["done"], [False, False, True, False])
        self.assertLessEqual(result["sampled_ms"], result["delivered_ms"])
