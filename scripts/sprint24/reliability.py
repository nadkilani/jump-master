"""Blend a local rate estimate with a web-trained verifier scheduler.

This is a shadow ranking experiment. No branch can verify an outcome,
modify the observation stream or grant permission to act.
"""

import argparse
import json
from math import erf, sqrt
from pathlib import Path
from statistics import median

import numpy as np
from threadpoolctl import threadpool_limits

from .slots import _eta, _jobs
from .uncertainty import fit, matrix, useful
from .window import train

POLICIES = ("eta", "boosted", "direct", "local", "group", "group_eta")


def meter(prefix):
    """Return a window score and a weight. Zero weight means use the learned prior."""
    recent = prefix[-8:]
    if any(not busy or warning or retries or noise for _, _, busy, warning, retries, noise in recent):
        return 0.0, 0.0
    points = [(t, p) for t, p, *_ in recent if p >= 0]
    if len(points) < 4 or not 0 < recent[-1][1] < 1:
        return 0.0, 0.0
    steps = [b - a for (_, a), (_, b) in zip(points, points[1:])]
    if min(steps) < 0 or steps[-1] <= 0 or sum(s > 0 for s in steps) < 3:
        return 0.0, 0.0
    slopes = [(q - p) / (b - a) for i, (a, p) in enumerate(points) for b, q in points[i + 1 :]]
    speed = median(slopes)
    if speed <= 0:
        return 0.0, 0.0
    scatter = 1.4826 * median(abs(s - speed) for s in slopes) / speed
    eta = (1 - points[-1][1]) / speed
    # Approximate a distribution over arrival, allowing an extra sample
    # of jitter. This penalizes jobs arriving before the slot can help.
    period = (points[-1][0] - points[0][0]) / (len(points) - 1)
    spread = sqrt(2 * (period**2 + (eta * scatter) ** 2))
    mass = (erf((500 - eta) / spread) - erf((100 - eta) / spread)) / 2
    return mass, min(1.0, len(points) / 6) / (1 + 4 * scatter)


def blend(prefixes, direct, eta):
    """Use observed reliability locally or require support across all four jobs."""
    mass, weights = np.array([meter(p) for p in prefixes]).T
    local = direct + weights * (mass - direct)
    supported = (weights.reshape(-1, 4) > 0).all(axis=1).repeat(4)
    return local, np.where(supported, local, direct), np.where(supported, eta, direct)


def override(prefixes, direct, eta, local, routed):
    """Use the rate rule only if the learned favorite may finish too early.

    Use one mean sampling interval as the uncertainty margin above the
    minimum useful lead. Only act on a supported favorite. The stricter
    variant also requires support on every other job in the group.
    """
    risk = []
    for index, offset in enumerate(direct.reshape(-1, 4).argmax(axis=1)):
        i = index * 4 + offset
        recent = prefixes[i][-8:]
        period = (recent[-1][0] - recent[0][0]) / max(1, len(recent) - 1)
        risk.append(-eta[i] <= 100 + period and meter(recent)[1] > 0)
    switch = np.repeat(risk, 4)
    return np.where(switch, local, direct), np.where(switch, routed, direct)


def evaluate(rows, model, *, early=False):
    if not rows or len(rows) % 8:
        raise ValueError("expected complete pairs of groups")
    prefixes = [p for p, _, _ in rows]
    eta = np.array([-_eta(p) for p in prefixes])
    base = fit("base").predict_proba(matrix(rows, "base"))[:, 1]
    direct = model.predict_proba(matrix(rows, "robust_masked"))[:, 1]
    scores = (eta, base, direct, *blend(prefixes, direct, eta))
    if early:
        scores += override(prefixes, direct, eta, scores[3], scores[4])
    choices = np.stack([v.reshape(-1, 4).argmax(axis=1) for v in scores], axis=1)
    selected = choices + np.arange(len(choices))[:, None] * 4
    valid = useful(rows)
    failed = valid & np.array([e == "failed" for _, e, _ in rows])
    counts = np.stack([valid[selected], failed[selected], choices != choices[:, [2]]], axis=-1)
    possible = valid.reshape(-1, 4).any(axis=1)
    return possible, counts


def report(blocks, *, early=False):
    names = POLICIES + ("early_local", "early_group") if early else POLICIES
    return paired_report(blocks, names)


def paired_report(blocks, names, *, references=POLICIES[:3], cluster=2):
    """Preserve the ETA, boosted, direct reference order for every comparison."""
    if names[:3] != POLICIES[:3]:
        raise ValueError("unexpected reference order")
    possible, counts = (np.concatenate(a) for a in zip(*blocks))
    # Resample the same matched blocks for the primary score and failure checks.
    columns = np.column_stack([possible, counts[:, :, 0], counts[:, :, 1]])
    pairs = columns.reshape(-1, cluster, 1 + 2 * len(names)).sum(axis=1)
    rng = np.random.default_rng(621)
    draws = np.array([pairs[rng.integers(len(pairs), size=len(pairs))].sum(axis=0) for _ in range(2000)])
    failed = draws[:, 1 + len(names) :]
    draws = draws[draws[:, 0] > 0]
    result = {"slots": len(counts), "opportunities": int(possible.sum())}
    for i, policy in enumerate(names):
        hits, errors, changes = counts[:, i].sum(axis=0).tolist()
        record = {"hits": hits, "failed_hits": errors, "different_from_direct": changes}
        # Two policies may find equally many failures in different groups.
        reference, candidate = counts[:, 2, 1], counts[:, i, 1]
        record["failed_gains"] = int(np.sum(candidate & ~reference))
        record["failed_losses"] = int(np.sum(reference & ~candidate))
        difference = 1000 * (failed[:, i] - failed[:, 2]) / len(counts)
        record["failed_per_1000_vs_direct"] = np.quantile(difference, [0.025, 0.975]).round(3).tolist()
        for ref in references:
            j = names.index(ref)
            if len(draws):
                delta = 100 * (draws[:, i + 1] - draws[:, j + 1]) / draws[:, 0]
                record[f"points_vs_{ref}"] = np.quantile(delta, [0.025, 0.975]).round(3).tolist()
        result[policy] = record
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=int, default=1804)
    parser.add_argument("--root", type=Path, help="parent of pipeline/ and shift/ from the download workers")
    args = parser.parse_args()
    if not 1804 <= args.first <= 99999980:
        parser.error("use twenty fresh development seeds below the blind range")
    with threadpool_limits(limits=1):
        models = train(32000, 201)
        if args.root:
            from .transfer_stress import score

            # Score the pre-registered comparison first with the same fitted
            # models. Avoid repeating a fit just to add the new policies.
            score(args.root / "shift", models=models)
            for name in ("pipeline", "shift"):
                blocks = []
                for i in range(12):
                    filename = f"batch{i}" if name == "pipeline" else str(46000 + 256 * i)
                    lines = (args.root / name / f"{filename}.jsonl").read_text().splitlines()
                    if len(lines) > 256 or (name == "pipeline" and len(lines) != 256):
                        raise ValueError("unexpected batch length")
                    if lines:
                        blocks.append(evaluate([json.loads(s) for s in lines], models[0]))
                print(json.dumps({name: report(blocks)}), flush=True)
        for first in (args.first, args.first + 10):
            blocks = [evaluate(list(_jobs(seed, 2000)), models[0]) for seed in range(first, first + 10)]
            print(json.dumps({str(first): report(blocks)}), flush=True)


if __name__ == "__main__":
    main()
