"""Does a failure-sensitive objective survive shortened observation histories?"""

from random import Random

from .budget import run_study, train
from .origin import shifted
from .status import perturb

BUDGETS = {name: ("sparse_secant", 32) for name in ("both", "mixed", "weighted", "conditional")}
NAMES = ("eta", "boosted", "direct", *BUDGETS)


def observe(rows, seed):
    """Thin the beginning of some histories independently of status and clock reset."""
    rng = Random(f"history/{seed}")
    for prefix, event, delay in rows:
        # Geometric number of delivered readings. Most records keep the
        # complete observation window, including naturally short prefixes.
        keep = 8
        if rng.randrange(2):
            keep = 1
            while keep < 8 and rng.randrange(4):
                keep += 1
        yield prefix[-keep:], event, delay


def importance(rows, conditional):
    """Extra training mass for useful failures, optionally limited to incomplete histories."""
    import numpy as np

    from .uncertainty import useful

    eligible = np.array([e == "failed" and (not conditional or len(p) < 8) for p, e, _ in rows])
    return 1.0 + 0.5 * (eligible & useful(rows))


def fit(_root, out, seed, _models):
    from .window import training_rows

    rows = perturb(training_rows(32000, seed), seed, "drop")
    full = list(shifted(rows, seed, False))
    mixed = list(shifted(observe(rows, seed), seed, False))
    out.mkdir(parents=True, exist_ok=True)
    for name, (encoder, trees) in BUDGETS.items():
        data = full if name == "both" else mixed
        weights = importance(data, name == "conditional") if name in ("weighted", "conditional") else None
        payload = train(data, trees, seed, weights=weights, encoder=encoder, learning_rate=0.18)
        (out / f"{name}.json").write_bytes(payload)


if __name__ == "__main__":
    run_study(__doc__, NAMES, 263, 2570, fit, budgets=BUDGETS)
