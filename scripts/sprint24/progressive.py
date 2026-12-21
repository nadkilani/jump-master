"""Reallocate one fixed tree budget among four pending watches."""

import argparse
from dataclasses import dataclass, replace
import json
from pathlib import Path
from random import Random

from .shadow import Shadow, _features
from .shortlist import candidates, cut

PILOT = 14
BUDGET = 4 * 57
NAMES = ("eta", "boosted", "direct", "pilot", "uniform", "two", "adaptive")


def allocate(scores, margin):
    keep = candidates(scores, margin)
    depth = PILOT if len(keep) == 1 else PILOT + (BUDGET - 4 * PILOT) // len(keep)
    return keep, depth


@dataclass(frozen=True)
class Race:
    model: Shadow
    margin: float | None

    def __post_init__(self):
        if len(self.model.trees) != 100:
            raise ValueError("expected the full 100-tree model")

    def pick(self, prefixes):
        if len(prefixes) != 4:
            raise ValueError("expected four pending jobs")
        model = self.model
        xs = [_features(p, model.encoder) for p in prefixes]
        head = model.trees[:PILOT]
        initial = [model._accumulate(x, head, model.bias) for x in xs]
        keep, depth = allocate(list(map(model._sigmoid, initial)), self.margin)
        if len(keep) == 1:
            return keep[0]
        tail = model.trees[PILOT:depth]
        return max(keep, key=lambda i: model._sigmoid(model._accumulate(xs[i], tail, initial[i])))


def fit_margin(model, seed):
    from .window import training_rows

    pilot = replace(model, trees=model.trees[:PILOT])
    rows = training_rows(4000, seed)
    Random(seed).shuffle(rows)
    gaps = []
    for i in range(0, len(rows), 4):
        ps = [p for p, _, _ in rows[i : i + 4]]
        scores = [pilot.probability(p) for p in ps]
        gaps.append(max(scores) - scores[model.pick(ps)])
    return cut(gaps, 0.95)


def compare(rows, boosted, model, margin):
    import numpy as np

    from .slots import _eta
    from .uncertainty import useful

    if not rows or len(rows) % 8:
        raise ValueError("expected paired groups")
    picks, widths = [], []
    for i in range(0, len(rows), 4):
        ps = [p for p, _, _ in rows[i : i + 4]]
        xs = [_features(p, model.encoder) for p in ps]
        # Score all counterfactual depths once. The timed reader only
        # evaluates the retained jobs after the first 14 trees.
        stages = {}
        previous, values = 0, [model.bias] * 4
        for depth in (PILOT, 57, 71, 100):
            chunk = model.trees[previous:depth]
            values = [model._accumulate(x, chunk, v) for x, v in zip(xs, values, strict=True)]
            stages[depth] = list(map(model._sigmoid, values))
            previous = depth
        pilot = stages[PILOT]
        chosen = [min(range(4), key=lambda j: _eta(ps[j])), boosted.pick(ps)]
        chosen.extend(max(range(4), key=stages[d].__getitem__) for d in (100, PILOT, 57))
        for rule in (None, margin):
            keep, depth = allocate(pilot, rule)
            chosen.append(max(keep, key=stages[depth].__getitem__))
        widths.append(len(keep))
        picks.append(chosen)
    picks = np.array(picks)
    selected = picks + np.arange(len(picks))[:, None] * 4
    valid = useful(rows)
    failed = valid & np.array([e == "failed" for _, e, _ in rows])
    counts = np.stack((valid[selected], failed[selected], picks != picks[:, [2]]), axis=-1)
    return (valid.reshape(-1, 4).any(axis=1), counts), np.bincount(widths, minlength=5)[1:]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--first", type=int)
    mode.add_argument("--time", type=Path)
    parser.add_argument("--train-seed", type=int)
    args = parser.parse_args()
    folder = args.root / "portable"
    boosted, model = (Shadow.load((folder / f"{k}.json").read_bytes()) for k in NAMES[1:3])
    if len(boosted.trees) * 4 != BUDGET or len(model.trees) != 100:
        parser.error("unexpected controls")
    if args.time:
        from .latency import time_groups

        margin = json.loads(args.time.read_text().splitlines()[0])["margin"]
        models = dict(
            boosted=boosted,
            direct=model,
            pilot=replace(model, trees=model.trees[:PILOT]),
            uniform=replace(model, trees=model.trees[:57]),
            two=Race(model, None),
            adaptive=Race(model, margin),
        )
        print(json.dumps(time_groups(folder, models)))
        return
    if not (2432 <= args.first <= 99999990 and 250 <= (args.train_seed or 0) < 1000000):
        parser.error("use fresh development seeds")
    from .reliability import paired_report
    from .slots import _jobs

    margin = fit_margin(model, args.train_seed)
    print(json.dumps(dict(margin=margin)), flush=True)
    results, widths = zip(
        *(compare(list(_jobs(i, 2000)), boosted, model, margin) for i in range(args.first, args.first + 10))
    )
    print(json.dumps(dict(widths=sum(widths).tolist(), **paired_report(results, NAMES, references=NAMES))))


if __name__ == "__main__":
    main()
