"""Measure local decision time, and compare the prepared and reactive paths.

Two different kinds of number come out of here and they are kept apart.
`benchmark` is measured: wall time on this machine for one observation to
become a decision. `compare` is modelled: event time under stated assumptions
about how often the screen is read and how long a reactive decision takes.
"""

from __future__ import annotations

import math
import platform
import statistics
import time
from collections.abc import Sequence

from replay_baseline import deliver, reactive_decide, reactive_replay
from replay_engine import Session, prepare, replay
from replay_format import MAX_EVENTS, Event, Replay

PHASES = 20


def percentile(sorted_values: Sequence[int], fraction: float) -> int:
    """Nearest rank: the smallest value with at least `fraction` at or below it."""
    return sorted_values[max(0, math.ceil(fraction * len(sorted_values)) - 1)]


def _summary(samples_ns: list[int]) -> dict[str, object]:
    samples_ns.sort()
    return {
        "count": len(samples_ns),
        "median_us": round(statistics.median(samples_ns) / 1000, 3),
        "p95_us": round(percentile(samples_ns, 0.95) / 1000, 3),
        "max_us": round(samples_ns[-1] / 1000, 3),
    }


def longest_trace() -> Replay:
    """The largest file format 1 allows: the answer is in the last event."""
    events = [Event(t, "book-a", "working") for t in range(MAX_EVENTS - 1)]
    return Replay("longest", "book-a", MAX_EVENTS, (*events, Event(MAX_EVENTS - 1, "book-a", "ready")))


def _time(traces: Sequence[Replay], iterations: int) -> dict[str, object]:
    clock = time.perf_counter_ns
    prep: list[int] = []
    prepared: list[int] = []
    reactive: list[int] = []
    for _ in range(iterations):
        for trace in traces:
            start = clock()
            session = Session(prepare(trace.scope, trace.deadline_ms))
            prep.append(clock() - start)
            for index, event in enumerate(trace.events):
                start = clock()
                decision = session.observe(index, event)
                prepared.append(clock() - start)
                if decision is not None:
                    break
            for count in range(1, len(trace.events) + 1):
                start = clock()
                decision = reactive_decide(trace.scope, trace.deadline_ms, trace.events, count)
                reactive.append(clock() - start)
                if decision is not None:
                    break
    return {"prepare": _summary(prep), "prepared": _summary(prepared), "reactive": _summary(reactive)}


def benchmark(traces: Sequence[Replay], iterations: int) -> dict[str, object]:
    """Time per observation, pooled over the scenarios and for the longest trace."""
    return {
        "measured": "wall time per observation, time.perf_counter_ns, one process, in memory",
        "machine": f"{platform.system()} {platform.machine()}, {platform.python_implementation()} "
        f"{platform.python_version()}",
        "iterations": iterations,
        "scenarios": _time(traces, iterations),
        "longest_trace": _time([longest_trace()], max(1, iterations // 100)),
    }


def compare(traces: Sequence[Replay], sample_ms: int, latency_ms: int) -> dict[str, object]:
    """Prepared against reactive: same decisions, and what delivery does to both.

    Each scenario is run under four conditions: every event delivered or the
    screen read every sample_ms, and a proposal at once (prepared) or after
    latency_ms (reactive). Sampled runs use up to PHASES distinct integer
    offsets of the read against the events, because the outcome depends on
    where the reads happen to fall.
    """
    count = min(PHASES, sample_ms)
    offsets = [sample_ms * k // count for k in range(count)]
    rows = []
    for trace in traces:
        want = replay(trace)
        row: dict[str, object] = {
            "scenario": trace.scenario,
            "expected": want.decision,
            "reactive_agrees": reactive_replay(trace) == want,
        }
        for delivery, step in (("every_event", 0), ("sampled", sample_ms)):
            phases = [0] if step == 0 else offsets
            for path, latency in (("prepared", 0), ("reactive", latency_ms)):
                runs = [deliver(trace, step, phase, latency) for phase in phases]
                right = [run for run in runs if run.decision == want.decision]
                delays = [
                    run.done_ms - want.t_ms
                    for run in right
                    if run.done_ms is not None and want.t_ms is not None and want.decision != "abstain"
                ]
                wrong = sorted({run.decision for run in runs if run.decision != want.decision})
                row[f"{delivery}_{path}"] = {
                    "correct": len(right),
                    "runs": len(runs),
                    "median_delay_ms": statistics.median(delays) if delays else None,
                    "wrong_decisions": wrong,
                }
        rows.append(row)
    return {
        "modelled": "event time, not measured; see README.md for the assumptions",
        "sample_ms": sample_ms,
        "reactive_latency_ms": latency_ms,
        "phases": count,
        "scenarios": rows,
    }
