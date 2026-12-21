"""Competing first events on synthetic import jobs. No runtime or UI inputs."""
import os
for key in ["OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"]:
    os.environ[key] = "1"

import numpy as np
from sklearn.neighbors import NearestNeighbors
from sklearn.metrics import balanced_accuracy_score, log_loss

# Twelve batches per job. Family defines the timing process and validation policy.
TRAIN = ("steady", "ramp", "noisy", "decay")
TEST = ("wave", "backlog", "deferred")
START = np.arange(50, 1551, 25)  # ms after decision, each window covers 100 ms


def simulate(name, n, seed):
    rng = np.random.default_rng(seed)
    t = np.arange(12) / 11
    pace = rng.uniform(22, 145, (n, 1))
    trend = {
        "steady": 1, "ramp": .6 + t, "noisy": 1, "decay": 1.5 - t,
        "wave": 1 + .38 * np.sin(2*np.pi*t), "backlog": 1, "deferred": 1,
    }[name]
    duration = pace * trend * rng.lognormal(0, .45 if name == "noisy" else .18, (n, 12))
    if name == "backlog":
        duration[:, 9:] *= rng.uniform(1, 4, (n, 1))
    # Synthetic preflight warnings per batch for duplicates and invalid records.
    # Actual checks start only after the first six staging batches.
    risk = rng.beta(.45, 2.8, (n, 2))
    warnings = rng.binomial(4, risk[:, None, :], (n, 6, 2))
    missing = rng.random(warnings.shape) < .15
    seen = np.where(missing, -1, warnings)
    future = rng.random((n, 6, 2)) < risk[:, None, :] * [.82, .60]
    if name == "deferred":
        # A different engine accumulates all warnings before raising a prompt.
        future[:, -1] = future.any(axis=1)
        future[:, :-1] = False
    # First failure takes precedence over conflict at the same time.
    outcomes = np.where(future[:, :, 1], 2, future[:, :, 0].astype(int))
    first = np.where(outcomes.any(axis=1), (outcomes > 0).argmax(axis=1), 5)
    event = outcomes[np.arange(n), first]
    delay = duration[:, 6:].cumsum(axis=1)[np.arange(n), first]
    return duration[:, :6], seen, event, delay


def features(prefix, warnings):
    rate = prefix[:, -3:].mean(axis=1)
    seen = (warnings >= 0).sum(axis=1)
    risk = (warnings.clip(min=0).sum(axis=1) + .5) / (4 * seen + 3)
    return np.column_stack([np.sqrt(risk)*5, np.log(rate/prefix.mean(axis=1)),
                            prefix.std(axis=1)/rate]), rate


def predict(train, prefix, warnings):
    dt, obs, event, delay = train
    x, train_rate = features(dt, obs)
    q, rate = features(prefix, warnings)
    # Estimate conditional joint distribution in units of recent batch time.
    idx = NearestNeighbors(n_neighbors=400).fit(x).kneighbors(q, return_distance=False)
    y = event[idx]
    time = (delay / train_rate)[idx] * rate[:, None]
    # Each neighbour votes for every interval that would contain its first event.
    hist = np.zeros((len(q), 3, len(START) + 1), dtype=int)
    row = np.arange(len(q))[:, None]
    for side, change in [(-100, 1), (0, -1)]:
        col = np.searchsorted(START, time + side, side="right")
        np.add.at(hist, (row, y, col), change)
    votes = hist.cumsum(axis=2)[:, :, :-1]
    probs = np.column_stack([(y == e).sum(axis=1)+1 for e in range(3)]) / (y.shape[1]+3)
    marginal = probs.argmax(axis=1)
    conditional = votes[np.arange(len(q)), marginal]
    best = votes.reshape(len(q), -1).argmax(axis=1)
    return probs, {
        "ready-rate": (np.zeros(len(q), int), np.maximum(50, 6*rate-50)),
        "event-rate": (marginal, np.maximum(50, 6*rate-50)),
        "independent": (marginal, START[votes.sum(axis=1).argmax(axis=1)]),
        "event-first": (marginal, START[conditional.argmax(axis=1)]),
        "joint": (best // len(START), START[best % len(START)]),
    }


def main():
    train = tuple(np.concatenate(z) for z in zip(*[
        simulate(task, 8000, i+422) for i, task in enumerate(TRAIN)]))
    print("event = accuracy, bal = balanced accuracy, window = timing only, both = same job")
    for i, task in enumerate(TEST):
        dt, obs, y, delay = simulate(task, 4000, i+929)
        probs, models = predict(train, dt, obs)
        print(f"\n{task} n={len(y)} counts={np.bincount(y)} event log loss={log_loss(y,probs):.4f}")
        print("model          event    bal window   both (%)")
        hits = {}
        for name, (event, start) in models.items():
            ok = (event == y)
            inside = (delay >= start) & (delay < start+100)
            hits[name] = ok & inside
            print(f"{name:13} {100*ok.mean():6.2f} {100*balanced_accuracy_score(y,event):6.2f} "
                  f"{100*inside.mean():6.2f} {100*hits[name].mean():6.2f}")
        diff = hits["event-first"].astype(int) - hits["independent"]
        print("event-first vs independent, approximate paired 95% interval (pp)",
              np.round(100*(diff.mean() + np.array([-1, 1])*1.96*diff.std()/np.sqrt(len(y))), 2))


if __name__ == "__main__":
    main()
