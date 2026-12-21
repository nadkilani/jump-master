"""Let measured transfers compete against visual watches for the same slot."""

import argparse
import json
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression

from . import cadence, refresh, source_mix
from .backoff import Table, key
from .distill import calibration
from .reliability import paired_report
from .shadow import Shadow
from .shock import START
from .slots import _eta
from .uncertainty import useful

PARENTS = ("eta", "boosted", "mixed")
NAMES = ("eta", "boosted", "direct", "mixed", "routed", "calibrated", "byte", "prior", "local_mixed", "local_byte")


class ByteETA:
    def __init__(self, table):
        self.table = table

    def probability(self, prefix):
        return self.table.lookup(key(prefix)[:1])


def fit(root, mixed, byte):
    # The older independent readers saw the stable and variable links.
    # Learn a separate mapping on the periodic cadence cohort only.
    _, old = cadence.load(root)
    valid = useful(r[:3] for r in old)
    prior, local = [], []
    for model in (mixed, byte):
        prior.append(source_mix.calibrate(root, model)[0])
        x = source_mix.logits([model.probability(p) for p, *_ in old])
        local.append(LogisticRegression().fit(x, valid))
    return (*prior, *local)


def scores(prefixes, sensor, boosted, direct, mixed, byte, mappings):
    base = np.array([direct.probability(p) for p in prefixes])
    pooled = np.array([mixed.probability(p) for p in prefixes])
    readings = [byte.probability(p) for p, trusted in zip(prefixes, sensor, strict=True) if trusted]

    def route(values, mapping=None):
        proposed = base.copy()
        if mapping is not None:
            values = mapping.predict_proba(source_mix.logits(values))[:, 1]
        proposed[sensor] = values
        return proposed

    return np.column_stack(
        (
            [-_eta(p) for p in prefixes],
            [boosted.probability(p) for p in prefixes],
            base,
            pooled,
            route(pooled[sensor]),
            route(pooled[sensor], mappings[0]),
            route(readings),
            route(readings, mappings[1]),
            route(pooled[sensor], mappings[2]),
            route(readings, mappings[3]),
        )
    )


def within_sensor(values, sensor):
    groups = sensor.reshape(-1, 4)
    if values.shape != (len(sensor), len(NAMES)) or not np.all(groups.sum(1) == 2):
        raise ValueError("expected two pending jobs per source")
    restricted = []
    for name in PARENTS:
        winner = values[:, NAMES.index(name)].reshape(-1, 4).argmax(1)
        preferred = groups[np.arange(len(winner)), winner]
        allowed = sensor == preferred.repeat(4)
        restricted.append(np.where(allowed, values[:, NAMES.index("byte")], -np.inf))
    return np.column_stack([values, *restricted])


def compare(pairs, seed, models):
    # One simulated eight-profile draw spans two adjacent waves. Drop
    # only the unmatched final wave, before inspecting outcomes.
    if len(pairs) < 8 or len(pairs) % 4:
        raise ValueError("expected complete waves")
    retained = pairs[: len(pairs) // 8 * 8]
    if any(a[1:3] != b[1:3] for a, b in retained):
        raise ValueError("paired views must share outcomes and delays")
    views = []
    for transfers in zip(*retained, strict=True):
        sensor, rows = zip(*source_mix.interleave([r[:3] for r in transfers], seed))
        sensor = np.array(sensor)
        views.append(scores([p for p, _, _ in rows], sensor, *models))
    # Control the source choice exactly on each decision. Only choose
    # between the two jobs on the sensor the parent already preferred.
    labels = NAMES + tuple(f"within_{n}" for n in PARENTS)
    matrix = np.column_stack([within_sensor(v, sensor) for v in views])
    names = labels + tuple("fresh_" + n for n in labels)
    chosen = matrix.reshape(-1, 4, len(names)).argmax(1) + np.arange(len(rows) // 4)[:, None] * 4
    y = useful(rows)
    failed = y & np.array([e == "failed" for _, e, _ in rows])
    possible = y.reshape(-1, 4).any(1)
    counts = np.stack([y[chosen], failed[chosen], chosen != chosen[:, [2]]], axis=-1)
    report = paired_report([(possible, counts)], names, references=names, cluster=4)
    report["unpaired_waves"] = (len(pairs) - len(retained)) // 4
    for label, mask in (("byte", sensor), ("visual", ~sensor)):
        report[label + "_offers"] = dict(
            useful=int((mask & y).reshape(-1, 4).any(1).sum()),
            failed=int((mask & failed).reshape(-1, 4).any(1).sum()),
        )
    for i, name in enumerate(names):
        idx = chosen[:, i]
        for label, mask in (("byte", sensor), ("visual", ~sensor)):
            selected = idx[mask[idx]]
            report[name][label] = dict(
                picks=len(selected), hits=int(y[selected].sum()), failed_hits=int(failed[selected].sum())
            )
        if 0 < i % len(labels) < len(NAMES):
            report[name]["byte_scores"] = calibration(y[sensor], matrix[sensor, i])
            report[name]["selected"] = calibration(y[idx], matrix[idx, i])
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--seed", type=int, required=True)
    cohorts = {"refresh": refresh.FIRST, **START}
    parser.add_argument("--cohort", choices=cohorts, default="refresh")
    args = parser.parse_args()
    if not 2462 <= args.seed < 100000000:
        parser.error("use a fresh development seed")
    root = args.root
    boosted, direct = (Shadow.load((root / "portable" / f"{k}.json").read_bytes()) for k in NAMES[1:3])
    mixed = Shadow.load((root / "replication/mixed.json").read_bytes())
    byte = ByteETA(Table.load((root / "backoff/247/byte.json").read_bytes()))
    mappings = fit(root, mixed, byte)
    print(json.dumps([[m.coef_.item(), m.intercept_.item()] for m in mappings]))
    _, pairs = cadence.load(root, first=cohorts[args.cohort], folder=args.cohort, transform=refresh.pair)
    print(json.dumps(compare(pairs, args.seed, (boosted, direct, mixed, byte, mappings))))


if __name__ == "__main__":
    main()
