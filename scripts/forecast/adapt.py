"""Follow-up: warm one byte verifier for either outcome on a fresh download cohort."""

import argparse
import json
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression

from .evaluate import calibration
from .predict import Forecast, features


def workload(model, path):
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        prefix, event, delay = json.loads(line)
        p = model.predict(prefix)
        eta = features(prefix)[7] * 4000
        rows.append(
            (p[1], p[5], eta, event == "ready" and 100 < delay <= 500, event == "failed" and 100 < delay <= 500)
        )
    ready, failed, eta, good, bad = np.array(rows).T
    chosen = np.column_stack((ready, failed)).reshape(-1, 8).argmax(axis=1)
    hits = np.column_stack((good, bad)).reshape(-1, 8)[np.arange(len(chosen)), chosen]
    print("separate branch hits", path, hits.sum())
    prob, y = ready + failed, good + bad
    return np.column_stack((np.log(prob / (1 - prob)), np.log1p(eta / 100))), y, prob


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("weights", "calibration", "fresh"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    model = Forecast(args.weights)
    x, y, _ = workload(model, args.calibration)
    test, truth, raw = workload(model, args.fresh)
    print("groups", len(raw) // 4, "available", truth.reshape(-1, 4).max(axis=1).sum())
    estimates = {"raw": raw}
    for name, cols in [("rescaled", [0]), ("ETA", [1]), ("both", [0, 1])]:
        fit = LogisticRegression().fit(x[:, cols], y)
        estimates[name] = fit.predict_proba(test[:, cols])[:, 1]
    print("method hits Brier slot_ECE spent_at_0.25 useful_at_0.25")
    for name, scores in estimates.items():
        confidence = scores.reshape(-1, 4).max(axis=1)
        chosen = scores.reshape(-1, 4).argmax(axis=1)
        hit = truth[np.arange(len(chosen)) * 4 + chosen]
        warm = confidence >= 0.25
        print(
            name, hit.sum(), np.mean((scores - truth) ** 2), calibration(confidence, hit), warm.sum(), hit[warm].sum()
        )


if __name__ == "__main__":
    main()
