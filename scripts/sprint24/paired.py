"""Compare two browser policies by resampling matched jobs within each run."""

import argparse
import json
from pathlib import Path

import numpy as np


def extract(rows):
    if any(r["unsafe"] or r["refusals"] or not r["correct"] for r in rows):
        raise ValueError("an ineligible policy cannot be promoted")
    return np.array([[r["duration"], *r["latencies"]] for r in rows if not r["cancel"]])


def compare(paths, base, candidate, repeats=2000):
    rng = np.random.default_rng(37)
    pairs, flags, costs = [], [], []
    for path in paths:
        runs = json.loads(path.read_text(encoding="utf-8"))
        a, b = runs[base], runs[candidate]
        if [(r["outcomes"], r["cancel"], r["revised"]) for r in a] != [
            (r["outcomes"], r["cancel"], r["revised"]) for r in b
        ]:
            raise ValueError("unmatched trials")
        pairs.append(np.stack([extract(a), extract(b)]))
        flags.append([r["revised"] for r in a if not r["cancel"]])
        if all("driver_cpu_ns" in row for row in a + b):
            costs.append(
                np.array(
                    [
                        [(y["driver_cpu_ns"] - x["driver_cpu_ns"]) / 1e6, y["reads"] - x["reads"]]
                        for x, y in zip(a, b, strict=True)
                    ]
                )
            )
    jobs = np.concatenate(pairs, axis=1)
    revised = np.concatenate(flags)

    def difference(index):
        times = jobs[:, index, :]
        delays = times[:, :, 1:].reshape(2, -1)
        scores = np.array(
            [
                np.quantile(delays, 0.95, method="inverted_cdf", axis=1),
                np.median(times[:, :, 0], axis=1),
                100 * (times[:, :, 0] <= 500).mean(axis=1),
                100 * (times[:, revised[index], 3] <= 40).mean(axis=1),
            ]
        )
        return scores[:, 1] - scores[:, 0]

    # Preserve each run's mix of corrected and ordinary jobs.
    strata = []
    start = 0
    for mask in flags:
        for kind in [True, False]:
            strata.append(start + np.flatnonzero(np.array(mask) == kind))
        start += len(mask)
    draws = [difference(np.concatenate([rng.choice(s, size=len(s)) for s in strata])) for _ in range(repeats)]
    print("candidate minus baseline, ms then percentage points, with paired 95% intervals")
    bounds = np.quantile(draws, [0.025, 0.975], axis=0)
    for name, delta, lo, hi in zip(
        ("p95", "median", "exact", "corrected"), difference(np.arange(start)), *bounds, strict=True
    ):
        print(name, round(delta, 2), round(lo, 2), round(hi, 2))

    # Include cancellations for resource costs. Resample adjacent blocks
    # to retain run-order effects and the same share of cancelled trials.
    if len(costs) == len(pairs):
        blocks = np.concatenate(costs).reshape(-1, 10, 2).mean(axis=1)
        drawn = rng.choice(blocks, size=(repeats, len(blocks)), axis=0).mean(axis=1)
        bounds = np.quantile(drawn, [0.025, 0.975], axis=0)
        for name, delta, lo, hi in zip(("driver ms/job", "reads/job"), blocks.mean(axis=0), *bounds, strict=True):
            print(name, round(delta, 2), round(lo, 2), round(hi, 2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs="+")
    parser.add_argument("--base", default="poll")
    parser.add_argument("--candidate", default="event")
    args = parser.parse_args()
    compare(args.paths, args.base, args.candidate)
