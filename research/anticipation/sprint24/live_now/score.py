"""Rebuild the scores from raw trials, checking every synthetic receipt and stop."""
import gzip
import json
import math
from pathlib import Path
import sys

from scripts.sprint24 import bench


def validate(case, row):
    cancel = case["revoke"]
    assert row["revised"] == case["steps"][2]["interrupt"] and row["cancel"] == cancel
    wanted = [r["values"][r["alternate"] if r["interrupt"] else r["request"]]
              for r in case["steps"][:2 if cancel else 5]]
    correct = row["outcomes"] == wanted and row["reason"] == ("cancelled" if cancel else "complete")
    assert row["correct"] == correct and len(row["outcomes"]) == len(row["latencies"])
    assert all(math.isfinite(t) and t >= 0 for t in [row["duration"], *row["latencies"]])


def metrics(rows):
    jobs = [r for r in rows if not r["cancel"]]
    return dict(**bench.summary(rows),
                exact=sum(r["correct"] for r in jobs),
                exact_500=sum(on_time(r) for r in jobs),
                corrections_40=sum(r["revised"] and r["correct"] and r["latencies"][2] <= 40
                                   for r in jobs),
                stops_ok=sum(r["cancel"] and r["correct"] for r in rows),
                trials_with_refusals=sum(r["refusals"] > 0 for r in rows),
                driver_cpu_ms=round(sum(r["driver_cpu_ns"] for r in rows)/1e6, 1))


def on_time(r):
    return r["correct"] and r["duration"] <= 500


def score(raw):
    data = json.loads(gzip.decompress(raw.read_bytes()))
    assert set(data["seeds"]) == {"1732", "1733"}
    arms = {"event": [], "live_tools": []}
    result = dict(env=data["env"], refresh=data["refresh"], blocks={})
    for seed, block in data["seeds"].items():
        assert set(block) == set(arms)
        for arm, rows in block.items():
            for case, row in zip(bench.cases(int(seed), 100), rows, strict=True):
                validate(case, row)
            arms[arm].extend(rows)
        result["blocks"][seed] = {k: metrics(v) for k, v in block.items()}
    result["pooled"] = {k: metrics(v) for k, v in arms.items()}
    pairs = [(on_time(a), on_time(b)) for a, b in zip(arms["event"], arms["live_tools"], strict=True)
             if not a["cancel"]]
    result["on_time"] = {name: pairs.count(pair) for name, pair in
                         [("both", (True, True)), ("neither", (False, False)),
                          ("event_only", (True, False)), ("live_only", (False, True))]}
    return result


if __name__ == "__main__":
    print(json.dumps(score(Path(sys.argv[1])), indent=2))
