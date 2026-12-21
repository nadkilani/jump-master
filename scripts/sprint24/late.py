"""Can the same small ranker tolerate missing job clocks and missing status?"""

from random import Random

from .budget import run_study, train
from .origin import shifted
from .status import perturb

BUDGETS = {name: ("sparse_secant", 32) for name in ("ordinary", "drop", "reset", "both", "short")}
NAMES = ("eta", "boosted", "direct", *BUDGETS)


def shorten(rows, seed):
    """For half the jobs, start observing at a recent reading. Keep the decision cut fixed."""
    rng = Random(f"join-count/{seed}")
    for prefix, event, delay in rows:
        if rng.randrange(2):
            suffix = prefix[-rng.randint(1, 8) :]
            first = suffix[0][0]
            prefix = [(t - first, *rest) for t, *rest in suffix]
        yield prefix, event, delay


def fit(_root, out, seed, _models):
    from .window import training_rows

    rows = training_rows(32000, seed)
    dropped = perturb(rows, seed, "drop")
    out.mkdir(parents=True, exist_ok=True)
    for name, (encoder, trees) in BUDGETS.items():
        data = dropped if name in ("drop", "both", "short") else rows
        if name in ("reset", "both"):
            data = list(shifted(data, seed, False))
        elif name == "short":
            data = list(shorten(data, seed))
        payload = train(data, trees, seed, encoder=encoder, learning_rate=0.18)
        (out / f"{name}.json").write_bytes(payload)


if __name__ == "__main__":
    run_study(__doc__, NAMES, 260, 2531, fit, budgets=BUDGETS)
