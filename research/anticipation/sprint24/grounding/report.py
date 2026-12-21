"""Regenerate the written results from recorded decisions and latency traces offline."""

from collections import Counter
import gzip
import hashlib
import json
import numpy as np

from engine import HERE, LABELS
from evaluate import contains, score
from timed import ARMS, cases

EVIDENCE = HERE / "evidence"
CONFIG = json.loads((HERE / "cutoffs.json").read_text())
POSITIVE = ("stable", "move", "change")


def read(name):
    opener = gzip.open if name.endswith(".gz") else open
    with opener(EVIDENCE / name, "rt") as file:
        return list(map(json.loads, file))


def vision(split):
    rows = read(split + ".jsonl.gz")
    frames = sorted({r["frame"] for r in rows})
    assert len(rows) == 384 and len(frames) == 32
    assert {(r["frame"], r["query"]) for r in rows} == {(f, q) for f in frames for q in LABELS}
    assert all(r["frame"].startswith("calendar_") == (split == "test") for r in rows)
    for r in rows:
        for _, _, u, v, hit in r["scores"].values():
            assert hit == bool(r["box"] and contains(r["box"], u, v))
    result = dict(visible=sum(bool(r["box"]) for r in rows), coverage=sum(r["covered"] for r in rows))
    for name, (threshold, gap) in CONFIG["cutoffs"].items():
        misses = Counter()
        for r in rows:
            counts = score([r], name, threshold, gap)
            if counts["miss"] + counts["false"] + counts["wrong"]:
                misses[r["query"]] += 1
        result[name] = dict(
            raw=dict(score(rows, name, 0, 0)),
            filtered=dict(score(rows, name, threshold, gap)),
            errors_by_label=dict(misses),
        )
    return result


def stats(ms):
    return [round(float(i), 3) for i in np.quantile(ms, [0.5, 0.95])]


def timing(base, file):
    rows = read(file)
    pairs = {}
    expected = [(s, f, m, b, d, a) for s, f, m, b, d, order in cases(base) for a in order]
    assert len(rows) == len(expected) == 144
    for row, spec in zip(rows, expected):
        assert tuple(row[k] for k in ("seed", "family", "mode", "busy", "lead_ms", "arm")) == spec
        label = row["query"]
        assert label == pairs.setdefault(row["seed"], label)
        mode = row["mode"]
        assert row["receipts"] in ([], [label])
        assert not row["receipts"] or mode in POSITIVE
        assert bool(row["receipts"]) == (row["status"] == "clicked")
        assert row["hits"] in (0, 1)
        assert not row["hits"] or (row["same"] and row["early"] and mode not in ("move", "change"))
        if mode in ("private", "cancel"):
            assert row["fresh_ns"] == 0 and row["point"] is None and row["calls"] == int(row["early"])
        else:
            assert row["calls"] == int(row["early"]) + 1 - row["hits"]
    result = {}
    measures = {}
    for arm in ARMS:
        group = [r for r in rows if r["arm"] == arm]
        actions = [r for r in group if r["mode"] in POSITIVE]
        assert len(actions) == 24
        measures[arm] = {k: np.array([r[k] for r in actions]) / 1e6 for k in ("wait_ns", "total_ns", "fresh_ns")}
        result[arm] = dict(
            exact=sum(bool(r["receipts"]) for r in actions),
            wrong_or_missed=[r["seed"] for r in actions if not r["receipts"]],
            premature_absent_proposals=sum(r["mode"] == "absent" and r["point"] is not None for r in group),
            outcomes=dict(Counter(r["status"] for r in group)),
            cache_hits=sum(r["hits"] for r in group),
            unused_preparations=sum(r["early"] and not r["hits"] for r in group),
            inference_calls=sum(r["calls"] for r in group),
            cpu_ms=round(sum(r["cpu_ns"] for r in group) / 1e6, 3),
            median_p95_ms={k.removesuffix("_ns"): stats(x) for k, x in measures[arm].items()},
        )
    draws = np.random.default_rng(base).integers(24, size=(5000, 24))
    diffs = {}
    for a, b in (("stable", "reactive"), ("stable", "eager"), ("eager", "reactive")):
        for key in ("wait_ns", "total_ns"):
            d = measures[a][key] - measures[b][key]
            low, high = np.quantile(np.median(d[draws], axis=1), [0.025, 0.975])
            diffs[f"{a}-{b} {key[:-3]}"] = [round(float(v), 3) for v in (np.median(d), low, high)]
    return dict(arms=result, paired_ms=diffs)


if __name__ == "__main__":
    for path, k in (("icons.npz", "weights"), ("compact.npz", "compact")):
        assert hashlib.sha256((HERE / path).read_bytes()).hexdigest() == CONFIG["weights"][k]
    profile = read("profile.jsonl")
    assert len(profile) == 64
    cost = {k: stats([r["ns"] / 1e6 for r in profile if r["model"] == k]) for k in ("compact", "cnn")}
    print(
        json.dumps(
            dict(
                dev=vision("dev"),
                test=vision("test"),
                profile=cost,
                first=timing(27400, "wait1.jsonl.gz"),
                second=timing(28400, "wait2.jsonl.gz"),
            ),
            indent=2,
        )
    )
