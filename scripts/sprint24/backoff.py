"""Learn when a meter's ETA predicts a useful slot with bounded table lookups."""

import argparse
from bisect import bisect_left
from dataclasses import dataclass
import json
from pathlib import Path

from .shadow import Shadow, _features, _number

SCHEMA = "jm-meter-backoff-1"
# ETA (seconds), recent warnings/retries, meter, motion, elapsed seconds.
LIMITS = (12, 4, 12, 4, 6)
NAMES = ("eta", "boosted", "direct", "web_eta", "web", "byte_eta", "byte", "pooled")


def key(prefix):
    x = _features(prefix, "base")
    eta = bisect_left((0, 0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.75, 1, 2), 4 * x[7])
    status = int(x[13] > 0) + 2 * int(x[5] > 0)
    progress = 0 if x[1] < 0 else 1 + int(10 * x[1])
    motion = int(x[9] > 0) + 2 * int(x[8] > 0)
    elapsed = bisect_left((0.25, 0.5, 1, 2, 4), 2 * x[0])
    return eta, status, progress, motion, elapsed


@dataclass(frozen=True)
class Table:
    cells: dict

    @classmethod
    def fit(cls, rows):
        from .uncertainty import useful

        if not rows:
            raise ValueError("missing histories")
        counts = {}
        for (prefix, _, _), hit in zip(rows, useful(rows), strict=True):
            path = key(prefix)
            for depth in range(len(path) + 1):
                node = counts.setdefault(path[:depth], [0, 0])
                node[0] += int(hit)
                node[1] += 1
        # Each prefix of a key is inserted before its children. Shrink
        # toward the coarser estimate with 16 equivalent observations.
        cells = {}
        for path, (hits, n) in counts.items():
            cells[path] = (hits + 16 * cells[path[:-1]]) / (n + 16) if path else (hits + 1) / (n + 2)
        return cls(cells)

    def pack(self):
        return json.dumps([SCHEMA, [[*k, p] for k, p in self.cells.items()]], separators=(",", ":")).encode()

    @classmethod
    def load(cls, payload):
        if len(payload) > 2**21:
            raise ValueError("oversized table")
        data = json.loads(payload)
        if not isinstance(data, list) or len(data) != 2 or data[0] != SCHEMA or not isinstance(data[1], list):
            raise ValueError("unknown table")
        cells = {}
        for row in data[1]:
            if not isinstance(row, list) or not 1 <= len(row) <= len(LIMITS) + 1:
                raise ValueError("invalid cell")
            path, p = tuple(row[:-1]), row[-1]
            if not all(type(i) is int and 0 <= i < bound for i, bound in zip(path, LIMITS)):
                raise ValueError("invalid bucket")
            if not _number(p) or not 0 <= p <= 1 or path in cells or (path and path[:-1] not in cells):
                raise ValueError("invalid estimate or missing parent")
            cells[path] = p
        if () not in cells:
            raise ValueError("missing prior")
        return cls(cells)

    def lookup(self, path):
        while path and path not in self.cells:
            path = path[:-1]
        return self.cells[path]

    def probability(self, prefix):
        return self.lookup(key(prefix))

    def pick(self, prefixes):
        if len(prefixes) != 4:
            raise ValueError("expected four pending jobs")
        return max(range(4), key=lambda i: self.probability(prefixes[i]))


def study(root, out, first, seed, models):
    import numpy as np

    from .adapt import batches
    from .budget import replace
    from .cadence import load, wave_report
    from .distill import calibration
    from .shared_link import BATCHES, FIRST
    from .slots import _eta, _jobs
    from .temporal import assess, report
    from .uncertainty import useful
    from .window import training_rows

    web = training_rows(32000, seed)
    prior = [row for name in ("prior_stable", "prior_variable") for batch in batches(root, name) for row in batch]
    out.mkdir(exist_ok=True, parents=True)
    for name, data in (("web", web), ("byte", prior), ("pooled", replace(web, prior, seed))):
        table = Table.fit(data)
        payload = table.pack()
        models[name] = Table.load(payload)
        if models[name] != table:
            raise RuntimeError("changed estimates on export")
        (out / f"{name}.json").write_bytes(payload)
        print(json.dumps(dict(model=name, jobs=len(data), cells=len(table.cells), bytes=len(payload))), flush=True)

    def scores(rows):
        result = []
        for p, *_ in rows:
            path = key(p)
            row = [-_eta(p), models["boosted"].probability(p), models["direct"].probability(p)]
            for name in ("web", "byte"):
                row.extend((models[name].lookup(path[:1]), models[name].lookup(path)))
            result.append([*row, models["pooled"].lookup(path)])
        return np.array(result)

    def summarize(name, blocks):
        samples = [assess(rows, scores(rows)) for rows in blocks]
        print(json.dumps({name: report(samples, NAMES, NAMES)}), flush=True)

    summarize("primary", (list(_jobs(i, 2000)) for i in range(first, first + 10)))
    for cohort in ("stable", "variable", "replication"):
        summarize(cohort, batches(root, cohort))
    paths = [root / "shared" / f"{FIRST + 256 * i}.jsonl" for i in range(BATCHES)]
    summarize("shared", ([json.loads(line) for line in p.read_text().splitlines()] for p in paths))
    _, waves = load(root)
    values = scores(waves)
    result = wave_report(waves, values, NAMES, NAMES)
    y = useful([r[:3] for r in waves])
    for name, column in zip(NAMES[1:], values.T[1:], strict=True):
        chosen = column.reshape(-1, 4).argmax(1) + np.arange(len(waves) // 4) * 4
        result[name]["selected"] = calibration(y[chosen], column[chosen])
    print(json.dumps({"cadence": result}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--first", type=int)
    parser.add_argument("--train-seed", type=int)
    parser.add_argument("--time", action="store_true")
    args = parser.parse_args()
    portable = args.root / "portable"
    models = {n: Shadow.load((portable / f"{n}.json").read_bytes()) for n in NAMES[1:3]}
    if args.time:
        from .latency import time_groups

        for n in ("web", "byte", "pooled"):
            models[n] = Table.load((args.out / f"{n}.json").read_bytes())
        print(json.dumps(time_groups(portable, models)))
    else:
        if not (2402 <= (args.first or 0) <= 99999990 and 247 <= (args.train_seed or 0) < 1000000):
            parser.error("use fresh training and development seeds")
        study(args.root, args.out, args.first, args.train_seed, models)
