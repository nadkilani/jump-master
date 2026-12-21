"""Fit next-event distributions. Selection uses only browser validation data."""

import argparse
import json
import time
from bisect import bisect_left
from itertools import chain
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier
from threadpoolctl import threadpool_limits

from . import sim
from .predict import EDGES, EVENTS, SCHEMA, features, rank

WEB = ("gmail", "drive", "calendar", "chrome")
OFFICE = ("word", "excel", "powerpoint")


def label(event: str, delay: int) -> int:
    return 4 * EVENTS.index(event) + (0 if event == "quiet" else bisect_left(EDGES, delay))


def dataset(episodes):
    x, y, delays = [], [], []
    for prefix, event, delay in episodes:
        x.append(features(prefix))
        y.append(label(event, delay))
        delays.append(delay)
    return np.array(x), np.array(y), np.array(delays)


def mixed(apps, per_app: int, seed: int):
    data = dataset(chain.from_iterable(sim.generate(app, per_app, seed) for app in apps))
    order = np.random.default_rng(seed).permutation(len(data[0]))
    return tuple(a[order] for a in data)


def cells(x):
    """Conventional conditional frequency baseline with coarse ETA and status bins."""
    return (
        (np.digitize(x[:, 1], [0, 0.25, 0.5, 0.75, 1]) * 5 + np.digitize(x[:, 7] * 4, [0.1, 0.5, 1, 2])) * 4
        + 2 * x[:, 3].astype(int)
        + x[:, 4].astype(int)
    )


def histogram(x, y):
    counts = np.ones((120, 17))
    np.add.at(counts, (cells(x), y), 1)
    return counts / counts.sum(axis=1, keepdims=True)


def scores(x, models):
    yield "prior", np.tile(models["prior"], (len(x), 1))
    yield "table", models["table"][cells(x)]
    for name, model in models.items():
        if name in ("linear", "net"):
            yield name, model.predict_proba(x)


def export(model, path: Path):
    if list(model.classes_) != list(range(17)):
        raise ValueError("missing classes")
    layers = [(w.T.tolist(), b.tolist()) for w, b in zip(model.coefs_, model.intercepts_, strict=True)]
    path.write_text(json.dumps(dict(schema=SCHEMA, layers=layers), allow_nan=False), encoding="utf-8")


def fit(x, y):
    models = dict(prior=np.bincount(y) / len(y), table=histogram(x, y))
    for name, estimator in [
        ("linear", LogisticRegression(max_iter=500)),
        (
            "net",
            MLPClassifier(
                (32, 16), batch_size=256, max_iter=100, early_stopping=True, n_iter_no_change=8, random_state=42
            ),
        ),
    ]:
        start = time.perf_counter()
        models[name] = estimator.fit(x, y)
        print(name, "seconds", round(time.perf_counter() - start, 2), "iterations", estimator.n_iter_)
    # Alternative objective: predict usable preparation directly, ignoring later events.
    models["direct"] = [
        HistGradientBoostingClassifier(max_leaf_nodes=15, random_state=42).fit(x, y == i) for i in (1, 5, 9)
    ]
    return models


def benchmark(path, model):
    import tracemalloc

    from .predict import Forecast

    tracemalloc.start()
    forecast = Forecast(path)
    print("file and traced load peak bytes", path.stat().st_size, tracemalloc.get_traced_memory()[1])
    tracemalloc.stop()
    samples = [p for p, _, _ in sim.generate("chrome", 5000, 620)]
    expected = model.predict_proba([features(p) for p in samples])
    times = []
    actual = []
    for prefix in samples:
        start = time.perf_counter_ns()
        actual.append(forecast.predict(prefix))
        rank(actual[-1])
        times.append(time.perf_counter_ns() - start)
    np.testing.assert_allclose(actual, expected, atol=1e-10, rtol=0)
    print("5000 parity checks, p50/p95 microseconds", np.percentile(times, [50, 95]) / 1000)


def main():
    from .evaluate import report

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--per-app", type=int, default=32000)
    parser.add_argument("--final", type=Path, help="export selected model here and unlock held-out evaluation")
    parser.add_argument("--downloads", type=Path, help="optional extra held-out JSONL with --final")
    args = parser.parse_args()
    x, y, _ = mixed(WEB, args.per_app, 107)
    print("training", len(x), np.bincount(y))
    models = fit(x, y)
    report("validation", models, mixed(WEB, 4000, 208), scores)
    if args.final:
        from . import challenge

        export(models["net"], args.final)
        report("office", models, mixed(OFFICE, 8000, 309), scores)
        report("media", models, dataset(challenge.generate(24000, 410)), scores)
        if args.downloads:
            lines = args.downloads.read_text(encoding="utf-8").splitlines()
            report("downloads", models, dataset(map(json.loads, lines)), scores)
        benchmark(args.final, models["net"])


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
