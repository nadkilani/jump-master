"""Can an observed byte count compete fairly with a visual progress estimate?

Offline transfer diagnostic only. Each source contributes two pending jobs
per group. Source is a property of the sensor, never a guess from page text.
"""

import argparse
import json
from pathlib import Path
from random import Random

import numpy as np
from scipy.special import logit
from sklearn.linear_model import LogisticRegression
from threadpoolctl import threadpool_limits

from .adapt import batches
from .distill import calibration
from .reliability import paired_report
from .shadow import FailureRank, Shadow
from .slots import _eta, _jobs
from .uncertainty import useful

LINKS = ("stable", "variable", "burst")
NAMES = ("eta", "boosted", "direct", "mixed", "failure_rank", "routed", "calibrated")


def logits(scores):
    return logit(np.clip(scores, 1e-6, 1 - 1e-6)).reshape(-1, 1)


def calibrate(root, mixed):
    # 60000 and 70000 are now development data. The mixed model itself
    # saw 30000 and 46000 only. Never fit on a new competition block.
    prior = [r for key in LINKS[:2] for batch in batches(root, key) for r in batch]
    x = logits([mixed.probability(p) for p, _, _ in prior])
    return LogisticRegression().fit(x, useful(prior))


def interleave(transfers, seed):
    if not transfers or len(transfers) % 8:
        raise ValueError("expected complete transfer blocks")
    rng = Random(f"source-mix/{seed}")
    visual = iter(_jobs(seed, len(transfers) // 4))
    for i in range(0, len(transfers), 2):
        group = [(True, row) for row in transfers[i : i + 2]] + [(False, next(visual)) for _ in range(2)]
        rng.shuffle(group)
        yield from group


def scores(prefixes, byte, boosted, rank, mixed, mapping):
    """No labels or future delays cross this boundary."""
    eta = np.array([-_eta(p) for p in prefixes])
    base = np.array([boosted.probability(p) for p in prefixes])
    direct = np.array([rank.useful.probability(p) for p in prefixes])
    pooled = np.array([mixed.probability(p) for p in prefixes])
    weighted = np.array([rank.score(p) for p in prefixes])
    routed = np.where(byte, pooled, direct)
    adjusted = routed.copy()
    adjusted[byte] = mapping.predict_proba(logits(pooled[byte]))[:, 1]
    return np.column_stack([eta, base, direct, pooled, weighted, routed, adjusted])


def evaluate(transfers, seed, models):
    source, rows = zip(*interleave(transfers, seed))
    byte = np.array(source)
    values = scores([p for p, _, _ in rows], byte, *models)
    chosen = values.reshape(-1, 4, len(NAMES)).argmax(axis=1)
    selected = chosen + np.arange(len(chosen))[:, None] * 4
    valid = useful(rows)
    failed = valid & np.array([e == "failed" for _, e, _ in rows])
    counts = np.stack([valid[selected], failed[selected], chosen != chosen[:, [2]]], axis=-1)
    return (valid.reshape(-1, 4).any(axis=1), counts), byte[selected], valid[byte], values[byte, -2:]


def summarize(blocks):
    matched, byte_picks, labels, estimates = zip(*blocks)
    # Eight concurrent downloads contribute to four adjacent groups.
    result = paired_report(matched, NAMES, references=NAMES[:4] + ("routed",), cluster=4)
    picks = np.concatenate(byte_picks)
    hits = np.concatenate([counts[:, :, 0] for _, counts in matched])
    for i, name in enumerate(NAMES):
        result[name].update(byte_picks=int(picks[:, i].sum()), byte_hits=int((picks & hits)[:, i].sum()))
    for name, p in zip(NAMES[-2:], np.concatenate(estimates).T, strict=True):
        result[name]["byte_calibration"] = calibration(np.concatenate(labels), p)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    root = args.root
    boosted = Shadow.load((root / "portable/boosted.json").read_bytes())
    rank = FailureRank.load((root / "rank/rank.json").read_bytes())
    mixed = Shadow.load((root / "replication/mixed.json").read_bytes())
    with threadpool_limits(limits=1):
        mapping = calibrate(root, mixed)
        print(json.dumps(dict(slope=mapping.coef_.item(), intercept=mapping.intercept_.item())))
        all_blocks = []
        for j, link in enumerate(LINKS):
            blocks = []
            for i in range(8):
                offset = 100000 + 10000 * j + 256 * i
                path = root / "competition" / f"{offset}.jsonl"
                rows = [json.loads(line) for line in path.read_text().splitlines()]
                if len(rows) > 256:
                    raise ValueError("oversized batch")
                blocks.append(evaluate(rows, 1924 + 8 * j + i, (boosted, rank, mixed, mapping)))
            summary = summarize(blocks)
            summary["discarded"] = 2048 - 2 * summary["slots"]
            print(json.dumps({link: summary}), flush=True)
            all_blocks.extend(blocks)
        print(json.dumps({"combined": summarize(all_blocks)}))


if __name__ == "__main__":
    main()
