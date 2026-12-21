"""Measure transfer when one busy status feed is broadcast to an entire group."""

import argparse
import json
from pathlib import Path

from .budget import evaluate
from .distill import homogeneous
from .shadow import Shadow
from .slots import OFFICE
from .status import NAMES, overlay
from .temporal import report


def broadcast(rows):
    """Use the noisiest status feed in the other group of a matched block."""
    if not rows or len(rows) % 8:
        raise ValueError("expected paired groups")

    def activity(prefix):
        return sum(warn for _, _, _, warn, *_ in prefix[-8:]), prefix[-1][4]

    for start in range(0, len(rows), 4):
        other = start ^ 4
        source = max((p for p, _, _ in rows[other : other + 4]), key=activity)
        for prefix, event, delay in rows[start : start + 4]:
            yield overlay(prefix, source), event, delay


def study(root, folder, seed):
    models = {}
    for name in NAMES[1:]:
        path = root / "portable" if name in NAMES[1:3] else folder
        models[name] = Shadow.load((path / f"{name}.json").read_bytes())

    for app in (*OFFICE, "media"):
        rows = homogeneous(app, seed)
        plain = evaluate(rows, models)
        noisy = evaluate(list(broadcast(rows)), models)
        if not (plain[2][:, NAMES.index("blind")] == noisy[2][:, NAMES.index("blind")]).all():
            raise ValueError("status information reached the blind model")
        print(
            json.dumps(dict(app=app, clean=report([plain], NAMES, NAMES), broadcast=report([noisy], NAMES, NAMES))),
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    if not 2528 <= args.seed < 100000000:
        parser.error("expected a fresh development seed")
    study(args.root, args.folder, args.seed)
