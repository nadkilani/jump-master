"""Evaluate missing-name recovery and a separate geometric fallback."""
from evaluate import TRAIN, TEST, features, pixels, make_pipeline, StandardScaler, LogisticRegression
from pathlib import Path
from PIL import Image
import json
import sys
import numpy as np


def snapshot(rows):
    out = Path("runs/context")
    extra = {}
    for app in TRAIN + TEST:
        current = json.loads((out / f"{app}-pre.json").read_text())
        old = [r for r in rows if r["app"] == app]
        assert len(current) == len(old)
        for before, now in zip(old,current):
            assert all(now[k] == before[k] for k in now if k not in ("parent","expandable"))
        extra[app] = [[r["parent"],r["expandable"]] for r in current]
    with Image.open(out / "sun.png") as im:
        extra["sun"] = [dict(r,pixels=pixels(im,r))
                        for r in json.loads((out / "sun.json").read_text())]
    Path("context.json").write_text(json.dumps(extra,indent=1)+"\n")


def main():
    rows = json.loads(Path("features.json").read_text())
    labels = json.loads(Path("labels.json").read_text())
    if "--extract" in sys.argv:
        snapshot(rows)
    extra = json.loads(Path("context.json").read_text())
    labels["sun"] = json.loads(Path("sun.json").read_text())
    assert len(extra["sun"]) == labels["sun"]["n"]
    rows.extend(extra["sun"])
    app = np.array([r["app"] for r in rows])
    train = np.isin(app,TRAIN)
    y = np.array([r["index"] in labels[r["app"]]["panels"] for r in rows])
    raw = np.array([features(r) for r in rows],float)
    extended = []
    for r in rows:
        parent, popup = ((r["parent"],r["expandable"]) if r["app"]=="sun"
                         else extra[r["app"]][r["index"]])
        extended.append(features(dict(r,name=r["name"] or parent,popup=r["popup"] or popup)))
    x = np.array(extended,float)

    def classify(z):
        m = make_pipeline(StandardScaler(), LogisticRegression(C=.5))
        return m.fit(z[train],y[train]).predict_proba(z)[:,1]

    full = classify(x)
    shape = classify(x[:,5:])
    pred = {"original":classify(raw), "parent":full, "rule":x[:,[0,2,3]].max(axis=1),
            "fallback":np.where(x[:,4],shape,full)}
    for name in [*TEST, "previous", "sun"]:
        mask = np.isin(app,TEST) if name=="previous" else app==name
        print(name, "missing names before/after",int(raw[mask,4].sum()),int(x[mask,4].sum()))
        for method,p in pred.items():
            ok = (p>=.5)==y
            fp = (mask & ~ok & ~y).sum()
            fn = (mask & ~ok & y).sum()
            print(f" {method:9} {ok[mask].sum()}/{mask.sum()} FP={fp} FN={fn}")


if __name__ == "__main__":
    main()
