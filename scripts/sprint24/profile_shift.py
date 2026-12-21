"""Break correlations between progress displays and workflow dynamics in training only."""

import argparse
from collections import Counter
import json
from pathlib import Path
from random import Random

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits

from .distill import ROBUST, calibration, export
from .failure_rank import train as fit_conditional
from .reliability import paired_report
from .shadow import FailureRank
from .slots import OFFICE, WEB, _eta, _jobs, _model, sim
from .uncertainty import matrix, perturb, useful
from .window import training_rows

APPS = WEB + OFFICE + ("media",)
NAMES = ("eta", "boosted", "direct", "weighted", "blind_cues", "randomized", "randomized_blind")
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


def train_pair(rows, seed):
    order = np.random.default_rng(seed).permutation(len(rows))
    x, y = matrix(rows, ROBUST)[order], useful(rows)[order]

    def fit(features):
        return HistGradientBoostingClassifier(max_leaf_nodes=15, random_state=42).fit(features, y)

    return fit(x), fit(without_cues(x))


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


def evaluate(rows, models):
    boosted, direct, conditional, blind, randomized, random_blind = models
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
    indices = values.reshape(-1, 4, len(NAMES)).argmax(axis=1)
    selected = indices + np.arange(len(indices))[:, None] * 4
    y = useful(rows)
    failures = y & np.array([e == "failed" for _, e, _ in rows])
    matched = np.stack([y[selected], failures[selected], indices != indices[:, [2]]], axis=-1)
    return (y.reshape(-1, 4).any(axis=1), matched), y, values


def report(blocks):
    matched, labels, values = zip(*blocks)
    result = paired_report(matched, NAMES, references=NAMES[:5])
    for name, p in zip(NAMES, np.concatenate(values).T, strict=True):
        if name not in ("eta", "weighted"):
            result[name]["all_jobs"] = calibration(np.concatenate(labels), p)
    return result


def experiment(root, first):
    seed = 201
    direct, blind = train_pair(training_rows(32000, seed), seed)
    if export(direct, ROBUST) != (root / "portable/direct.json").read_bytes():
        raise ValueError("different direct fit")
    conditional, _ = fit_conditional()
    randomized, random_blind = train_pair(randomized_rows(32000, seed), seed)
    models = _model(), direct, conditional, blind, randomized, random_blind
    print(json.dumps({"trees": [model.n_iter_ for model in models]}), flush=True)
    blocks = {mode: [] for mode in ("clean", "silent", "unrelated", "coarse")}
    for i in range(first, first + 10):
        jobs = list(_jobs(i, 2000))
        for mode, samples in blocks.items():
            rows = jobs if mode == "clean" else list(degraded(jobs, mode))
            block = evaluate(rows, models)
            if mode in ("silent", "unrelated"):
                np.testing.assert_array_equal(block[2][:, [4, 6]], blocks["clean"][-1][2][:, [4, 6]])
            samples.append(block)
    for mode, samples in blocks.items():
        print(json.dumps({mode: report(samples)}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--first", type=int)
    action.add_argument("--attribute", action="store_true")
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        if args.attribute:
            print(json.dumps(attribution(args.root)))
        elif 1948 <= args.first <= 99999990:
            experiment(args.root, args.first)
        else:
            parser.error("use ten fresh development seeds")
