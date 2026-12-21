"""Does substituting independently verified historical transfers for web jobs help?"""

import argparse
import json
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits

from .distill import ROBUST, compare, export, summarize
from .shadow import Shadow
from .slots import _jobs
from .uncertainty import fit, matrix, useful
from .window import training_rows


def batches(root, cohort):
    """Keep the old calibration series disjoint from all evaluation offsets."""
    directory, first, count = {
        "prior_stable": ("pipeline", 30000, 12),
        "prior_variable": ("shift", 46000, 12),
        "stable": ("refine", 60000, 6),
        "variable": ("refine", 70000, 6),
        "burst": ("burst", 80000, 12),
    }[cohort]
    for i in range(count):
        name = f"batch{i}" if directory == "pipeline" else str(first + 256 * i)
        path = root / directory / f"{name}.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        if len(rows) > 256 or len(rows) % 8 or (directory == "pipeline" and len(rows) != 256):
            raise ValueError(f"invalid batch {path}")
        if rows:
            yield rows


def train(root):
    prior = [r for c in ("prior_stable", "prior_variable") for batch in batches(root, c) for r in batch]
    if not prior:
        raise ValueError("no historical downloads")
    web = training_rows(32000, 201)
    order = np.random.default_rng(201).permutation(len(web))
    x, y = matrix(web, ROBUST)[order], useful(web)[order]
    del web

    def classifier():
        return HistGradientBoostingClassifier(max_leaf_nodes=15, random_state=42).fit(x, y)

    direct = classifier()
    # Retain the same 128k budget, training order for other rows and model capacity.
    rng = np.random.default_rng(205)
    replace = rng.choice(len(x), size=len(prior), replace=False)
    x[replace], y[replace] = matrix(prior, ROBUST), useful(prior)
    return {"boosted": fit("base"), "direct": direct, "mixed": classifier()}, len(prior)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--first", type=int, required=True)
    args = parser.parse_args()
    if not 1856 <= args.first <= 99999990:
        parser.error("use ten fresh development seeds")
    with threadpool_limits(limits=1):
        models, replaced = train(args.root)
        print(json.dumps({"replaced": replaced}), flush=True)
        shadows = {k: Shadow.load(export(m, "base" if k == "boosted" else ROBUST)) for k, m in models.items()}
        for cohort, total in (("stable", 1536), ("variable", 1536), ("burst", 3072)):
            blocks = []
            early = 0
            for rows in batches(args.root, cohort):
                early += sum(delay <= 100 for _, _, delay in rows)
                blocks.append(compare(rows, models, shadows, early=True))
            stats = summarize(blocks)
            stats.update(early=early, discarded=total - 4 * stats["slots"])
            print(json.dumps({cohort: stats}), flush=True)
        blocks = [
            compare(list(_jobs(i, 2000)), models, shadows, early=True) for i in range(args.first, args.first + 10)
        ]
        print(json.dumps({"development": summarize(blocks)}))


if __name__ == "__main__":
    main()
