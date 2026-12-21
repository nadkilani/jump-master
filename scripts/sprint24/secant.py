"""Spend fewer trees on a more robust progress estimate."""

import json

from .budget import run_study, train
from .progressive import PILOT
from .shadow import Shadow

BUDGETS = {n: (n, 32) for n in ("base", "sparse_secant", "secant", "robust_masked")}
BUDGETS["pilot"] = ("robust_masked", PILOT)
NAMES = ("eta", "boosted", "direct", *BUDGETS)


def fit(root, out, seed, models):
    from .window import training_rows

    rows = training_rows(32000, seed)
    out.mkdir(parents=True, exist_ok=True)
    for name, (encoder, trees) in BUDGETS.items():
        if name == "pilot":
            direct = json.loads((root / "portable/direct.json").read_bytes())
            direct["trees"] = direct["trees"][:PILOT]
            artifact = json.dumps(direct, separators=(",", ":")).encode()
            if Shadow.load(artifact).trees != models["direct"].trees[:PILOT]:
                raise ValueError("pilot changed on export")
        else:
            artifact = train(rows, trees, seed, encoder=encoder, learning_rate=0.18)
        (out / f"{name}.json").write_bytes(artifact)


if __name__ == "__main__":
    run_study(__doc__, NAMES, 253, 2465, fit, budgets=BUDGETS)
