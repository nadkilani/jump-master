"""Change training data while keeping the incumbent's 16 features and tree budget."""

import argparse
import json
from pathlib import Path

from .latency import time_groups
from .shadow import Shadow

NAMES = ("eta", "boosted", "direct", "clean", "masked", "randomized", "hybrid")


def replace(rows, prior, seed):
    """Substitute prior verified observations without increasing sample size."""
    from random import Random

    if not prior or len(prior) >= len(rows):
        raise ValueError("need both historical and simulated examples")
    result = list(rows)
    for i, row in zip(Random(seed).sample(range(len(rows)), len(prior)), prior, strict=True):
        result[i] = row
    return result


def binary_examples(x, targets):
    """Represent Bernoulli cross entropy with fractional success and failure weights."""
    import numpy as np

    p = np.asarray(targets, dtype=float)
    if p.shape != (len(x),) or not np.isfinite(p).all() or np.any((p < 0) | (p > 1)):
        raise ValueError("expected one probability per example")
    return np.repeat(x, 2, axis=0), np.tile([0, 1], len(p)), np.column_stack((1 - p, p)).ravel()


def train(rows, trees, seed, *, weights=None, targets=None, omit_start=False, encoder="base", learning_rate=0.1):
    import numpy as np
    from sklearn.ensemble import HistGradientBoostingClassifier

    from .distill import export
    from .uncertainty import matrix, useful

    order = np.random.default_rng(seed).permutation(len(rows))
    x = matrix(rows, encoder)[order]
    if omit_start:
        # The only absolute timestamp in the base encoding. A constant cannot split.
        x[:, 0] = 0
    sample_weight = None if weights is None else weights[order]
    features, labels = x, useful(rows)[order]
    if targets is not None:
        if weights is not None or len(targets) != len(x):
            raise ValueError("expected unweighted rows with one target each")
        features, labels, sample_weight = binary_examples(x, np.asarray(targets)[order])
    estimator = HistGradientBoostingClassifier(
        max_iter=trees, max_leaf_nodes=15, early_stopping=False, random_state=42, learning_rate=learning_rate
    ).fit(features, labels, sample_weight=sample_weight)
    payload = export(estimator, encoder)
    model = Shadow.load(payload)
    # Check a fixed training slice before independent evaluation on the reader.
    actual = np.array([model.probability(rows[i][0]) for i in order[:512]])
    expected = estimator.predict_proba(x[:512])[:, 1]
    np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-12)
    np.testing.assert_array_equal(actual.reshape(-1, 4).argmax(1), expected.reshape(-1, 4).argmax(1))
    return payload


def fit(root, out, seed, trees):
    from .adapt import batches
    from .profile_shift import randomized_rows
    from .slots import WEB, sim
    from .window import training_rows

    out.mkdir(parents=True, exist_ok=True)
    clean = [r for app in WEB for r in sim.generate(app, 32000, seed)]
    (out / "clean.json").write_bytes(train(clean, trees, seed))
    del clean
    (out / "masked.json").write_bytes(train(training_rows(32000, seed), trees, seed))
    randomized = randomized_rows(32000, seed)
    (out / "randomized.json").write_bytes(train(randomized, trees, seed))
    prior = [r for key in ("prior_stable", "prior_variable") for batch in batches(root, key) for r in batch]
    (out / "hybrid.json").write_bytes(train(replace(randomized, prior, seed), trees, seed))
    print(json.dumps(dict(seed=seed, trees=trees, historical=len(prior))), flush=True)


def evaluate(rows, models):
    import numpy as np

    from .slots import _eta
    from .temporal import assess

    scores = np.array([[-_eta(p), *(m.probability(p) for m in models.values())] for p, _, _ in rows])
    return assess(rows, scores)


def experiment(root, models, first, names=NAMES):
    from .adapt import batches, rebase
    from .profile_shift import degraded
    from .slots import _jobs
    from .temporal import report

    blocks = {key: [] for key in ("original", "late", "unrelated", "coarse")}
    for i in range(first, first + 10):
        rows = list(_jobs(i, 2000))
        for key in blocks:
            data = rows if key == "original" else rebase(rows) if key == "late" else list(degraded(rows, key))
            blocks[key].append(evaluate(data, models))
    for key, samples in blocks.items():
        print(json.dumps({key: report(samples, names, names)}), flush=True)
    for key in ("stable", "variable", "replication"):
        samples = [evaluate(rows, models) for rows in batches(root, key)]
        print(json.dumps({key: report(samples, names, names)}), flush=True)


def run_study(description, names, min_seed, min_first, prepare, *, budgets=None):
    """Share the controls, exported cost checks and evaluation across equal-budget fits."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--train-seed", type=int)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--first", type=int)
    action.add_argument("--time", action="store_true")
    args = parser.parse_args()
    portable = args.root / "portable"
    models = {k: Shadow.load((portable / f"{k}.json").read_bytes()) for k in names[1:3]}
    trees = len(models["boosted"].trees)
    if not args.time:
        if (
            not min_first <= args.first <= 99999990
            or args.train_seed is None
            or not min_seed <= args.train_seed < 1000000
        ):
            parser.error("expected fresh training and development seeds")
        from threadpoolctl import threadpool_limits

        with threadpool_limits(limits=1):
            prepare(args.root, args.out, args.train_seed, models)
    for key in names[3:]:
        model = Shadow.load((args.out / f"{key}.json").read_bytes())
        expected = budgets[key] if budgets is not None else ("base", trees)
        if (model.encoder, len(model.trees)) != expected:
            raise ValueError("mismatched inference budget")
        models[key] = model
    if args.time:
        print(json.dumps(time_groups(portable, models)))
    else:
        experiment(args.root, models, args.first, names)


if __name__ == "__main__":
    run_study(
        __doc__, NAMES, 213, 2050, lambda root, out, seed, models: fit(root, out, seed, len(models["boosted"].trees))
    )
