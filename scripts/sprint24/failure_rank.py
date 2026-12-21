"""Give a useful failure check 1.5 times the rank weight of a useful success.

Only the auxiliary classifier is fitted. The primary metric still credits
both equally. One speculative slot never replaces any actual failure check.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits

from .adapt import batches, rebase
from .distill import ROBUST, export
from .observations import encode
from .reliability import paired_report
from .shadow import FailureRank, Shadow
from .slots import _eta, _jobs
from .uncertainty import matrix, useful
from .window import training_rows

NAMES = ("eta", "boosted", "direct", "failure_rank")


def train():
    """Estimate P(failed | useful, prefix) on the useful subset of direct's web rows."""
    rows = training_rows(32000, 201)
    order = np.random.default_rng(201).permutation(len(rows))
    subset = [rows[i] for i in order[useful(rows)[order]]]
    labels = np.array([event == "failed" for _, event, _ in subset])
    model = HistGradientBoostingClassifier(max_leaf_nodes=15, random_state=42)
    model.fit(matrix(subset, ROBUST), labels)
    return model, {"web": len(rows), "useful": len(subset), "failed": int(labels.sum())}


def pack(direct_path, conditional):
    data = {
        "schema": FailureRank.schema,
        "useful": json.loads(direct_path.read_bytes()),
        "conditional": json.loads(export(conditional, ROBUST)),
    }
    return json.dumps(data, allow_nan=False, separators=(",", ":")).encode()


def choices(prefixes, boosted, direct, conditional, mixed=None, packed=None):
    """Rank within each group. The weighted score can exceed one."""
    eta = np.array([-_eta(p) for p in prefixes])
    base = np.array([boosted.probability(p) for p in prefixes])
    p_useful = np.array([direct.probability(p) for p in prefixes])
    q = conditional.predict_proba(np.array([encode(p, ROBUST) for p in prefixes]))[:, 1]
    scores = (eta, base, p_useful, p_useful * (1 + 0.5 * q))
    if packed is not None:
        actual = np.array([packed.score(p) for p in prefixes])
        np.testing.assert_allclose(actual, scores[3], rtol=0, atol=1e-12)
        np.testing.assert_array_equal(actual.reshape(-1, 4).argmax(1), scores[3].reshape(-1, 4).argmax(1))
    if mixed is not None:
        p_mixed = np.array([mixed.probability(p) for p in prefixes])
        scores += (p_mixed, p_mixed * (1 + 0.5 * q))
    return np.column_stack([s.reshape(-1, 4).argmax(axis=1) for s in scores])


def evaluate(rows, models):
    if not rows or len(rows) % 8:
        raise ValueError("expected complete pairs of groups")
    picks = choices([p for p, _, _ in rows], *models)
    selected = picks + np.arange(len(picks))[:, None] * 4
    eligible = useful(rows)
    failed = eligible & np.array([event == "failed" for _, event, _ in rows])
    counts = np.stack([eligible[selected], failed[selected], picks != picks[:, [2]]], axis=-1)
    return eligible.reshape(-1, 4).any(axis=1), counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, required=True, help="directory containing boosted.json and direct.json")
    parser.add_argument("--first", type=int, default=1898)
    parser.add_argument("--root", type=Path, help="also replay stable, variable and burst transfers")
    parser.add_argument(
        "--mixed", type=Path, help="replicate with a frozen mixed model, late watches and new transfers"
    )
    parser.add_argument("--export-rank", type=Path, help="check and save the direct + conditional ranker")
    args = parser.parse_args()
    if not 1898 <= args.first <= 99999990:
        parser.error("use ten fresh development seeds below the blind range")
    if args.mixed and (not args.root or args.first < 1912):
        parser.error("replication requires the transfer root and fresh seeds")
    boosted, direct = (Shadow.load((args.models / f"{name}.json").read_bytes()) for name in NAMES[1:3])
    if (boosted.encoder, direct.encoder) != ("base", ROBUST):
        parser.error("expected the frozen boosted and direct encoders")
    with threadpool_limits(limits=1):
        conditional, sizes = train()
        print(json.dumps({"training": sizes, "first": args.first}), flush=True)
        mixed = packed = None
        if args.export_rank:
            payload = pack(args.models / "direct.json", conditional)
            packed = FailureRank.load(payload)
        names = NAMES
        cohorts = (("stable", 1536), ("variable", 1536), ("burst", 3072))
        if args.mixed:
            mixed = Shadow.load(args.mixed.read_bytes())
            if mixed.encoder != ROBUST:
                parser.error("wrong mixed model encoder")
            names += ("mixed", "mixed_failure_rank")
            cohorts = (("replication", 3072),)

        models = boosted, direct, conditional, mixed, packed

        def report(data):
            references = names[:3] + (("mixed",) if args.mixed else ())
            return paired_report(data, names, references=references)

        clean, late = [], []
        for seed in range(args.first, args.first + 10):
            rows = list(_jobs(seed, 2000))
            clean.append(evaluate(rows, models))
            if args.mixed:
                late.append(evaluate(rebase(rows), models))
        print(json.dumps({"clean": report(clean)}), flush=True)
        if late:
            print(json.dumps({"late": report(late)}), flush=True)
        if args.root:
            for cohort, total in cohorts:
                blocks = [evaluate(rows, models) for rows in batches(args.root, cohort)]
                result = report(blocks)
                result["discarded"] = total - 4 * result["slots"]
                print(json.dumps({cohort: result}), flush=True)
        if args.export_rank:
            args.export_rank.write_bytes(payload)


if __name__ == "__main__":
    main()
