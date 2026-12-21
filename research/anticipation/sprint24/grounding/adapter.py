"""Research-only async locate(target, frame) interface. Never dispatches a click."""

import asyncio
from copy import copy
from threading import Event

from engine import LABELS, Scope, Specialist


class IconGrounder:
    """One session, one event loop. current(frame) must attest the supplied frame
    is current and in scope, returning a Scope or None. Call invalidate immediately
    on interruption, stop, scope loss or privacy change. Never use a cached action.
    """

    name = "synthetic-icons"

    def __init__(self, current, model="compact"):
        self.current = current
        self.specialist = Specialist(model)
        self.token = Event()
        self.lock = asyncio.Lock()

    def invalidate(self):
        self.token.set()
        self.token = Event()
        self.specialist.invalidate()

    async def prepare(self, frame):
        await self._run(None, frame)

    async def locate(self, target, frame):
        if target not in LABELS:
            return None
        return await self._run(target, frame)

    async def _run(self, target, frame):
        token = self.token
        async with self.lock:
            if token.is_set():
                return None
            scope = self.current(frame)
            if not isinstance(scope, Scope) or not scope.allowed or not scope.window:
                self.invalidate()
                return None
            # The thread owns a private result slot. Work already inside a native
            # kernel can finish, but cannot repopulate the live cache after a stop.
            worker = copy(self.specialist)
            jpeg = frame.jpeg

            def compute():
                if token.is_set():
                    return None
                if target is None:
                    return worker.prepare(jpeg, scope)
                return worker.lookup(target, jpeg, scope)

            try:
                point = await asyncio.to_thread(compute)
                if token.is_set() or self.current(frame) != scope or frame.jpeg != jpeg:
                    self.invalidate()
                    return None
            except (Exception, asyncio.CancelledError):
                self.invalidate()
                raise
            self.specialist = worker
            return point
