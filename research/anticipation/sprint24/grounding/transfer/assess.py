"""Compare deployed prototypes with multi-scale normalized retrieval."""

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import time

from engine import Specialist, Scope
from glyphs import LABELS as BASE
from specialist import LABELS, Atlas, accepted

HERE = Path(__file__).resolve().parent


def inside(point, box):
    return bool(
        point and box and box["x"] <= point[0] < box["x"] + box["w"] and box["y"] <= point[1] < box["y"] + box["h"]
    )


def load(path):
    with (gzip.open if path.suffix == ".gz" else open)(path, "rt") as f:
        return list(map(json.loads, f))


def measure(folder, old):
    model = Atlas(HERE / "vectors.npz")
    base = Specialist("compact") if old else None
    for index, record in enumerate(load(folder / "truth.jsonl")):
        jpeg = (folder / record["frame"]).read_bytes()
        boxes = {b["label"]: b for b in record["boxes"] if b["label"] in LABELS}
        predictions = {}
        for policy in ("atlas", "base") if index % 2 else ("base", "atlas"):
            if policy == "base" and base is None:
                continue
            start = time.perf_counter_ns()
            if policy == "atlas":
                points, predictions = model.score(jpeg)
                elapsed = time.perf_counter_ns() - start
            else:
                scope = Scope(index, 0, "synthetic")
                base.prepare(jpeg, scope)
                original = {l: base.lookup(l, jpeg, scope) for l in BASE}
                cost = time.perf_counter_ns() - start
        yield dict(
            frame=record["frame"],
            boxes=boxes,
            covered=[l for l, b in boxes.items() if any(inside(p, b) for p in points)],
            predictions=predictions,
            original=original if old else {},
            ns=elapsed,
            base_ns=cost if old else 0,
        )


def count(rows, cut, labels=LABELS, old=False):
    c = Counter()
    for r in rows:
        for label in labels:
            box = r["boxes"].get(label)
            pred = r["predictions"].get(label)
            point = r["original"].get(label) if old else (pred[-2:] if accepted(pred, cut) else None)
            if point:
                c["hit" if inside(point, box) else ("wrong" if box else "false")] += 1
            else:
                c["miss" if box else "absent"] += 1
    return c


def fit(rows):
    choices = []
    for confidence in range(55, 96, 2):
        for gap in (0, 0.01, 0.03, 0.05, 0.08):
            for ambiguity in (0.015, 0.04, 0.08):
                cut = (confidence / 100, gap, ambiguity)
                c = count(rows, cut)
                e = c["wrong"] + c["false"]
                choices.append((c["hit"] - 5 * e, -e, cut))
    return max(choices)[2]


def report(rows, cut):
    print("queries", len(rows) * len(LABELS), "covered", sum(len(r["covered"]) for r in rows))
    print("raw", dict(count(rows, (0, 0, 0))))
    print("filtered", cut, dict(count(rows, cut)))
    print("common", dict(count(rows, cut, BASE)))
    if rows[0]["original"]:
        print("v1", dict(count(rows, None, BASE, True)))
    print("new", dict(count(rows, cut, LABELS[len(BASE) :])))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--fit", action="store_true")
    args = ap.parse_args()
    sha = hashlib.sha256((HERE / "vectors.npz").read_bytes()).hexdigest()
    config = HERE / "settings.json"
    if args.fit:
        assert all(r["frame"].startswith("dev") for r in load(args.folder / "truth.jsonl"))
    else:
        data = json.loads(config.read_text())
        assert data["sha256"] == sha
    with args.output.open("x") as out:
        for row in measure(args.folder, not args.fit):
            print(json.dumps(row, separators=(",", ":")), file=out, flush=True)
    rows = load(args.output)
    if args.fit:
        cut = fit(rows)
        with config.open("x") as f:
            print(json.dumps(dict(sha256=sha, cutoffs=cut), indent=2), file=f)
    else:
        cut = data["cutoffs"]
    report(rows, cut)
