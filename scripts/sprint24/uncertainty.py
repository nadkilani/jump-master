"""Web-only ablations for sparse and stale progress signals. Shadow scoring only."""

import json
from pathlib import Path
from functools import cache
from random import Random

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits

from .observations import encode
from .slots import WEB, _jobs, sim

CANDIDATES = ("base", "history", "quality", "robust", "sequence", "masked", "robust_masked", "sequence_masked")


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
