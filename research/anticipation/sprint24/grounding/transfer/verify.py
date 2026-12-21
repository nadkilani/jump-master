"""Offline evidence audit and whole-scene resampling."""

import json
from pathlib import Path
import numpy as np

from assess import BASE, LABELS, count, load

ROOT = Path(__file__).resolve().parent


def transfer():
    rows = load(ROOT / "evidence/transfer.jsonl.gz")
    cut = json.loads((ROOT / "settings.json").read_text())["cutoffs"]
    assert len(rows) == 48
    assert {r["frame"] for r in rows} == {f"{app}_{i}.jpg" for i in range(9132, 9156) for app in ("sheet", "editor")}
    for r in rows:
        assert set(r["original"]) == set(BASE)
        assert set(r["boxes"]) <= set(LABELS)
        assert set(r["covered"]) <= set(r["boxes"])
    # Compare share of present queries hit, including all misses and mistaken positions.
    total = np.array([len(set(BASE) & set(r["boxes"])) for r in rows])
    hits = np.array([count([r], cut, BASE)["hit"] - count([r], None, BASE, True)["hit"] for r in rows])
    draws = np.random.default_rng(6815).integers(48, size=(5000, 48))
    interval = 100 * np.quantile(hits[draws].sum(1) / total[draws].sum(1), [0.025, 0.975])
    return dict(
        original=count(rows, None, BASE, True),
        shared=count(rows, cut, BASE),
        new=count(rows, cut, LABELS[len(BASE) :]),
        difference_pp=[round(float(x), 2) for x in (100 * hits.sum() / total.sum(), *interval)],
        visible_candidates=sum(len(r["covered"]) for r in rows),
        all=count(rows, cut),
        raw=count(rows, (0, 0, 0)),
        classes={label: dict(count(rows, cut, [label])) for label in LABELS},
    )


def stream(path):
    rows = load(ROOT / "evidence" / path)
    assert [(r["seed"], r["phase"]) for r in rows] == [
        (i, k) for i in range(20) for k in ("start", "status", "scroll", "shift", "revoke", "return")
    ]
    for r in rows:
        assert r["cold"]["points"] == r["reuse"]["points"]
        if r["phase"] in ("start", "revoke", "return"):
            assert not r["reuse"]["retained"]
        if r["phase"] == "revoke":
            assert not r["reuse"]["points"] and r["reuse"]["total"] == 0
    warm = [r for r in rows if r["phase"] in ("status", "scroll", "shift")]
    times = {a: np.array([r[a]["ns"] for r in warm]) / 1e6 for a in ("cold", "reuse")}
    delta = (times["reuse"] - times["cold"]).reshape(20, 3)
    draws = np.random.default_rng(917).integers(20, size=(5000, 20))
    bounds = np.quantile(np.median(delta[draws], axis=(1, 2)), [0.025, 0.975])
    return dict(
        descriptors=sum(r["reuse"]["total"] for r in warm),
        reused=sum(r["reuse"]["retained"] for r in warm),
        median_p95_ms={a: np.round(np.quantile(x, [0.5, 0.95]), 3).tolist() for a, x in times.items()},
        paired_ms=np.round([np.median(delta), *bounds], 3).tolist(),
    )


if __name__ == "__main__":
    print(
        json.dumps(
            dict(transfer=transfer(), cleared=stream("stream.jsonl.gz"), plain=stream("plain.jsonl.gz")), indent=2
        )
    )
