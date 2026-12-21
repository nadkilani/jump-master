"""No browser or external connections. Test synthetic in-flight invalidation."""

import asyncio
from types import SimpleNamespace
import threading
import unittest
from unittest.mock import patch
from adapter import IconGrounder
from engine import Scope


class TestAdapter(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.scope = Scope(7, 12, "draft")
        self.frame = SimpleNamespace(jpeg=b"fixture")
        self.agent = IconGrounder(lambda f: self.scope)

    async def test_cancel(self):
        for reason in ("invalidated", "scope", "task"):
            self.setUp()
            loop = asyncio.get_running_loop()
            entered = asyncio.Event()
            finish = threading.Event()

            def work(image, loop=loop, entered=entered, finish=finish):
                loop.call_soon_threadsafe(entered.set)
                if not finish.wait(5):
                    raise TimeoutError
                return [], None

            with (
                patch("engine.propose", side_effect=work),
                patch("engine.ranked", return_value={"add": [(0.99, 10, 20)]}),
            ):
                task = asyncio.create_task(self.agent.locate("add", self.frame))
                await asyncio.wait_for(entered.wait(), 5)
                if reason == "invalidated":
                    self.agent.invalidate()
                elif reason == "scope":
                    self.scope = None
                else:
                    task.cancel()
                finish.set()
                if reason == "task":
                    with self.assertRaises(asyncio.CancelledError):
                        await task
                else:
                    self.assertIsNone(await task)
                self.assertIsNone(self.agent.specialist._key)

    async def test_not_allowed(self):
        self.scope = None
        self.assertIsNone(await self.agent.locate("add", self.frame))
        self.assertIsNone(await self.agent.locate("send", self.frame))
        self.assertEqual(self.agent.specialist.calls, 0)
