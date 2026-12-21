"""Offline three-way event forecasts. Synthetic observations in, probabilities out."""

import json
import os
from pathlib import Path

for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[var] = "1"

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import balanced_accuracy_score, log_loss


# One workflow per application. Columns are generated independently within a task.
# Each row gives name, risk prevalences (conflict, rejection, connection loss),
# per-tick refresh chance of latent state, observation dropout, read error.
TRAIN = [
    ("chrome_download", (.18, .08, .14), .05, .27, .09),
    ("drive_copy", (.32, .17, .08), .10, .40, .06),
    ("excel_export", (.34, .12, .04), .03, .30, .11),
    ("gmail_draft_sync", (.11, .06, .19), .15, .35, .08),
]
TEST = [
    ("word_save_as", (.25, .13, .06), .06, .36, .08),
    ("calendar_reservation", (.42, .09, .13), .18, .48, .09),
    ("powerpoint_publish", (.20, .23, .15), .09, .31, .15),
]
EVENTS = ("ready", "conflict", "error")
TICKS = 6


def observe(task, n, rng):
    _, prevalence, refresh, dropout, noise = task
    state = rng.random((n, 3)) < prevalence
    # A synthetic workspace theme is correlated with the initial hidden state.
    # Never derive this feature from future outcomes.
    theme = np.argmax(np.column_stack([np.full(n, .5), state]), axis=1)
    theme = np.where(rng.random(n) < .9, theme, rng.integers(4, size=n))
    blind = rng.random(n) < .1
    trace = []
    for _ in range(TICKS):
        risk_flag = state ^ (rng.random(state.shape) < noise)
        missing = (rng.random(state.shape) < dropout) | blind[:, None]
        trace.append(np.where(missing, -1, risk_flag).astype(int))
        # The last update occurs after the decision point, before the result.
        state = np.where(rng.random(state.shape) < refresh,
                         rng.random(state.shape) < prevalence, state)
    return np.stack(trace, axis=1), theme, state


def generate(tasks, n, seed):
    rng = np.random.default_rng(seed)
    rows = []
    for task in tasks:
        x, theme, future = observe(task, n, rng)
        # Failed requests take precedence over a review prompt.
        rejected = future[:, 1:].any(axis=1) | (rng.random(n) < .025)
        y = np.where(rejected, 2, future[:, 0].astype(int))
        rows.append((x, theme, y))
    return tuple(np.concatenate(col) for col in zip(*rows))


def history(x):
    seen = x >= 0
    age = np.where(seen.any(axis=1), seen[:, ::-1].argmax(axis=1), TICKS)
    latest = np.take_along_axis(x[:, ::-1], age[:, None, :].clip(max=TICKS-1), axis=1)
    return latest[:, 0], np.hstack([latest[:, 0], age, seen.sum(axis=1), (x == 1).sum(axis=1)])


def table(train, y, test):
    """27 smoothed posteriors for all possible three-channel summaries."""
    keys = np.array([1, 3, 9])
    counts = np.ones((27, 3))
    np.add.at(counts, ((train + 1) @ keys, y), 1)
    return (counts / counts.sum(axis=1, keepdims=True))[(test + 1) @ keys]


def boost(train, y, test):
    model = HistGradientBoostingClassifier(
        max_leaf_nodes=9, max_iter=65, learning_rate=.10, l2_regularization=5,
        early_stopping=False, random_state=190,
    ).fit(train, y)
    return model.predict_proba(test)


def estimate(x):
    """Method of moments for independently refreshing two-state channels."""
    x = np.where(x >= 0, x, np.nan)
    mean = np.nanmean(x, axis=(0, 1))
    centered = x - mean

    def cov(k):
        return np.nanmean(centered[:, :-k] * centered[:, k:], axis=(0, 1))

    # Lag-k covariance decays by (1-refresh)**k. Pool channels for stability.
    one = cov(1)
    persist = np.clip(cov(4).sum() / max(one.sum(), .001), .001, .999) ** (1 / 3)
    # For symmetric read error, C(1)/persist + (E[X]-.5)^2 = (.5-noise)^2.
    signal = np.sqrt(np.clip(np.mean(one / persist + (mean - .5)**2), .01, .245))
    noise = .5 - signal
    prevalence = np.clip((mean - noise) / (1 - 2 * noise), .005, .995)
    return prevalence, 1 - persist, noise


def filtered(x, params):
    """Predict after the sixth transition. Only the 2.5% shock rate is given."""
    prevalence, refresh, noise = params
    post = np.broadcast_to(prevalence, (len(x), 3))
    for tick in x.transpose(1, 0, 2):
        likelihood = np.where(tick == 1, 1 - noise, noise)
        risk = post * likelihood
        posterior = risk / (risk + (1 - post) * (1 - likelihood))
        post = np.where(tick < 0, post, posterior) * (1 - refresh) + prevalence * refresh
    allowed = (1 - post[:, 1]) * (1 - post[:, 2]) * .975
    return np.column_stack([allowed * (1 - post[:, 0]), allowed * post[:, 0], 1 - allowed])


def score(p, y):
    assert np.isfinite(p).all() and (p >= 0).all() and np.allclose(p.sum(axis=1), 1)
    conf, choice = p.max(axis=1), p.argmax(axis=1)
    high = conf >= .9
    correct = choice == y
    # Expected calibration error of the most probable outcome, ten fixed bins.
    bins = np.minimum(9, (conf * 10).astype(int))
    values = {
        "accuracy": correct.mean(),
        "balanced_accuracy": balanced_accuracy_score(y, choice),
        "log_loss": log_loss(y, p, labels=range(3)),
        "brier_sum": np.square(p - np.eye(3)[y]).sum(axis=1).mean(),
        "ece": np.abs(np.bincount(bins, weights=correct - conf)).sum() / len(y),
        "coverage90": high.mean(),
        "precision90": correct[high].mean() if high.any() else None,
    }
    return {k: None if v is None else round(float(v), 5) for k, v in values.items()}


def run():
    assert {row[0] for row in TRAIN}.isdisjoint(row[0] for row in TEST)
    t, u, z = generate(TRAIN, 8000, 7110)
    x, v, y = generate(TEST, 4000, 8230)
    a, b = history(t)
    c, d = history(x)
    # Compare the same model and same traces under a theme permutation.
    ctx, shifted = np.split(boost(np.column_stack([b, u]), z, np.vstack([
        np.column_stack([d, v]), np.column_stack([d, 3 - v]),
    ])), 2)
    # Exploratory follow-up. Separate, earlier, unlabelled synthetic traces
    # for each new profile. No statistics computed on the scoring set.
    rng = np.random.default_rng(471)
    support = [observe(task, 500, rng)[0] for task in TEST]
    adapted = np.vstack([filtered(test, estimate(extra))
                         for test, extra in zip(np.split(x, len(TEST)), support)])
    forecasts = {
        "prior": np.tile(np.bincount(z) / len(z), (len(y), 1)),
        "snapshot_table": table(t[:, -1], z, x[:, -1]),
        "last_known_table": table(a, z, c),
        "history": boost(b, z, d),
        "pooled_filter": filtered(x, estimate(t)),
        "adapted_filter": adapted,
        "context": ctx,
        "context_permuted": shifted,
    }
    blind = (x == -1).all(axis=(1, 2))
    assert np.unique(forecasts["history"][blind], axis=0).shape[0] == 1
    groups = {"test": np.ones(len(y), bool), "blind": blind,
              **{task[0]: np.arange(len(y)) // 4000 == i for i, task in enumerate(TEST)}}
    report = {}
    for name, mask in groups.items():
        report[name] = {
            "counts": dict(zip(EVENTS, np.bincount(y[mask]).tolist())),
            **{k: score(p[mask], y[mask]) for k, p in forecasts.items()},
        }
    # Paired bootstrap, stratified within fixed test workflows.
    rng = np.random.default_rng(8407)
    report["accuracy_delta"] = {}
    for m, ref in [("history", "last_known_table"), ("context_permuted", "context"),
                   ("pooled_filter", "history"), ("adapted_filter", "pooled_filter"),
                   ("last_known_table", "snapshot_table")]:
        diff = ((forecasts[m].argmax(axis=1) == y).astype(float)
                - (forecasts[ref].argmax(axis=1) == y)).reshape(len(TEST), -1)
        boot = [np.take_along_axis(diff, rng.integers(diff.shape[1], size=diff.shape),
                                   axis=1).mean() for _ in range(2000)]
        report["accuracy_delta"][f"{m} minus {ref}"] = np.round(
            [diff.mean(), *np.quantile(boot, [.025, .975])], 5).tolist()
    return report


if __name__ == "__main__":
    result = run()
    Path(__file__).with_name("results.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"test": result["test"], "accuracy_delta": result["accuracy_delta"]}, indent=2))
