"""Train a single small scorer against three rivals, with no rivals needed at inference."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.special import expit, softmax
from threadpoolctl import threadpool_limits

from .adapt import batches, rebase
from .distill import ROBUST, homogeneous
from .profile_shift import degraded, randomized_rows
from .shadow import Shadow
from .slots import OFFICE, _eta, _jobs
from .small import HIDDEN, SCHEMA, Tiny
from .temporal import assess, report
from .timing import standardize
from .uncertainty import matrix, useful

OBJECTIVES = ("point", "pairs", "subset")
NAMES = ("eta", "boosted", "direct", *OBJECTIVES)
# All subsets of four. Condition on the observed number of useful jobs,
# including multiple simultaneous positives, only during training.
SETS = (np.arange(16)[:, None] >> np.arange(4)) & 1
COUNTS = SETS.sum(axis=1)


def gradient(scores, truth, objective):
    """Logit derivative of the summed binary loss plus an optional contest loss."""
    z = scores.reshape(-1, 4)
    y = truth.reshape(-1, 4)
    g = expit(z) - y
    if objective == "pairs":
        # Count each unordered pair once. The transpose term is the
        # derivative for the other end, with the opposite sign.
        win = expit(z[:, :, None] - z[:, None, :])
        different = y[:, :, None] != y[:, None, :]
        g += ((win - y[:, :, None]) * different).sum(axis=2) / 3
    elif objective == "subset":
        allowed = y.sum(axis=1)[:, None] == COUNTS
        likelihood = softmax(np.where(allowed, z @ SETS.T, -np.inf), axis=1)
        g += likelihood @ SETS - y
    elif objective != "point":
        raise ValueError("unknown objective")
    return g.ravel()


def forward(x, weights):
    w, b, v, c = weights
    h = np.maximum(x @ w + b, 0)
    return h, h @ v + c


def fit(x, y, valid, truth, seed, objective, epochs=32):
    """Matched initialization, random group reshuffles and validation Brier rule."""
    if len(x) % 4:
        raise ValueError("expected complete four-job groups")
    rng = np.random.default_rng(seed)
    weights = [
        rng.normal(0, np.sqrt(2 / x.shape[1]), (x.shape[1], HIDDEN)),
        np.zeros(HIDDEN),
        rng.normal(0, 1 / np.sqrt(HIDDEN), HIDDEN),
        np.array([-2.0]),
    ]
    first = [np.zeros_like(w) for w in weights]
    second = [np.zeros_like(w) for w in weights]
    best = np.inf
    step = at = 0
    for epoch in range(1, epochs + 1):
        order = rng.permutation(len(x))
        for i in range(0, len(x), 1024):
            idx = order[i : i + 1024]
            a = x[idx]
            h, score = forward(a, weights)
            g = gradient(score, y[idx], objective) / len(idx)
            dh = g[:, None] * weights[2] * (h > 0)
            gradients = (a.T @ dh, dh.sum(0), h.T @ g, g.sum(keepdims=True))
            step += 1
            for j, grad in enumerate(gradients):
                first[j] = 0.9 * first[j] + 0.1 * grad
                second[j] = 0.999 * second[j] + 0.001 * grad**2
                denom = np.sqrt(second[j] / (1 - 0.999**step)) + 1e-8
                weights[j] -= 0.003 * first[j] / ((1 - 0.9**step) * denom)
        loss = np.mean((expit(forward(valid, weights)[1]) - truth) ** 2)
        if loss < best:
            at, best = epoch, loss
            snapshot = [w.copy() for w in weights]
        if epoch - at >= 6:
            break
    if not at:
        raise ValueError("no finite validation result")
    return snapshot, dict(epoch=at, iterations=epoch, brier=float(best))


def pack(center, scale, weights):
    w, b, v, c = weights
    data = dict(
        schema=SCHEMA,
        center=center.tolist(),
        scale=scale.tolist(),
        hidden=np.column_stack((b, w.T)).tolist(),
        output=[c.item(), *v.tolist()],
    )
    return json.dumps(data, allow_nan=False, separators=(",", ":")).encode()


def train(seed, out):
    rows = randomized_rows(32000, seed)
    valid = randomized_rows(2000, 1000000 + seed)
    x, y = matrix(rows, ROBUST), useful(rows)
    del rows
    center, scale = x.mean(axis=0), np.maximum(x.std(axis=0), 0.05)
    x = standardize(x, center, scale)
    check = standardize(matrix(valid, ROBUST), center, scale)
    out.mkdir(exist_ok=True, parents=True)
    stats, models = {}, []
    for name in OBJECTIVES:
        weights, stats[name] = fit(x, y, check, useful(valid), seed, name)
        payload = pack(center, scale, weights)
        model = Tiny.load(payload)
        actual = np.array([model.probability(p) for p, _, _ in valid])
        expected = expit(forward(check, weights)[1])
        np.testing.assert_allclose(actual, expected, atol=1e-12, rtol=0)
        np.testing.assert_array_equal(actual.reshape(-1, 4).argmax(1), expected.reshape(-1, 4).argmax(1))
        (out / f"{name}.json").write_bytes(payload)
        models.append(model)
    print(json.dumps(dict(seed=seed, validation=stats)), flush=True)
    return models


def evaluate(rows, models):
    scores = np.array([[-_eta(p), *(m.probability(p) for m in models)] for p, _, _ in rows])
    return assess(rows, scores)


def experiment(root, out, seed, first):
    controls = [Shadow.load((root / "portable" / f"{n}.json").read_bytes()) for n in NAMES[1:3]]
    models = controls + train(seed, out)

    def emit(key, blocks):
        print(json.dumps({key: report(blocks, NAMES, NAMES)}), flush=True)

    views = {k: [] for k in ("original", "late", "unrelated", "coarse")}
    for i in range(first, first + 10):
        rows = list(_jobs(i, 2000))
        for key in views:
            data = rows if key == "original" else rebase(rows) if key == "late" else list(degraded(rows, key))
            views[key].append(evaluate(data, models))
    for key, blocks in views.items():
        emit(key, blocks)
    for app in (*OFFICE, "media"):
        emit(app, [evaluate(homogeneous(app, first), models)])
    for key in ("stable", "variable", "replication"):
        emit(key, [evaluate(rows, models) for rows in batches(root, key)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--train-seed", type=int, required=True)
    parser.add_argument("--first", type=int, required=True)
    args = parser.parse_args()
    if not 225 <= args.train_seed < 1000000 or not 2186 <= args.first <= 99999990:
        parser.error("expected fresh training and development seeds")
    with threadpool_limits(limits=1):
        experiment(args.root, args.out, args.train_seed, args.first)
