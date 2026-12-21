"""Secondary replay. Can a more recent measurement pay for its own delay?"""

import argparse
import json
from pathlib import Path

from . import cadence, refresh, shock
from .backoff import Table

FIRST = {"refresh": refresh.FIRST, **shock.START}
POLICIES = ("periodic", "uncertain", "always")


def decisions(model, pairs):
    """Decide whether to request a new reading before seeing any of its content."""
    if len(pairs) != 4:
        raise ValueError("expected a complete wave")
    old = [model.probability(p[0][0]) for p in pairs]
    best = max(range(4), key=old.__getitem__)
    uncertain = old[best] < 0.5
    fresh = model.pick([p[1][0] for p in pairs])
    return (best, False), (fresh, True) if uncertain else (best, False), (fresh, True)


def credit(delay, read_ms, extra=None):
    """Delay is relative to read END. Expiry stays fixed at read START + 500 ms."""
    if delay < 0 or read_ms < 0 or (extra is not None and extra < 0):
        raise ValueError("negative elapsed time")
    end = delay + read_ms
    lead = end if extra is None else delay - extra
    return 100 < lead and end <= 500, abs(lead - 100) <= 0.5 or abs(end - 500) <= 0.5


def score(root, folder):
    import numpy as np

    model = Table.load((root / "backoff/247/byte.json").read_bytes())

    def collect(wave):
        pairs = list(refresh.pair(wave))
        if pairs:
            yield pairs, wave["read_us"] / 1000, decisions(model, pairs)

    counts, waves = cadence.load(root, first=FIRST[folder], folder=folder, transform=collect)
    if not waves:
        raise ValueError("no eligible waves")
    print(json.dumps(dict(**counts, eligible=len(waves))))
    # Resample matched waves, never individual jobs. No denominator change
    # between policies, even if no job makes the common deadline.
    draws = np.random.default_rng(621).integers(len(waves), size=(2000, len(waves)))
    for extra in (0, 25, 50, 100):
        report = {}
        for i, name in enumerate(POLICIES):
            refreshed = failed = borderline = 0
            hits = []
            for pairs, read_ms, choices in waves:
                selected, use = choices[i]
                _, event, delay, _ = pairs[selected][0]
                ok, edge = credit(delay, read_ms, extra if use else None)
                refreshed += use
                failed += ok and event == "failed"
                borderline += edge
                hits.append(int(ok))
            samples = np.asarray(hits)[draws].sum(axis=1)
            if not i:
                baseline = samples
            report[name] = dict(
                reads=refreshed,
                hits=sum(hits),
                failed_hits=failed,
                near_boundary=borderline,
                delta_hits=np.quantile(samples - baseline, [0.025, 0.975]).tolist(),
            )
        print(json.dumps(dict(extra_ms=extra, **report)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("folder", choices=FIRST)
    args = parser.parse_args()
    score(args.root, args.folder)
