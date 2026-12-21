"""Useful slot recall for a verifier that handles either success or failure.

A group is an opportunity if at least one of its four jobs will be ready or
failed in (100, 500] ms. One speculative slot can cover at most one job.
All policies always choose, including in groups with no possible hit.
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


def history(prefix: tuple[sim.Sample, ...]) -> list[float]:
    # Treat a reading with simultaneous distraction and missing busy signal
    # as unreliable. Preserve the original inputs for comparison.
    recent = prefix[-8:]
    now = recent[-1][0]
    meter = [(t, p) for t, p, b, _, _, noise in recent if p >= 0 and (b or not noise)]
    if not meter:
        return features(prefix) + [-1] * 6
    t, p = meter[-1]
    changed = t
    for previous, v in reversed(meter[:-1]):
        if v != p:
            break
        changed = previous
    advances = [v - u for (_, u), (_, v) in zip(meter, meter[1:]) if v > u]
    peak = max(v for _, v in meter)
    return features(prefix) + [p, now - t, now - changed, peak - p, len(advances), max(advances, default=0)]


@cache
def _model(extended: bool = False) -> HistGradientBoostingClassifier:
    # Fixed before evaluation. Learn the shared verifier's utility directly
    # from 32k web jobs, without access to Office, media or scoring seeds.
    if extended:
        data = [(history(p), label(e, d)) for app in WEB for p, e, d in sim.generate(app, 8000, 107)]
        order = np.random.default_rng(107).permutation(len(data))
        columns, labels = zip(*data)
        x, y = np.array(columns)[order], np.array(labels)[order]
    else:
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


def score(seed: int, groups: int = 2000, *, pairs: list | None = None) -> dict:
    """Recall percentages are null if there are no opportunities."""
    if seed < 0 or groups < 1:
        raise ValueError("need a nonnegative seed and at least one group")
    with threadpool_limits(limits=1):
        prefixes, eta, useful = [], [], []
        for prefix, event, delay in _jobs(seed, groups):
            prefixes.append(prefix)
            eta.append(_eta(prefix))
            useful.append(event in ("ready", "failed") and 100 < delay <= 500)
        choices = []
        for encoder in (features, history):
            model = _model(encoder is history)
            predictions = model.predict_proba([encoder(p) for p in prefixes])[:, 1]
            choices.append(predictions.reshape(groups, 4).argmax(axis=1))

    eligible = np.array(useful).reshape(groups, 4)
    opportunities = int(eligible.any(axis=1).sum())
    rows = np.arange(groups)
    rule = eligible[rows, np.array(eta).reshape(groups, 4).argmin(axis=1)]
    learned, extended = (eligible[rows, choice] for choice in choices)
    if pairs is not None:
        if groups % 2:
            raise ValueError("paired analysis requires complete pairs of groups")
        pairs.extend(np.stack([eligible.any(axis=1), learned, extended], axis=1).reshape(-1, 2, 3).sum(axis=1))
    return {
        "groups": groups,
        "opportunities": opportunities,
        "eligible_jobs": int(eligible.sum()),
        "eta_hits": int(rule.sum()),
        "boosted_hits": int(learned.sum()),
        "eta_recall_pct": 100 * int(rule.sum()) / opportunities if opportunities else None,
        "boosted_recall_pct": 100 * int(learned.sum()) / opportunities if opportunities else None,
        "history_hits": int(extended.sum()),
        "history_recall_pct": 100 * int(extended.sum()) / opportunities if opportunities else None,
        "history_vs_boosted_only": int((extended & ~learned).sum()),
        "boosted_vs_history_only": int((learned & ~extended).sum()),
        "eta_only": int((rule & ~learned).sum()),
        "boosted_only": int((learned & ~rule).sum()),
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seeds", nargs="+", type=int)
    blocks = []
    for seed in parser.parse_args().seeds:
        print(seed, score(seed, pairs=blocks), flush=True)
    samples = np.array(blocks)
    rng = np.random.default_rng(991)
    draws = []
    for _ in range(2000):
        opportunities, base, new = samples[rng.integers(len(samples), size=len(samples))].sum(axis=0)
        draws.append(100 * (new - base) / opportunities)
    print("Opportunities, boosted hits, history hits", samples.sum(axis=0))
    print("History minus boosted, paired 95% interval in percentage points", np.quantile(draws, [0.025, 0.975]))
