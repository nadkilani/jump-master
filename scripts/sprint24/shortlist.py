"""Spend neural computation only when the cheaper tree leaves plausible rivals.

The calibration target here is the full predictor's choice, never action
authority. A shortlist can lose coverage under a change of workflow.
"""

import argparse
from dataclasses import dataclass
import json
from math import ceil, isfinite
from pathlib import Path

from .blend import Blend
from .shadow import Shadow, _features


def candidates(scores, margin):
    """None selects a fixed top two. Preserve first-index ties in the final rank."""
    if len(scores) != 4:
        raise ValueError("expected four scores")
    if margin is None:
        return sorted(sorted(range(4), key=scores.__getitem__, reverse=True)[:2])
    if not isfinite(margin) or not 0 <= margin <= 1:
        raise ValueError("invalid margin")
    best = max(scores)
    return [i for i in range(4) if best - scores[i] <= margin]


def cut(differences, coverage):
    """Finite-sample upper quantile on independent web groups only."""
    if not differences or not 0 < coverage < 1:
        raise ValueError("invalid calibration sample or coverage")
    k = ceil(coverage * (len(differences) + 1))
    return sorted(differences)[k - 1] if k <= len(differences) else 1.0


@dataclass(frozen=True)
class Shortlist:
    model: Blend
    margin: float | None

    def pick(self, prefixes):
        if len(prefixes) != 4:
            raise ValueError("expected four pending jobs")
        xs = [_features(p, self.model.tree.encoder) for p in prefixes]
        scores = [self.model.tree._predict(x) for x in xs]
        keep = candidates(scores, self.margin)
        if len(keep) == 1:
            return keep[0]
        return max(keep, key=lambda i: self.model.combine(prefixes[i], xs[i], scores[i]))


def forecasts(rows, model):
    """Compute the whole counterfactual once for scoring, outside the timer."""
    for i in range(0, len(rows), 4):
        ps = [p for p, _, _ in rows[i : i + 4]]
        tree = [model.tree.probability(p) for p in ps]
        full = [model.probability(p) for p in ps]
        yield tree, full, max(range(4), key=full.__getitem__)


def simulate(rows, model, boosted, direct, margins):
    import numpy as np

    from .slots import _eta
    from .uncertainty import useful

    if not rows or len(rows) % 8:
        raise ValueError("expected whole eight-job blocks")
    picks, calls = [], []
    for i, (tree, full, winner) in enumerate(forecasts(rows, model)):
        ps = [p for p, _, _ in rows[i * 4 : i * 4 + 4]]
        ranked = [
            min(range(4), key=lambda j: _eta(ps[j])),
            boosted.pick(ps),
            direct.pick(ps),
            max(range(4), key=tree.__getitem__),
            winner,
        ]
        work = []
        for margin in margins:
            keep = candidates(tree, margin)
            ranked.append(max(keep, key=full.__getitem__))
            work.append(len(keep) if len(keep) > 1 else 0)
        picks.append(ranked)
        calls.append(work)
    picks = np.array(picks)
    selected = picks + np.arange(len(picks))[:, None] * 4
    valid = useful(rows)
    failed = valid & np.array([e == "failed" for _, e, _ in rows])
    counts = np.stack((valid[selected], failed[selected], picks != picks[:, [2]]), axis=-1)
    return (valid.reshape(-1, 4).any(axis=1), counts), picks != picks[:, [4]], np.array(calls)


def report(blocks):
    import numpy as np

    from .reliability import paired_report

    names = ("eta", "boosted", "direct", "randomized", "blend", "two", "p95", "p99")
    matched, disagreements, calls = zip(*blocks)
    stats = paired_report(matched, names, references=names[:5])
    for i, name in enumerate(names):
        record = stats[name]
        record["missed_winners"] = int(np.concatenate(disagreements)[:, i].sum())
        if i >= 5:
            record["calls_per_group"] = float(np.concatenate(calls)[:, i - 5].mean())
    return stats


def experiment(root, model, first):
    from .adapt import batches, rebase
    from .calibrate import web_rows
    from .slots import _jobs

    boosted = Shadow.load((root / "portable/boosted.json").read_bytes())
    direct = Shadow.load((root / "portable/direct.json").read_bytes())
    data = web_rows(3000000 + first)
    diffs = [max(tree) - tree[best] for tree, _, best in forecasts(data, model)]
    margins = (None, cut(diffs, 0.95), cut(diffs, 0.99))
    print(json.dumps(dict(first=first, margins=margins)), flush=True)
    original, late = [], []
    for i in range(first, first + 10):
        rows = list(_jobs(i, 2000))
        original.append(simulate(rows, model, boosted, direct, margins))
        late.append(simulate(rebase(rows), model, boosted, direct, margins))
    for key, blocks in (("original", original), ("late", late)):
        print(json.dumps({key: report(blocks)}), flush=True)
    for key in ("stable", "variable", "replication"):
        blocks = [simulate(rows, model, boosted, direct, margins) for rows in batches(root, key)]
        print(json.dumps({key: report(blocks)}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("model", type=Path)
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument("--first", type=int)
    command.add_argument("--time", type=Path)
    args = parser.parse_args()
    model = Blend.load(args.model.read_bytes())
    if args.time:
        from .latency import time_groups

        margins = json.loads(args.time.read_text().splitlines()[0])["margins"]
        base = Shadow.load((args.root / "portable/boosted.json").read_bytes())
        models = dict(boosted=base, randomized=model.tree, blend=model)
        models.update({name: Shortlist(model, m) for name, m in zip(("two", "p95", "p99"), margins, strict=True)})
        print(json.dumps(time_groups(args.root / "portable", models)))
    else:
        if not 2040 <= args.first <= 96999989:
            parser.error("use fresh development seeds")
        experiment(args.root, model, args.first)
