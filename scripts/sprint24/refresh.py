"""Compare equal-length periodic and decision-aligned histories on one timeline."""

import argparse
import json
import math
from pathlib import Path

from . import cadence
from .backoff import Table, key
from .shadow import Shadow

FIRST = 150000
POLICIES = ("eta", "boosted", "direct", "mixed", "byte", "pooled", "byte_eta")


def pair(wave):
    if not math.isfinite(wave["read_us"]) or wave["read_us"] < 0:
        raise ValueError("invalid refresh time")
    for (prefix, event, delay, age), latest in zip(wave["rows"], wave["latest"], strict=True):
        previous = prefix[-1][0]
        if not previous <= latest[0] <= previous + age:
            raise ValueError("refresh outside the observation window")
        # One replacement, even for equal rounded clocks. Never add a
        # sample, skip an absent partial file or use completion status.
        yield (prefix, event, delay, age), (prefix[:-1] + [latest], event, delay, previous + age - latest[0])


def score(root, *, first=FIRST, folder="refresh"):
    import numpy as np

    from .slots import _eta

    costs = []

    def observe(wave):
        if wave["rows"]:
            costs.append(wave["read_us"])
        return pair(wave)

    counts, pairs = cadence.load(root, first=first, folder=folder, transform=observe)
    models = [Shadow.load((root / "portable" / f"{k}.json").read_bytes()) for k in POLICIES[1:3]]
    models.append(Shadow.load((root / "replication/mixed.json").read_bytes()))
    byte = Table.load((root / "backoff/247/byte.json").read_bytes())
    models.extend((byte, Table.load((root / "backoff/247/pooled.json").read_bytes())))

    def values(rows):
        return [[-_eta(p), *(m.probability(p) for m in models), byte.lookup(key(p)[:1])] for p, *_ in rows]

    before, after = zip(*pairs, strict=True)
    scores = np.column_stack((values(before), values(after)))
    names = POLICIES + tuple("fresh_" + k for k in POLICIES)
    result = cadence.wave_report(before, scores, names, names)
    print(json.dumps(dict(**counts, read_us=np.percentile(costs, [50, 95, 100]).tolist())))
    for name, rows in (("periodic", before), ("fresh", after)):
        ages = [r[-1] for r in rows]
        missing = sum(p[-1][1] < 0 for p, *_ in rows)
        print(json.dumps(dict(view=name, age_ms=np.percentile(ages, [50, 95, 100]).tolist(), missing=missing)))
    print(json.dumps(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--offset", type=int)
    mode.add_argument("--score", type=Path)
    args = parser.parse_args()
    if args.score:
        score(args.score)
    elif args.offset not in range(FIRST, FIRST + cadence.BATCHES * cadence.WAVES * 8, cadence.WAVES * 8):
        parser.error("expected a fresh transfer batch")
    else:
        cadence.run_batch(args.offset, refresh=True)
