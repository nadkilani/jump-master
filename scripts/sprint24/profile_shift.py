"""Break correlations between progress displays and workflow dynamics in training only."""

import argparse
from collections import Counter
import json
from pathlib import Path
from random import Random

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits

from .adapt import batches
from .distill import ROBUST, calibration, export, homogeneous
from .failure_rank import train as fit_conditional
from .reliability import paired_report
from .shadow import FailureRank
from .slots import OFFICE, WEB, _eta, _jobs, _model, sim
from .uncertainty import matrix, perturb, useful
from .window import training_rows

APPS = WEB + OFFICE + ("media",)
NAMES = ("eta", "boosted", "direct", "weighted", "blind_cues", "randomized", "randomized_blind")
EXTRA = ("specialists", "marked")
# Current warning, current retries, fraction of warnings in the last eight.
CUES = [4, 5, 13]


def app_order(seed, groups):
    """Replay the shuffle for attribution only, never as an input to a policy."""
    order = Random(f"slots/{seed}")
    apps = list(APPS)
    for _ in range(groups // 2):
        order.shuffle(apps)
        yield from apps


def attribution(root):
    """Decompose the earlier net hit changes by the selected job, including exchanges."""
    rank = FailureRank.load((root / "rank/rank.json").read_bytes())
    result = {app: Counter() for app in APPS}
    switches = 0
    for seed in range(1912, 1922):
        rows = list(_jobs(seed, 2000))
        tags = list(app_order(seed, 2000))
        targets = useful(rows)
        for i in range(0, len(rows), 4):
            prefixes = [r[0] for r in rows[i : i + 4]]
            a, b = i + rank.useful.pick(prefixes), i + rank.pick(prefixes)
            switches += a != b
            for name, j in (("direct", a), ("weighted", b)):
                if targets[j]:
                    result[tags[j]][name + "_" + rows[j][1]] += 1
    return {"switches": switches, "credited_jobs": result}


def profiles(seed):
    """Draw one profile per job. A rejected cut cannot change that profile."""
    rng = Random(f"workflow/{seed}")
    web = [sim._JOBS[app] for app in WEB]
    columns = tuple(zip(*web))
    while True:
        yield sim._Job(*(rng.choice(values) for values in columns))


def randomized_rows(per_app, seed):
    jobs = profiles(seed)
    events = Random(f"events/{seed}")
    masks = Random(seed + 1)
    data = []
    for _ in range(len(WEB) * per_app):
        job = next(jobs)
        row = None
        while row is None:
            row = sim._attempt(job, events, events.randint(1, 26))
        prefix, event, delay = row
        mode = masks.choice(("clean", "clean", "missing", "stale"))
        data.append((perturb(prefix, masks, mode), event, delay))
    return data


def without_cues(x):
    clean = x.copy()
    clean[:, CUES] = 0
    return clean


def mark(x, known):
    """Represent missing status separately from observing no warning and no retries."""
    features = x.copy()
    features[np.ix_(~known, CUES)] = -1
    return features


def train_pair(rows, seed, *, status=False):
    order = np.random.default_rng(seed).permutation(len(rows))
    x, y = matrix(rows, ROBUST)[order], useful(rows)[order]

    def fit(features):
        return HistGradientBoostingClassifier(max_leaf_nodes=15, random_state=42).fit(features, y)

    models = fit(x), fit(without_cues(x))
    if status:
        known = np.random.default_rng(seed + 1).random(len(rows)) >= 0.5
        models += (fit(mark(x, known)),)
    return models


def degraded(rows, mode):
    """Change sensors only. Keep shuffled observations inside each bootstrap block."""
    if not rows or len(rows) % 8 or mode not in ("silent", "unrelated", "coarse"):
        raise ValueError("expected a known shift and whole blocks")
    for i, (prefix, event, delay) in enumerate(rows):
        donor = rows[i ^ 4][0]
        readings = []
        for age, (t, p, busy, warning, retries, noise) in enumerate(reversed(prefix)):
            if mode == "silent":
                warning, retries = False, 0
            elif mode == "unrelated":
                warning, retries = donor[-min(age + 1, len(donor))][3:5]
            elif p >= 0:
                p = int(p * 10) / 10
            readings.append((t, p, busy, warning, retries, noise))
        yield tuple(reversed(readings)), event, delay


def partial(rows, seed):
    """Per group two job-bound channels, two from a different job, assigned before scoring."""
    known = np.zeros(len(rows), dtype=bool)
    rng = Random(f"scope/{seed}")
    for i in range(0, len(rows), 4):
        known[rng.sample(range(i, i + 4), 2)] = True
    return [r if k else other for r, other, k in zip(rows, degraded(rows, "unrelated"), known, strict=True)], known


def evaluate(rows, models, known=None):
    boosted, direct, conditional, blind, randomized, random_blind = models[:6]
    x = matrix(rows, ROBUST)
    censored = without_cues(x)
    p = direct.predict_proba(x)[:, 1]
    values = np.column_stack(
        (
            [-_eta(prefix) for prefix, _, _ in rows],
            boosted.predict_proba(matrix(rows, "base"))[:, 1],
            p,
            p * (1 + 0.5 * conditional.predict_proba(x)[:, 1]),
            blind.predict_proba(censored)[:, 1],
            randomized.predict_proba(x)[:, 1],
            random_blind.predict_proba(censored)[:, 1],
        )
    )
    if known is not None:
        routed = np.where(known, values[:, 5], values[:, 6])
        marked = models[6].predict_proba(mark(x, known))[:, 1]
        values = np.column_stack([values, routed, marked])
    indices = values.reshape(-1, 4, values.shape[1]).argmax(axis=1)
    selected = indices + np.arange(len(indices))[:, None] * 4
    y = useful(rows)
    failures = y & np.array([e == "failed" for _, e, _ in rows])
    matched = np.stack([y[selected], failures[selected], indices != indices[:, [2]]], axis=-1)
    return (y.reshape(-1, 4).any(axis=1), matched), y, values


def report(blocks, names=NAMES):
    matched, labels, values = zip(*blocks)
    result = paired_report(matched, names, references=names)
    for name, p in zip(names, np.concatenate(values).T, strict=True):
        if name not in ("eta", "weighted"):
            result[name]["all_jobs"] = calibration(np.concatenate(labels), p)
    return result


def experiment(root, first, status_seed=None):
    seed = 201
    direct, blind = train_pair(training_rows(32000, seed), seed)
    if export(direct, ROBUST) != (root / "portable/direct.json").read_bytes():
        raise ValueError("different direct fit")
    conditional, _ = fit_conditional()
    study = status_seed is not None
    if study:
        seed = status_seed
    models = (_model(), direct, conditional, blind) + train_pair(randomized_rows(32000, seed), seed, status=study)
    print(json.dumps({"trees": [model.n_iter_ for model in models], "random_seed": seed}), flush=True)
    modes = ("clean", "partial", "misbound") if study else ("clean", "silent", "unrelated", "coarse")
    names = NAMES + EXTRA if study else NAMES
    blocks = {mode: [] for mode in modes}
    for i in range(first, first + 10):
        jobs = list(_jobs(i, 2000))
        for mode, samples in blocks.items():
            known = np.ones(len(jobs), dtype=bool) if study else None
            if mode == "partial":
                rows, known = partial(jobs, i)
            elif mode == "misbound":
                # The adapter falsely claims that both unrelated streams belong to the target.
                rows = partial(jobs, i)[0]
            else:
                rows = jobs if mode == "clean" else list(degraded(jobs, mode))
            block = evaluate(rows, models, known)
            if mode in ("silent", "unrelated"):
                np.testing.assert_array_equal(block[2][:, [4, 6]], blocks["clean"][-1][2][:, [4, 6]])
            samples.append(block)
    for mode, samples in blocks.items():
        print(json.dumps({mode: report(samples, names)}), flush=True)
    if study:
        for app in (*OFFICE, "media"):
            rows = homogeneous(app, first)
            result = evaluate(rows, models, np.ones(len(rows), dtype=bool))
            print(json.dumps({app: report([result], names)}), flush=True)
        for key in ("stable", "variable", "replication"):
            checks = [evaluate(rows, models, np.zeros(len(rows), dtype=bool)) for rows in batches(root, key)]
            print(json.dumps({key: report(checks, names)}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--first", type=int)
    action.add_argument("--attribute", action="store_true")
    parser.add_argument("--status-seed", type=int, choices=(206, 207, 208))
    args = parser.parse_args()
    if args.status_seed and args.first != 1958 + (args.status_seed - 206) * 10:
        parser.error("use the fresh block reserved for this fit")
    with threadpool_limits(limits=1):
        if args.attribute:
            print(json.dumps(attribution(args.root)))
        elif 1948 <= args.first <= 99999990:
            experiment(args.root, args.first, args.status_seed)
        else:
            parser.error("use ten fresh development seeds")
