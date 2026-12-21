"""Does auxiliary supervision improve a small temporal slot predictor?

No app identity, source metadata or action interface. Fit on randomized
web workflows. Select epochs on a disjoint web-only validation stream.
"""

import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.neural_network import MLPClassifier
from threadpoolctl import threadpool_limits

from .adapt import batches, rebase
from .distill import ROBUST, calibration, export, homogeneous
from .observations import encode
from .profile_shift import degraded, randomized_rows
from .reliability import paired_report
from .slots import OFFICE, _eta, _jobs, _model
from .uncertainty import matrix, useful
from .window import training_rows

NAMES = ("eta", "boosted", "direct", "randomized", "summary", "single", "multi", "blend")


def temporal(prefix):
    """Right-aligned, observed changes with separate padding and missingness."""
    recent = prefix[-8:]
    now = recent[-1][0]
    seq = [0.0] * (9 * (8 - len(recent)))
    previous = None
    for t, p, busy, warning, retries, noise in recent:
        delta = 0 if p < 0 or previous is None else p - previous
        seq.extend((1, (now - t) / 1000, p >= 0, max(p, 0), delta, busy, warning, min(retries, 4) / 4, noise))
        if p >= 0:
            previous = p
    return seq


def inputs(prefixes, x):
    return np.column_stack([x, [temporal(p) for p in prefixes]])


def targets(rows):
    """Auxiliary binary labels use the same already verified training outcomes."""
    terminal = np.array([e in ("ready", "failed") for _, e, _ in rows])
    delay = np.array([d for _, _, d in rows])
    return np.column_stack(
        [
            useful(rows),
            terminal & (delay <= 100),
            terminal & (delay <= 1000),
            [e == "failed" for _, e, _ in rows],
            [e in ("revised", "interrupted") for _, e, _ in rows],
        ]
    )


def primary(model, x):
    # sklearn binary returns [negative, positive], multilabel one column per target.
    return model.predict_proba(x)[:, 0 if model.n_outputs_ > 1 else 1]


def train_net(x, y, val, truth, seed, epochs=40):
    model = MLPClassifier((64, 24), batch_size=512, learning_rate_init=0.002, random_state=seed)
    best = np.inf
    at = 0
    start = perf_counter()
    rng = np.random.default_rng(seed)
    for epoch in range(1, epochs + 1):
        order = rng.permutation(len(x))
        model.partial_fit(x[order], y[order], classes=np.arange(y.shape[1] if y.ndim == 2 else 2))
        loss = np.mean((primary(model, val) - truth) ** 2)
        if loss < best:
            best, at = loss, epoch
            weights = [a.copy() for a in model.coefs_], [a.copy() for a in model.intercepts_]
        if epoch >= at + 5:
            break
    model.coefs_, model.intercepts_ = weights
    return model, dict(
        epoch=at,
        iterations=epoch,
        brier=float(best),
        seconds=perf_counter() - start,
        params=sum(a.size for group in weights for a in group),
    )


def train(root, seed):
    def tree(x, y, key):
        order = np.random.default_rng(key).permutation(len(x))
        return HistGradientBoostingClassifier(max_leaf_nodes=15, random_state=42).fit(x[order], y[order])

    data = training_rows(32000, 201)
    direct = tree(matrix(data, ROBUST), useful(data), 201)
    if export(direct, ROBUST) != (root / "portable/direct.json").read_bytes():
        raise ValueError("direct comparator changed")
    del data
    rows = randomized_rows(32000, seed)
    val = randomized_rows(2000, 1000000 + seed)
    x = matrix(rows, ROBUST)
    y = targets(rows)
    randomized = tree(x, y[:, 0], seed)
    features = inputs((p for p, _, _ in rows), x)
    valid = inputs((p for p, _, _ in val), matrix(val, ROBUST))
    center = features.mean(0)
    scale = np.maximum(features.std(0), 0.05)
    x = np.clip((features - center) / scale, -5, 5)
    check = np.clip((valid - center) / scale, -5, 5)
    width = randomized.n_features_in_
    summary, summary_stats = train_net(x[:, :width], y[:, 0], check[:, :width], useful(val), seed)
    single, single_stats = train_net(x, y[:, 0], check, useful(val), seed)
    multi, multi_stats = train_net(x, y, check, useful(val), seed)
    print(json.dumps(dict(seed=seed, summary=summary_stats, single=single_stats, multi=multi_stats)), flush=True)
    return _model(), direct, randomized, summary, single, multi, center, scale


def predict(prefixes, models):
    boosted, direct, randomized, summary, single, multi, center, scale = models
    x = np.array([encode(p, ROBUST) for p in prefixes])
    z = np.clip((inputs(prefixes, x) - center) / scale, -5, 5)
    tree = randomized.predict_proba(x)[:, 1]
    joint = primary(multi, z)
    return np.column_stack(
        [
            [-_eta(p) for p in prefixes],
            boosted.predict_proba([encode(p, "base") for p in prefixes])[:, 1],
            direct.predict_proba(x)[:, 1],
            tree,
            primary(summary, z[:, : x.shape[1]]),
            primary(single, z),
            joint,
            (tree + joint) / 2,
        ]
    )


def evaluate(rows, models):
    if not rows or len(rows) % 8:
        raise ValueError("expected complete pairs of four-job groups")
    scores = predict([p for p, _, _ in rows], models)
    choices = scores.reshape(-1, 4, len(NAMES)).argmax(axis=1)
    selected = choices + np.arange(len(choices))[:, None] * 4
    valid = useful(rows)
    failed = valid & np.array([e == "failed" for _, e, _ in rows])
    counts = np.stack([valid[selected], failed[selected], choices != choices[:, [2]]], axis=-1)
    return (valid.reshape(-1, 4).any(axis=1), counts), valid, scores


def report(blocks):
    matched, labels, scores = zip(*blocks)
    result = paired_report(matched, NAMES, references=NAMES[:6])
    y = np.concatenate(labels)
    for name, p in zip(NAMES[1:], np.concatenate(scores).T[1:], strict=True):
        chosen = p.reshape(-1, 4).argmax(1) + np.arange(len(p) // 4) * 4
        result[name].update(all_jobs=calibration(y, p), selected=calibration(y[chosen], p[chosen]))
    return result


def experiment(root, first, seed):
    models = train(root, seed)
    blocks = {key: [] for key in ("original", "late", "unrelated", "coarse")}
    for i in range(first, first + 10):
        rows = list(_jobs(i, 2000))
        for key in blocks:
            data = rows if key == "original" else rebase(rows) if key == "late" else list(degraded(rows, key))
            blocks[key].append(evaluate(data, models))
    for key, samples in blocks.items():
        print(json.dumps({key: report(samples)}), flush=True)
    for app in (*OFFICE, "media"):
        print(json.dumps({app: report([evaluate(homogeneous(app, first), models)])}), flush=True)
    for key in ("stable", "variable", "replication"):
        print(json.dumps({key: report([evaluate(rows, models) for rows in batches(root, key)])}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--first", type=int, required=True)
    parser.add_argument("--train-seed", type=int, required=True)
    args = parser.parse_args()
    if not 1998 <= args.first <= 99999990 or not 0 <= args.train_seed < 1000000:
        parser.error("use development seeds outside the blind range")
    with threadpool_limits(limits=1):
        experiment(args.root, args.first, args.train_seed)
