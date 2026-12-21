"""Train for prefixes likely to compete for the one available slot.

Only a frozen pilot sees the training prefixes to compute weights. There
is no pilot, extra feature or additional evaluation at inference time.
"""

import argparse
import json
from pathlib import Path

from .budget import experiment, train
from .latency import time_groups
from .shadow import Shadow

NAMES = ("eta", "boosted", "direct", "pooled", "pooled_weighted", "randomized", "randomized_weighted")


def weights(scores):
    """Mix uniform mass with the expected distribution of a four-way winner.

    For a tie spanning quantiles [a,b], share the probability b**4 - a**4
    equally across its mass. This is a proxy assuming independent rivals.
    """
    import numpy as np

    scores = np.asarray(scores, dtype=float)
    if scores.ndim != 1 or scores.size == 0 or not np.isfinite(scores).all():
        raise ValueError("expected a finite vector of pilot scores")
    ordered = np.sort(scores)
    a = np.searchsorted(ordered, scores, side="left") / scores.size
    b = np.searchsorted(ordered, scores, side="right") / scores.size
    return 0.25 + 0.75 * (a + b) * (a * a + b * b)


def fit_pair(rows, pilot, seed, out, name):
    import numpy as np

    w = weights([pilot.probability(p) for p, _, _ in rows])
    for suffix, importance in (("", None), ("_weighted", w)):
        data = train(rows, len(pilot.trees), seed, weights=importance)
        (out / f"{name}{suffix}.json").write_bytes(data)
    return dict(rows=len(rows), mean=float(w.mean()), effective=float(w.sum() ** 2 / np.dot(w, w)))


def fit(pilot, seed, out):
    from .profile_shift import randomized_rows
    from .window import training_rows

    out.mkdir(parents=True, exist_ok=True)
    pooled = fit_pair(training_rows(16000, seed) + randomized_rows(16000, seed), pilot, seed, out, "pooled")
    randomized = fit_pair(randomized_rows(32000, seed), pilot, seed, out, "randomized")
    print(json.dumps(dict(seed=seed, pooled=pooled, randomized=randomized)), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--train-seed", type=int)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--first", type=int)
    mode.add_argument("--time", action="store_true")
    args = parser.parse_args()
    portable = args.root / "portable"
    models = {k: Shadow.load((portable / f"{k}.json").read_bytes()) for k in NAMES[1:3]}
    if not args.time:
        if not 2090 <= args.first <= 99999990 or args.train_seed is None or not 216 <= args.train_seed < 1000000:
            parser.error("expected fresh training and development seeds")
        from threadpoolctl import threadpool_limits

        with threadpool_limits(limits=1):
            fit(models["boosted"], args.train_seed, args.out)
    for name in NAMES[3:]:
        model = Shadow.load((args.out / f"{name}.json").read_bytes())
        if model.encoder != "base" or len(model.trees) != len(models["boosted"].trees):
            raise ValueError("mismatched inference budget")
        models[name] = model
    if args.time:
        print(json.dumps(time_groups(portable, models)))
    else:
        experiment(args.root, models, args.first, NAMES)


if __name__ == "__main__":
    main()
