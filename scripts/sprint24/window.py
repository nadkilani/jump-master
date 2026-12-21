"""Can factoring a useful slot into deadline and lead-time probabilities help?

Only development experiments. Train on web jobs, then compare on whole
matched groups and optionally on previously recorded loopback transfers.
"""

import argparse
import json
from pathlib import Path
from random import Random

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits

from .slots import WEB, _eta, _jobs, sim
from .uncertainty import fit, matrix, perturb, useful


def labels(rows):
    by_end = np.array([event in ("ready", "failed") and delay <= 500 for _, event, delay in rows])
    return by_end, useful(rows)


def training_rows(per_app, seed):
    rng = Random(seed + 1)
    return [
        (perturb(p, rng, rng.choice(("clean", "clean", "missing", "stale"))), e, d)
        for app in WEB
        for p, e, d in sim.generate(app, per_app, seed)
    ]


def train(per_app, seed):
    """Hold prefixes and capacity per tree fixed between the two objectives."""
    rows = training_rows(per_app, seed)
    x = matrix(rows, "robust_masked")
    by_end, hit = labels(rows)
    order = np.random.default_rng(seed).permutation(len(x))

    def model(y, subset=order):
        return HistGradientBoostingClassifier(max_leaf_nodes=15, random_state=42).fit(x[subset], y[subset])

    # The conditional model learns which near-term results arrive too
    # soon to use a slot. At inference neither stage gets an outcome.
    return model(hit), model(by_end), model(hit, order[by_end[order]])


def compare(rows, models):
    if not rows or len(rows) % 8:
        raise ValueError("expected complete pairs of four-job groups")
    y = useful(rows)
    x = matrix(rows, "robust_masked")
    direct, deadline, lead = [m.predict_proba(x)[:, 1] for m in models]
    scores = {
        "eta": np.array([-_eta(p) for p, _, _ in rows]),
        "boosted": fit("base").predict_proba(matrix(rows, "base"))[:, 1],
        "robust_masked": fit("robust_masked").predict_proba(x)[:, 1],
        "direct": direct,
        "factored": deadline * lead,
    }
    groups = y.reshape(-1, 4)
    hits = {k: groups[np.arange(len(groups)), s.reshape(-1, 4).argmax(axis=1)] for k, s in scores.items()}
    pairs = np.stack([groups.any(axis=1), *hits.values()], axis=1).reshape(-1, 2, 6).sum(axis=1)
    brier = {k: float(np.mean((s - y) ** 2)) for k, s in scores.items() if k != "eta"}
    return pairs, brier


def report(blocks):
    pairs = np.concatenate([p for p, _ in blocks])
    totals = pairs.sum(axis=0)
    rng = np.random.default_rng(381)
    draws = np.array([pairs[rng.integers(len(pairs), size=len(pairs))].sum(axis=0) for _ in range(2000)])
    draws = draws[draws[:, 0] > 0]
    result = {"groups": 2 * len(pairs), "opportunities": int(totals[0])}
    for i, key in enumerate(("eta", "boosted", "robust_masked", "direct", "factored"), 1):
        result[key] = {"hits": int(totals[i])}
        if key != "eta":
            result[key]["brier"] = sum(len(p) * b[key] for p, b in blocks) / len(pairs)
        if len(draws):
            for ref, j in (("boosted", 2), ("direct", 4)):
                delta = 100 * (draws[:, i] - draws[:, j]) / draws[:, 0]
                result[key][f"points_vs_{ref}"] = np.quantile(delta, [0.025, 0.975]).tolist()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train-seed", type=int, required=True)
    parser.add_argument("--per-app", type=int, choices=(8000, 32000, 64000), default=8000)
    parser.add_argument("--first", type=int, required=True)
    parser.add_argument("--transfers", type=Path)
    args = parser.parse_args()
    if not 1774 <= args.first <= 99999990:
        parser.error("use ten fresh development seeds below the blind range")
    with threadpool_limits(limits=1):
        models = train(args.per_app, args.train_seed)
        blocks = [compare(list(_jobs(seed, 2000)), models) for seed in range(args.first, args.first + 10)]
        print(json.dumps({"simulation": report(blocks)}), flush=True)
        if args.transfers:
            blocks = []
            for i in range(12):
                rows = [json.loads(s) for s in (args.transfers / f"batch{i}.jsonl").read_text().splitlines()]
                if len(rows) != 256:
                    raise ValueError("incomplete transfer batch")
                blocks.append(compare(rows, models))
            print(json.dumps({"transfer": report(blocks)}), flush=True)


if __name__ == "__main__":
    main()
