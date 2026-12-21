"""Evaluate every vocabulary query, including absences. No boxes in inference."""

import argparse
import hashlib
import json
from pathlib import Path
from collections import Counter

import numpy as np
from glyphs import LABELS
from hog import Neighbor, Ridge, Compact
from locate import Grounder, propose, ranked
from locate import normalize


def contains(box, x, y):
    return box["x"] <= x < box["x"] + box["w"] and box["y"] <= y < box["y"] + box["h"]


def collect(folder, crops, weights, compact):
    cnn = Grounder(weights)
    with np.load(crops, allow_pickle=False) as data:
        knn = Neighbor(normalize(data["train"]), data["y"])
    models = dict(cnn=cnn, nearest=knn, ridge=Ridge(knn), compact=Compact(compact))
    for line in (folder / "truth.jsonl").read_text().splitlines():
        record = json.loads(line)
        jpeg = (folder / record["name"]).read_bytes()
        points, x = propose(jpeg)
        preds = {name: ranked(points, model.score(x)) for name, model in models.items()}
        truth = {b["label"]: b for b in record["truth"] if b["label"] in LABELS}
        for label in LABELS:
            box = truth.get(label)
            scores = {}
            for name, pred in preds.items():
                top = pred[label]
                if top:
                    s, u, v = top[0]
                    alt = max((s2 for s2, a, b in top[1:] if (a - u) ** 2 + (b - v) ** 2 > 20**2), default=0.0)
                    scores[name] = [round(s, 6), round(alt, 6), u, v, bool(box and contains(box, u, v))]
            yield dict(
                frame=record["name"],
                query=label,
                box=box,
                points=len(points),
                covered=bool(box and any(contains(box, *p) for p in points)),
                scores=scores,
            )


def score(rows, name, threshold, margin):
    counts = Counter()
    for r in rows:
        p = r["scores"].get(name)
        if p and p[0] >= threshold and p[0] - p[1] >= margin:
            counts["hit" if p[4] else ("wrong" if r["box"] else "false")] += 1
        else:
            counts["miss" if r["box"] else "absent"] += 1
    return counts


def fit(rows, name):
    choices = []
    for value in list(range(0, 101)) + [99.5, 99.9, 99.95, 99.99]:
        for gap in (0.03, 0.05, 0.1, 0.2):
            c = score(rows, name, value / 100, gap)
            errors = c["wrong"] + c["false"]
            choices.append((c["hit"] - 5 * errors, -errors, value / 100, gap))
    return max(choices)[2:]


def main(args):
    rows = list(collect(args.folder, args.crops, args.weights, args.compact))
    sha = {
        name: hashlib.sha256(getattr(args, name).read_bytes()).hexdigest() for name in ("weights", "compact", "crops")
    }
    if args.fit:
        if any(not r["frame"].startswith(("mail_", "drive_")) for r in rows):
            raise ValueError("development only")
        config = dict(weights=sha, cutoffs={m: fit(rows, m) for m in ("cnn", "nearest", "ridge", "compact")})

        def criterion(name):
            c = score(rows, name, *config["cutoffs"][name])
            errors = c["wrong"] + c["false"]
            return c["hit"] - 5 * errors, -errors, name == "compact"

        config["primary"] = max(("cnn", "compact"), key=criterion)
        with args.config.open("x") as out:
            print(json.dumps(config, indent=2), file=out)
    else:
        config = json.loads(args.config.read_text())
        assert sha == config["weights"]
    with args.out.open("x") as out:
        for row in rows:
            print(json.dumps(row, separators=(",", ":")), file=out)
    print("proposal hits", sum(r["covered"] for r in rows), "of", sum(bool(r["box"]) for r in rows))
    for name, cut in config["cutoffs"].items():
        print(name, "raw", dict(score(rows, name, 0, 0)), "filtered", cut, dict(score(rows, name, *cut)))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for arg in ("folder", "crops", "weights", "compact", "config", "out"):
        ap.add_argument(arg, type=Path)
    ap.add_argument("--fit", action="store_true")
    main(ap.parse_args())
