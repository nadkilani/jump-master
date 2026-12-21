"""Web-only ablations for sparse and stale progress signals. Shadow scoring only."""

import json
from pathlib import Path
from functools import cache
from random import Random

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits

from .slots import WEB, _jobs, features, history, sim

CANDIDATES = ("base", "history", "quality", "robust", "sequence", "masked", "robust_masked", "sequence_masked")


def encode(prefix, name):
    if name == "base":
        return features(prefix)
    row = history(prefix)
    if name in ("history", "masked"):
        return row
    recent = prefix[-8:]
    now = recent[-1][0]
    meter = [(t, p) for t, p, *_ in recent if p >= 0]
    # Quantify ambiguity of progress separately from the rate estimate.
    slopes = sorted((q - p) * 1000 / (b - a) for i, (a, p) in enumerate(meter) for b, q in meter[i + 1 :])
    row += [len(meter), now - meter[-1][0] if meter else -1, sum(v < 0 for v in slopes), sum(v == 0 for v in slopes)]
    if name == "quality":
        return row
    speed = slopes[len(slopes) // 2] if slopes else 0
    eta = (1 - meter[-1][1]) * 1000 / speed - (now - meter[-1][0]) if speed > 0 else -1
    row += [speed, eta, slopes[-1] - slopes[0] if slopes else -1]
    if name.startswith("sequence"):
        # Right align past samples. Padding is distinct from an absent meter.
        row += [-2] * 4 * (8 - len(recent))
        for t, p, busy, warning, *_ in recent:
            row.extend((now - t, p, int(busy), int(warning)))
    return row


def perturb(prefix, rng, mode):
    """Change delivered readings only. Never resample outcomes or time."""
    result = []
    for i, sample in enumerate(prefix):
        t, p, *signals = sample
        if mode == "missing" and rng.random() < 0.35:
            p = -1
        elif mode == "stale" and i and rng.random() < 0.35:
            p = prefix[max(0, i - rng.randint(1, 4))][1]
        result.append((t, p, *signals))
    return tuple(result)


def matrix(rows, name):
    return np.array([encode(prefix, name) for prefix, _, _ in rows])


def useful(rows):
    return np.array([event in ("ready", "failed") and 100 < delay <= 500 for _, event, delay in rows])


def measure(rows, probabilities):
    y = useful(rows)
    selected = y.reshape(-1, 4)[np.arange(len(y) // 4), probabilities.reshape(-1, 4).argmax(axis=1)]
    return {
        "groups": len(selected),
        "opportunities": int(y.reshape(-1, 4).any(axis=1).sum()),
        "hits": int(selected.sum()),
        "brier": float(np.mean((probabilities - y) ** 2)),
    }


@cache
def fit(name):
    """Only the training observations vary. All models see the same 32k outcomes."""
    train = [row for app in WEB for row in sim.generate(app, 8000, 107)]
    order = np.random.default_rng(107).permutation(len(train))
    if name.endswith("masked"):
        rng = Random(83)
        train = [(perturb(p, rng, rng.choice(("clean", "clean", "missing", "stale"))), e, d) for p, e, d in train]
    x = matrix(train, name)
    return HistGradientBoostingClassifier(max_leaf_nodes=15, random_state=42).fit(x[order], useful(train)[order])


def experiment(seed: int, names=CANDIDATES, transfers: Path | None = None):
    """Compare against paired fresh development groups."""
    if transfers is None:
        clean = list(_jobs(seed, 2000))
        sets = {"clean": clean}
        for mode in ("missing", "stale"):
            rng = Random(f"{mode}/{seed}")
            sets[mode] = [(perturb(p, rng, mode), e, d) for p, e, d in clean]
    else:
        sets = {"transfer": [json.loads(line) for line in transfers.read_text().splitlines()]}
        if not sets["transfer"] or len(sets["transfer"]) % 4:
            raise ValueError("incomplete transfer groups")
    scores = {}
    with threadpool_limits(limits=1):
        for name in names:
            model = fit(name)
            scores[name] = {
                key: measure(rows, model.predict_proba(matrix(rows, name))[:, 1]) for key, rows in sets.items()
            }
    return scores
