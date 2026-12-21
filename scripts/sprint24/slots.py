"""Useful slot recall for a verifier that handles either success or failure.

A group is an opportunity if at least one of its four jobs will be ready or
failed in (100, 500] ms. One speculative slot can cover at most one job.
Both policies always choose, including in groups with no possible hit.
No predictions are sent to the desktop.
"""

from functools import cache
from math import inf
from random import Random

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits

from scripts.forecast import challenge, sim
from scripts.forecast.predict import features
from scripts.forecast.train import OFFICE, WEB, label, mixed


@cache
def _model() -> HistGradientBoostingClassifier:
    # Fixed before evaluation. Learn the shared verifier's utility directly
    # from 32k web jobs, without access to Office, media or scoring seeds.
    x, y, _ = mixed(WEB, 8000, 107)
    useful = np.isin(y, [label("ready", 500), label("failed", 500)])
    return HistGradientBoostingClassifier(max_leaf_nodes=15, random_state=42).fit(x, useful)


def _eta(prefix: tuple[sim.Sample, ...]) -> float:
    """Extrapolate from the first and last visible readings in the feature window."""
    known = [(t, p) for t, p, *_ in prefix[-8:] if p >= 0]
    if not known:
        return inf
    start, initial = known[0]
    end, final = known[-1]
    if final == 1:
        return 0
    if final <= initial:
        return inf
    remaining = (1 - final) * (end - start) / (final - initial)
    return max(0, remaining - (prefix[-1][0] - end))


def _jobs(seed: int, groups: int):
    # Each pair of groups is a fresh permutation of all eight profiles.
    # An odd final group uses only the first four. Ties go to the first job.
    order = Random(f"slots/{seed}")
    n = (groups + 1) // 2
    streams = [sim.generate(app, n, 2**32 + seed) for app in WEB + OFFICE]
    streams.append(challenge.generate(n, 2**32 + seed))
    for i in range(0, groups, 2):
        order.shuffle(streams)
        for stream in streams[: 4 * (groups - i)]:
            yield next(stream)


def score(seed: int, groups: int = 2000) -> dict:
    """Recall percentages are null if there are no opportunities."""
    if seed < 0 or groups < 1:
        raise ValueError("need a nonnegative seed and at least one group")
    with threadpool_limits(limits=1):
        model = _model()
        x, eta, useful = [], [], []
        for prefix, event, delay in _jobs(seed, groups):
            x.append(features(prefix))
            eta.append(_eta(prefix))
            useful.append(event in ("ready", "failed") and 100 < delay <= 500)
        predictions = model.predict_proba(x)[:, 1]

    eligible = np.array(useful).reshape(groups, 4)
    opportunities = int(eligible.any(axis=1).sum())
    rows = np.arange(groups)
    rule = eligible[rows, np.array(eta).reshape(groups, 4).argmin(axis=1)]
    learned = eligible[rows, predictions.reshape(groups, 4).argmax(axis=1)]
    return {
        "groups": groups,
        "opportunities": opportunities,
        "eligible_jobs": int(eligible.sum()),
        "eta_hits": int(rule.sum()),
        "boosted_hits": int(learned.sum()),
        "eta_recall_pct": 100 * int(rule.sum()) / opportunities if opportunities else None,
        "boosted_recall_pct": 100 * int(learned.sum()) / opportunities if opportunities else None,
        "eta_only": int((rule & ~learned).sum()),
        "boosted_only": int((learned & ~rule).sum()),
    }
