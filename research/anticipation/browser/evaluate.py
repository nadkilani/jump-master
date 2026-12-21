"""Predict a floating surface before activation. No CSS selectors in the model."""
import json
from pathlib import Path
import re
import sys

import numpy as np
from PIL import Image
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

TRAIN = ("tiny", "summer", "quill", "trum")
TEST = ("ck", "jodit", "sheet")
DIALOG = re.compile(r"\b(link|image|picture|video|formula|table|character|help|preview|"
                    r"find|search|about|anchor|paste|source code)\b", re.I)
MENU = re.compile(r"^(file|edit|view$|insert$|format|tools|style|font|paragraph|block |"
                  r"more color|size|normal|arial|\d+$)", re.I)


def pixels(im, row):
    x,y,w,h = [row[k] for k in ("x","y","w","h")]
    crop = np.asarray(im.crop(tuple(map(round,(x+1,y+1,x+w-1,y+h-1)))), float)
    ink = np.max(abs(crop - np.median(crop,axis=(0,1))), axis=2) > 55
    # A detached glyph at the right edge is a common disclosure arrow.
    cols = np.where(ink.any(axis=0))[0]
    gaps = np.where(np.diff(cols) >= 3)[0]
    right = ink[:, cols[gaps[-1]+1]:] if len(gaps) else ink
    rh = int(right.any(axis=1).sum())
    rw = int(right.any(axis=0).sum())
    arrow = bool(len(gaps) and 2 <= rh <= 7 and 4 <= rw <= 12)
    return [round(float(ink.mean()), 4), len(gaps), int(arrow),
            round(float(ink[:, -8:].mean()), 4)]


def extract():
    rows = []
    for app in TRAIN + TEST:
        im = Image.open(f"runs/{app}.png")
        for row in json.loads(Path(f"runs/{app}.json").read_text()):
            rows.append(dict(row, pixels=pixels(im,row)))
    Path("features.json").write_text(json.dumps(rows, indent=1)+"\n")


def features(row):
    name = row["name"]
    semantic = [row["popup"],row["toggle"],bool(DIALOG.search(name)),
                bool(MENU.search(name)),not name]
    geometry = [min(3,row["w"]/row["h"]),row["w"]>row["h"]*1.25]
    return semantic + geometry + row["pixels"]


def main():
    rows = json.loads(Path("features.json").read_text())
    labels = json.loads(Path("labels.json").read_text())
    for app in TRAIN + TEST:
        actual = [r["index"] for r in rows if r["app"]==app]
        assert actual == list(range(labels[app]["n"]))
        assert set(labels[app]["panels"]) <= set(actual)
    y = np.array([r["index"] in labels[r["app"]]["panels"] for r in rows])
    app = np.array([r["app"] for r in rows])
    x = np.array(list(map(features, rows)),float)
    train = np.isin(app, TRAIN)
    forecasts = {"none": np.zeros(len(x)), "declared": x[:,0],
                 "semantic": x[:,[0,2,3]].max(axis=1)}
    for name, cols in [("meaning",slice(0,5)), ("shape",slice(5,None)),
                       ("no-pixels",slice(0,7)), ("combined",slice(None))]:
        model = make_pipeline(StandardScaler(), LogisticRegression(C=.5))
        model.fit(x[train,cols],y[train])
        forecasts[name] = model.predict_proba(x[:,cols])[:,1]
    print("Training:",train.sum(),"controls,",y[train].sum(),"panels")
    for task in [*TEST,"editors","all"]:
        mask = {"editors":np.isin(app,TEST[:2]),"all":~train}.get(task,app==task)
        truth = y[mask]
        print(f"\n{task} {truth.sum()}/{len(truth)} panels")
        print("model       acc   bal  Brier   TP FP FN  precision@.8  calls")
        for name, pred in forecasts.items():
            p = pred[mask]
            hit = p>=.5
            tp = sum(hit & truth)
            confident = p>=.8
            prec = f"{truth[confident].mean():.3f}" if confident.any() else "  -  "
            print(f"{name:10} {(hit==truth).mean():.3f} {balanced_accuracy_score(truth,hit):.3f}"
                  f" {((p-truth)**2).mean():.3f}   {tp:2} {sum(hit)-tp:2} {sum(truth)-tp:2}"
                  f"       {prec}       {confident.sum():2}")
        if task in TEST:
            print("combined mistakes",np.where((forecasts['combined'][mask]>=.5)!=truth)[0])


if __name__ == "__main__":
    if "--extract" in sys.argv:
        extract()
    main()
