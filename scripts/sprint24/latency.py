"""Single-process shadow cost on pre-generated groups. Run with python -S."""

import json
from math import ceil
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns, process_time_ns
import tracemalloc

from .blend import Blend
from .shadow import FailureRank, Shadow
from .small import Tiny


def profile(root: Path, rank: Path | None = None, blend: Path | None = None, small: Path | None = None):
    """Include validation, features, scoring and first-maximum selection."""
    models, results = {}, {}
    variants = ("boosted", "direct", "hard", "soft") if rank is None else ("boosted", "direct", "failure_rank")
    artifacts = {name: (Shadow, root / f"{name}.json") for name in variants}
    if rank is not None:
        artifacts["failure_rank"] = (FailureRank, rank)
    if blend is not None:
        artifacts["blend"] = (Blend, blend)
    if small is not None:
        for name in ("point", "pairs", "subset"):
            artifacts[name] = (Tiny, small / f"{name}.json")
    for name, (kind, path) in artifacts.items():
        payload = path.read_bytes()
        tracemalloc.start()
        model = kind.load(payload)
        models[name] = model
        live, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        if isinstance(model, Tiny):
            trees = 0
        elif isinstance(model, FailureRank):
            trees = len(model.useful.trees) + len(model.conditional.trees)
        else:
            trees = len(model.tree.trees if isinstance(model, Blend) else model.trees)
        results[name] = dict(trees=trees, json_bytes=len(payload), live_bytes=live, peak_bytes=peak)

    for name, times in time_groups(root, models).items():
        results[name].update(times)
    return results


def time_groups(root, models):
    results = {name: {} for name in models}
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
