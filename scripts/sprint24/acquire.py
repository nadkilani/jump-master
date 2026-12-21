"""Learn whether to wait for one new observation before spending the single slot."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
from random import Random

import numpy as np
from sklearn.tree import DecisionTreeRegressor
from threadpoolctl import threadpool_limits

from . import cadence, lead, refresh
from .backoff import Table
from .reliability import paired_report
from .shadow import Shadow
from .slots import _eta, _jobs
from .window import training_rows

LAGS = (0, 25, 50, 100)


def visible(prefixes):
    """No model calls, source tags, outcomes, read duration or new measurements."""
    if len(prefixes) != 4:
        raise ValueError("expected four watches")
    if not all(prefixes):
        return None  # No complete group yet. Need the new measurement.
    rows = []
    for p in prefixes:
        recent = p[-8:]
        now, progress, busy, warning, retries, _ = recent[-1]
        rows.append(
            (
                min(4000, _eta(recent)),
                progress,
                now - recent[0][0],
                sum(r[1] >= 0 for r in recent),
                int(busy),
                int(warning or retries > 0),
            )
        )
    rows.sort()
    first, second = rows[:2]
    return (*first, second[0] - first[0], max(r[1] for r in rows), sum(r[5] for r in rows))


@dataclass(frozen=True)
class Example:
    inputs: tuple | None
    previous: int
    latest: int
    # Delay from the new reading's return to independent verification.
    outcomes: tuple
    read_ms: float

    def credit(self, use, lag):
        if not use and self.inputs is None:
            raise ValueError("no previous group")
        event, delay = self.outcomes[self.latest if use else self.previous]
        hit = event in ("ready", "failed") and lead.credit(delay, self.read_ms, lag if use else None)[0]
        return int(hit), int(hit and event == "failed")


def example(model, previous, latest, outcomes, read_ms):
    x = visible(previous)
    # Compute both potential choices for offline training and evaluation only.
    # The tree sees only x and the configured delay.
    return Example(x, model.pick(previous) if x is not None else -1, model.pick(latest), outcomes, read_ms)


def fit(examples):
    x, y = [], []
    for row in examples:
        if row.inputs is None:
            continue
        base = row.credit(False, 0)[0]
        for lag in LAGS:
            x.append((*row.inputs, lag))
            y.append(row.credit(True, lag)[0] - base)
    if not x:
        raise ValueError("no paired training examples")
    # Waiting can only lose value as delivery gets slower, holding evidence fixed.
    return DecisionTreeRegressor(
        max_leaf_nodes=16, min_samples_leaf=0.02, monotonic_cst=[0] * (len(x[0]) - 1) + [-1], random_state=0
    ).fit(x, y)


def request(tree, inputs, lag):
    available = [(*x, lag) for x in inputs if x is not None]
    decisions = iter(tree.predict(available) > 0 if available else ())
    return np.array([True if x is None else next(decisions) for x in inputs])


def evaluate(rows, tree, lag, cluster):
    # Match whole waves, or adjacent pairs of simulated groups. Keep the
    # initially unobservable groups in every arm and charge for the read.
    if not rows or cluster not in (1, 2) or len(rows) % cluster:
        raise ValueError("expected full clusters")
    forced = np.array([r.inputs is None for r in rows])
    learned = request(tree, [r.inputs for r in rows], lag)
    always = np.ones_like(forced)
    draws = np.random.default_rng(621).integers(len(rows) // cluster, size=(2000, len(rows) // cluster), dtype=np.int32)
    result = {"groups": len(rows)}
    samples = {}
    for name, decisions in (("previous", forced), ("latest", always), ("learned", learned)):
        values = np.array([r.credit(use, lag) for r, use in zip(rows, decisions, strict=True)])
        hits, failed = values.sum(axis=0).tolist()
        blocks = values.reshape(-1, cluster, 2).sum(axis=1, dtype=np.int8)
        samples[name] = blocks[draws].sum(axis=1)
        result[name] = dict(hits=hits, failed=failed, reads=int(decisions.sum()))
    for base in ("previous", "latest"):
        diff = samples["learned"] - samples[base]
        result[f"delta_vs_{base}"] = np.quantile(diff, [0.025, 0.975], axis=0).round(2).tolist()
    return result


def transfers(root, folder, model):
    def collect(wave):
        pairs = list(refresh.pair(wave))
        if pairs:
            previous, latest = zip(*pairs, strict=True)
            yield example(
                model,
                [r[0] for r in previous],
                [r[0] for r in latest],
                tuple(r[1:3] for r in previous),
                wave["read_us"] / 1000,
            )

    _, rows = cadence.load(root, first=lead.FIRST[folder], folder=folder, transform=collect)
    if not rows:
        raise ValueError("no eligible waves")
    return rows


def measured(root):
    model = Table.load((root / "backoff/247/byte.json").read_bytes())
    tree = fit(transfers(root, "refresh", model))
    for folder in ("drop", "recover"):
        waves = transfers(root, folder, model)
        for lag in LAGS:
            print(json.dumps(dict(folder=folder, lag=lag, **evaluate(waves, tree, lag, 1))), flush=True)


def simulated(jobs, model):
    for group in zip(*[iter(jobs)] * 4, strict=True):
        latest = [prefix[-8:] for prefix, _, _ in group]
        yield example(model, [p[:-1] for p in latest], latest, tuple((e, d) for _, e, d in group), 0)


def synthetic(root, seed, first):
    from .temporal import assess

    boosted, direct = (Shadow.load((root / f"portable/{n}.json").read_bytes()) for n in ("boosted", "direct"))
    train = training_rows(8000, seed)
    Random(f"acquire/{seed}").shuffle(train)
    tree = fit(simulated(train, boosted))
    names = ("eta", "boosted", "direct", "previous", "learned")
    blocks, rows = [], []
    for i in range(first, first + 10):
        jobs = list(_jobs(i, 2000))
        batch = list(simulated(jobs, boosted))
        learned = request(tree, [r.inputs for r in batch], 0)
        scores = np.asarray([[-_eta(p), boosted.probability(p), direct.probability(p)] for p, _, _ in jobs])
        extra = []
        for use, row in zip(learned, batch, strict=True):
            previous = row.latest if row.inputs is None else row.previous
            extra.extend((int(j == previous), int(j == (row.latest if use else previous))) for j in range(4))
        blocks.append(assess(jobs, np.column_stack((scores, extra)))[0])
        rows.extend(batch)
    print(json.dumps({"primary": paired_report(blocks, names, references=names)}), flush=True)
    for lag in (0, 50):
        print(json.dumps(dict(lag=lag, **evaluate(rows, tree, lag, 2))), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--train-seed", type=int)
    parser.add_argument("--first", type=int)
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        if args.train_seed is None and args.first is None:
            measured(args.root)
        elif (
            args.train_seed is None
            or args.first is None
            or not 266 <= args.train_seed < 1000000
            or not 2609 <= args.first <= 99999990
        ):
            parser.error("expected fresh training and development seeds")
        else:
            synthetic(args.root, args.train_seed, args.first)
