"""Time the read-only correction path separately from its prior CPU cost."""

import argparse
from functools import partial
import json
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter_ns, process_time_ns

from .handoff import prepare, rank, repair
from .shadow import Shadow


def timed(fn, *args):
    cpu = process_time_ns()
    wall = perf_counter_ns()
    result = fn(*args)
    return result, (perf_counter_ns() - wall, process_time_ns() - cpu)


def summary(samples):
    wall, cpu = zip(*samples)
    return {
        "median_us": median(wall) / 1000,
        "p95_us": sorted(wall)[ceil(len(wall) * 0.95) - 1] / 1000,
        "cpu_us": median(cpu) / 1000,
    }


def burst(board, changes, model):
    """Invalidate the whole affected set before repairing any of it."""
    turns = {i: board.hold(i) for i in changes}
    if (4 + len(changes)) * len(model.trees) > 228:
        board.stop()
        return None
    for i, prefix in changes.items():
        board.resolve(i, turns[i], "replace")
        ticket = board.submit(i, False)
        if not board.accept(i, ticket, rank(prefix, False, model, None)):
            return None
    return board.take()


def profile(model, groups, changed=None):
    if len(model.trees) not in (28, 32):
        raise ValueError("expected the 28 or 32-tree visual ranker")
    if changed == 4 and len(model.trees) > 28:
        raise ValueError("full replacement requires the reserve model")
    if len(groups) != 1050:
        raise ValueError("need 50 warmups and 1,000 measured groups")
    samples = {name: [] for name in ("reactive", "advance", "repair", "combined")}
    wins = 0
    for i, current in enumerate(groups):
        index, order = (i // 4) % 4, i % 4
        previous = list(current)
        lanes = [(index + j) % 4 for j in range(1 if changed is None else changed)]
        for lane in lanes:
            previous[lane] = groups[i ^ 1][lane]
        if changed is not None:
            order = 0  # All replies delivered before the shared change.

        def build(old, lane, delivery):
            scores = [rank(p, False, model, None) for p in old]
            return *prepare(scores, [False] * 4, lane, delivery), scores[lane]

        (board, ticket, expired), early = timed(build, previous, index, order)
        # Both paths already have their observations. The reactive control
        # directly chooses among four visual jobs, with no ticket overhead.
        use = partial(
            repair, board, ticket, expired, index, order, False, partial(rank, current[index], False, model, None)
        )
        if changed is not None:
            use = partial(burst, board, {lane: current[lane] for lane in lanes}, model)
        if (i // 16) % 2:
            expected, full = timed(model.pick, current)
            obtained, update = timed(use)
        else:
            obtained, update = timed(use)
            expected, full = timed(model.pick, current)
        if obtained != expected:
            raise RuntimeError("stale or missing score")
        if i >= 50:
            wins += update[0] < full[0]
            samples["advance"].append(early)
            samples["reactive"].append(full)
            samples["repair"].append(update)
            samples["combined"].append(tuple(a + b for a, b in zip(early, update, strict=True)))
    return {"faster": wins, **{name: summary(values) for name, values in samples.items()}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--fit", type=int, required=True, choices=(263, 264, 265, 272, 273, 274))
    parser.add_argument("--changed", type=int, choices=range(5), help="simultaneous edits after all replies")
    args = parser.parse_args()
    path = f"partial/{args.fit}/weighted.json" if args.fit < 272 else f"renewal/{args.fit}/reserve.json"
    model = Shadow.load((args.root / path).read_bytes())
    groups = [json.loads(line) for line in (args.root / "portable/groups.jsonl").read_text().splitlines()]
    print(json.dumps(profile(model, groups, args.changed)))
