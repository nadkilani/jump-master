"""Reproduce UX #5 on development blocks only, with the published scorer."""
import json
import sys
from itertools import batched
from pathlib import Path

# Supply a separate export of the pinned research revision (see README).
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
from scripts.sprint24 import slots


def no_preparation(prefixes):
    """Explicit synthetic null policy. Has no access to outcomes."""
    return None


def run(seed):
    block = slots.score(seed)
    opportunities = selected = hits = 0
    for jobs in batched(slots._jobs(seed, block["groups"]), 4):
        choice = no_preparation(tuple(p for p, _, _ in jobs))
        useful = [e in ("ready", "failed") and 100 < d <= 500 for _, e, d in jobs]
        opportunities += any(useful)
        if choice is not None:
            selected += 1
            hits += useful[choice]
    assert opportunities == block["opportunities"]
    assert selected == hits == 0
    return dict(seed=seed, **block, null_selections=selected, null_hits=hits)


if __name__ == "__main__":
    blocks = [run(seed) for seed in (1732, 1733)]
    counts = {k: sum(b[k] for b in blocks) for k in (
        "groups", "opportunities", "null_selections", "null_hits", "eta_hits",
        "boosted_hits", "history_hits", "eta_only", "boosted_only"
    )}
    rates = {k.replace("_hits", "_recall_pct"): 100 * n / counts["opportunities"]
             for k, n in counts.items() if k.endswith("_hits")}
    print(json.dumps({"release_score": None, "development_blocks": blocks,
                      "pooled": {**counts, **rates}}, indent=2))
