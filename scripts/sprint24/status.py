"""Train a small ranker against status streams that can belong to other jobs."""

from random import Random

from .budget import run_study, train

BUDGETS = {name: ("sparse_secant", 32) for name in ("ordinary", "blind", "drop", "foreign")}
NAMES = ("eta", "boosted", "direct", *BUDGETS)


def overlay(prefix, donor):
    """Align by time before the observation cut. Never borrow a later signal."""
    lead = donor[-1][0] - prefix[-1][0]
    i = 0
    result = []
    for t, progress, busy, _, _, noise in prefix:
        while i < len(donor) and donor[i][0] <= t + lead:
            i += 1
        warning, retries = donor[i - 1][3:5] if i else (False, 0)
        result.append((t, progress, busy, warning, retries, noise))
    return tuple(result)


def perturb(rows, seed, mode):
    """Use the same recipients across partial corruption experiments."""
    if mode not in ("blind", "drop", "foreign") or len(rows) < 2 or len(rows) % 2:
        raise ValueError("expected a known mode and paired training rows")
    order = list(range(len(rows)))
    Random(f"status/{seed}").shuffle(order)
    result = list(rows)
    for j, i in enumerate(order):
        if j % 2 and mode != "blind":
            continue
        prefix, event, delay = rows[i]
        source = rows[order[j + 1]][0] if mode == "foreign" else []
        result[i] = (
            overlay(prefix, source) if source else tuple((t, p, b, False, 0, n) for t, p, b, _, _, n in prefix),
            event,
            delay,
        )
    return result


def fit(_root, out, seed, _models):
    from .window import training_rows

    rows = training_rows(32000, seed)
    out.mkdir(parents=True, exist_ok=True)
    for name, (encoder, trees) in BUDGETS.items():
        data = rows if name == "ordinary" else perturb(rows, seed, name)
        payload = train(data, trees, seed, encoder=encoder, learning_rate=0.18)
        (out / f"{name}.json").write_bytes(payload)


if __name__ == "__main__":
    run_study(__doc__, NAMES, 257, 2498, fit, budgets=BUDGETS)
