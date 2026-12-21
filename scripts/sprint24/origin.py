"""Ablate uncertainty in watch start time at the incumbent inference budget."""

import json
from random import Random

from .budget import run_study, train
from .shadow import Shadow

NAMES = ("eta", "boosted", "direct", "hard", "reset", "partial", "omit")


def shifted(rows, seed, partial):
    """Keep all relative times and readings. Only the observer's time zero moves."""
    rng = Random(f"start/{seed}")
    for prefix, event, delay in rows:
        recent = prefix[-8:]
        first = recent[0][0]
        offset = rng.randint(0, first) if partial else first * rng.randrange(2)
        yield [(t - offset, *signals) for t, *signals in recent], event, delay


def fit(_root, out, seed, models):
    from .uncertainty import useful
    from .window import training_rows

    rows = training_rows(32000, seed)
    out.mkdir(exist_ok=True, parents=True)
    splits = {}
    for name in NAMES[3:]:
        data = list(shifted(rows, seed, name == "partial")) if name in ("reset", "partial") else rows
        payload = train(data, len(models["boosted"].trees), seed, targets=useful(rows), omit_start=name == "omit")
        model = Shadow.load(payload)
        splits[name] = sum(node[0] == 0 for tree in model.trees for node in tree)
        if name == "omit" and splits[name]:
            raise ValueError("omitted clock entered a tree")
        (out / f"{name}.json").write_bytes(payload)
    print(json.dumps(dict(seed=seed, start_splits=splits)), flush=True)


if __name__ == "__main__":
    run_study(__doc__, NAMES, 244, 2366, fit)
