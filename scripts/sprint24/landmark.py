"""Compare hiding observations with forecasting from an aging, pending watch.

Only training jobs can be moved forward in time. A terminal event, correction
or interruption at or before a proposed landmark retires that example.
"""

import argparse
import json
from pathlib import Path
from random import Random

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits

from .adapt import batches
from .budget import replace
from .cadence import load, wave_report
from .freshness import LAGS, delivered, features_of, observations
from .profile_shift import randomized_rows
from .shadow import Shadow
from .slots import _eta, _jobs
from .temporal import assess, report
from .uncertainty import useful

NAMES = ("eta", "boosted", "direct", "hidden", "hidden_sparse", "forward", "forward_sparse")

MATCHED = (*NAMES[:3], "narrow", "broad", "forward")


def advance(rows, ages):
    """Shift a training label only while pending and within the 2 s observation horizon."""
    result = []
    for (prefix, event, delay), age in zip(rows, ages, strict=True):
        if not 0 <= age <= 1500:
            raise ValueError("insufficient observed future for a 500 ms horizon")
        if delay > age:
            result.append((prefix, event, delay - age, age))
    return result


def sparse(prefix, step):
    """Retain the first received reading in each nonempty interval."""
    if step < 1:
        raise ValueError("expected positive sampling interval")
    kept = [prefix[0]]
    anchor = prefix[0][0]
    for sample in prefix[1:]:
        if (sample[0] - anchor) // step != (kept[-1][0] - anchor) // step:
            kept.append(sample)
    return kept


def downsample(prefixes, ages, seed):
    rng = Random(f"stride/{seed}")
    visible = [sparse(p, rng.randint(40, 400)) for p in prefixes]
    lost = [p[-1][0] - q[-1][0] for p, q in zip(prefixes, visible, strict=True)]
    return visible, np.asarray(ages) + lost


def training_sets(rows, seed):
    rng = Random(f"landmark/{seed}")
    forward = advance(rows, [0 if rng.randrange(3) == 0 else rng.randint(1, 500) for _ in rows])
    # Match count without preferentially keeping slower jobs for the retrospective control.
    ordinary = rng.sample(rows, len(forward))
    observed, ages = observations(ordinary, seed, "jitter")
    yield observed, ages, useful(ordinary)
    visible, events, remaining, ages = zip(*forward)
    yield visible, np.asarray(ages), useful(zip(visible, events, remaining, strict=True))


def matched_sets(rows, seed):
    """Pair different jobs in one shuffled cycle, matching the actual observation age."""
    if len(rows) < 2:
        raise ValueError("need distinct jobs")
    rng = Random(f"matched/{seed}")
    cycle = rng.sample(rows, len(rows))
    ordinary, broad, later = [], [], []
    for i, row in enumerate(cycle):
        lag = 0 if rng.randrange(3) == 0 else rng.randint(1, 500)
        shown, age = delivered(row[0], lag)
        # A predecessor's outcome cannot preferentially retain its own hidden label.
        shifted = advance([cycle[i - 1]], [age])
        if shifted:
            ordinary.append(row)
            broad.append(shown)
            later.extend(shifted)
    if not later:
        raise ValueError("no pending watches")
    narrow, age = observations(ordinary, seed, "jitter")
    labels = useful(ordinary)
    yield narrow, age, labels
    visible, events, remaining, ages = zip(*later)
    yield broad, np.asarray(ages), labels
    yield visible, np.asarray(ages), useful(zip(visible, events, remaining, strict=True))


def train(root, seed, transfers, matched):
    rows = randomized_rows(32000, seed)
    if transfers:
        old = [r for cohort in ("prior_stable", "prior_variable") for block in batches(root, cohort) for r in block]
        rows = replace(rows, old, seed)
    models = []
    stats = []
    sets = matched_sets if matched else training_sets
    for visible, ages, labels in sets(rows, seed):
        order = np.random.default_rng(seed).permutation(len(labels))
        stats.append(dict(jobs=len(labels), positives=int(labels.sum()), mean_age=float(ages.mean())))
        variants = [(visible, ages)]
        if not matched:
            variants.append(downsample(visible, ages, seed))
        for prefixes, age in variants:
            x = np.column_stack([features_of(prefixes), age])
            tree = HistGradientBoostingClassifier(
                max_iter=100, max_leaf_nodes=15, early_stopping=False, random_state=42
            )
            models.append(tree.fit(x[order], labels[order]))
    print(json.dumps(dict(seed=seed, transfers=transfers, training=stats)), flush=True)
    controls = [Shadow.load((root / "portable" / f"{name}.json").read_bytes()) for name in NAMES[1:3]]
    return controls, models


def predict(visible, ages, controls, models):
    x = np.column_stack([features_of(visible), ages])
    baseline = np.array([[-_eta(p), *(m.probability(p) for m in controls)] for p in visible])
    return np.column_stack([baseline, *(model.predict_proba(x)[:, 1] for model in models)])


def measured(root, models, names):
    counts, data = load(root)
    prefixes, _, _, ages = zip(*data)
    scores = predict(prefixes, np.asarray(ages), *models)
    comparison = wave_report(data, scores, names, names)
    print(json.dumps(dict(measured=comparison, collection=counts)), flush=True)


def experiment(root, first, seed, transfers, with_measurements, matched):
    names = MATCHED if matched else NAMES
    models = train(root, seed, transfers, matched)
    views = {k: [] for k in (*LAGS, "sparse")}
    for i in range(first, first + 10):
        rows = list(_jobs(i, 2000))
        for mode in views:
            if mode == "sparse":
                prefixes = [p for p, _, _ in rows]
                visible, ages = downsample(prefixes, np.zeros(len(rows), dtype=int), i)
            else:
                visible, ages = observations(rows, i, mode)
            views[mode].append(assess(rows, predict(visible, ages, *models)))
    for mode, blocks in views.items():
        print(json.dumps({mode: report(blocks, names, names)}), flush=True)
    if with_measurements:
        measured(root, models, names)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--train-seed", type=int, required=True)
    parser.add_argument("--first", type=int, required=True)
    parser.add_argument("--transfers", action="store_true")
    parser.add_argument("--measured", action="store_true")
    parser.add_argument("--matched", action="store_true")
    args = parser.parse_args()
    if not 235 <= args.train_seed < 1000000 or not 2276 <= args.first <= 99999990:
        parser.error("expected fresh training and development seeds")
    with threadpool_limits(limits=1):
        experiment(args.root, args.first, args.train_seed, args.transfers, args.measured, args.matched)
