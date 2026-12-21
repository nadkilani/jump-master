"""Can an observed byte count compete fairly with a visual progress estimate?

Offline transfer diagnostic only. Each source contributes two pending jobs
per group. Source is a property of the sensor, never a guess from page text.
"""

import argparse
import json
from pathlib import Path
from random import Random

import numpy as np
from scipy.optimize import brentq
from scipy.special import expit, logit
from sklearn.linear_model import LogisticRegression
from threadpoolctl import threadpool_limits

from .adapt import batches
from .distill import calibration
from .reliability import paired_report
from .shadow import FailureRank, Shadow
from .slots import _eta, _jobs
from .uncertainty import useful

LINKS = ("stable", "variable", "burst")
NAMES = ("eta", "boosted", "direct", "mixed", "failure_rank", "routed", "calibrated", "offset")


def logits(scores):
    return logit(np.clip(scores, 1e-6, 1 - 1e-6)).reshape(-1, 1)


def calibrate(root, mixed):
    # 60000 and 70000 are now development data. The mixed model itself
    # saw 30000 and 46000 only. Never fit on a new competition block.
    prior = [r for key in LINKS[:2] for batch in batches(root, key) for r in batch]
    x = logits([mixed.probability(p) for p, _, _ in prior])
    valid = useful(prior)
    if not 0 < valid.mean() < 1:
        raise ValueError("need both classes in calibration data")
    # At the maximum likelihood intercept, mean prediction equals the observed rate.
    offset = brentq(lambda b: expit(x + b).mean() - valid.mean(), -50, 50)
    return LogisticRegression().fit(x, valid), offset


def interleave(transfers, seed):
    if not transfers or len(transfers) % 8:
        raise ValueError("expected complete transfer blocks")
    rng = Random(f"source-mix/{seed}")
    visual = iter(_jobs(seed, len(transfers) // 4))
    for i in range(0, len(transfers), 2):
        group = [(True, row) for row in transfers[i : i + 2]] + [(False, next(visual)) for _ in range(2)]
        rng.shuffle(group)
        yield from group


def assignments(rows, seed):
    """Every job keeps its position, once exact and once rounded down to deciles."""
    if not rows or len(rows) % 8:
        raise ValueError("expected complete eight-transfer blocks")
    rng = Random(f"sensor-swap/{seed}")
    for i in range(0, len(rows), 4):
        exact = rng.sample(range(4), 2)
        for swap in (False, True):
            for j, (prefix, event, delay) in enumerate(rows[i : i + 4]):
                byte = (j in exact) != swap
                if not byte:
                    prefix = [(t, int(p * 10) / 10, *signals) for t, p, *signals in prefix]
                yield byte, (prefix, event, delay)


def scores(prefixes, byte, boosted, rank, mixed, mapping, offset):
    """No labels or future delays cross this boundary."""
    eta = np.array([-_eta(p) for p in prefixes])
    base = np.array([boosted.probability(p) for p in prefixes])
    direct = np.array([rank.useful.probability(p) for p in prefixes])
    pooled = np.array([mixed.probability(p) for p in prefixes])
    weighted = np.array([rank.score(p) for p in prefixes])
    routed = np.where(byte, pooled, direct)
    adjusted = routed.copy()
    adjusted[byte] = mapping.predict_proba(logits(pooled[byte]))[:, 1]
    shifted = routed.copy()
    shifted[byte] = expit(logits(pooled[byte]).ravel() + offset)
    return np.column_stack([eta, base, direct, pooled, weighted, routed, adjusted, shifted])


def evaluate(transfers, seed, models, *, swap=False):
    groups = assignments if swap else interleave
    source, rows = zip(*groups(transfers, seed))
    byte = np.array(source)
    values = scores([p for p, _, _ in rows], byte, *models)
    chosen = values.reshape(-1, 4, len(NAMES)).argmax(axis=1)
    selected = chosen + np.arange(len(chosen))[:, None] * 4
    valid = useful(rows)
    failed = valid & np.array([e == "failed" for _, e, _ in rows])
    counts = np.stack([valid[selected], failed[selected], chosen != chosen[:, [2]]], axis=-1)
    opportunities = np.stack([(valid & mask).reshape(-1, 4).any(1) for mask in (byte, ~byte)], axis=1)
    return (valid.reshape(-1, 4).any(axis=1), counts), byte[selected], valid[byte], values[byte, -3:], opportunities


def summarize(blocks):
    matched, byte_picks, labels, estimates, opportunities = zip(*blocks)
    # Eight concurrent downloads contribute to four adjacent groups.
    result = paired_report(matched, NAMES, references=NAMES[:4] + ("routed", "offset"), cluster=4)
    picks = np.concatenate(byte_picks)
    counts = np.concatenate([c for _, c in matched])
    result["unique_transfers"] = 2 * result["slots"]
    for j, (sensor, picked) in enumerate((("byte", picks), ("visual", ~picks))):
        result[sensor + "_opportunities"] = int(np.concatenate(opportunities)[:, j].sum())
        failures = picked & counts[:, :, 1]
        parent = failures[:, NAMES.index("routed")]
        for i, name in enumerate(NAMES):
            result[name][sensor] = dict(
                picks=int(picked[:, i].sum()),
                hits=int((picked[:, i] & counts[:, i, 0]).sum()),
                failed_hits=int(failures[:, i].sum()),
                failed_gains_vs_routed=int((failures[:, i] & ~parent).sum()),
                failed_losses_vs_routed=int((~failures[:, i] & parent).sum()),
            )
    for name, p in zip(NAMES[-3:], np.concatenate(estimates).T, strict=True):
        result[name]["byte_calibration"] = calibration(np.concatenate(labels), p)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--swap", action="store_true", help="paired exact and decile meters on the same jobs")
    args = parser.parse_args()
    root = args.root
    boosted = Shadow.load((root / "portable/boosted.json").read_bytes())
    rank = FailureRank.load((root / "rank/rank.json").read_bytes())
    mixed = Shadow.load((root / "replication/mixed.json").read_bytes())
    with threadpool_limits(limits=1):
        mapping, offset = calibrate(root, mixed)
        print(json.dumps(dict(offset=offset, slope=mapping.coef_.item(), intercept=mapping.intercept_.item())))
        all_blocks = []
        for j, link in enumerate(LINKS):
            blocks = []
            for i in range(8):
                start = 100000 + 10000 * j + 256 * i
                path = root / "competition" / f"{start}.jsonl"
                rows = [json.loads(line) for line in path.read_text().splitlines()]
                if len(rows) > 256:
                    raise ValueError("oversized batch")
                seed = start if args.swap else 1924 + 8 * j + i
                blocks.append(evaluate(rows, seed, (boosted, rank, mixed, mapping, offset), swap=args.swap))
            summary = summarize(blocks)
            summary["discarded"] = 2048 - 2 * summary["slots"]
            print(json.dumps({link: summary}), flush=True)
            all_blocks.extend(blocks)
        print(json.dumps({"combined": summarize(all_blocks)}))


if __name__ == "__main__":
    main()
