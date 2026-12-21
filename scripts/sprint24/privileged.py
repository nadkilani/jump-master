"""Can a clean-meter teacher train a cheaper scorer for noisy prefixes?"""

import json
from random import Random

from .budget import run_study, train

NAMES = ("eta", "boosted", "direct", "hard", "same", "clean", "half")


def views(per_app, seed):
    from .slots import WEB, sim
    from .uncertainty import perturb

    rng = Random(seed + 1)
    for app in WEB:
        for prefix, event, delay in sim.generate(app, per_app, seed):
            masked = perturb(prefix, rng, rng.choice(("clean", "clean", "missing", "stale")))
            yield prefix, (masked, event, delay)


def fit(_root, out, seed, models):
    import numpy as np

    from .uncertainty import useful

    out.mkdir(exist_ok=True, parents=True)
    clean, rows = zip(*views(32000, seed))
    teacher = models["direct"]
    truth = useful(rows).astype(float)
    same = np.array([teacher.probability(p) for p, _, _ in rows])
    privileged = np.array([teacher.probability(p) for p in clean])
    targets = (truth, same, privileged, 0.5 * (privileged + truth))
    for name, target in zip(NAMES[3:], targets, strict=True):
        payload = train(rows, len(models["boosted"].trees), seed, targets=target)
        (out / f"{name}.json").write_bytes(payload)
    print(json.dumps(dict(seed=seed, jobs=len(rows), changed=int(np.sum(same != privileged)))), flush=True)


if __name__ == "__main__":
    run_study(__doc__, NAMES, 231, 2246, fit)
