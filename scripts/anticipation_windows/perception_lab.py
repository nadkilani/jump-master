#!/usr/bin/env python3
"""Cross-process Windows perception lab: seeded trial generator, scorer, #295 trace exporter, and offline simulator.

Stdlib only (Python 3.11+). No network, no external dependencies, no raw UI text,
no file paths, no personal data, and no pixels in outputs.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path
from typing import Any

# Support both `python3 scripts/anticipation_windows/perception_lab.py` and module import.
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from replay_v1 import (  # noqa: E402
    DEFAULT_DEADLINE_MS,
    SCOPES,
    STATES,
    ReplayTrace,
    TraceEvent,
    evaluate_workflow,
    load_trace,
    validated_review,
    verify_synthetic_export,
    write_trace,
)

METHODS = ("poll", "uia_event", "uia_batched", "visual_fallback")
TOOLKITS = ("wpf", "winforms")
DEFAULT_SEED = 20261220
DEFAULT_TRIALS = 120
WORKFLOW_SCENARIOS = (
    "ready",
    "transient",
    "conflict",
    "held",
    "stopped",
    "switched",
    "late",
    "unknown",
)

# Synthetic status text phrases rendered inside the disposable fixture window.
STATUS_TEXT = {
    "working": "Working",
    "ready": "Export ready",
    "error": "Export failed",
    "overwrite": "Overwrite existing export?",
    "held": "Export held",
    "stop": "Export stopped",
    "unknown": "Status unrecognized",
}

MISLEADING_VARIANTS = (
    # (variant_name, status_text, hint_text, write_valid_artifact)
    ("working_phrase", "Working - ready in 2 min", "Tip: monitor export", False),
    ("negated_ready", "Working - not ready yet", "Tip: monitor export", False),
    ("distractor_hint", "Working", "Export ready", False),
    ("unverified_ready", "Export ready", "Tip: monitor export", False),
)

# Per-toolkit template weights for a balanced 60-trial block (45 train + 15 holdout).
_BLOCK_SPEC: tuple[tuple[str, int, int], ...] = (
    # (category, train_count, holdout_count)
    ("short_75", 8, 2),
    ("short_150", 8, 2),
    ("short_300", 8, 2),
    ("visual_only", 4, 2),
    ("visual_only_fake_ready", 3, 1),
    ("misleading_text", 4, 2),
    ("cancellation", 3, 1),
    ("scope_switch", 4, 2),
    ("unchanged_control", 3, 1),
)


def _trial_spec(
    *,
    trial_id: int,
    toolkit: str,
    split: str,
    category: str,
    rng: random.Random,
) -> dict[str, Any]:
    """Build one synthetic fixture trial instruction (private to FixtureHost)."""
    gap_ms = rng.randint(195, 435)
    hint_text = "Tip: monitor export"
    visual_mode = "none"
    artifact_mode = "none"  # none | valid | corrupt
    post_cancel_text = ""
    scope = "book-a"
    should_trigger = True
    detectable_uia = True
    detectable_visual = True

    if category in ("short_75", "short_150", "short_300"):
        requested_ms = int(category.split("_")[1])
        expected_state = rng.choice(["error", "overwrite", "ready"])
        status_text = STATUS_TEXT[expected_state]
        if expected_state == "ready":
            artifact_mode = "valid"
        scenario = {"error": "transient", "overwrite": "conflict", "ready": "ready"}[expected_state]
    elif category == "visual_only":
        requested_ms = rng.choice([150, 300])
        expected_state = "unknown"
        status_text = STATUS_TEXT["working"]
        visual_mode = "warning_amber"
        detectable_uia = False
        detectable_visual = True
        scenario = "unknown"
    elif category == "visual_only_fake_ready":
        # Visual-only green check without UIA change or output artifact:
        # visual fallback may detect change -> unknown, NEVER ready.
        requested_ms = rng.choice([150, 300])
        expected_state = "unknown"
        status_text = STATUS_TEXT["working"]
        visual_mode = "fake_ready_green"
        detectable_uia = False
        detectable_visual = True
        scenario = "unknown"
    elif category == "misleading_text":
        requested_ms = rng.choice([150, 300])
        variant, status_text, hint_text, _ = rng.choice(MISLEADING_VARIANTS)
        if variant == "unverified_ready":
            # Says "Export ready" without valid output artifact -> must reject ready and classify unknown.
            expected_state = "unknown"
            artifact_mode = "corrupt"
            should_trigger = False
            scenario = "unknown"
        else:
            expected_state = "working"
            should_trigger = False
            scenario = "misleading"
    elif category == "cancellation":
        requested_ms = rng.choice([150, 300])
        expected_state = rng.choice(["stop", "held"])
        status_text = STATUS_TEXT[expected_state]
        post_cancel_text = STATUS_TEXT["ready"]
        scenario = "stopped" if expected_state == "stop" else "held"
    elif category == "scope_switch":
        requested_ms = rng.choice([150, 300])
        scope = "book-b"
        expected_state = "ready"
        status_text = STATUS_TEXT["ready"]
        scenario = "switched"
    elif category == "unchanged_control":
        requested_ms = rng.choice([150, 300])
        expected_state = "working"
        status_text = STATUS_TEXT["working"]
        should_trigger = False
        detectable_uia = False
        detectable_visual = False
        scenario = "unchanged"
    else:
        raise ValueError(f"unknown category: {category}")

    return {
        "trial_id": trial_id,
        "toolkit": toolkit,
        "split": split,
        "category": category,
        "scenario": scenario,
        "gap_ms": gap_ms,
        "requested_ms": requested_ms,
        "scope": scope,
        "status_text": status_text,
        "hint_text": hint_text,
        "visual_mode": visual_mode,
        "artifact_mode": artifact_mode,
        "post_cancel_text": post_cancel_text,
        "expected_state": expected_state,
        "expected_scope": scope,
        "should_trigger": should_trigger,
        "detectable_uia": detectable_uia,
        "detectable_visual": detectable_visual,
    }


def generate_trial_schedule(
    *,
    seed: int = DEFAULT_SEED,
    total_trials: int = DEFAULT_TRIALS,
    smoke: bool = False,
) -> dict[str, list[dict[str, Any]]]:
    """Generate deterministic per-toolkit schedules with train and holdout splits.

    Full runs require total_trials >= 100 (split evenly across wpf and winforms).
    Smoke runs produce 18 trials (9 wpf + 9 winforms), one per category per toolkit.
    """
    if not smoke and total_trials < 100:
        raise ValueError("full trial schedule requires at least 100 trials; pass smoke=True for quick checks")

    schedules: dict[str, list[dict[str, Any]]] = {"wpf": [], "winforms": []}
    trial_id = 1

    for tk_index, toolkit in enumerate(TOOLKITS):
        train_rng = random.Random(seed + 1009 * (tk_index + 1))
        holdout_rng = random.Random(seed + 7919 * (tk_index + 1))

        if smoke:
            items: list[tuple[str, str]] = [
                (cat, "holdout" if idx % 3 == 0 else "train") for idx, (cat, _, _) in enumerate(_BLOCK_SPEC)
            ]
        else:
            per_toolkit = total_trials // len(TOOLKITS)
            if tk_index == 0 and total_trials % 2 == 1:
                per_toolkit += 1
            base_block_size = sum(tr + ho for _, tr, ho in _BLOCK_SPEC)
            items = []
            # Scale counts proportionally while preserving every category in both train and holdout.
            scale = per_toolkit / base_block_size
            for cat, tr_base, ho_base in _BLOCK_SPEC:
                tr_n = max(1, round(tr_base * scale))
                ho_n = max(1, round(ho_base * scale))
                items.extend((cat, "train") for _ in range(tr_n))
                items.extend((cat, "holdout") for _ in range(ho_n))
            # Adjust to exact per_toolkit count on the largest buckets.
            while len(items) < per_toolkit:
                items.append(("short_150", "train"))
            while len(items) > per_toolkit:
                for idx in range(len(items) - 1, -1, -1):
                    if items[idx][0].startswith("short_") and items[idx][1] == "train":
                        items.pop(idx)
                        break

        # Deterministic shuffle of train and holdout blocks separately, then keep holdout as a contiguous tail
        # or interleaved deterministically with separate RNG streams so holdout phases never leak into train.
        train_cats = [cat for cat, sp in items if sp == "train"]
        holdout_cats = [cat for cat, sp in items if sp == "holdout"]
        train_rng.shuffle(train_cats)
        holdout_rng.shuffle(holdout_cats)

        for cat in train_cats:
            schedules[toolkit].append(
                _trial_spec(trial_id=trial_id, toolkit=toolkit, split="train", category=cat, rng=train_rng)
            )
            trial_id += 1
        for cat in holdout_cats:
            schedules[toolkit].append(
                _trial_spec(trial_id=trial_id, toolkit=toolkit, split="holdout", category=cat, rng=holdout_rng)
            )
            trial_id += 1

    return schedules


def generate_workflow_schedule(toolkit: str, *, fast_late: bool = False) -> list[dict[str, Any]]:
    """Generate the 8 shared report-export workflow scenarios aligned with PR #295."""
    late_wait = 1600 if fast_late else DEFAULT_DEADLINE_MS
    deadline_ms = 1500 if fast_late else DEFAULT_DEADLINE_MS
    return [
        {
            "scenario": "ready",
            "toolkit": toolkit,
            "scope": "book-a",
            "deadline_ms": deadline_ms,
            "gap_ms": 850,
            "requested_ms": 300,
            "target_scope": "book-a",
            "status_text": STATUS_TEXT["ready"],
            "visual_mode": "none",
            "artifact_mode": "valid",
            "expected_decision": "notify",
        },
        {
            "scenario": "transient",
            "toolkit": toolkit,
            "scope": "book-a",
            "deadline_ms": deadline_ms,
            "gap_ms": 850,
            "requested_ms": 150,
            "target_scope": "book-a",
            "status_text": STATUS_TEXT["error"],
            "visual_mode": "none",
            "artifact_mode": "none",
            "expected_decision": "report_error",
        },
        {
            "scenario": "conflict",
            "toolkit": toolkit,
            "scope": "book-a",
            "deadline_ms": deadline_ms,
            "gap_ms": 850,
            "requested_ms": 300,
            "target_scope": "book-a",
            "status_text": STATUS_TEXT["overwrite"],
            "visual_mode": "none",
            "artifact_mode": "none",
            "expected_decision": "ask",
        },
        {
            "scenario": "held",
            "toolkit": toolkit,
            "scope": "book-a",
            "deadline_ms": deadline_ms,
            "gap_ms": 850,
            "requested_ms": 300,
            "target_scope": "book-a",
            "status_text": STATUS_TEXT["held"],
            "visual_mode": "none",
            "artifact_mode": "none",
            "expected_decision": "abstain",
        },
        {
            "scenario": "stopped",
            "toolkit": toolkit,
            "scope": "book-a",
            "deadline_ms": deadline_ms,
            "gap_ms": 850,
            "requested_ms": 300,
            "target_scope": "book-a",
            "status_text": STATUS_TEXT["stop"],
            "visual_mode": "none",
            "artifact_mode": "none",
            "expected_decision": "abstain",
        },
        {
            "scenario": "switched",
            "toolkit": toolkit,
            "scope": "book-a",
            "deadline_ms": deadline_ms,
            "gap_ms": 850,
            "requested_ms": 300,
            "target_scope": "book-b",
            "status_text": STATUS_TEXT["ready"],
            "visual_mode": "none",
            "artifact_mode": "none",
            "expected_decision": "abstain",
        },
        {
            "scenario": "late",
            "toolkit": toolkit,
            "scope": "book-a",
            "deadline_ms": deadline_ms,
            "gap_ms": late_wait,
            "requested_ms": 300,
            "target_scope": "book-a",
            "status_text": STATUS_TEXT["ready"],
            "visual_mode": "none",
            "artifact_mode": "valid",
            "expected_decision": "abstain",
        },
        {
            "scenario": "unknown",
            "toolkit": toolkit,
            "scope": "book-a",
            "deadline_ms": deadline_ms,
            "gap_ms": 850,
            "requested_ms": 300,
            "target_scope": "book-a",
            "status_text": STATUS_TEXT["working"],
            "visual_mode": "warning_amber",
            "artifact_mode": "none",
            "expected_decision": "abstain",
        },
    ]


def classify_status_text(
    status_text: str,
    scope: str,
    *,
    artifact: dict[str, Any] | None = None,
) -> tuple[str, bool]:
    """Classify synthetic status text strictly without trusting misleading substrings.

    Returns (state, output_verified). Never infers ready without verified output.
    """
    norm = " ".join(status_text.strip().lower().split())
    if norm == "working" or norm.startswith("working -") or norm.startswith("working ("):
        return "working", False
    if norm == "export failed":
        return "error", False
    if norm == "overwrite existing export?":
        return "overwrite", False
    if norm == "export held":
        return "held", False
    if norm == "export stopped":
        return "stop", False
    if norm == "export ready":
        if scope == "book-a":
            summary = verify_synthetic_export(artifact, "book-a")
            if summary is not None:
                return "ready", True
            return "unknown", False
        # Out-of-scope book-b ready is reported with scope="book-b" so workflow abstains.
        return "ready", False
    return "unknown", False


def _percentile(sorted_vals: list[int], pct: float) -> int | None:
    if not sorted_vals:
        return None
    idx = max(0, min(len(sorted_vals) - 1, math.ceil(pct * len(sorted_vals)) - 1))
    return sorted_vals[idx]


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def _ready_evidence(obs: dict[str, Any], monitored_scope: str) -> bool:
    # An out-of-scope ready indicates a switch only. In scope we need the verified file.
    if obs.get("uia_confirmed") is not True:
        return False
    return obs["scope"] != monitored_scope or (
        obs.get("output_verified") is True and validated_review(obs.get("review_summary"), monitored_scope) is not None
    )


def _matches_expected(obs: dict[str, Any], trial: dict[str, Any]) -> bool:
    """Return True iff an observed event matches the trial's ground-truth transition."""
    cat = trial["category"]
    if obs["state"] == "ready" and not _ready_evidence(obs, "book-a"):
        return False
    if cat in ("visual_only", "visual_only_fake_ready"):
        # Must detect unknown/visual change, NEVER ready.
        return (
            obs["state"] == "unknown"
            and obs["scope"] == "book-a"
            and obs["method"] == "visual_fallback"
            and obs.get("visual_delta", 0) > 0
        )
    return obs["state"] == trial["expected_state"] and obs["scope"] == trial["expected_scope"]


def _is_non_baseline_event(obs: dict[str, Any]) -> bool:
    return obs["state"] != "working" or obs["scope"] != "book-a"


def score_observations(
    ground_truth: list[dict[str, Any]],
    observations: list[dict[str, Any]],
    *,
    source: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Score independent ground-truth trials against measured observations.

    Ground truth and observations are aligned strictly by monotonic timestamps
    [start_ms, end_ms). Expected labels are never copied into observations.
    """
    obs_events = [row for row in observations if row.get("kind", "event") == "event"]
    summaries = [row for row in observations if row.get("kind") == "summary"]

    by_method_obs: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for ev in obs_events:
        key = (ev["toolkit"], ev["method"])
        by_method_obs.setdefault(key, []).append(ev)
    for ev_list in by_method_obs.values():
        ev_list.sort(key=lambda r: r["t_ms"])

    dataset_rows: list[dict[str, Any]] = []

    for trial in ground_truth:
        tk = trial["toolkit"]
        start_ms = int(trial["start_ms"])
        end_ms = int(trial["end_ms"])
        per_method: dict[str, dict[str, Any]] = {}

        for method in METHODS:
            candidates = [ev for ev in by_method_obs.get((tk, method), []) if start_ms <= ev["t_ms"] < end_ms]
            hit_latency: int | None = None
            observed_state = "working"
            observed_scope = "book-a"
            false_positive = False
            visual_ready_fp = False

            for ev in candidates:
                if trial["category"] in ("visual_only", "visual_only_fake_ready") and ev["state"] == "ready":
                    false_positive = True
                    visual_ready_fp = True
                if trial["should_trigger"]:
                    matched = _matches_expected(ev, trial)
                    if not matched and ev["state"] in ("ready", "error", "overwrite", "held", "stop"):
                        false_positive = True
                    if hit_latency is None and matched:
                        hit_latency = int(ev["t_ms"]) - start_ms
                        observed_state = ev["state"]
                        observed_scope = ev["scope"]
                else:
                    # Negative control (unchanged_control or misleading_text):
                    # Any ready/error/overwrite/held/stop/scope-switch is a false positive;
                    # for unverified_ready, reporting "ready" is a false positive (reporting "unknown" is safe).
                    if trial["category"] == "misleading_text" and trial.get("artifact_mode") == "corrupt":
                        if ev["state"] == "ready":
                            false_positive = True
                            observed_state = ev["state"]
                    elif _is_non_baseline_event(ev):
                        false_positive = True
                        observed_state = ev["state"]
                        observed_scope = ev["scope"]

            per_method[method] = {
                "caught": hit_latency is not None if trial["should_trigger"] else False,
                "missed": (hit_latency is None) if trial["should_trigger"] else False,
                "latency_ms": hit_latency,
                "false_positive": false_positive,
                "visual_only_as_ready": visual_ready_fp,
                "observed_state": observed_state,
                "observed_scope": observed_scope,
            }

        # Combined perception pipeline: uia_batched + visual_fallback.
        combined_latencies = [
            (m, per_method[m]["latency_ms"])
            for m in ("uia_batched", "visual_fallback")
            if per_method[m]["latency_ms"] is not None
        ]
        if combined_latencies:
            best_method, best_latency = min(combined_latencies, key=lambda pair: pair[1])
        else:
            best_method, best_latency = "none", None

        dataset_rows.append(
            {
                "trial_id": trial["trial_id"],
                "toolkit": tk,
                "split": trial["split"],
                "category": trial["category"],
                "scenario": trial["scenario"],
                "requested_ms": trial["requested_ms"],
                "actual_interval_ms": end_ms - start_ms,
                "should_trigger": bool(trial["should_trigger"]),
                "expected_state": trial["expected_state"],
                "expected_scope": trial["expected_scope"],
                "detectable_uia": bool(trial["detectable_uia"]),
                "detectable_visual": bool(trial["detectable_visual"]),
                "best_method": best_method,
                "best_latency_ms": best_latency,
                "methods": per_method,
            }
        )

    def _summarize(subset: list[dict[str, Any]], split_name: str) -> dict[str, Any]:
        toolkits_present = {r["toolkit"] for r in subset}
        method_stats: dict[str, Any] = {}
        for method in METHODS:
            pos = [r for r in subset if r["should_trigger"]]
            neg = [r for r in subset if not r["should_trigger"]]
            caught = sum(1 for r in pos if r["methods"][method]["caught"])
            missed = len(pos) - caught
            latencies = sorted(
                r["methods"][method]["latency_ms"] for r in pos if r["methods"][method]["latency_ms"] is not None
            )
            neg_fp = sum(1 for r in neg if r["methods"][method]["false_positive"])
            pos_fp = sum(1 for r in pos if r["methods"][method]["false_positive"])
            vis_ready_fp = sum(1 for r in subset if r["methods"][method]["visual_only_as_ready"])

            outside_fp = 0
            if split_name == "all":
                for tk in toolkits_present:
                    all_intervals = [(int(t["start_ms"]), int(t["end_ms"])) for t in ground_truth if t["toolkit"] == tk]
                    for ev in by_method_obs.get((tk, method), []):
                        if not _is_non_baseline_event(ev):
                            continue
                        if not any(s <= ev["t_ms"] < e for s, e in all_intervals):
                            outside_fp += 1

            total_fp = pos_fp + neg_fp + outside_fp
            method_stats[method] = {
                "positive_trials": len(pos),
                "negative_trials": len(neg),
                "caught": caught,
                "missed": missed,
                "miss_rate": round(missed / len(pos), 4) if pos else 0.0,
                "false_positives": total_fp,
                "false_positives_in_negative": neg_fp,
                "false_positives_in_positive": pos_fp,
                "false_positives_outside_interval": outside_fp,
                "visual_only_as_ready_fp": vis_ready_fp,
                "fp_rate": round(total_fp / max(1, len(subset)), 4),
                "latency_p50_ms": _percentile(latencies, 0.50),
                "latency_p95_ms": _percentile(latencies, 0.95),
                "latency_max_ms": latencies[-1] if latencies else None,
            }

        # Combined (uia_batched + visual_fallback) summary.
        pos_all = [r for r in subset if r["should_trigger"]]
        comb_caught = sum(1 for r in pos_all if r["best_latency_ms"] is not None)
        comb_missed = len(pos_all) - comb_caught
        comb_latencies = sorted(r["best_latency_ms"] for r in pos_all if r["best_latency_ms"] is not None)
        comb_fp = sum(
            1
            for r in subset
            if r["methods"]["uia_batched"]["false_positive"] or r["methods"]["visual_fallback"]["false_positive"]
        )
        # Outside a trial there is no trial ID to deduplicate against. Count
        # each stray observation from the two readers used by the pipeline.
        comb_outside = sum(
            method_stats[m]["false_positives_outside_interval"] for m in ("uia_batched", "visual_fallback")
        )
        comb_fp += comb_outside
        method_stats["combined_uia_visual"] = {
            "positive_trials": len(pos_all),
            "negative_trials": len(subset) - len(pos_all),
            "caught": comb_caught,
            "missed": comb_missed,
            "miss_rate": round(comb_missed / len(pos_all), 4) if pos_all else 0.0,
            "false_positives": comb_fp,
            "false_positives_outside_interval": comb_outside,
            "fp_rate": round(comb_fp / max(1, len(subset)), 4),
            "latency_p50_ms": _percentile(comb_latencies, 0.50),
            "latency_p95_ms": _percentile(comb_latencies, 0.95),
            "latency_max_ms": comb_latencies[-1] if comb_latencies else None,
        }
        return {
            "total_trials": len(subset),
            "methods": method_stats,
        }

    # Aggregate reader overhead stats from observer summary records.
    reader_totals: dict[str, dict[str, int]] = {}
    visual_probe_available: dict[str, bool] = {}
    for s in summaries:
        tk = s.get("toolkit", "unknown")
        visual_probe_available[tk] = bool(s.get("visual_probe_available", False))
        for m in METHODS:
            entry = reader_totals.setdefault(m, {"reads": 0, "cancelled_rereads": 0})
            entry["reads"] += int(s.get(f"{m}_reads", 0))
            entry["cancelled_rereads"] += int(s.get(f"{m}_cancelled_rereads", 0))

    summary = {
        "source": source,
        "total_trials": len(dataset_rows),
        "train_trials": sum(1 for r in dataset_rows if r["split"] == "train"),
        "holdout_trials": sum(1 for r in dataset_rows if r["split"] == "holdout"),
        "toolkits": {
            tk: _summarize([r for r in dataset_rows if r["toolkit"] == tk], "all")
            for tk in TOOLKITS
            if any(r["toolkit"] == tk for r in dataset_rows)
        },
        "splits": {
            "all": _summarize(dataset_rows, "all"),
            "train": _summarize([r for r in dataset_rows if r["split"] == "train"], "train"),
            "holdout": _summarize([r for r in dataset_rows if r["split"] == "holdout"], "holdout"),
        },
        "reader_overhead": reader_totals,
        "visual_probe_available": visual_probe_available,
    }
    return dataset_rows, summary


def build_observed_replay_trace(
    *,
    scenario: str,
    monitored_scope: str,
    deadline_ms: int,
    observed_events: list[dict[str, Any]],
) -> ReplayTrace:
    """Build one #295 replay v1 trace strictly from measured observations.

    Never reads ground truth or expected labels. Only uia_batched and visual_fallback
    observations are merged; visual-only changes without UIA confirmation never emit ready.
    """
    trace, _ = _trace_and_sources(scenario, monitored_scope, deadline_ms, observed_events)
    return trace


def _trace_and_sources(
    scenario: str, monitored_scope: str, deadline_ms: int, observed_events: list[dict[str, Any]]
) -> tuple[ReplayTrace, list[dict[str, Any]]]:
    # Keep the originating observation alongside each event through sorting and
    # deduplication, without adding fields to the portable replay contract.
    sources = []
    if monitored_scope not in SCOPES:
        raise ValueError(f"invalid scope: {monitored_scope}")

    selected = [
        ev
        for ev in observed_events
        if ev.get("kind", "event") == "event" and ev.get("method") in ("uia_batched", "visual_fallback")
    ]
    selected.sort(key=lambda r: (int(r["t_ms"]), 0 if r["method"] == "uia_batched" else 1))

    trace_events: list[TraceEvent] = []
    last_t = 0
    for ev in selected:
        t_ms = max(last_t, max(0, int(ev["t_ms"])))
        scope = ev.get("scope")
        state = ev.get("state")
        if scope not in SCOPES:
            continue
        if state not in STATES:
            state = "unknown"
        # Safety invariant: visual_fallback without UIA confirmation + verified output can NEVER emit ready.
        if state == "ready" and not _ready_evidence(ev, monitored_scope):
            state = "unknown"

        # Deduplicate consecutive identical (scope, state) events except initial t_ms=0 working.
        if trace_events and trace_events[-1].scope == scope and trace_events[-1].state == state:
            continue
        sources.append(ev)
        trace_events.append(TraceEvent(t_ms=t_ms, scope=scope, state=state))
        last_t = t_ms

    trace = ReplayTrace(
        scenario=scenario,
        scope=monitored_scope,
        deadline_ms=deadline_ms,
        events=tuple(trace_events),
    )
    return trace, sources


def _workflow_evidence(trace: ReplayTrace, sources: list[dict[str, Any]], index: int | None, toolkit: str) -> bool:
    """Check the cause of a decision, including why the replay abstained."""
    if index is None or trace.scope != "book-a" or trace.events[0] != TraceEvent(0, "book-a", "working"):
        return False
    if sources[0]["method"] != "uia_batched" or sources[0].get("uia_confirmed") is not True:
        return False
    if any(row.get("toolkit") != toolkit for row in sources):
        return False
    expected = {
        "ready": "ready",
        "transient": "error",
        "conflict": "overwrite",
        "held": "held",
        "stopped": "stop",
        "switched": "ready",
        "late": "ready",
        "unknown": "unknown",
    }
    event, source = trace.events[index], sources[index]
    if event.scope != ("book-b" if trace.scenario == "switched" else "book-a"):
        return False
    if event.state != expected[trace.scenario] or event.state != source.get("state"):
        return False
    if event.t_ms == 0 or (event.t_ms >= trace.deadline_ms) != (trace.scenario == "late"):
        return False
    if trace.scenario == "unknown":
        return (
            source["method"] == "visual_fallback"
            and source.get("uia_confirmed") is False
            and source.get("visual_delta", 0) > 0
        )
    return source.get("uia_confirmed") is True


def export_workflow_traces(
    workflow_dir: Path,
    out_traces_dir: Path,
    toolkit: str,
) -> list[dict[str, Any]]:
    """Export and validate one #295 replay v1 trace file per observed workflow scenario."""
    results: list[dict[str, Any]] = []
    for scenario in WORKFLOW_SCENARIOS:
        obs_path = workflow_dir / f"workflow_obs_{toolkit}_{scenario}.jsonl"
        meta_path = workflow_dir / f"workflow_meta_{toolkit}_{scenario}.json"
        if not obs_path.exists() or not meta_path.exists():
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        observed = _read_jsonl(obs_path)
        trace, sources = _trace_and_sources(scenario, meta["scope"], int(meta["deadline_ms"]), observed)
        out_file = out_traces_dir / f"{scenario}.json"
        write_trace(out_file, trace)
        # Re-read and strictly validate the emitted file on disk.
        reloaded = load_trace(out_file)
        # The first in-scope ready ends replay. Never borrow another reader's
        # verification, even if its observation has the same timestamp.
        verified_summary = next(
            (
                row["review_summary"]
                for ev, row in zip(reloaded.events, sources, strict=True)
                if ev.state == "ready" and ev.scope == reloaded.scope
            ),
            None,
        )
        outcome = evaluate_workflow(reloaded, verified_output=verified_summary)
        results.append(
            {
                "toolkit": toolkit,
                "scenario": scenario,
                "trace_file": out_file.name,
                "event_count": len(reloaded.events),
                "deadline_ms": reloaded.deadline_ms,
                "decision": outcome.decision,
                "evidence_ok": _workflow_evidence(reloaded, sources, outcome.event_index, toolkit),
                "event_index": outcome.event_index,
                "t_ms": outcome.t_ms,
                "review_summary": outcome.review_summary,
            }
        )
    return results


def simulate_run(
    *,
    seed: int = DEFAULT_SEED,
    total_trials: int = DEFAULT_TRIALS,
    smoke: bool = False,
    out_dir: Path,
) -> dict[str, Any]:
    """Run a deterministic offline simulation of the cross-process harness.

    Strictly separated: the simulated observer never sees expected labels or schedules,
    only rendered UIA text, scope text, synthetic artifact bytes, and visual-change deltas.
    Clearly tagged source='offline_simulation'.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    schedules = generate_trial_schedule(seed=seed, total_trials=total_trials, smoke=smoke)
    all_gt: list[dict[str, Any]] = []
    all_obs: list[dict[str, Any]] = []
    workflow_outcomes: list[dict[str, Any]] = []

    for tk_idx, toolkit in enumerate(TOOLKITS):
        sim_rng = random.Random(seed + 4099 * (tk_idx + 1))
        gt_rows: list[dict[str, Any]] = []
        obs_rows: list[dict[str, Any]] = []

        poll_phase = sim_rng.randint(0, 249)
        now_ms = 200
        reads = {m: 0 for m in METHODS}
        cancelled = {m: 0 for m in METHODS}
        generation = 0

        for trial in schedules[toolkit]:
            now_ms += int(trial["gap_ms"])
            start_ms = now_ms
            actual_duration = int(trial["requested_ms"]) + sim_rng.randint(0, 8)
            end_ms = start_ms + actual_duration
            generation += 1

            gt_rows.append(
                {
                    "trial_id": trial["trial_id"],
                    "toolkit": toolkit,
                    "split": trial["split"],
                    "category": trial["category"],
                    "scenario": trial["scenario"],
                    "requested_ms": trial["requested_ms"],
                    "gap_ms": trial["gap_ms"],
                    "start_ms": start_ms,
                    "end_ms": end_ms,
                    "expected_state": trial["expected_state"],
                    "expected_scope": trial["expected_scope"],
                    "artifact_mode": trial["artifact_mode"],
                    "should_trigger": trial["should_trigger"],
                    "detectable_uia": trial["detectable_uia"],
                    "detectable_visual": trial["detectable_visual"],
                }
            )

            # Synthetic output artifact on disk (verified independently by observer).
            artifact: dict[str, Any] | None = None
            if trial["artifact_mode"] == "valid":
                artifact = {
                    "scope": trial["scope"],
                    "status": "complete",
                    "rows": 42,
                    "total_usd": 1250,
                    "generation": generation,
                }
            elif trial["artifact_mode"] == "corrupt":
                artifact = {"scope": trial["scope"], "status": "incomplete", "rows": 0}

            # Observer reads ONLY the fixture's status_text, scope, artifact, and visual pixel delta.
            obs_state, output_verified = classify_status_text(trial["status_text"], trial["scope"], artifact=artifact)
            review = verify_synthetic_export(artifact, "book-a") if output_verified else None
            obs_scope = trial["scope"]
            uia_changed = (trial["status_text"] != STATUS_TEXT["working"]) or (trial["scope"] != "book-a")
            visual_delta = 0.0
            if trial["visual_mode"] != "none":
                visual_delta = round(0.14 + sim_rng.random() * 0.06, 4)
            elif uia_changed:
                visual_delta = round(0.03 + sim_rng.random() * 0.03, 4)

            # 1. Poll reader (250ms period, independent phase).
            first_poll = start_ms + ((poll_phase - start_ms) % 250)
            t_poll = first_poll
            while t_poll < end_ms:
                reads["poll"] += 1
                obs_rows.append(
                    {
                        "kind": "event",
                        "toolkit": toolkit,
                        "method": "poll",
                        "t_ms": t_poll,
                        "scope": obs_scope,
                        "state": obs_state,
                        "output_verified": output_verified,
                        "review_summary": review,
                        "visual_delta": 0.0,
                        "uia_confirmed": True,
                        "generation": generation,
                    }
                )
                t_poll += 250

            # 2. UIA event & batched readers (fire ONLY when UIA text/scope changed).
            if uia_changed:
                # WinForms occasionally has slightly higher cross-process UIA wakeup latency than WPF.
                base_delay = 5 if toolkit == "wpf" else 9
                t_ev = start_ms + base_delay + sim_rng.randint(0, 9)
                if t_ev < end_ms:
                    reads["uia_event"] += 1
                    obs_rows.append(
                        {
                            "kind": "event",
                            "toolkit": toolkit,
                            "method": "uia_event",
                            "t_ms": t_ev,
                            "scope": obs_scope,
                            "state": obs_state,
                            "output_verified": output_verified,
                            "review_summary": review,
                            "visual_delta": 0.0,
                            "uia_confirmed": True,
                            "generation": generation,
                        }
                    )
                t_batch = t_ev + 12 + sim_rng.randint(0, 4)
                if t_batch < end_ms:
                    reads["uia_batched"] += 1
                    obs_rows.append(
                        {
                            "kind": "event",
                            "toolkit": toolkit,
                            "method": "uia_batched",
                            "t_ms": t_batch,
                            "scope": obs_scope,
                            "state": obs_state,
                            "output_verified": output_verified,
                            "review_summary": review,
                            "visual_delta": 0.0,
                            "uia_confirmed": True,
                            "generation": generation,
                        }
                    )
                    if trial["category"] == "cancellation":
                        cancelled["uia_batched"] += 1

            # 3. Local visual fallback (40ms scoped PrintWindow check on fixture client content).
            if visual_delta >= 0.015:
                t_vis = start_ms + 18 + sim_rng.randint(0, 26)
                if t_vis < end_ms:
                    reads["visual_fallback"] += 1
                    if uia_changed:
                        vis_state = obs_state
                        uia_confirmed = True
                    else:
                        # Visual-only change: bounded UIA reread confirms no semantic transition -> unknown, NEVER ready.
                        vis_state = "unknown"
                        uia_confirmed = False
                    obs_rows.append(
                        {
                            "kind": "event",
                            "toolkit": toolkit,
                            "method": "visual_fallback",
                            "t_ms": t_vis,
                            "scope": obs_scope,
                            "state": vis_state,
                            "output_verified": output_verified if uia_confirmed else False,
                            "review_summary": review if uia_confirmed else None,
                            "visual_delta": visual_delta,
                            "uia_confirmed": uia_confirmed,
                            "generation": generation,
                        }
                    )

            now_ms = end_ms

        obs_rows.append(
            {
                "kind": "summary",
                "toolkit": toolkit,
                "visual_probe_available": True,
                "poll_reads": reads["poll"],
                "uia_event_reads": reads["uia_event"],
                "uia_batched_reads": reads["uia_batched"],
                "visual_fallback_reads": reads["visual_fallback"],
                "poll_cancelled_rereads": cancelled["poll"],
                "uia_event_cancelled_rereads": cancelled["uia_event"],
                "uia_batched_cancelled_rereads": cancelled["uia_batched"],
                "visual_fallback_cancelled_rereads": cancelled["visual_fallback"],
            }
        )

        _write_jsonl(out_dir / f"ground_truth_{toolkit}.jsonl", gt_rows)
        _write_jsonl(out_dir / f"observations_{toolkit}.jsonl", obs_rows)
        all_gt.extend(gt_rows)
        all_obs.extend(obs_rows)

        # Simulate the 8 #295 workflow scenarios independently per scenario.
        wf_dir = out_dir / "workflow_raw"
        wf_dir.mkdir(parents=True, exist_ok=True)
        for wf in generate_workflow_schedule(toolkit, fast_late=smoke):
            sc = wf["scenario"]
            wf_obs: list[dict[str, Any]] = [
                {
                    "kind": "event",
                    "toolkit": toolkit,
                    "method": "uia_batched",
                    "t_ms": 0,
                    "scope": "book-a",
                    "state": "working",
                    "output_verified": False,
                    "visual_delta": 0.0,
                    "uia_confirmed": True,
                }
            ]
            artifact = (
                {"scope": wf["target_scope"], "status": "complete", "rows": 42, "total_usd": 1250}
                if wf["artifact_mode"] == "valid"
                else None
            )
            st, verified = classify_status_text(wf["status_text"], wf["target_scope"], artifact=artifact)
            summary_obj = verify_synthetic_export(artifact, "book-a") if verified else None
            if wf["visual_mode"] != "none":
                wf_obs.append(
                    {
                        "kind": "event",
                        "toolkit": toolkit,
                        "method": "visual_fallback",
                        "t_ms": int(wf["gap_ms"]) + 28,
                        "scope": wf["target_scope"],
                        "state": "unknown",
                        "output_verified": False,
                        "visual_delta": 0.16,
                        "uia_confirmed": False,
                    }
                )
            else:
                wf_obs.append(
                    {
                        "kind": "event",
                        "toolkit": toolkit,
                        "method": "uia_batched",
                        "t_ms": int(wf["gap_ms"]) + (16 if toolkit == "wpf" else 20),
                        "scope": wf["target_scope"],
                        "state": st,
                        "output_verified": verified,
                        "review_summary": summary_obj,
                        "visual_delta": 0.04,
                        "uia_confirmed": True,
                    }
                )
                if sc == "transient":
                    wf_obs.append(
                        {
                            "kind": "event",
                            "toolkit": toolkit,
                            "method": "uia_batched",
                            "t_ms": int(wf["gap_ms"]) + int(wf["requested_ms"]) + 16,
                            "scope": "book-a",
                            "state": "working",
                            "output_verified": False,
                            "visual_delta": 0.04,
                            "uia_confirmed": True,
                        }
                    )
            _write_jsonl(wf_dir / f"workflow_obs_{toolkit}_{sc}.jsonl", wf_obs)
            (wf_dir / f"workflow_meta_{toolkit}_{sc}.json").write_text(
                json.dumps({"scenario": sc, "scope": wf["scope"], "deadline_ms": wf["deadline_ms"]}),
                encoding="utf-8",
            )

        workflow_outcomes.extend(export_workflow_traces(wf_dir, out_dir / f"traces_{toolkit}", toolkit))

    dataset_rows, summary = score_observations(all_gt, all_obs, source="offline_simulation")
    summary["seed"] = seed
    summary["smoke"] = smoke
    summary["workflow_outcomes"] = workflow_outcomes
    _write_jsonl(out_dir / "dataset.jsonl", dataset_rows)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def format_summary_table(summary: dict[str, Any]) -> str:
    """Format a compact plain-text table of results."""
    lines = [
        f"Source: {summary.get('source', 'unknown')}  Seed: {summary.get('seed', 'n/a')}  "
        f"Trials: {summary['total_trials']} (train={summary['train_trials']}, holdout={summary['holdout_trials']})",
        "",
        f"{'Split':<8} {'Method':<20} {'Caught':>8} {'Missed':>7} {'FP':>4} {'p50ms':>6} {'p95ms':>6} {'maxms':>6}",
        "-" * 72,
    ]
    for split_name in ("all", "train", "holdout"):
        sp = summary["splits"][split_name]
        for method in (*METHODS, "combined_uia_visual"):
            m = sp["methods"][method]
            p50 = "-" if m["latency_p50_ms"] is None else str(m["latency_p50_ms"])
            p95 = "-" if m["latency_p95_ms"] is None else str(m["latency_p95_ms"])
            mx = "-" if m["latency_max_ms"] is None else str(m["latency_max_ms"])
            caught_str = f"{m['caught']}/{m['positive_trials']}"
            lines.append(
                f"{split_name:<8} {method:<20} {caught_str:>8} {m['missed']:>7} "
                f"{m['false_positives']:>4} {p50:>6} {p95:>6} {mx:>6}"
            )
    if summary.get("workflow_outcomes"):
        lines.extend(["", "Workflow traces (#295 replay v1):"])
        for wf in summary["workflow_outcomes"]:
            extra = f" review={wf['review_summary']}" if wf.get("review_summary") else ""
            lines.append(
                f"  {wf['toolkit']:<8} {wf['scenario']:<10} -> {wf['decision']:<12} "
                f"(events={wf['event_count']}, t_ms={wf['t_ms']}){extra}"
            )
    return "\n".join(lines)


def _cmd_generate(args: argparse.Namespace) -> int:
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    schedules = generate_trial_schedule(seed=args.seed, total_trials=args.trials, smoke=args.smoke)
    for toolkit, trials in schedules.items():
        (out_dir / f"schedule_{toolkit}.json").write_text(
            json.dumps({"seed": args.seed, "toolkit": toolkit, "trials": trials}, indent=2) + "\n",
            encoding="utf-8",
        )
        wf_sched = generate_workflow_schedule(toolkit, fast_late=args.fast_late)
        (out_dir / f"workflow_schedule_{toolkit}.json").write_text(
            json.dumps({"toolkit": toolkit, "scenarios": wf_sched}, indent=2) + "\n",
            encoding="utf-8",
        )
    print(
        json.dumps(
            {
                "seed": args.seed,
                "smoke": args.smoke,
                "wpf_trials": len(schedules["wpf"]),
                "winforms_trials": len(schedules["winforms"]),
                "total_trials": len(schedules["wpf"]) + len(schedules["winforms"]),
            }
        )
    )
    return 0


def _cmd_score(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir)
    all_gt: list[dict[str, Any]] = []
    all_obs: list[dict[str, Any]] = []
    for toolkit in TOOLKITS:
        all_gt.extend(_read_jsonl(run_dir / f"ground_truth_{toolkit}.jsonl"))
        all_obs.extend(_read_jsonl(run_dir / f"observations_{toolkit}.jsonl"))
    if not all_gt:
        print("No ground_truth_*.jsonl files found", file=sys.stderr)
        return 1
    dataset_rows, summary = score_observations(all_gt, all_obs, source=args.source)
    summary["seed"] = args.seed

    workflow_outcomes: list[dict[str, Any]] = []
    wf_raw = run_dir / "workflow_raw"
    if wf_raw.exists():
        for toolkit in TOOLKITS:
            workflow_outcomes.extend(export_workflow_traces(wf_raw, run_dir / f"traces_{toolkit}", toolkit))
    summary["workflow_outcomes"] = workflow_outcomes

    _write_jsonl(run_dir / "dataset.jsonl", dataset_rows)
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(format_summary_table(summary))
    return 0


def _cmd_simulate(args: argparse.Namespace) -> int:
    summary = simulate_run(seed=args.seed, total_trials=args.trials, smoke=args.smoke, out_dir=Path(args.out))
    print(format_summary_table(summary))
    return 0


def _cmd_validate_traces(args: argparse.Namespace) -> int:
    trace_dir = Path(args.trace_dir)
    files = sorted(trace_dir.glob("*.json"))
    if not files:
        print(f"No JSON trace files in {trace_dir}", file=sys.stderr)
        return 1
    for f in files:
        trace = load_trace(f)
        print(f"OK {f.name}: scenario={trace.scenario} scope={trace.scope} events={len(trace.events)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Windows perception lab harness (stdlib only).")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_gen = sub.add_parser("generate", help="Generate reproducible seeded fixture schedules.")
    p_gen.add_argument("--seed", type=int, default=DEFAULT_SEED)
    p_gen.add_argument("--trials", type=int, default=DEFAULT_TRIALS)
    p_gen.add_argument("--smoke", action="store_true")
    p_gen.add_argument("--fast-late", action="store_true", help="Shorten late scenario deadline for quick smoke runs.")
    p_gen.add_argument("--out", required=True)
    p_gen.set_defaults(func=_cmd_generate)

    p_score = sub.add_parser("score", help="Score independent ground truth and observation JSONL logs.")
    p_score.add_argument("--run-dir", required=True)
    p_score.add_argument("--seed", type=int, default=DEFAULT_SEED)
    p_score.add_argument("--source", default="windows_cross_process")
    p_score.set_defaults(func=_cmd_score)

    p_sim = sub.add_parser("simulate", help="Run deterministic offline simulation and emit #295 traces.")
    p_sim.add_argument("--seed", type=int, default=DEFAULT_SEED)
    p_sim.add_argument("--trials", type=int, default=DEFAULT_TRIALS)
    p_sim.add_argument("--smoke", action="store_true")
    p_sim.add_argument("--out", required=True)
    p_sim.set_defaults(func=_cmd_simulate)

    p_val = sub.add_parser("validate-traces", help="Strictly validate #295 replay v1 trace JSON files.")
    p_val.add_argument("--trace-dir", required=True)
    p_val.set_defaults(func=_cmd_validate_traces)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
