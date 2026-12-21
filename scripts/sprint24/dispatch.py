"""Replay measured service times on one serial worker shared across groups.

Only committed results enter the evidence ledger. Stops revoke attribution
immediately. They cannot preempt CPU work or remove independent verification.
"""

import argparse
from collections import deque
from dataclasses import dataclass, field
import json
from pathlib import Path

import numpy as np

from .interrupt import Watch
from .manifest import RANKERS, Job

POLICIES = ("plain", "demand", "eta", "boosted", "hard", "priority")
# Wall time multipliers represent reduced worker availability, not measurements.
LOADS = {"paced": (25, 1), "burst": (0, 1), "limited": (5, 8)}
WIDTH = 20


@dataclass
class Record:
    outcomes: dict = field(default_factory=dict)
    latencies: list = field(default_factory=list)
    failures: list = field(default_factory=list)
    drain: list = field(default_factory=list)
    cpu: float = 0
    built: int = 0
    expired: int = 0
    reuse: int = 0
    suppressed: int = 0
    blocked: int = 0


def replay(groups, policy, gap, scale):
    """Each episode starts empty. A group has one possible plan and four watches."""
    if policy not in POLICIES or gap < 0 or scale <= 0:
        raise ValueError("invalid worker settings")
    ranker = "boosted" if policy == "priority" else policy
    pending = deque()
    expected = {}
    commits = []
    for k, (_, jobs) in enumerate(groups):
        if len(jobs) != 4:
            raise ValueError("need four jobs per group")
        at = k * gap
        if ranker in RANKERS:
            pending.append((at, k))
        for j, job in enumerate(jobs):
            if job.commits:
                commits.append((at + job.delay, k, j))
                expected[k, j] = job.event
    checks = deque(sorted(commits))
    plans = set()
    result = Record()
    now = 0.0

    def spend(cost):
        nonlocal now
        wall, cpu = cost
        if not np.isfinite([wall, cpu]).all() or min(wall, cpu) < 0:
            raise ValueError("invalid service time")
        now += wall * scale
        result.cpu += cpu

    while checks or pending:
        # FIFO breaks ties in favor of committed evidence. Priority also
        # takes any ready check before an older queued reservation.
        if checks and (not pending or checks[0][0] <= pending[0][0] or (policy == "priority" and checks[0][0] <= now)):
            arrived, k, j = checks.popleft()
            job = groups[k][1][j]
            stop = k * gap + job.stop if job.stop is not None else float("inf")
            now = max(now, arrived)
            owner = Watch()
            ticket = owner.submit()
            if stop <= now:
                owner.resolve(owner.onset(), "stop")
            use = (k, j) in plans and job.useful and now <= k * gap + 500 and now < stop
            cost = job.plain if policy == "plain" else job.planned if use else job.demand
            result.reuse += use
            spend(cost)
            if stop <= now:
                owner.resolve(owner.onset(), "stop")
            accepted = owner.consume(ticket)
            if accepted != (now < stop) or (k, j) in result.outcomes:
                raise RuntimeError("stale, duplicate or missing attribution")
            result.outcomes[k, j] = job.event
            result.suppressed += not accepted
            result.latencies.append(now - arrived)
            if job.event != "ready":
                result.failures.append(now - arrived)
            continue

        at, k = pending.popleft()
        choices, jobs = groups[k]
        index, wall, cpu = choices[ranker]
        now = max(now, at)
        if now >= at + 100:
            result.expired += 1
            continue
        spend((wall, cpu))
        job = jobs[index]
        stop = at + job.stop if job.stop is not None else float("inf")
        retired = min(at + job.delay, stop)
        # At this boundary only already received events can affect admission.
        if now >= min(at + 100, retired):
            result.expired += 1
            continue
        if policy == "priority" and checks and checks[0][0] <= now:
            result.blocked += 1
            continue
        result.built += 1
        spend(job.build)
        if stop <= now:
            result.drain.append(now - stop)
        if now > at + 100 or now >= retired:
            result.expired += 1
        else:
            plans.add((k, index))
    if result.outcomes != expected:
        raise RuntimeError("verification evidence changed")
    return result


def interval(values):
    """Paired bootstrap of complete independent queue episodes."""
    values = np.asarray(values)
    rng = np.random.default_rng(712)
    draws = rng.choice(values, (2000, len(values))).mean(axis=1)
    return [round(float(x), 5) for x in (values.mean(), *np.quantile(draws, [0.025, 0.975]))]


def summary(records, policy):
    def combined(key):
        return [v for r in records[policy] for v in getattr(r, key)]

    def totals(key):
        return sum(getattr(r, key) for r in records[policy])

    def p95(samples):
        return float(np.quantile(samples, 0.95, method="inverted_cdf")) if samples else None

    elapsed, failures, drain = map(combined, ("latencies", "failures", "drain"))
    result = dict(
        commits=len(elapsed),
        failures=len(failures),
        suppressed=totals("suppressed"),
        built=totals("built"),
        expired=totals("expired"),
        blocked=totals("blocked"),
        reuse=totals("reuse"),
        interrupted_builds=len(drain),
        max_drain_ms=max(drain, default=0),
        mean_ms=float(np.mean(elapsed)),
        p95_ms=p95(elapsed),
        failed_p95_ms=p95(failures),
        cpu_per_group=totals("cpu") / (WIDTH * len(records[policy])),
    )
    for ref in ("plain", "demand", "boosted"):
        result["saved_vs_" + ref] = interval(
            [(sum(a.latencies) - sum(b.latencies)) / WIDTH for a, b in zip(records[ref], records[policy], strict=True)]
        )
    return result


def evaluate(groups):
    if len(groups) != 2000:
        raise ValueError("expected one full development block")
    result = dict(groups=len(groups), opportunities=sum(any(j.useful for j in jobs) for _, jobs in groups))
    for name in RANKERS:
        picks = [jobs[choices[name][0]] for choices, jobs in groups]
        result[name] = dict(
            hits=sum(j.useful for j in picks), failed_hits=sum(j.useful and j.event != "ready" for j in picks)
        )
    for name, (gap, scale) in LOADS.items():
        records = {
            p: [replay(groups[i : i + WIDTH], p, gap, scale) for i in range(0, len(groups), WIDTH)] for p in POLICIES
        }
        result[name] = {p: summary(records, p) for p in POLICIES}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    args = parser.parse_args()
    data = [json.loads(line) for line in args.trace.read_text().splitlines()]
    groups = [(row["choices"], [Job(**j) for j in row["jobs"]]) for row in data]
    print(json.dumps(evaluate(groups)))
