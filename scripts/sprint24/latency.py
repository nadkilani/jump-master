"""Single-process shadow cost on pre-generated groups. Run with python -S."""

import json
from math import ceil
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns, process_time_ns
import tracemalloc

from .shadow import FailureRank, Shadow


def profile(root: Path, rank: Path | None = None):
    """Include validation, features, scoring and first-maximum selection."""
    models, results = {}, {}
    variants = ("boosted", "direct", "hard", "soft") if rank is None else ("boosted", "direct", "failure_rank")
    for name in variants:
        is_rank = name == "failure_rank"
        payload = (rank if is_rank else root / f"{name}.json").read_bytes()
        tracemalloc.start()
        model = FailureRank.load(payload) if is_rank else Shadow.load(payload)
        models[name] = model
        live, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        trees = len(model.useful.trees) + len(model.conditional.trees) if is_rank else len(model.trees)
        results[name] = dict(trees=trees, json_bytes=len(payload), live_bytes=live, peak_bytes=peak)

    groups = [json.loads(line) for line in (root / "groups.jsonl").read_text().splitlines()]
    if len(groups) != 1050:
        raise ValueError("expected 50 warmup and 1000 measured groups")
    for group in groups[:50]:
        for model in models.values():
            model.pick(group)
    times = {name: [] for name in models}
    names = list(models)
    for i, group in enumerate(groups[50:]):
        start = i % len(names)
        for name in names[start:] + names[:start]:
            model = models[name]
            cpu = process_time_ns()
            then = perf_counter_ns()
            model.pick(group)
            elapsed = perf_counter_ns() - then
            times[name].append((elapsed, process_time_ns() - cpu))
    for name, samples in times.items():
        wall, cpu = zip(*samples)
        results[name].update(
            median_us=median(wall) / 1000,
            p95_us=sorted(wall)[ceil(0.95 * len(wall)) - 1] / 1000,
            median_cpu_us=median(cpu) / 1000,
        )
    return results


if __name__ == "__main__":
    print(json.dumps(profile(*map(Path, sys.argv[1:]))))
