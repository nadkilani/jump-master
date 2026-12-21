"""Can meter precision align slot probabilities without changing the underlying ranker?

Offline development replay. Resolution is known to the synthetic adapter.
Both views of a transfer stay in the same uncertainty block.
"""

import argparse
import json
from pathlib import Path
from random import Random

import numpy as np
from sklearn.linear_model import LogisticRegression
from threadpoolctl import threadpool_limits

from . import source_mix as mix
from .adapt import batches
from .distill import calibration
from .reliability import paired_report
from .shadow import FailureRank, Shadow
from .uncertainty import useful

TRAIN_BINS = (5, 10, 20)
UNSEEN = tuple(n for n in range(3, 41) if n not in TRAIN_BINS)
NAMES = mix.NAMES + ("dual", "precision")


def coarse(prefix, bins):
    return [(t, int(p * bins) / bins if p >= 0 else p, *rest) for t, p, *rest in prefix]


def views(rows, seed, varied):
    """Reuse the exact same complementary assignments as the decile control."""
    rng = Random(f"meter-precision/{seed}")
    for i, (exact, row) in enumerate(mix.assignments(rows, seed)):
        if exact or not varied:
            yield 0 if exact else 10, row
        else:
            # Quantize from the original, never from the already rounded view.
            prefix, event, delay = rows[4 * (i // 8) + i % 4]
            bins = rng.choice(UNSEEN)
            yield bins, (coarse(prefix, bins), event, delay)


def features(prefixes, bins, pooled):
    """A shared intercept and slope, with deviations for uncertain readings."""
    x = mix.logits(pooled).ravel()
    widths, relative = [], []
    for p, n in zip(prefixes, bins, strict=True):
        progress = p[-1][1]
        width = 1 / n if n and 0 <= progress < 1 else 0
        widths.append(10 * width)  # scale in deciles
        relative.append(min(1.0, width / (1 - progress)) if width else 0)
    return np.column_stack((x, widths, x * widths, relative, x * relative))


def fit(root, mixed):
    exact, offset = mix.calibrate(root, mixed)
    prior = [r for key in mix.LINKS[:2] for batch in batches(root, key) for r in batch]
    y = useful(prior)
    matrices = []
    for n in (0, *TRAIN_BINS):
        prefixes = [coarse(p, n) if n else p for p, _, _ in prior]
        scores = [mixed.probability(p) for p in prefixes]
        matrices.append(features(prefixes, [n] * len(prior), scores))
    # Each historical transfer contributes one exact and one coarse example
    # by weight, irrespective of the number of rounded views.
    k = len(TRAIN_BINS)
    rounded = LogisticRegression(C=1 / k).fit(np.vstack(matrices[1:])[:, :1], np.tile(y, k))
    weights = np.repeat([1] + [1 / k] * k, len(prior))
    precision = LogisticRegression().fit(np.vstack(matrices), np.tile(y, k + 1), sample_weight=weights)
    return exact, offset, rounded, precision


def score(prefixes, bins, boosted, rank, mixed, exact, offset, rounded, precision):
    byte = bins == 0
    controls = mix.scores(prefixes, byte, boosted, rank, mixed, exact, offset)
    x = features(prefixes, bins, controls[:, NAMES.index("mixed")])
    dual = controls[:, NAMES.index("calibrated")].copy()
    dual[~byte] = rounded.predict_proba(x[~byte, :1])[:, 1]
    return np.column_stack((controls, dual, precision.predict_proba(x)[:, 1]))


def evaluate(rows, seed, models, *, varied):
    bins, jobs = zip(*views(rows, seed, varied))
    values = score([p for p, _, _ in jobs], np.array(bins), *models)
    chosen = values.reshape(-1, 4, len(NAMES)).argmax(axis=1)
    selected = chosen + np.arange(len(chosen))[:, None] * 4
    valid = useful(jobs)
    failed = valid & np.array([e == "failed" for _, e, _ in jobs])
    counts = np.stack((valid[selected], failed[selected], chosen != chosen[:, [2]]), axis=-1)
    byte = np.array(bins) == 0
    return (valid.reshape(-1, 4).any(axis=1), counts), byte[selected], byte, valid, values


def summarize(blocks):
    matched, picked, byte, valid, scores = zip(*blocks)
    references = NAMES[:4] + ("routed", "offset", "dual")
    result = paired_report(matched, NAMES, references=references, cluster=4)
    picked, byte, valid, scores = map(np.concatenate, (picked, byte, valid, scores))
    counts = np.concatenate([c for _, c in matched])
    result["unique_transfers"] = int(byte.sum())
    for source, mask, picks in (("byte", byte, picked), ("coarse", ~byte, ~picked)):
        result[source + "_opportunities"] = int((valid & mask).reshape(-1, 4).any(1).sum())
        failed = picks & counts[:, :, 1]
        ready = picks & counts[:, :, 0] & ~failed
        for i, name in enumerate(NAMES):
            record = {"picks": int(picks[:, i].sum())}
            for label, outcomes in (("failed", failed), ("ready", ready)):
                ref, current = outcomes[:, NAMES.index("mixed")], outcomes[:, i]
                record[label + "_hits"] = int(current.sum())
                record[label + "_gains_vs_mixed"] = int((current & ~ref).sum())
                record[label + "_losses_vs_mixed"] = int((ref & ~current).sum())
            if name not in ("eta", "failure_rank"):
                record.update(calibration(valid[mask], scores[mask, i]))
            result[name][source] = record
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args().root
    boosted = Shadow.load((root / "portable/boosted.json").read_bytes())
    rank = FailureRank.load((root / "rank/rank.json").read_bytes())
    mixed = Shadow.load((root / "replication/mixed.json").read_bytes())
    with threadpool_limits(limits=1):
        models = (boosted, rank, mixed, *fit(root, mixed))
        for mode in ("decile", "varied"):
            combined = []
            for j, link in enumerate(mix.LINKS):
                blocks = []
                for i in range(8):
                    seed = 100000 + 10000 * j + 256 * i
                    path = root / "competition" / f"{seed}.jsonl"
                    rows = [json.loads(s) for s in path.read_text().splitlines()]
                    if len(rows) > 256:
                        raise ValueError("oversized batch")
                    blocks.append(evaluate(rows, seed, models, varied=mode == "varied"))
                report = summarize(blocks)
                report["discarded"] = 2048 - report["unique_transfers"]
                print(json.dumps({mode: {link: report}}), flush=True)
                combined.extend(blocks)
            print(json.dumps({mode: {"combined": summarize(combined)}}), flush=True)


if __name__ == "__main__":
    main()
