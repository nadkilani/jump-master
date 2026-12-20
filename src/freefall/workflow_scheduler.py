"""A small offline dependency scheduler with real concurrent local workers.

A run is a fixed graph of tasks. Each task names a worker from a fixed
allowlist of in-process functions, the tasks it depends on, and constant
parameters written in the workflow definition. Nothing in a task comes from a
trace: the scheduler never runs a command, evaluates code, opens a socket or
takes a path from outside. Workers see only a sandbox handle (workflow_sandbox)
and the results of the tasks they depend on.

What the scheduler guarantees, and the tests check:

- independent tasks run at the same time on a thread pool, and a rendezvous
  proves it: every task in a group must be in flight together or none passes;
- a failure invalidates everything downstream of it and nothing else;
- a cancel or the deadline stops what has not started, tells running workers,
  and discards whatever they return afterwards;
- a retry happens only after a TransientError, at most MAX_ATTEMPTS in all;
- every attempt is timed against one monotonic clock.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

MAX_TASKS = 32
MAX_WORKERS = 8
MAX_ATTEMPTS = 3
RENDEZVOUS_TIMEOUT_S = 2.0
RETRY_PAUSE_S = 0.005

SUCCEEDED = "succeeded"
FAILED = "failed"
INVALIDATED = "invalidated"
CANCELED = "canceled"


class WorkflowError(ValueError):
    """The workflow definition breaks a bound. Raised before anything runs."""


class TransientError(RuntimeError):
    """A worker failed in a way that may pass on a later attempt."""


class WorkerFailed(RuntimeError):
    """A worker refused its evidence. The reason is a short code, not text from a file."""


class Canceled(RuntimeError):
    """A worker noticed the run was canceled."""


@dataclass(frozen=True, slots=True)
class Task:
    name: str
    worker: str
    deps: tuple[str, ...] = ()
    params: Mapping[str, Any] = field(default_factory=dict)
    attempts: int = 1
    rendezvous: str | None = None


@dataclass(slots=True)
class Record:
    name: str
    worker: str
    state: str = CANCELED
    reason: str = "not_started"
    attempts: int = 0
    start_ms: float | None = None
    end_ms: float | None = None
    met_ms: float | None = None  # when this task passed its rendezvous

    def output(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "worker": self.worker,
            "state": self.state,
            "reason": self.reason,
            "attempts": self.attempts,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "met_ms": self.met_ms,
        }


@dataclass(frozen=True, slots=True)
class Context:
    """What one worker attempt may use."""

    task: str
    params: Mapping[str, Any]
    inputs: Mapping[str, Any]
    sandbox: Any
    cancel_event: threading.Event
    _rendezvous: threading.Barrier | None
    _cancel_run: Callable[[str], None]
    _met: Callable[[], None]

    @property
    def canceled(self) -> bool:
        return self.cancel_event.is_set()

    def check(self) -> None:
        if self.cancel_event.is_set():
            raise Canceled("canceled")

    def sleep(self, seconds: float) -> None:
        """Wait, but wake at once on cancel."""
        if self.cancel_event.wait(seconds):
            raise Canceled("canceled")

    def rendezvous(self) -> None:
        """Block until every task in this task's group is in flight."""
        if self._rendezvous is None:
            return
        try:
            self._rendezvous.wait(RENDEZVOUS_TIMEOUT_S)
        except threading.BrokenBarrierError:
            self.check()
            raise WorkerFailed("no_overlap") from None
        self._met()

    def cancel_run(self, reason: str) -> None:
        """Stop the whole run, as a person's stop would."""
        self._cancel_run(reason)


Worker = Callable[[Context], Mapping[str, Any]]


@dataclass(frozen=True, slots=True)
class RunResult:
    records: tuple[Record, ...]
    results: Mapping[str, Mapping[str, Any]]
    canceled: str | None
    canceled_ms: float | None
    wall_ms: float

    def record(self, name: str) -> Record:
        return next(r for r in self.records if r.name == name)

    def all_succeeded(self) -> bool:
        return self.canceled is None and all(r.state == SUCCEEDED for r in self.records)

    def max_concurrency(self) -> int:
        edges = []
        for r in self.records:
            if r.start_ms is not None and r.end_ms is not None:
                edges += [(r.start_ms, 1), (r.end_ms, -1)]
        best = now = 0
        for _, step in sorted(edges, key=lambda e: (e[0], e[1])):
            now += step
            best = max(best, now)
        return best

    def met(self, names: tuple[str, ...]) -> bool:
        """True when every named task passed the rendezvous, so all were in flight at once."""
        return all(self.record(n).met_ms is not None for n in names)

    def overlap_ms(self, names: tuple[str, ...]) -> float:
        """How long every named task was running at once. 0 if they never were."""
        spans = [self.record(n) for n in names]
        if any(r.start_ms is None or r.end_ms is None for r in spans):
            return 0.0
        return round(max(0.0, min(r.end_ms for r in spans) - max(r.start_ms for r in spans)), 3)


def _check(tasks: tuple[Task, ...], registry: Mapping[str, Worker]) -> tuple[str, ...]:
    if not 0 < len(tasks) <= MAX_TASKS:
        raise WorkflowError(f"a workflow holds 1 to {MAX_TASKS} tasks")
    names = [t.name for t in tasks]
    if len(set(names)) != len(names):
        raise WorkflowError("task names must be unique")
    groups: dict[str, int] = {}
    for t in tasks:
        if t.worker not in registry:
            raise WorkflowError(f"{t.name}: worker {t.worker!r} is not on the allowlist")
        if type(t.attempts) is not int or not 1 <= t.attempts <= MAX_ATTEMPTS:
            raise WorkflowError(f"{t.name}: attempts must be 1 to {MAX_ATTEMPTS}")
        for dep in t.deps:
            if dep not in names or dep == t.name:
                raise WorkflowError(f"{t.name}: unknown dependency {dep!r}")
        if t.rendezvous is not None:
            groups[t.rendezvous] = groups.get(t.rendezvous, 0) + 1
    if any(n < 2 for n in groups.values()):
        raise WorkflowError("a rendezvous group needs at least two tasks")
    # Kahn's algorithm: an order exists exactly when there is no cycle.
    order: list[str] = []
    waiting = {t.name: set(t.deps) for t in tasks}
    while waiting:
        free = sorted(n for n, deps in waiting.items() if not deps)
        if not free:
            raise WorkflowError("the dependencies form a cycle")
        for n in free:
            order.append(n)
            del waiting[n]
        for deps in waiting.values():
            deps.difference_update(free)
    return tuple(order)


class Scheduler:
    """Runs one workflow graph. A scheduler instance is used once."""

    def __init__(self, registry: Mapping[str, Worker], workers: int = 4, budget_s: float = 5.0) -> None:
        if not 1 <= workers <= MAX_WORKERS:
            raise WorkflowError(f"workers must be 1 to {MAX_WORKERS}")
        if not 0 < budget_s <= 60:
            raise WorkflowError("the budget must be above 0 and at most 60 s")
        self._registry = MappingProxyType(dict(registry))
        self._workers = workers
        self._budget_s = budget_s
        self._cancel = threading.Event()
        self._cancel_reason: str | None = None
        self._canceled_at: float | None = None
        self._lock = threading.Lock()
        self._used = False

    def cancel(self, reason: str) -> None:
        with self._lock:
            if self._cancel_reason is None:
                self._cancel_reason = reason
                self._canceled_at = time.perf_counter()
        self._cancel.set()
        for barrier in getattr(self, "_barriers", {}).values():
            barrier.abort()

    def run(self, tasks: tuple[Task, ...] | list[Task], sandbox: Any) -> RunResult:
        tasks = tuple(tasks)
        order = _check(tasks, self._registry)
        if self._used:
            raise WorkflowError("a scheduler runs one workflow; make a new one")
        self._used = True
        by_name = {t.name: t for t in tasks}
        children: dict[str, list[str]] = {t.name: [] for t in tasks}
        for t in tasks:
            for dep in t.deps:
                children[dep].append(t.name)
        sizes: dict[str, int] = {}
        for t in tasks:
            if t.rendezvous:
                sizes[t.rendezvous] = sizes.get(t.rendezvous, 0) + 1
        self._barriers = {g: threading.Barrier(n) for g, n in sizes.items()}
        records = {t.name: Record(t.name, t.worker) for t in tasks}
        results: dict[str, Mapping[str, Any]] = {}
        t0 = time.perf_counter()
        deadline = t0 + self._budget_s

        def now_ms() -> float:
            return round((time.perf_counter() - t0) * 1000, 3)

        def invalidate(name: str) -> None:
            for child in children[name]:
                rec = records[child]
                if rec.attempts == 0 and rec.reason == "not_started":
                    rec.state, rec.reason = INVALIDATED, "upstream:" + name
                    invalidate(child)

        def attempt(task: Task) -> Mapping[str, Any]:
            ctx = Context(
                task=task.name,
                params=MappingProxyType(dict(task.params)),
                inputs=MappingProxyType({d: results[d] for d in task.deps}),
                sandbox=sandbox,
                cancel_event=self._cancel,
                _rendezvous=self._barriers.get(task.rendezvous) if task.rendezvous else None,
                _cancel_run=self.cancel,
                _met=lambda: setattr(records[task.name], "met_ms", now_ms()),
            )
            ctx.check()
            out = self._registry[task.worker](ctx)
            if not isinstance(out, Mapping):
                raise WorkerFailed("bad_result")
            return MappingProxyType(dict(out))

        running: dict[Future, str] = {}
        with ThreadPoolExecutor(max_workers=self._workers, thread_name_prefix="wf") as pool:

            def submit(name: str) -> None:
                rec = records[name]
                rec.attempts += 1
                if rec.start_ms is None:
                    rec.start_ms = now_ms()
                rec.state, rec.reason = "running", "running"
                running[pool.submit(attempt, by_name[name])] = name

            def ready() -> list[str]:
                return [
                    n
                    for n in order
                    if records[n].attempts == 0
                    and records[n].reason == "not_started"
                    and all(records[d].state == SUCCEEDED for d in by_name[n].deps)
                ]

            for name in ready():
                submit(name)
            while running:
                left = deadline - time.perf_counter()
                if left <= 0 and not self._cancel.is_set():
                    self.cancel("deadline")
                finished, _ = wait(list(running), timeout=max(left, 0.01), return_when=FIRST_COMPLETED)
                for fut in finished:
                    name = running.pop(fut)
                    rec = records[name]
                    exc = fut.exception()
                    if self._cancel.is_set():
                        # Whatever came back after a cancel is not evidence.
                        rec.state, rec.reason, rec.end_ms = CANCELED, "canceled", now_ms()
                        continue
                    if exc is None:
                        results[name] = fut.result()
                        rec.state, rec.reason, rec.end_ms = SUCCEEDED, "ok", now_ms()
                    elif isinstance(exc, TransientError) and rec.attempts < by_name[name].attempts:
                        time.sleep(RETRY_PAUSE_S * rec.attempts)
                        submit(name)
                        continue
                    else:
                        code = str(exc) if isinstance(exc, (WorkerFailed, TransientError, Canceled)) else "crashed"
                        if isinstance(exc, TransientError):
                            code = "retries_exhausted:" + code
                        rec.state, rec.reason, rec.end_ms = FAILED, code, now_ms()
                        # A failed member can never reach its rendezvous; release the rest.
                        group = by_name[name].rendezvous
                        if group:
                            self._barriers[group].abort()
                        invalidate(name)
                if not self._cancel.is_set():
                    for name in ready():
                        submit(name)
        wall = now_ms()
        for rec in records.values():
            if rec.state == "running":
                rec.state, rec.reason, rec.end_ms = CANCELED, "canceled", wall
            elif rec.attempts == 0 and rec.reason == "not_started" and self._cancel_reason:
                rec.reason = "canceled_before_start"
        return RunResult(
            tuple(records[n] for n in order),
            MappingProxyType(results),
            self._cancel_reason,
            None if self._canceled_at is None else round((self._canceled_at - t0) * 1000, 3),
            wall,
        )
