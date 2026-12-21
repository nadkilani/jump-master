"""How much does the age of each observation matter in a four-job batch?

Observation delays are synthetic even for the previously collected downloads.
Hide updates after an initial observation. Keep the independent decision clock,
pending jobs, outcome labels and one-slot budget fixed.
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
from .distill import ROBUST, calibration
from .profile_shift import randomized_rows
from .reliability import paired_report
from .shadow import Shadow
from .shared_link import BATCHES, FIRST
from .slots import _eta, _jobs
from .temporal import assess
from .uncertainty import useful
from .observations import encode

NAMES = ("eta", "boosted", "direct", "ignore", "batch", "individual", "misstamped", "elapsed_eta")
LAGS = {"fresh": (0,), "jitter": (0, 0, 50, 100, 200, 300), "backlog": (0, 150, 350, 550)}


def delivered(prefix, lag):
    """The first observation was delivered when the watch opened."""
    if not prefix or lag < 0:
        raise ValueError("need an open watch and nonnegative lag")
    now = prefix[-1][0]
    n = len(prefix)
    while n > 1 and prefix[n - 1][0] > now - lag:
        n -= 1
    return prefix[:n], now - prefix[n - 1][0]


def observations(rows, seed, mode):
    rng = Random(f"delivery/{seed}")
    visible = []
    ages = []
    for prefix, _, _ in rows:
        shown, age = delivered(prefix, rng.choice(LAGS[mode]))
        visible.append(shown)
        ages.append(age)
    return visible, np.array(ages)


def inputs(x, ages):
    if len(x) % 4 or ages.shape != (len(x),) or not np.isfinite(ages).all() or np.any(ages < 0):
        raise ValueError("expected one finite age for every job in complete groups")
    latest = ages.reshape(-1, 4).min(axis=1).repeat(4)
    return [np.column_stack([x, v]) for v in (np.zeros_like(ages), latest, ages)]


def features_of(visible):
    return np.asarray([encode(p, ROBUST) for p in visible])


def train(root, seed, transfers):
    rows = randomized_rows(32000, seed)
    if transfers:
        old = [r for key in ("prior_stable", "prior_variable") for block in batches(root, key) for r in block]
        rows = replace(rows, old, seed)
    visible, ages = observations(rows, seed, "jitter")
    x, y = features_of(visible), useful(rows)
    order = np.random.default_rng(seed).permutation(len(x))
    models = []
    for features in inputs(x, ages):
        estimator = HistGradientBoostingClassifier(
            max_iter=100, max_leaf_nodes=15, early_stopping=False, random_state=42
        )
        models.append(estimator.fit(features[order], y[order]))
    controls = [Shadow.load((root / "portable" / f"{name}.json").read_bytes()) for name in NAMES[1:3]]
    return controls, models


def predict(visible, ages, controls, models):
    # No events, delays or withheld values are consulted by the scorers.
    features = inputs(features_of(visible), ages)
    eta = np.array([_eta(p) for p in visible])
    baseline = np.array([[m.probability(p) for m in controls] for p in visible])
    scores = [model.predict_proba(x)[:, 1] for model, x in zip(models, features, strict=True)]
    wrong = models[-1].predict_proba(features[1])[:, 1]
    return np.column_stack([-eta, baseline, *scores, wrong, -np.maximum(0, eta - ages)])


def evaluate(rows, seed, mode, models):
    visible, ages = observations(rows, seed, mode)
    scores = predict(visible, ages, *models)
    return assess(rows, scores), ages


def summarize(blocks):
    data, ages = zip(*blocks)
    # The final deterministic ETA has no probability or calibration.
    result = paired_report([matched for matched, _, _ in data], NAMES, references=NAMES[:6])
    labels = np.concatenate([y for _, y, _ in data])
    scores = np.concatenate([s for _, _, s in data])
    age = np.concatenate(ages).reshape(-1, 4)
    result["stale_jobs"] = int((age > 0).sum())
    result["mixed_age_groups"] = int((np.ptp(age, axis=1) > 0).sum())
    result["max_age_ms"] = int(age.max())
    for i, name in enumerate(NAMES[1:-1], start=1):
        p = scores[:, i]
        chosen = p.reshape(-1, 4).argmax(1) + 4 * np.arange(len(age))
        result[name]["selected"] = calibration(labels[chosen], p[chosen])
    return result


def experiment(root, first, seed, transfers):
    models = train(root, seed, transfers)
    views = {key: [] for key in LAGS}
    for i in range(first, first + 10):
        rows = list(_jobs(i, 2000))
        for mode in views:
            views[mode].append(evaluate(rows, i, mode, models))
    for mode, blocks in views.items():
        print(json.dumps({mode: summarize(blocks)}), flush=True)
    for key in ("variable", "replication", "shared"):
        if key == "shared":
            paths = [root / "shared" / f"{FIRST + i * 256}.jsonl" for i in range(BATCHES)]
            groups = ([json.loads(s) for s in path.read_text().splitlines()] for path in paths)
        else:
            groups = batches(root, key)
        blocks = [evaluate(rows, f"{key}/{i}", "jitter", models) for i, rows in enumerate(groups)]
        print(json.dumps({key: summarize(blocks)}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--first", type=int, required=True)
    parser.add_argument("--train-seed", type=int, required=True)
    parser.add_argument("--transfers", action="store_true")
    args = parser.parse_args()
    if not 228 <= args.train_seed < 1000000 or not 2216 <= args.first <= 99999990:
        parser.error("use fresh training and development seeds")
    with threadpool_limits(limits=1):
        experiment(args.root, args.first, args.train_seed, args.transfers)
