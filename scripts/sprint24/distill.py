"""Compare equal-size hard and distilled shadow schedulers with their teacher."""

import argparse
import json
from pathlib import Path
from random import Random

import numpy as np
from scipy.special import expit
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits

from scripts.forecast import challenge, sim
from scripts.forecast.train import OFFICE

from .reliability import blend, override, paired_report
from .shadow import SCHEMA, WIDTH, Shadow
from .slots import _eta, _jobs
from .uncertainty import fit, matrix, perturb, useful
from .window import training_rows

ROBUST = "robust_masked"


def export(model, encoder):
    """Adapt sklearn 1.8's private histogram tree layout to a data-only format."""
    if isinstance(model, HistGradientBoostingClassifier):
        if model.loss != "log_loss" or model.classes_.tolist() != [0, 1]:
            raise ValueError("expected binary useful-slot labels")
    elif not isinstance(model, HistGradientBoostingRegressor) or model.loss != "squared_error":
        raise ValueError("expected a logit regressor")
    if model.n_features_in_ != WIDTH[encoder]:
        raise ValueError("encoder mismatch")
    trees = []
    for (predictor,) in model._predictors:
        tree = []
        for n in predictor.nodes:
            if n["is_categorical"]:
                raise ValueError("unsupported categorical split")
            if n["is_leaf"]:
                tree.append([float(n["value"])])
            else:
                tree.append([int(n["feature_idx"]), float(n["num_threshold"]), int(n["left"]), int(n["right"])])
        trees.append(tree)
    artifact = dict(schema=SCHEMA, encoder=encoder, bias=float(model._baseline_prediction.item()), trees=trees)
    return json.dumps(artifact, allow_nan=False, separators=(",", ":")).encode()


def train(student_seed):
    """Teacher and students have disjoint web-only training sets."""
    rows = training_rows(32000, 201)
    order = np.random.default_rng(201).permutation(len(rows))
    direct = HistGradientBoostingClassifier(max_leaf_nodes=15, random_state=42).fit(
        matrix(rows, ROBUST)[order], useful(rows)[order]
    )
    del rows
    examples = training_rows(8000, student_seed)
    x = matrix(examples, ROBUST)
    params = dict(max_iter=24, max_leaf_nodes=12, learning_rate=0.2, early_stopping=False, random_state=42)
    hard = HistGradientBoostingClassifier(**params).fit(x, useful(examples))
    soft = HistGradientBoostingRegressor(**params).fit(x, direct.decision_function(x))
    return {"boosted": fit("base"), "direct": direct, "hard": hard, "soft": soft}


def reference(model, x):
    if isinstance(model, HistGradientBoostingRegressor):
        return expit(model.predict(x))
    return model.predict_proba(x)[:, 1]


def compare(rows, models, shadows, *, early=False):
    if not rows or len(rows) % 8:
        raise ValueError("expected complete eight-job blocks")
    scores = {"eta": np.array([-_eta(p) for p, _, _ in rows])}
    errors = {}
    matrices = {name: matrix(rows, name) for name in {s.encoder for s in shadows.values()}}
    for name, model in models.items():
        shadow = shadows[name]
        expected = reference(model, matrices[shadow.encoder])
        actual = np.array([shadow.probability(p) for p, _, _ in rows])
        errors[name] = float(np.max(np.abs(actual - expected)))
        np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-12)
        np.testing.assert_array_equal(actual.reshape(-1, 4).argmax(1), expected.reshape(-1, 4).argmax(1))
        scores[name] = actual
    if early:
        prefixes = [p for p, _, _ in rows]
        direct, eta = scores["direct"], scores["eta"]
        local, routed, _ = blend(prefixes, direct, eta)
        scores["early_group"] = override(prefixes, direct, eta, local, routed)[1]
    valid = useful(rows)
    choices = np.column_stack([v.reshape(-1, 4).argmax(1) for v in scores.values()])
    selected = choices + np.arange(len(choices))[:, None] * 4
    failed = valid & np.array([e == "failed" for _, e, _ in rows])
    counts = np.stack([valid[selected], failed[selected], choices != choices[:, [2]]], axis=-1)
    return (valid.reshape(-1, 4).any(axis=1), counts), valid, scores, errors


def calibration(y, p):
    bins = np.minimum(9, (10 * p).astype(int))
    gaps = np.bincount(bins, weights=p - y)
    return {"brier": float(np.mean((p - y) ** 2)), "ece10": float(np.abs(gaps).sum() / len(p))}


def summarize(blocks):
    matched, labels, scores, errors = zip(*blocks)
    names = tuple(scores[0])
    extra = tuple(k for k in ("hard", "early_group", "mixed", "relative") if k in names)
    result = paired_report(matched, names, references=names[:3] + extra)
    y = np.concatenate(labels)
    for name in errors[0]:
        p = np.concatenate([s[name] for s in scores])
        chosen = p.reshape(-1, 4).argmax(1) + np.arange(len(p) // 4) * 4
        result[name].update(
            all_jobs=calibration(y, p),
            selected=calibration(y[chosen], p[chosen]),
            max_export_error=max(e[name] for e in errors),
        )
    return result


def homogeneous(app, seed):
    """Separate stress cases with no easier competing web job in the group."""
    if app == "media":
        return list(challenge.generate(8000, 2**33 + seed))
    return list(sim.generate(app, 8000, 2**33 + seed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=int, required=True)
    parser.add_argument("--student-seed", type=int, default=204)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--transfers", type=Path)
    parser.add_argument("--stress", action="store_true")
    args = parser.parse_args()
    if not 1846 <= args.first <= 99999990 or not 204 <= args.student_seed < 100000000:
        parser.error("use development seeds and disjoint student data")
    args.out.mkdir(parents=True, exist_ok=True)
    with threadpool_limits(limits=1):
        models = train(args.student_seed)
        shadows = {}
        for name, model in models.items():
            payload = export(model, "base" if name == "boosted" else ROBUST)
            shadows[name] = Shadow.load(payload)
            (args.out / f"{name}.json").write_bytes(payload)
        if args.transfers:
            for cohort, offset in (("stable", 60000), ("variable", 70000)):
                blocks = []
                for i in range(6):
                    path = args.transfers / f"{offset + 256 * i}.jsonl"
                    rows = [json.loads(line) for line in path.read_text().splitlines()]
                    if len(rows) > 256:
                        raise ValueError("oversized transfer block")
                    if rows:
                        blocks.append(compare(rows, models, shadows))
                print(json.dumps({cohort: summarize(blocks)}), flush=True)
        modes = ("clean", "missing", "stale") if args.stress else ("clean",)
        results = {mode: [] for mode in modes}
        for seed in range(args.first, args.first + 10):
            jobs = list(_jobs(seed, 2000))
            if seed == args.first:
                with (args.out / "groups.jsonl").open("w", encoding="utf-8") as out:
                    for i in range(0, 4200, 4):
                        print(json.dumps([p for p, _, _ in jobs[i : i + 4]]), file=out)
            for mode in modes:
                rng = Random(f"{mode}/{seed}")
                rows = jobs if mode == "clean" else [(perturb(p, rng, mode), e, d) for p, e, d in jobs]
                results[mode].append(compare(rows, models, shadows))
        for mode in modes:
            print(json.dumps({mode: summarize(results[mode])}), flush=True)
        if args.stress:
            for app in (*OFFICE, "media"):
                rows = homogeneous(app, args.first)
                print(json.dumps({app: summarize([compare(rows, models, shadows)])}), flush=True)


if __name__ == "__main__":
    main()
