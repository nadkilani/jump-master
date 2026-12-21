"""Can a spare read shorten the wait for evidence when notifications are late?

Offline counterfactual only. Keep the original four-job slot label and report
it separately from the value of one read between fixed checks at 100 and 500.
No dispatch, desktop connection, suppression of ordinary checks or retries.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

from .adapt import batches, rebase
from .distill import ROBUST, homogeneous
from .profile_shift import randomized_rows
from .reliability import paired_report
from .shadow import Shadow
from .slots import OFFICE, _eta, _jobs
from .temporal import inputs, train_net
from .uncertainty import matrix, useful

TIMES = np.arange(150, 500, 50)
NAMES = ("eta", "boosted", "direct", "forecast", "joint")
PLANS = NAMES + ("midpoint", "extrapolate", "timed_boosted", "timed_forecast")


def targets(rows):
    """First head predicts the original useful window, the rest cumulative incidence."""
    delay = np.array([d for _, _, d in rows])
    return useful(rows)[:, None] & (delay[:, None] <= np.r_[500, TIMES])


def design(rows):
    return inputs((p for p, _, _ in rows), matrix(rows, ROBUST))


def standardize(x, center, scale):
    return np.clip((x - center) / scale, -5, 5)


def train(root, seed, *, transfers=False):
    rows = randomized_rows(32000, seed)
    prior = []
    if transfers:
        from .budget import replace

        prior = [r for key in ("prior_stable", "prior_variable") for block in batches(root, key) for r in block]
        rows = replace(rows, prior, seed)
    validation = randomized_rows(2000, 1000000 + seed)
    x = design(rows)
    center = x.mean(0)
    scale = np.maximum(x.std(0), 0.05)
    model, stats = train_net(
        standardize(x, center, scale),
        targets(rows),
        standardize(design(validation), center, scale),
        useful(validation),
        seed,
    )
    # Give each static baseline its own best web validation time among
    # the jobs it actually selected. No transfer jobs enter this choice.
    readers = [Shadow.load((root / "portable" / f"{n}.json").read_bytes()) for n in ("boosted", "direct")]
    provisional = model, center, scale, np.full(4, 300), *readers
    picks, _, _ = decide([p for p, _, _ in validation], design(validation), provisional)
    gain = targets(validation)[:, 1:] * (500 - TIMES)
    fixed = TIMES[gain[picks[:, :4]].mean(axis=0).argmax(axis=1)]
    print(
        json.dumps(
            dict(seed=seed, historical=len(prior), fixed=dict(zip(NAMES[:4], fixed.tolist(), strict=True)), **stats)
        ),
        flush=True,
    )
    return model, center, scale, fixed, *readers


def incidence(predictions):
    """Rearrange crossing heads monotonically and bound them by total incidence."""
    if predictions.ndim != 2 or predictions.shape[1] != 1 + len(TIMES):
        raise ValueError("expected the eight cumulative heads")
    if not ((predictions >= 0) & (predictions <= 1)).all():
        raise ValueError("invalid probabilities")
    return np.minimum(predictions[:, :1], np.sort(predictions[:, 1:], axis=1))


def value(predictions):
    return incidence(predictions) * (500 - TIMES)


def median_time(predictions):
    """Midpoint of the first bin crossing half the predicted useful mass."""
    return 125 + 50 * (incidence(predictions) < predictions[:, :1] / 2).sum(axis=1)


def decide(prefixes, x, models):
    """Only observed measurements enter the ranker and timing decisions."""
    model, center, scale, fixed, boosted, direct = models
    estimates = model.predict_proba(standardize(x, center, scale))
    gain = value(estimates)
    eta = np.array([_eta(p) for p in prefixes])
    scores = np.column_stack(
        [
            -eta,
            [boosted.probability(p) for p in prefixes],
            [direct.probability(p) for p in prefixes],
            estimates[:, 0],
            gain.max(axis=1),
        ]
    )
    pick = scores.reshape(-1, 4, len(NAMES)).argmax(axis=1) + np.arange(len(x) // 4)[:, None] * 4
    boost = pick[:, 1]
    # First five select independently. The remaining four isolate time choice
    # while retaining the exact same boosted or forecast job.
    jobs = np.column_stack([pick, boost, boost, boost, pick[:, 3]])
    times = np.full_like(jobs, 300)
    times[:, :4] = fixed
    times[:, PLANS.index("extrapolate")] = np.where(
        np.isfinite(eta[boost]), np.clip(np.ceil(eta[boost] / 50) * 50, 150, 450), fixed[1]
    )
    for name in ("joint", "timed_boosted", "timed_forecast"):
        i = PLANS.index(name)
        times[:, i] = TIMES[gain[jobs[:, i]].argmax(axis=1)]
    return jobs, times, estimates


def saved(hit, delay, time, lag):
    """An observation can only help between the event and its ordinary evidence."""
    return np.where(hit & (delay <= time), np.maximum(0, np.minimum(delay + lag, 500) - time), 0)


def evaluate(rows, models):
    if not rows or len(rows) % 8:
        raise ValueError("need complete paired groups")
    jobs, times, predicted = decide([p for p, _, _ in rows], design(rows), models)
    truth = useful(rows)
    hit = truth[jobs]
    failed = hit & np.array([e == "failed" for _, e, _ in rows])[jobs]
    delay = np.array([d for _, _, d in rows])[jobs]
    counts = np.stack([hit, failed, jobs != jobs[:, [2]]], axis=-1)
    matched = truth.reshape(-1, 4).any(axis=1), counts[:, : len(NAMES)]
    late = saved(hit, delay, times, 500)
    fast = saved(hit, delay, times, 50)
    observed = np.array([d for _, _, d in rows])[truth]
    errors = np.column_stack([abs(median_time(predicted)[truth] - observed), abs(300 - observed)])
    return matched, late, fast, late * failed, ((predicted[:, 0] - truth) ** 2).mean(), errors


def delta(values):
    """Normal interval over independent pairs of four-job groups."""
    pairs = values.reshape(-1, 2).mean(axis=1)
    if len(pairs) < 2:
        raise ValueError("expected multiple group pairs")
    mean = float(pairs.mean())
    radius = 1.96 * float(pairs.std(ddof=1)) / np.sqrt(len(pairs))
    return [round(float(v), 4) for v in (mean, mean - radius, mean + radius)]


def report(blocks):
    matched, late, fast, failed, loss, errors = zip(*blocks)
    result = paired_report(matched, NAMES, references=NAMES[:4])
    conditional = np.concatenate(errors)
    result["useful_jobs"] = len(conditional)
    if len(conditional):
        result["conditional_mae_ms"], result["midpoint_mae_ms"] = conditional.mean(axis=0).tolist()
    result["forecast_brier"] = float(np.average(loss, weights=[len(m[0]) for m in matched]))
    late, fast, failed = map(np.concatenate, (late, fast, failed))
    for i, name in enumerate(PLANS):
        base = 3 if name == "timed_forecast" else 1
        result.setdefault(name, {}).update(
            earlier=int((late[:, i] > 0).sum()),
            earlier_failed=int((failed[:, i] > 0).sum()),
            fallback_ms=float(late[:, i].mean()),
            lag50_ms=float(fast[:, i].mean()),
            reference=NAMES[base],
            fallback_delta=delta(late[:, i] - late[:, base]),
            lag50_delta=delta(fast[:, i] - fast[:, base]),
        )
    return result


def compare(clean, mixed):
    """Do not confound changes of job with changes of read time."""
    result = {"clean": report(clean), "mixed": report(mixed)}
    for left, right in zip(clean, mixed, strict=True):
        # Validate identical opportunities, reference outcomes and baseline
        # timing. The validation corpus for those controls has not changed.
        np.testing.assert_array_equal(left[0][0], right[0][0])
        np.testing.assert_array_equal(left[0][1][:, :3], right[0][1][:, :3])
        np.testing.assert_array_equal(left[1][:, :3], right[1][:, :3])
    for key in ("timed_boosted", "joint"):
        i = PLANS.index(key)
        result[key] = {
            label: delta(np.concatenate([b[j][:, i] - a[j][:, i] for a, b in zip(clean, mixed, strict=True)]))
            for j, label in ((1, "fallback_delta"), (2, "lag50_delta"))
        }
    return result


def experiment(root, seed, first, *, paired=False):
    models = train(root, seed)
    mixed = train(root, seed, transfers=True) if paired else None

    def emit(key, groups):
        clean, other = [], []
        for rows in groups:
            clean.append(evaluate(rows, models))
            if mixed is not None:
                other.append(evaluate(rows, mixed))
        result = compare(clean, other) if paired else report(clean)
        print(json.dumps({key: result}), flush=True)

    for view in ("original", "late"):
        groups = (list(_jobs(i, 2000)) for i in range(first, first + 10))
        emit(view, groups if view == "original" else map(rebase, groups))
    for app in (*OFFICE, "media"):
        emit(app, [homogeneous(app, first)])
    for key in ("stable", "variable", "replication"):
        emit(key, batches(root, key))
    if paired:
        from .shared_link import BATCHES, FIRST

        files = [root / "shared" / f"{FIRST + 256 * i}.jsonl" for i in range(BATCHES)]
        emit("shared", ([json.loads(line) for line in f.read_text().splitlines()] for f in files))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--train-seed", type=int, required=True)
    parser.add_argument("--first", type=int, required=True)
    parser.add_argument("--paired-transfer", action="store_true")
    args = parser.parse_args()
    if args.paired_transfer and (args.train_seed < 222 or args.first < 2156):
        parser.error("use fresh seeds for transfer training")
    if not 219 <= args.train_seed < 1000000 or not 2124 <= args.first <= 99999990:
        parser.error("use fresh training and development seeds")
    with threadpool_limits(limits=1):
        experiment(args.root, args.train_seed, args.first, paired=args.paired_transfer)
