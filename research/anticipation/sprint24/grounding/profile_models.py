"""Warm model latency from in-memory JPEG through 12 class proposals, shuffled within image."""

from pathlib import Path
import json
import random
import sys
import time
import numpy as np
from engine import Scope, Specialist


def main(folder, out):
    models = {name: Specialist(name) for name in ("cnn", "compact")}
    images = {p.name: p.read_bytes() for p in sorted(folder.glob("*.jpg"))}
    assert len(images) == 32
    scope = Scope(0, 0, "synthetic")
    for model in models.values():
        model.prepare(next(iter(images.values())), scope)
    rng = random.Random(331)
    with out.open("x") as stream:
        for frame, jpeg in images.items():
            order = list(models)
            rng.shuffle(order)
            for name in order:
                start = time.perf_counter_ns()
                models[name].prepare(jpeg, scope)
                elapsed = time.perf_counter_ns() - start
                print(json.dumps(dict(model=name, frame=frame, ns=elapsed)), file=stream, flush=True)
    rows = list(map(json.loads, out.read_text().splitlines()))
    for name in models:
        print(name, np.quantile([r["ns"] / 1e6 for r in rows if r["model"] == name], [0.5, 0.95]))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
