"""Skip a reading only when separate training jobs support the decision."""

import argparse
import json
from pathlib import Path
from random import Random

import numpy as np
from scipy.stats import binomtest
from threadpoolctl import threadpool_limits

from . import acquire
from .reliability import paired_report
from .shadow import Shadow
from .slots import _eta, _jobs
from .temporal import assess
from .window import training_rows


def skip(gains, losses):
    """An exact one-sided sign test on discordant pairs. Ties provide no support."""
    return losses > gains and binomtest(losses, losses + gains, alternative="greater").pvalue < 0.05


def confirm(tree, held):
    """Keep paired observations from the same group together at each delivery delay."""
    supported = {}
    eligible = [r for r in held if r.inputs is not None]
    for lag in acquire.LAGS:
        supported[lag] = set()
        if not eligible:
            continue
        leaves = tree.apply([(*r.inputs, lag) for r in eligible])
        delta = np.array([r.credit(True, lag)[0] - r.credit(False, 0)[0] for r in eligible])
        for leaf in np.unique(leaves):
            outcomes = delta[leaves == leaf]
            if skip(int(sum(outcomes > 0)), int(sum(outcomes < 0))):
                supported[lag].add(leaf)
    return supported


def requests(tree, supported, inputs, lag):
    """A supported decision against waiting still holds at a higher delivery cost."""
    if lag not in acquire.LAGS:
        raise ValueError("unknown delay")
    eligible = np.array([x is not None for x in inputs])
    read = np.ones(len(inputs), dtype=bool)
    if eligible.any():
        for cost in acquire.LAGS:
            if cost > lag:
                break
            x = [(*v, cost) for v in inputs if v is not None]
            read[eligible] &= (tree.predict(x) > 0) | ~np.isin(tree.apply(x), list(supported[cost]))
    return read


def compare(root, seed, first):
    boosted, direct = (Shadow.load((root / f"portable/{n}.json").read_bytes()) for n in ("boosted", "direct"))
    jobs = training_rows(8000, seed)
    Random(f"acquire/{seed}").shuffle(jobs)
    train = list(acquire.simulated(jobs, boosted))
    mid = len(train) // 2
    full, half = acquire.fit(train), acquire.fit(train[:mid])
    supported = confirm(half, train[mid:])
    names = ("eta", "boosted", "direct", "previous", "full", "half", "confirmed")
    blocks, costs = [], {}
    for i in range(first, first + 10):
        jobs = list(_jobs(i, 2000))
        batch = list(acquire.simulated(jobs, boosted))
        inputs = [r.inputs for r in batch]
        for lag in (50, 0):
            policies = {
                "previous": np.array([x is None for x in inputs]),
                "full": acquire.request(full, inputs, lag),
                "half": acquire.request(half, inputs, lag),
                "confirmed": requests(half, supported, inputs, lag),
            }
            accounting = costs.setdefault(lag, {})
            for n, flags in (("boosted", [True] * len(batch)), *policies.items()):
                hit, failed = np.sum([r.credit(use, lag) for r, use in zip(batch, flags, strict=True)], axis=0)
                previous = accounting.setdefault(n, [0, 0, 0])
                previous[0] += int(hit)
                previous[1] += int(failed)
                previous[2] += int(sum(flags))
            if lag == 0:
                extra = []
                for j, row in enumerate(batch):
                    choices = [row.latest if flags[j] else row.previous for flags in policies.values()]
                    extra.extend([int(k == picked) for picked in choices] for k in range(4))
                base = [[-_eta(p), boosted.probability(p), direct.probability(p)] for p, _, _ in jobs]
                blocks.append(assess(jobs, np.column_stack((base, extra)))[0])
    report = paired_report(blocks, names, references=names)
    for name, (hits, failed, _) in costs[0].items():
        if (hits, failed) != (report[name]["hits"], report[name]["failed_hits"]):
            raise ValueError("diagnostic and primary credits disagree")
    print(json.dumps(dict(primary=report, counts=costs)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--first", type=int, required=True)
    parser.add_argument("--train-seed", type=int, required=True)
    args = parser.parse_args()
    if not 269 <= args.train_seed < 1000000 or not 2639 <= args.first <= 99999990:
        parser.error("expected fresh training and development seeds")
    with threadpool_limits(limits=1):
        compare(args.root, args.train_seed, args.first)
