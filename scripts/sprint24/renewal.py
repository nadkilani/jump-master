"""Budget a second score for every watch. Label uncertainty affects training only."""

from .budget import run_study, train
from .origin import shifted
from .partial import importance, observe
from .status import perturb

BUDGETS = {
    name: ("sparse_secant", size) for name, size in (("weighted", 32), ("reserve", 28), ("margin", 28), ("lead", 28))
}
NAMES = ("eta", "boosted", "direct", *BUDGETS)


def confidence(rows, mode):
    """Reduce training influence near either boundary, or only for short usable lead."""
    import numpy as np

    if mode not in BUDGETS:
        raise ValueError("unknown weighting")
    weights = importance(rows, False)
    if mode in ("weighted", "reserve"):
        return weights
    for i, (_, event, delay) in enumerate(rows):
        if event not in ("failed", "ready"):
            continue
        if mode == "lead" and not 100 < delay < 150:
            continue
        distance = min(abs(delay - 100), abs(delay - 500))
        # Preserve half of the original weight even for an exact tie.
        weights[i] *= 0.5 + 0.5 * np.clip(distance / 50, 0, 1)
    return weights


def fit(_root, out, seed, _models):
    from .window import training_rows

    rows = perturb(training_rows(32000, seed), seed, "drop")
    mixed = list(shifted(observe(rows, seed), seed, False))
    out.mkdir(parents=True, exist_ok=True)
    for name, (encoder, trees) in BUDGETS.items():
        payload = train(mixed, trees, seed, weights=confidence(mixed, name), encoder=encoder, learning_rate=0.18)
        (out / f"{name}.json").write_bytes(payload)


if __name__ == "__main__":
    run_study(__doc__, NAMES, 272, 2735, fit, budgets=BUDGETS)
