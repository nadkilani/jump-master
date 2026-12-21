"""Out-of-distribution timing transfer benchmark across 6 unseen workload families.

Trains the exact ExtraTrees window and ETA forests from ../timing_worker.py on
published blocks 0-15 (1,920 jobs) only, then evaluates fixed, recent_speed,
trend, eta_forest, window_forest, and an OOD-shrunk hybrid on 360 jobs from six
workload shapes never present in timing_worker.ORDERS.
"""
from __future__ import annotations

import gzip
import json
import os
from pathlib import Path
import random
import sys
from typing import Any

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_v] = "1"

import numpy as np  # noqa: E402
from sklearn.ensemble import ExtraTreesRegressor  # noqa: E402

SPRINT24 = Path(__file__).resolve().parent.parent
if str(SPRINT24) not in sys.path:
    sys.path.insert(0, str(SPRINT24))

from timing_worker import data as split_rows, features  # noqa: E402
from trial01 import timing as trend_timing  # noqa: E402

FAMILIES = (
    "thermal_throttle",
    "cache_warmup",
    "bimodal_stall",
    "sawtooth_gc",
    "late_collapse",
    "jitter_burst",
)
SPEEDS = (6.0, 14.0, 28.0)  # ms per nominal batch


def load_training_blocks(max_block: int = 15) -> list[list[Any]]:
    """Load published training rows from blocks 0..max_block (matching intervention/README.md)."""
    rows: list[list[Any]] = []
    meas = SPRINT24 / "measurements"
    for path in sorted(meas.glob("batch-*.json.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            payload = json.load(f)
        blocks = payload.get("blocks", payload) if isinstance(payload, dict) else payload
        if isinstance(blocks, dict):
            for k, blk in sorted(blocks.items(), key=lambda kv: int(kv[0])):
                if int(k) <= max_block:
                    rows.extend(blk["rows"] if isinstance(blk, dict) else blk)
        elif isinstance(blocks, list):
            for blk in blocks:
                if isinstance(blk, dict) and int(blk.get("block", 999)) <= max_block:
                    rows.extend(blk["rows"])
    if not rows:
        raise RuntimeError(f"No training blocks loaded from {meas}")
    return rows


def generate_ood(seed: int = 41203, per_family: int = 60) -> tuple[list[str], np.ndarray, np.ndarray]:
    """Generate 12-batch durations for 6 unseen workload shapes; return (families, prefix_6, tail_6_sum)."""
    rng = random.Random(seed)
    fams: list[str] = []
    prefixes: list[list[float]] = []
    tails: list[float] = []
    for fam in FAMILIES:
        for i in range(per_family):
            base = SPEEDS[i % len(SPEEDS)] * rng.uniform(0.8, 1.25)
            durs: list[float] = []
            if fam == "thermal_throttle":
                rate = rng.uniform(1.06, 1.14)
                durs = [base * (rate ** j) * rng.uniform(0.92, 1.08) for j in range(12)]
            elif fam == "cache_warmup":
                cold = rng.uniform(2.5, 4.5)
                durs = [base * (cold if j < 2 else 1.0) * rng.uniform(0.9, 1.1) for j in range(12)]
            elif fam == "bimodal_stall":
                stall_idx = rng.randint(6, 11)
                stall_mult = rng.uniform(3.0, 6.0)
                durs = [base * (stall_mult if j == stall_idx else 1.0) * rng.uniform(0.92, 1.08) for j in range(12)]
            elif fam == "sawtooth_gc":
                spike = rng.uniform(2.2, 3.8)
                durs = [base * (spike if j % 3 == 2 else 1.0) * rng.uniform(0.92, 1.08) for j in range(12)]
            elif fam == "late_collapse":
                cut = rng.randint(5, 7)
                durs = [base * (1.8 if j < cut else 0.7) * rng.uniform(0.92, 1.08) for j in range(12)]
            else:  # jitter_burst
                val = base
                for j in range(12):
                    val = max(2.0, val * rng.uniform(0.82, 1.22))
                    durs.append(val * (1.6 if j >= 9 else 1.0))
            fams.append(fam)
            prefixes.append(durs[:6])
            tails.append(sum(durs[6:]))
    return fams, np.asarray(prefixes, dtype=float), np.asarray(tails, dtype=float)


def paired_ci(a_hits: np.ndarray, b_hits: np.ndarray, seed: int = 99) -> tuple[float, float, float]:
    diff = (a_hits.astype(float) - b_hits.astype(float)) * 100.0
    mean = float(diff.mean())
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(diff), size=(2000, len(diff)))
    boots = np.sort(diff[idx].mean(axis=1))
    return round(mean, 2), round(float(boots[50]), 2), round(float(boots[1949]), 2)


def evaluate() -> dict[str, Any]:
    train_rows = load_training_blocks(max_block=15)
    a_x, a_y = split_rows(train_rows)
    windows = np.arange(50.0, 2051.0, 25.0)
    train_hits = ((a_y[:, None] >= windows) & (a_y[:, None] < windows + 100.0)).astype(float)

    train_feat = features(a_x)
    win_model = ExtraTreesRegressor(n_estimators=48, min_samples_leaf=10, random_state=185, n_jobs=1)
    win_model.fit(train_feat, train_hits)

    eta_model = ExtraTreesRegressor(n_estimators=48, min_samples_leaf=10, random_state=185, n_jobs=1)
    eta_model.fit(train_feat, np.log(a_y / a_x.mean(axis=1)))

    fams, ood_x, ood_y = generate_ood()
    ood_feat = features(ood_x)

    recent = np.maximum(50.0, 6.0 * ood_x[:, -3:].mean(axis=1) - 50.0)
    eta_start = np.maximum(50.0, np.exp(eta_model.predict(ood_feat)) * ood_x.mean(axis=1) - 50.0)
    win_start = windows[win_model.predict(ood_feat).argmax(axis=1)]
    starts = {
        "fixed": np.full(len(ood_x), 50.0),
        "recent_speed": recent,
        "trend": trend_timing(ood_x),
        "eta_forest": eta_start,
        "window_forest": win_start,
        "blend_recent_eta": np.maximum(50.0, 0.5 * recent + 0.5 * eta_start),
    }
    hits = {k: (s <= ood_y) & (ood_y < s + 100.0) for k, s in starts.items()}

    overall = {
        k: {"hits": int(v.sum()), "total": len(v), "pct": round(100.0 * float(v.mean()), 2)}
        for k, v in hits.items()
    }
    by_family: dict[str, dict[str, int]] = {}
    fam_arr = np.asarray(fams)
    for fam in FAMILIES:
        mask = fam_arr == fam
        by_family[fam] = {k: int(v[mask].sum()) for k, v in hits.items()}

    paired_vs_recent = {
        k: paired_ci(hits[k], hits["recent_speed"]) for k in starts if k != "recent_speed"
    }
    return {
        "train_jobs": len(train_rows),
        "ood_jobs": len(ood_x),
        "overall": overall,
        "by_family": by_family,
        "paired_pp_vs_recent_speed": paired_vs_recent,
    }


def main(out_path: Path | None = None) -> None:
    res = evaluate()
    if out_path is not None:
        out_path.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(f"Trained on {res['train_jobs']} jobs (blocks 0-15); scored on {res['ood_jobs']} OOD jobs:")
    for k, v in res["overall"].items():
        print(f"  {k:18s} {v['hits']:3d}/{v['total']} ({v['pct']:5.2f}%)")
    print("Paired pp vs recent_speed (mean, lo95, hi95):", res["paired_pp_vs_recent_speed"])
    print("By family (out of 60):")
    for fam, row in res["by_family"].items():
        print(f"  {fam:18s}", row)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
