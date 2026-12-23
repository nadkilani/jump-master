"""Every request this task makes to its model passes here (issues 15 and 16).

The brain builds the task's model with `freefall.server.session.get_provider`.
`install(ctx)` replaces that function, in this worker process only, with one
that wraps the model in `Metered`. A worker runs one task, so the wrapper is
this task's. Nothing in the brain changes.

`Metered.request()` is one real model request:
- every `guards` function runs first and may refuse it by returning a reason;
  a refused request never reaches the model (`LimitReached` is raised);
- every `observers` function gets a record when it starts and when it ends:
  counts only, never the prompt, the reply or a screenshot;
- every `takers` function gets what is about to be sent, for the person to
  look at (features/sent.py). It must not store it or write it to a log.

`Calls.planner`, when set, writes the task's lines instead of the model (the
video moment search, features/video_search.py). Its lines still go through the
brain's parser, the safety gate and the client like any model reply; it asks
the model questions through `Metered.request()`, so guards and counting apply.
"""
import time

from freefall.providers.base import ProviderError

from .events import log


class LimitReached(ProviderError):
    """A guard refused the next model request. The model was not called."""


class Calls:
    """The model requests of one task."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.guards = []      # fn(calls) -> None, or a reason (str) to refuse the request
        self.observers = []   # fn(record): {"n", "phase": "start"|"end", "images", tokens, "seconds", "complete"}
        self.wait_out = None  # fn(error) -> seconds to wait before the refused request is planned again, or None
        self.takers = []      # fn(n, messages, images): what the request sends
        self.planner = None   # async generator fn(model, messages, kw) -> text, or None
        self.started = 0      # requests sent to the model
        self.refused = None   # the reason of the first refused request

    def notify(self, record):
        for fn in list(self.observers):
            try:
                fn(record)
            except Exception as exc:  # noqa: BLE001 - counting never ends a task
                log("model call observer failed: " + type(exc).__name__)

    def check(self):
        """The reason to refuse the next request, or None."""
        if self.refused is not None:
            return self.refused
        for fn in list(self.guards):
            try:
                reason = fn(self)
            except Exception as exc:  # noqa: BLE001 - fail closed: a broken guard refuses
                log("model call guard failed: " + type(exc).__name__)
                reason = "guard"
            if reason:
                self.refused = str(reason)
                return self.refused
        return None


def _count(value):
    """A token count the provider reported, or None. Never a guess."""
    return value if type(value) is int and value >= 0 else None


class Metered:
    """The task's model, with every request checked and counted."""

    def __init__(self, inner, calls):
        self._inner = inner
        self._calls = calls

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def wait_out(self, error):
        """The brain asks this when a model call failed and nothing of its turn ran (brain/loop.py)."""
        return self._calls.wait_out(error) if self._calls.wait_out is not None else None

    async def stream(self, messages, *, images=(), tools=(), max_tokens=800):
        planner = self._calls.planner
        if planner is not None:
            async for delta in planner(self, messages, {"images": images, "tools": tools, "max_tokens": max_tokens}):
                yield delta
            return
        async for delta in self.request(messages, images=images, tools=tools, max_tokens=max_tokens):
            yield delta

    async def request(self, messages, *, images=(), tools=(), max_tokens=800):
        calls = self._calls
        reason = calls.check()
        if reason is not None:
            raise LimitReached("Paused before the next model request (" + reason + ").")
        calls.started += 1
        n = calls.started
        calls.notify({"n": n, "phase": "start", "images": len(images)})
        for take in calls.takers:
            try:
                take(n, messages, images)
            except Exception as exc:  # noqa: BLE001 - showing it never ends a task
                log("showing what was sent failed: " + type(exc).__name__)
        start = time.perf_counter()
        complete = False
        # Only the task's own model: a step check has a provider of its own and keeps its short retries.
        self._inner.hand_back_limits = calls.wait_out is not None
        try:
            async for delta in self._inner.stream(messages, images=images, tools=tools, max_tokens=max_tokens):
                yield delta
            complete = True
        finally:
            timing = getattr(self._inner, "timing", None)
            calls.notify({"n": n, "phase": "end", "images": len(images), "complete": complete,
                          "input_tokens": _count(getattr(timing, "input_tokens", None)),
                          "output_tokens": _count(getattr(timing, "output_tokens", None)),
                          "timing": timing,
                          "seconds": round(time.perf_counter() - start, 3)})


def install(ctx):
    """This task's Calls. The first call wraps the brain's model factory."""
    calls = ctx.state.get("model_calls")
    if calls is not None:
        return calls
    calls = ctx.state["model_calls"] = Calls(ctx)
    from freefall.server import session as brain_session
    original = getattr(brain_session.get_provider, "original", brain_session.get_provider)

    def metered(spec, config=None):
        return Metered(original(spec, config), calls)
    metered.original = original
    brain_session.get_provider = metered
    return calls
