"""Keep independent verification running while the final observation is in transit."""

import argparse
import asyncio
from functools import partial
import json
import math
from pathlib import Path
import time

from . import cadence
from .backoff import Table

FIRST = {"arrival0": 180000, "arrival50": 190000}
LAG = {"arrival0": 0, "arrival50": 50}
POLICIES = ("periodic", "mask", "refresh", "learned")


def sample_group(folders):
    latest = [cadence.sample(folder, opened) for folder, opened in folders]
    return latest, time.monotonic()


async def observe(workers, transfers, chosen, start, *, lag):
    """Only disposable folders and start times cross the thread boundary."""
    if not chosen:
        return {}
    folders = [(workers[i][1], transfers[i][0]) for i in chosen]
    latest, sampled = await asyncio.to_thread(sample_group, folders)
    if lag:
        await asyncio.sleep(lag / 1000)
    # No yield between the clock reading and snapshot of terminal notifications.
    delivered = time.monotonic()
    done = [transfers[i][2].done() for i in chosen]
    return dict(
        latest=latest,
        lag_ms=lag,
        sampled_ms=1000 * (sampled - start),
        delivered_ms=1000 * (delivered - start),
        done=done,
    )


def validate(wave, lag):
    """Cross-check recorded notifications using all eight verified timestamps."""
    checked = wave["checked_ms"]
    if len(checked) != 8 or not all(map(math.isfinite, checked)):
        raise ValueError("incomplete verification clocks")
    order, _, _ = cadence.plan(wave["start"])
    pending = [j for j in order if checked[j] > 0]
    chosen = pending[:4] if len(pending) >= 4 else []
    if wave["pending"] != len(pending) or wave["chosen"] != chosen or len(wave["rows"]) != len(chosen):
        raise ValueError("decision group changed")
    if not chosen:
        return
    delivered = wave["delivered_ms"]
    if wave["lag_ms"] != lag or not (0 <= wave["sampled_ms"] <= delivered < math.inf):
        raise ValueError("invalid delivery clock")
    # Allow one microsecond for timer precision. A configured delay is
    # not evidence that the delivery path actually incurred that delay.
    if delivered - wave["sampled_ms"] + 0.001 < lag:
        raise ValueError("shorter than configured delivery delay")
    for i, row, reading, done in zip(chosen, wave["rows"], wave["latest"], wave["done"], strict=True):
        p, event, delay, age = row
        expected = "failed" if cadence.schedule(wave["start"] + i)[0] else "ready"
        if done is not (checked[i] <= delivered) or delay != round(checked[i]) or event != expected:
            raise ValueError("verification mismatch")
        if not p[-1][0] <= reading[0] <= p[-1][0] + age + math.ceil(wave["sampled_ms"]):
            raise ValueError("measurement outside observation window")


def pick(scores, done):
    if len(done) != 4 or len(scores) != 4:
        raise ValueError("expected frozen group of four")
    return max((i for i in range(4) if not done[i]), key=scores.__getitem__, default=None)


def credit(wave, index, waited):
    if index is None:
        return 0, 0
    if waited and wave["done"][index]:
        raise ValueError("picked a terminal job")
    end = wave["checked_ms"][wave["chosen"][index]]
    start = wave["delivered_ms"] if waited else 0
    hit = end - start > 100 and end <= 500
    return int(hit), int(hit and wave["rows"][index][1] == "failed")


def score(root, name):
    import numpy as np
    from . import acquire

    lag = LAG[name]

    def collect(wave):
        validate(wave, lag)
        if wave["chosen"]:
            yield wave

    counts, waves = cadence.load(root, first=FIRST[name], folder=name, transform=collect)
    model = Table.load((root / "backoff/247/byte.json").read_bytes())
    tree = acquire.fit(acquire.transfers(root, "refresh", model))
    previous = [[row[0] for row in w["rows"]] for w in waves]
    decisions = acquire.request(tree, [acquire.visible(group) for group in previous], lag)
    results = []
    during = failures = empty = missing = 0
    for wave, old, wait in zip(waves, previous, decisions, strict=True):
        done = wave["done"]
        during += sum(done)
        failures += sum(v and r[1] == "failed" for v, r in zip(done, wave["rows"], strict=True))
        empty += all(done)
        missing += sum(r[1] == -1 for r in wave["latest"])
        periodic = [model.probability(p) for p in old]
        fresh = [model.probability(p[:-1] + [r]) for p, r in zip(old, wave["latest"], strict=True)]
        before = credit(wave, pick(periodic, [False] * 4), False)
        masked = credit(wave, pick(periodic, done), True)
        after = credit(wave, pick(fresh, done), True)
        results.append((before, masked, after, after if wait else before))

    def percentiles(field):
        return np.percentile([wave[field] for wave in waves], [50, 95, 100]).tolist()

    report = dict(
        **counts,
        eligible=len(waves),
        sampled_ms=percentiles("sampled_ms"),
        delivered_ms=percentiles("delivered_ms"),
        verified_during_wait=during,
        failures_during_wait=failures,
        all_done=empty,
        missing=missing,
        learned_reads=int(decisions.sum()),
    )
    # Fresh and old use the same set of observable completions at delivery.
    values = np.asarray(results)
    draws = np.random.default_rng(621).integers(len(waves), size=(2000, len(waves)))
    samples = values[draws].sum(axis=1)
    for i, policy in enumerate(POLICIES):
        entry = dict(hits=int(values[:, i, 0].sum()), failed=int(values[:, i, 1].sum()))
        for j in range(i):
            entry["vs_" + POLICIES[j]] = np.quantile(samples[:, i] - samples[:, j], [0.025, 0.975], axis=0).tolist()
        report[policy] = entry
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", choices=FIRST)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--offset", type=int)
    mode.add_argument("--score", type=Path)
    args = parser.parse_args()
    first = FIRST[args.cohort]
    if args.score:
        score(args.score, args.cohort)
    elif args.offset not in range(first, first + cadence.BATCHES * cadence.WAVES * 8, cadence.WAVES * 8):
        parser.error("expected complete cohort batch")
    else:
        cadence.run_batch(args.offset, observe=partial(observe, lag=LAG[args.cohort]))
