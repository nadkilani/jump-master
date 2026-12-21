"""Where do failure preparations go when a watch starts late?"""

import argparse
from collections import Counter
import json
from pathlib import Path
from random import Random

import numpy as np

from .adapt import rebase
from .budget import evaluate
from .late import NAMES as CLOCK
from .partial import NAMES as PARTIAL
from .profile_shift import app_order, degraded
from .shadow import Shadow
from .slots import _jobs
from .temporal import report


def join(rows, seed):
    """Discard readings before a random lookback. Use the first delivered sample as zero."""
    rng = Random(f"join-time/{seed}")
    for prefix, event, delay in rows:
        start = prefix[-1][0] - rng.randint(80, 640)
        observed = [r for r in prefix[-8:] if r[0] >= start]
        origin = observed[0][0]
        yield [(t - origin, *fields) for t, *fields in observed], event, delay


def credit(rows, truth, scores, tags):
    """Only the evaluation side sees source names and verified outcomes."""
    if len(tags) != len(rows) or len(rows) % 8 or len(rows) != len(truth) or len(rows) != len(scores):
        raise ValueError("expected complete tagged pairs of groups")
    indices = scores.reshape(-1, 4, scores.shape[1]).argmax(axis=1) + np.arange(len(rows) // 4)[:, None] * 4
    totals = [Counter() for _ in range(scores.shape[1])]
    for group in indices:
        for result, i in zip(totals, group, strict=True):
            if truth[i]:
                result[f"{tags[i]}_{rows[i][1]}"] += 1
    return totals


def replay(models, first, count, view):
    names = ("eta", *models)
    by_app = {n: Counter() for n in names}
    samples = []
    for seed in range(first, first + count):
        jobs = list(_jobs(seed, 2000))
        if view == "late":
            rows = rebase(jobs)
        else:
            rows = list(join(jobs, seed))
            if view == "collision":
                rows = list(degraded(rows, "unrelated"))
        sample = evaluate(rows, models)
        samples.append(sample)
        tags = list(app_order(seed, 2000))
        for name, counts in zip(names, credit(rows, sample[1], sample[2], tags), strict=True):
            by_app[name].update(counts)
    result = report(samples, names, names)
    for name in names:
        if sum(by_app[name].values()) != result[name]["hits"]:
            raise ValueError("credit mismatch")
        result[name]["by_app"] = by_app[name]
    return result


def audit(root, seed):
    old = seed in range(257, 260)
    if old:
        study, names = "status", ("boosted", "direct", "drop")
    elif seed in range(260, 263):
        study, names, first = "late", CLOCK[1:], 2561 + 3 * (seed - 260)
    elif seed in range(263, 266):
        study, names, first = "partial", PARTIAL[1:], 2600 + 3 * (seed - 263)
    else:
        raise ValueError("expected a status, clock or partial history fit")
    folder = root / study / str(seed)
    models = {}
    for name in names:
        directory = root / "portable" if name in ("boosted", "direct") else folder
        models[name] = Shadow.load((directory / f"{name}.json").read_bytes())
    if old:
        result = replay(models, 2498 + 10 * (seed - 257), 10, "late")
        previous = json.loads(folder.with_suffix(".jsonl").read_text().splitlines()[1])["late"]
        for name in ("eta", *models):
            for k in ("hits", "failed_hits"):
                if result[name][k] != previous[name][k]:
                    raise ValueError("previous totals changed")
        print(json.dumps({"late": result}))
    else:
        for view in ("join", "collision"):
            print(json.dumps({view: replay(models, first, 3, view)}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--train-seed", type=int, required=True)
    args = parser.parse_args()
    audit(args.root, args.train_seed)
