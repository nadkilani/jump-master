"""Frozen-model challenge with a distinct mechanism, contention for a shared folder."""

import json
from pathlib import Path

from forecast import TRAIN, boost, estimate, filtered, generate, history, np, score, table


def contention(n, seed):
    rng = np.random.default_rng(seed)
    congested = rng.random(n) < .35
    # One pending transfer per synthetic folder. Independent background uploads
    # can consume remaining slots and take the same name before our commit.
    slots = rng.integers(1, 8, size=n)
    offline = np.zeros(n, dtype=int)
    busy = rng.random(n) < .15
    trace = []
    for _ in range(6):
        flags = np.column_stack([busy, slots <= 1, offline > 0])
        # Snapshots are sometimes missing as a unit or stale during an outage.
        missing = rng.random(n) < np.where(offline > 0, .7, .22)
        read = flags ^ (rng.random(flags.shape) < .05)
        trace.append(np.where(missing[:, None], -1, read))
        offline = np.maximum(offline - 1, 0)
        offline[rng.random(n) < np.where(congested, .12, .02)] = 2
        arriving = (rng.random(n) < np.where(congested, .65, .18)) & (offline == 0) & (slots > 0)
        slots -= arriving
        busy |= arriving & (rng.random(n) < .1)
    error = (slots == 0) | (offline > 0)
    return np.stack(trace, axis=1), np.where(error, 2, busy.astype(int))


if __name__ == "__main__":
    train, _, labels = generate(TRAIN, 8000, 7110)
    x, y = contention(12000, 291002)
    a, b = history(train)
    c, d = history(x)
    methods = {
        "prior": np.tile(np.bincount(labels) / len(labels), (len(y), 1)),
        "snapshot_table": table(train[:, -1], labels, x[:, -1]),
        "last_known_table": table(a, labels, c),
        "history": boost(b, labels, d),
        "pooled_filter": filtered(x, estimate(train)),
        "adapted_filter": filtered(x, estimate(contention(500, 152)[0])),
    }
    report = {"counts": np.bincount(y).tolist(),
              **{k: score(p, y) for k, p in methods.items()}}
    output = json.dumps(report, indent=2, allow_nan=False)
    Path(__file__).with_name("stress.json").write_text(output + "\n", encoding="utf-8")
    print(output)
