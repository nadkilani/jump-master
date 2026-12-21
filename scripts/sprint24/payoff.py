"""Replay four competing verifications with measured synthetic worksheet costs.

Service durations are real. Event times and shared-server waiting are
simulated. A forecast can allocate one parse, never skip a verification.
"""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
from random import Random

import numpy as np

from .interrupt import Watch
from .preparse import OUTCOMES, Prepared, finish, sample, timed
from .shadow import Shadow
from .slots import _eta, _jobs

POLICIES = ("none", "eta", "largest", "boosted", "masked", "value", "discounted")
SIZES = (1000, 3000, 12000)


@dataclass(frozen=True)
class Service:
    event: str
    delay: int
    stop: int | None
    changed: bool
    prep: tuple
    plain: tuple
    cached: tuple

    @property
    def commits(self):
        return self.event in OUTCOMES

    @property
    def useful(self):
        return self.commits and 100 < self.delay <= 500


def measure(row, size, rng, replacement, plain_first):
    """Sample costs for both paths once. Replay only costs incurred by each arm."""
    _, kind, delay = row
    event = rng.choice(OUTCOMES[1:]) if kind == "failed" else kind
    changed = rng.random() < replacement
    stop = rng.randrange(1, 501) if rng.random() < 0.125 else None
    staged, committed, manifest = sample(rng, size, event if event in OUTCOMES else "ready", changed)
    owner = Watch()
    ticket = owner.submit()
    plan, *prep = timed(Prepared.build, staged, ticket)
    costs = {}
    if event in OUTCOMES:
        for plain in (plain_first, not plain_first):
            watch = Watch() if plain else owner
            key = watch.submit() if plain else ticket
            verdict, *cost = timed(finish, watch, key, committed, manifest, None if plain else plan)
            if verdict != (event, True, not plain and not changed):
                raise RuntimeError("wrong verification, identity or reuse")
            costs[plain] = tuple(cost)
    return Service(event, delay, stop, changed, tuple(prep), costs.get(True, ()), costs.get(False, ()))


def choose(policy, prefixes, sizes, models):
    """No staged bytes, future events, stops, timings or replacement flags."""
    if policy == "none":
        return None
    if policy == "eta":
        return min(range(4), key=lambda i: _eta(prefixes[i]))
    if policy == "largest":
        return max(range(4), key=sizes.__getitem__)
    if policy in ("value", "discounted"):
        # A fixed price per unit of preparation. Even below break-even
        # we must choose one job, usually a smaller one to limit waste.
        price = 0.25 if policy == "discounted" else 0.0
        return max(range(4), key=lambda i: sizes[i] * (models["boosted"].probability(prefixes[i]) - price))
    return models[policy].pick(prefixes)


def replay(jobs, selected, rank_ms=0.0, rank_cpu=0.0):
    """One serialized verifier. Charge all work, even when an early event queues."""
    if len(jobs) != 4 or (selected is not None and selected not in range(4)):
        raise ValueError("expected four jobs with at most one preparation")
    owners = [Watch() for _ in jobs]
    tickets = [w.submit() for w in owners]
    chosen = jobs[selected] if selected is not None else None
    service, cpu = chosen.prep if chosen else (0, 0)
    available = rank_ms + service
    cpu += rank_cpu
    hit = bool(chosen and chosen.useful)
    exceeded = available > 100
    elapsed = available
    latencies = []
    reuse = cancelled = failures = failed_reuse = 0
    for i in sorted(range(4), key=lambda j: jobs[j].delay):
        job = jobs[i]
        if not job.commits:
            continue
        watch, ticket = owners[i], tickets[i]
        start = max(elapsed, job.delay)
        stopped = job.stop is not None and job.stop <= start
        use = i == selected and hit and not exceeded and not stopped and start <= 500
        wall, work = job.cached if use else job.plain
        elapsed = start + wall
        cpu += work
        latencies.append(elapsed - job.delay)
        # This ticket belongs to the inert log, separate from the parse ticket.
        # A stop during verification wins a tie with attribution.
        if job.stop is not None and job.stop <= elapsed:
            watch.resolve(watch.onset(), "stop")
        accepted = watch.consume(ticket)
        if accepted != (job.stop is None or job.stop > elapsed):
            raise RuntimeError("stale or missing attribution")
        cancelled += not accepted
        failures += job.event != "ready"
        if use and not job.changed:
            reuse += 1
            failed_reuse += job.event != "ready"
    return dict(
        hit=int(hit),
        failed_hit=int(hit and chosen.event != "ready"),
        reuse=reuse,
        failed_reuse=failed_reuse,
        stopped=cancelled,
        failures=failures,
        overrun=int(exceeded),
        cpu=cpu,
        rank=rank_ms,
        latencies=latencies,
    )


def interval(values):
    """Use both decisions from each eight-job profile permutation together."""
    pairs = np.array(values).reshape(-1, 2).mean(axis=1)
    rng = np.random.default_rng(303)
    means = rng.choice(pairs, (2000, len(pairs))).mean(axis=1)
    return [float(pairs.mean()), *np.quantile(means, [0.025, 0.975]).tolist()]


def report(rows, opportunities):
    size = len(rows)
    result = dict(groups=size, opportunities=opportunities)
    for policy in POLICIES:
        samples = [r[policy] for r in rows]
        latencies = np.array([v for s in samples for v in s["latencies"]])
        if not len(latencies):
            raise ValueError("no committed outcomes")
        totals = {
            key: sum(s[key] for s in samples)
            for key in ("hit", "failed_hit", "reuse", "failed_reuse", "stopped", "failures", "overrun")
        }
        if any(
            len(r[policy]["latencies"]) != len(r["none"]["latencies"]) or r[policy]["failures"] != r["none"]["failures"]
            for r in rows
        ):
            raise RuntimeError("different outcome evidence across policies")
        totals.update(
            commits=len(latencies),
            mean_ms=float(latencies.mean()),
            p95_ms=float(np.quantile(latencies, 0.95, method="inverted_cdf")),
            mean_cpu_ms=float(np.mean([s["cpu"] for s in samples])),
            mean_rank_ms=float(np.mean([s["rank"] for s in samples])),
        )
        for base in ("none", "boosted"):
            extra = [r[policy]["cpu"] - r[base]["cpu"] for r in rows]
            totals["extra_cpu_vs_" + base] = interval(extra)
            savings = [sum(r[base]["latencies"]) - sum(r[policy]["latencies"]) for r in rows]
            totals["saving_vs_" + base] = interval(savings)
        result[policy] = totals
    return result


def run(root, seed, groups, replacement):
    models = dict(
        boosted=Shadow.load((root / "portable/boosted.json").read_bytes()),
        masked=Shadow.load((root / "budget/213/masked.json").read_bytes()),
    )
    stream = iter(_jobs(seed, groups))
    rng = Random(f"payoff/{seed}")
    manifests = Random(f"size/{seed}")
    records = []
    opportunities = 0
    for g in range(groups):
        rows = [next(stream) for _ in range(4)]
        prefixes = [r[0] for r in rows]
        sizes = [manifests.choice(SIZES) for _ in rows]
        decisions = {p: timed(choose, p, prefixes, sizes, models) for p in rng.sample(POLICIES, len(POLICIES))}
        jobs = [
            measure(row, size, rng, replacement, (g + i) % 2 == 0)
            for i, (row, size) in enumerate(zip(rows, sizes, strict=True))
        ]
        opportunities += any(j.useful for j in jobs)
        records.append(
            {p: replay(jobs, *choice) if p != "none" else replay(jobs, None) for p, choice in decisions.items()}
        )
        if (g + 1) % 250 == 0:
            print(json.dumps(dict(seed=seed, processed=g + 1)), flush=True)
    return report(records, opportunities)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--replacement", type=float, required=True)
    args = parser.parse_args()
    if not 2080 <= args.seed < 100000000 or not 0 <= args.replacement <= 1:
        parser.error("use development seeds and a probability in [0, 1]")
    print(json.dumps(run(args.root, args.seed, 2000, args.replacement)))
