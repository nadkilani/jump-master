"""Single-shot ETA estimates with no workload identifiers in the inputs."""
import csv
from pathlib import Path

import numpy as np
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.linear_model import Ridge
from threadpoolctl import threadpool_limits


def prefix_features(prefix):
    k = prefix.shape[1]
    dt = np.diff(prefix, axis=1, prepend=0)
    rate = prefix[:, -1] / k
    relative = dt / rate[:, None]
    slope = relative @ np.linspace(-1, 1, k) / k
    return np.column_stack([
        np.log(rate), relative, relative.std(axis=1), np.median(relative, axis=1),
        relative[:, -3:].mean(axis=1), slope,
    ])


def forecast(prefix, truth, family, order, double_holdout):
    k = prefix.shape[1]
    dt = np.diff(prefix, axis=1, prepend=0)
    eta = (12 - k) * dt.mean(axis=1)
    pred = {
        "earliest": np.full_like(eta, 100),
        "linear": eta,
        "recent3": (12 - k) * dt[:, -3:].mean(axis=1),
        "median": (12 - k) * np.median(dt, axis=1),
        "train_prior": np.empty_like(eta),
        "ridge": np.empty_like(eta),
        "trees": np.empty_like(eta),
    }
    x = prefix_features(prefix)
    for f in np.unique(family):
        for o in np.unique(order) if double_holdout else [None]:
            test = (family == f) & ((order == o) if o else True)
            train = (family != f) & ((order != o) if o else True)
            pred["train_prior"][test] = np.median(truth[train])
            # Fit direct log ETA. Regularization controls extrapolation on unseen hardware costs.
            for name, model in [
                ("ridge", Ridge(alpha=10)),
                ("trees", ExtraTreesRegressor(
                    n_estimators=96, min_samples_leaf=5, random_state=711, n_jobs=1)),
            ]:
                model.fit(x[train], np.log(truth[train]))
                pred[name][test] = np.exp(model.predict(x[test]))
    return pred


def hits(eta, truth):
    # Starting earlier than the minimum qualifying lead can only lose eligible events.
    start = np.maximum(50, eta - 50)
    return (truth >= 50) & (truth >= start) & (truth < start + 100)


def summary(traces, family, order, k=6, stress=False):
    prefix = traces[:, :k]
    y = traces[:, -1] - prefix[:, -1]
    pred = forecast(prefix, y, family, order, stress)
    print(f"\nk={k} double_holdout={stress} lead>=50ms={sum(y >= 50)}/{len(y)}")
    print("model         MAE   p95AE  hits")
    for name, eta in pred.items():
        ae = np.abs(eta - y)
        print(f"{name:11} {ae.mean():6.2f} {np.percentile(ae,95):7.2f} {hits(eta,y).sum():5}")
    if k == 6:
        for split in [family, order]:
            print("slice         linear MAE/hits | ridge MAE/hits | trees MAE/hits")
            for label in np.unique(split):
                m = split == label
                print(f"{label:12}", " | ".join(
                    f"{abs(pred[name][m] - y[m]).mean():7.2f} / {hits(pred[name][m], y[m]).sum():2}"
                    for name in ["linear", "ridge", "trees"]
                ))
        # Descriptive interval, conditional on the five measured workload families.
        rng = np.random.default_rng(220)
        sample = rng.integers(0, len(y), (10000, len(y)))
        for name, base in [("ridge", "linear"), ("ridge", "recent3"), ("ridge", "earliest"), ("trees", "linear")]:
            diff = np.abs(pred[base] - y) - np.abs(pred[name] - y)
            gain = hits(pred[name], y).astype(int) - hits(pred[base], y)
            print(name, "vs", base, "paired 95% resampled job intervals, MAE reduction (ms), hit gain (pp)",
                  np.percentile(diff[sample].mean(axis=1), [2.5, 97.5]).round(2),
                  np.percentile(gain[sample].mean(axis=1)*100, [2.5, 97.5]).round(2))


def main():
    with Path(__file__).with_name("traces.csv").open() as f:
        rows = list(csv.DictReader(f))
    traces = np.array([[float(r[f"elapsed_us_{i}"]) / 1000 for i in range(1, 13)] for r in rows])
    family = np.array([r["family"] for r in rows])
    order = np.array([r["order"] for r in rows])
    assert len(rows) == len(set(r["job"] for r in rows)) == 250
    assert (np.diff(traces, axis=1, prepend=0) > 0).all()
    print("duration p10, median, p90 (ms)", np.percentile(traces[:, -1], [10, 50, 90]))
    with threadpool_limits(limits=1):
        for k in [3, 6, 9]:
            summary(traces, family, order, k)
        summary(traces, family, order, stress=True)


if __name__ == "__main__":
    main()
