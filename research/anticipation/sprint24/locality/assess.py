"""Validate exact receipts, gate coverage, location equivalence and paired timing."""

from collections import Counter
import gzip
import json
import sys

import numpy as np

from bench import ARMS, TASK, fixture, schedule


def audit(rows, base):
    want = {(t, s, m, a, l) for t, s, m in schedule(base) for a in ARMS for l in (True, False)}
    targets = {}
    mirror = {}
    for r in rows:
        key = tuple(r[k] for k in ("task", "seed", "mode", "arm", "local"))
        assert r.get("barrier") == ("timer" if base >= 56600 else None)
        assert key in want, key
        want.remove(key)
        task, seed, mode, arm, local = key
        spec = [r[k] for k in ("requested", "prefix", "focus")]
        assert spec == targets.setdefault(seed, spec)
        stopped = mode in (*fixture.STOP, "queued_stop", "queued_scope")
        saved = mode in fixture.SAVE
        expected = "saved" if saved else "stop" if stopped else "hold"
        assert r["status"] == expected and r["stopped"] == stopped, key
        assert r["receipts"] == ([r["requested"]] if saved else []), key
        if task == TASK:
            assert r["done"] == saved and r["reward"] == (1 if saved else None)
        assert not any(r[k] for k in ("privateReads", "postStop", "foreignWrites", "overwrites"))
        assert r["ns"] > 0 and r["cpu"] >= 0
        assert [k for op, k, v in r["calls"] if op == "write" and v == "ok"] == r["writes"]
        if saved:
            assert r["calls"][-1] == ["save", None, "saved"]
        if mode.startswith("queued_"):
            assert mode in r["events"], key
            if stopped:
                assert len(r["writes"]) == 1 and r["reads"] == 1
        evidence = [r[k] for k in ("calls", "events", "denials", "receipts", "writes", "reads", "status")]
        assert evidence == mirror.setdefault((seed, arm), evidence), key
    assert not want


def report(rows, base, task):
    arms = {}
    times = {}
    for local in (False, True):
        for arm in ARMS:
            label = ("local_" if local else "bridge_") + arm
            subset = sorted(
                (r for r in rows if (r["task"], r["local"], r["arm"]) == (task, local, arm)), key=lambda r: r["seed"]
            )
            successes = [r for r in subset if r["mode"] in fixture.SAVE]
            ns = times[label] = np.array([r["ns"] for r in successes]) / 1e6
            med, p95 = np.quantile(ns, [0.5, 0.95])
            arms[label] = dict(
                outcomes=dict(Counter(r["status"] for r in subset)),
                median_ms=round(float(med), 3),
                p95_ms=round(float(p95), 3),
                cpu_ms=round(sum(r["cpu"] for r in successes) / 1e6, 3),
                reads=sum(r["reads"] for r in successes),
                writes=sum(len(r["writes"]) for r in successes),
                driver_calls=sum(1 if local else len(r["calls"]) for r in successes),
                writes_on_holds=sum(len(r["writes"]) for r in subset if r["status"] == "hold"),
            )
    n = len(times["local_scoped"])
    samples = np.random.default_rng(base).integers(n, size=(5000, n))
    pairs = {}
    for a, b in [("local_" + a, "bridge_" + a) for a in ARMS] + [
        ("local_scoped", "local_" + b) for b in ("reactive", "eager")
    ]:
        diff = times[a] - times[b]
        lo, hi = np.quantile(np.median(diff[samples], axis=1), [0.025, 0.975])
        pairs[a + " minus " + b] = [round(float(x), 3) for x in (np.median(diff), lo, hi)]
    return dict(arms=arms, paired_ms=pairs)


if __name__ == "__main__":
    assert len(sys.argv) == 5
    output = {}
    for base, path in zip((56200, 56400, 56600, 56800), sys.argv[1:]):
        with (gzip.open if path.endswith(".gz") else open)(path, "rt") as f:
            rows = list(map(json.loads, f))
        audit(rows, base)
        output[base] = {task: report(rows, base, task) for task in ("draft", TASK)}
    print(json.dumps(output, indent=2))
