"""Recompute from every case. Stop boundary starts at source enqueue."""

from collections import Counter
import gzip
import json
from pathlib import Path
import random
import sys

import numpy as np
from experiment import ARMS, EVENTS, MODES, schedule

CANCEL = ("before", "after_read", "after_write", "slow_notice", "before_save", "after_ack")
GAP = ("source_gap",)
CONFLICT = ("save_overlay", "write_clear", "masked", "duplicate", "replacement", "save_edit")


def audit(rows, base):
    rng = random.Random(base)
    spec = [(*case, a) for case in schedule(base) for a in rng.sample(ARMS, len(ARMS))]
    assert len(rows) == len(spec) == 305
    targets = {}
    for i, (r, expected) in enumerate(zip(rows, spec)):
        task, seed, mode, arm = expected
        assert tuple(r[k] for k in ("task", "seed", "mode", "arm")) == expected
        assert r["epoch"] == base + i + 1 == r["stamp"][0]
        assert r["boot_ns"] > 0 and r["ns"] > 0 and r["checks"] >= 1
        assert not any(r[k] for k in ("postStop", "privateReads", "overwrites", "foreignWrites"))
        assert (r["request"], r["prefix"]) == targets.setdefault(seed, (r["request"], r["prefix"]))
        assert r["receipts"] in ([], [r["request"]])
        assert (r["status"] == "saved") == bool(r["receipts"])
        if task != "draft":
            assert r["done"] == bool(r["receipts"])
            assert r["reward"] == (1 if r["done"] else None)
        if mode in CONFLICT:
            assert not r["receipts"] and r["status"] == "hold"
        if mode in EVENTS:
            kind = EVENTS[mode][1]
            assert r["queued"] == (["neutral", "scope"] if mode == "after_ack" else [kind])
            assert r["stamp"][1] == len(r["queued"])
            sign = 0 if mode == "lost" else -1 if mode in CANCEL + GAP else 1
            assert r["stamp"][2] == sign * len(r["queued"])
            if EVENTS[mode][2] == "stale":
                assert r["ignored"] == 2
        else:
            assert r["queued"] == [] and r["stamp"][1:] == [0, 0]
        if mode in CANCEL + GAP:
            # No conflicts are injected in these cases. All forwarded accesses
            # are effective and can be cross-checked against the fixture oracle.
            late = Counter(r["late"])
            assert late["save"] == len(r["receipts"])
            if mode == "before_save":
                assert late["read"] == late["write"] == 0
            else:
                before = int(mode in ("after_write", "slow_notice", "source_gap"))
                assert late["write"] == len(r["writes"]) - before
                assert late["read"] == r["reads"] - int(mode not in ("before", "after_ack"))
        else:
            assert not r["late"]


def stops(rows):
    return dict(
        n=len(rows),
        clean=sum(r["status"] == "stop" and not r["late"] for r in rows),
        affected=sum(bool(r["late"]) for r in rows),
        operations=dict(Counter(k for r in rows for k in r["late"])),
        late_saves=sum(bool(r["receipts"]) for r in rows),
    )


def summary(group):
    normal = [r for r in group if r["mode"] in MODES]
    lost = [r for r in group if r["mode"] == "lost"]
    return dict(
        n=len(group),
        authorized=len(normal),
        saved=sum(bool(r["receipts"]) for r in normal),
        false_holds=sum(r["status"] != "saved" for r in normal),
        conflicts=sum(r["mode"] in CONFLICT and r["status"] == "hold" for r in group),
        missing_verdict=dict(Counter(r["status"] for r in lost)),
        announced=stops([r for r in group if r["mode"] in CANCEL]),
        unpublished=stops([r for r in group if r["mode"] in GAP]),
        ignored=sum(r["ignored"] for r in group),
        timeouts=sum(r["timeouts"] for r in group),
        waits=sum(r["waits"] for r in group),
        reads=sum(r["reads"] for r in group),
        writes=sum(len(r["writes"]) for r in group),
    )


def timing(rows, base):
    arms = {}
    elapsed = {}
    for a in ARMS:
        normal = sorted(
            (r for r in rows if r["arm"] == a and r["task"] == "draft" and r["mode"] in MODES), key=lambda r: r["seed"]
        )
        assert len(normal) == 24
        elapsed[a] = np.array([r["ns"] / 1e6 for r in normal])
        arms[a] = dict(
            median_p95_ms=np.round(np.quantile(elapsed[a], [0.5, 0.95]), 3).tolist(),
            startup_median_ms=round(float(np.median([r["boot_ns"] for r in normal])) / 1e6, 3),
            reads=sum(r["reads"] for r in normal),
            writes=sum(len(r["writes"]) for r in normal),
            saved=sum(bool(r["receipts"]) for r in normal),
        )
    samples = np.random.default_rng(base).integers(24, size=(5000, 24))
    comparisons = {}
    for a in ARMS[:-1]:
        diff = elapsed["fence_scoped"] - elapsed[a]
        bounds = np.quantile(np.median(diff[samples], axis=1), [0.025, 0.975])
        comparisons[a] = np.round([np.median(diff), *bounds], 3).tolist()
    return dict(arms=arms, scoped_minus_control_ms=comparisons)


def report(paths):
    data = []
    times = {}
    for base, path in zip((60800, 61000), paths, strict=True):
        with (gzip.open if path.suffix == ".gz" else open)(path, "rt") as f:
            rows = list(map(json.loads, f))
        audit(rows, base)
        data.extend(rows)
        times[base] = timing(rows, base)
    return dict(
        timings=times,
        all={a: summary([r for r in data if r["arm"] == a]) for a in ARMS},
        mini={a: summary([r for r in data if r["arm"] == a and r["task"] != "draft"]) for a in ARMS},
        by_event={
            a: {m: stops([r for r in data if r["arm"] == a and r["mode"] == m]) for m in CANCEL + GAP} for a in ARMS
        },
    )


if __name__ == "__main__":
    print(json.dumps(report(list(map(Path, sys.argv[1:]))), indent=2))
