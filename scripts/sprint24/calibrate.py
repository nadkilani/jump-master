"""Calibrate a preparation forecast after selection, using only held-out web jobs.

The scalar alternatives adjust the displayed forecast for the selected job.
Only stacking changes the ranking. Every group still spends one slot.
"""

import argparse
import json
from pathlib import Path
from random import Random

import numpy as np
from sklearn.linear_model import LogisticRegression
from threadpoolctl import threadpool_limits

from . import temporal
from .adapt import batches, rebase
from .distill import calibration
from .profile_shift import degraded
from .slots import WEB, _jobs, sim
from .source_mix import logits
from .uncertainty import useful

NAMES = ("eta", "boosted", "direct", "randomized", "multi", "blend", "stack")
COLUMNS = [temporal.NAMES.index(name) for name in NAMES[:-1]]


def winners(values):
    return np.arange(len(values) // 4) * 4 + values.reshape(-1, 4).argmax(axis=1)


def web_rows(seed):
    rows = [row for app in WEB for row in sim.generate(app, 8000, seed)]
    Random(f"calibration/{seed}").shuffle(rows)
    return rows


def components(scores):
    # Standard web tree, randomized tree and primary temporal forecast.
    return logits(scores[:, 2:5]).reshape(-1, 3)


def fit(scores, truth):
    x = logits(scores[:, -1])
    selected = winners(scores[:, -1])
    return (
        LogisticRegression().fit(x, truth),
        LogisticRegression().fit(x[selected], truth[selected]),
        LogisticRegression().fit(components(scores), truth),
    )


def evaluate(rows, models, stack, portable=None):
    prefixes = [p for p, _, _ in rows]
    scores = temporal.predict(prefixes, models)[:, COLUMNS]
    if portable is not None:
        deployed = np.array([portable.probability(p) for p in prefixes])
        np.testing.assert_allclose(deployed, scores[:, -1], rtol=0, atol=1e-12)
        np.testing.assert_array_equal(winners(deployed), winners(scores[:, -1]))
    values = np.column_stack([scores, stack.predict_proba(components(scores))[:, 1]])
    return temporal.assess(rows, values)


def compare(labels, predictions, reference):
    """Compare squared error on each policy's chosen job. Resample eight-job blocks."""
    losses = (predictions - labels) ** 2
    paired = (losses - reference).reshape(-1, 2).mean(axis=1)
    rng = np.random.default_rng(48)
    deltas = [rng.choice(paired, size=len(paired)).mean() for _ in range(2000)]
    return dict(
        **calibration(labels, predictions),
        bias=float(np.mean(predictions - labels)),
        brier_delta_vs_blend=np.quantile(deltas, [0.025, 0.975]).tolist(),
    )


def report(blocks, fits):
    result = temporal.report(blocks, NAMES, references=NAMES[:4] + ("blend",))
    _, labels, scores = zip(*blocks)
    y = np.concatenate(labels)
    values = np.concatenate(scores)
    idx = winners(values[:, -2])
    raw = values[idx, -2]
    reference = (raw - y[idx]) ** 2
    for i, name in enumerate(NAMES[1:], 1):
        chosen = winners(values[:, i])
        result[name]["selected"] = compare(y[chosen], values[chosen, i], reference)
    for model, name in zip(fits[:2], ("all_web", "chosen_web"), strict=True):
        p = model.predict_proba(logits(raw))[:, 1]
        result["blend"][name] = compare(y[idx], p, reference)
    return result


def experiment(root, seed, first, output):
    from .blend import Blend, pack

    models = temporal.train(root, seed)
    payload = pack(models)
    portable = Blend.load(payload)
    web = web_rows(2000000 + seed)
    scores = temporal.predict([p for p, _, _ in web], models)[:, COLUMNS]
    fits = fit(scores, useful(web))
    print(
        json.dumps(
            dict(
                first=first,
                coefficients=[m.coef_[0].tolist() for m in fits],
                intercepts=[m.intercept_.item() for m in fits],
            )
        ),
        flush=True,
    )
    blocks = {key: [] for key in ("original", "late", "unrelated", "coarse")}
    for i in range(first, first + 10):
        rows = list(_jobs(i, 2000))
        for key in blocks:
            data = rows if key == "original" else rebase(rows) if key == "late" else list(degraded(rows, key))
            blocks[key].append(evaluate(data, models, fits[-1], portable if key == "original" else None))
    for key, samples in blocks.items():
        print(json.dumps({key: report(samples, fits)}), flush=True)
    for key in ("stable", "variable", "replication"):
        samples = [evaluate(rows, models, fits[-1], portable) for rows in batches(root, key)]
        print(json.dumps({key: report(samples, fits)}), flush=True)
    output.write_bytes(payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--first", type=int, required=True)
    parser.add_argument("--train-seed", type=int, required=True)
    parser.add_argument("--export", type=Path, required=True)
    args = parser.parse_args()
    if not 2030 <= args.first <= 99999990 or not 0 <= args.train_seed < 1000000:
        parser.error("use disjoint training and development seeds outside the blind range")
    with threadpool_limits(limits=1):
        experiment(args.root, args.train_seed, args.first, args.export)
