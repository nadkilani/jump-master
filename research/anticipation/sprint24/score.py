"""Frozen development suite. See README for the allowed inputs."""
import os
for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[var] = "1"

import csv
import importlib
import json
from pathlib import Path
import sys

import numpy as np
from sklearn.metrics import balanced_accuracy_score, log_loss

ROOT = Path(__file__).resolve().parents[1]
# The earlier standalone scripts use sibling imports with duplicate filenames.
sys.path.insert(0, str(ROOT/"event"))
import forecast as ev
from stress import contention
sys.modules.pop("forecast")
sys.path[0] = str(ROOT/"joint")
import forecast as jt
from adapt import schedule
sys.path[0] = str(ROOT/"browser")
import evaluate as ui
sys.path.pop(0)


def browser_data():
    def read(file):
        return json.loads((ROOT/"browser"/file).read_text())

    rows, labels, ctx = read("features.json"), read("labels.json"), read("context.json")
    rows.extend(ctx["sun"])
    labels["sun"] = read("sun.json")
    controls, y, train = [], [], []
    for row in rows:
        app, i = row["app"], row["index"]
        parent, popup = ((row["parent"],row["expandable"]) if app=="sun" else ctx[app][i])
        control = {key:row[key] for key in ("name","popup","toggle","w","h","pixels")}
        control.update(name=row["name"] or parent, popup=row["popup"] or popup)
        controls.append(control)
        y.append(i in labels[app]["panels"])
        train.append(app in ui.TRAIN)
    train = np.array(train)
    assert train.sum()==90 and (~train).sum()==106
    return [r for r,t in zip(controls,train) if t],np.array(y)[train],[
        r for r,t in zip(controls,train) if not t],np.array(y)[~train]


def run(model):
    scores, audit = {}, {}
    def record(name, ok):
        assert ok.ndim == 1 and ok.dtype == bool
        scores[name] = round(100*ok.mean(),4)
        audit[name] = {"hits":int(ok.sum()),"total":len(ok)}

    train = ev.generate(ev.TRAIN,8000,7110)
    for label, profiles in (("event",ev.TEST),("contention",[None])):
        preds, actual = [], []
        for i,task in enumerate(profiles):
            if task is None:
                x,y = contention(12000,291002)
                support = contention(500,152)[0]
            else:
                x,_,y = ev.generate([task],4000,7430+i)
                support = ev.generate([task],500,8000+i)[0]
            p = model.event(train[0],train[2],support,x)
            assert p.shape==(len(y),3) and (p>=0).all() and np.allclose(p.sum(1),1)
            preds.extend(p)
            actual.extend(y)
        p,y = np.array(preds),np.array(actual)
        record(label,p.argmax(1)==y)
        audit[label].update(bal_acc=round(balanced_accuracy_score(y,p.argmax(1)),5),
                            loss=round(log_loss(y,p),5))

    x,y,q,truth = browser_data()
    pred = model.browser(x,y,q)
    assert pred.shape==truth.shape and pred.dtype==bool
    record("panels",pred==truth)
    audit["panels"].update(fp=int(sum(pred & ~truth)),fn=int(sum(~pred & truth)))

    with (ROOT/"timing/traces.csv").open() as f:
        rows = list(csv.DictReader(f))
    ts = np.array([[float(r[f"elapsed_us_{i}"])/1000 for i in range(1,13)] for r in rows])
    prefix = np.diff(ts[:,:6],axis=1,prepend=0)
    actual = ts[:,-1]-ts[:,5]
    start = np.asarray(model.timing(prefix))
    assert start.shape==actual.shape and (start>=50).all() and np.isfinite(start).all()
    record("timing",(start<=actual)&(actual<start+100))

    train = tuple(np.concatenate(z) for z in zip(*[
        jt.simulate(task,8000,i+422) for i,task in enumerate(jt.TRAIN)]))
    hits, types = [], []
    for i,task in enumerate(jt.TEST):
        dt,obs,y,delay = jt.simulate(task,4000,i+10130)
        support = jt.simulate(task,128,i+10150)
        choice,start = model.joint(train,support,dt,obs)
        assert choice.shape==start.shape==y.shape and np.isin(choice,[0,1,2]).all()
        assert (start>=50).all() and np.isfinite(start).all()
        types.append(choice==y)
        hits.append((choice==y)&(start<=delay)&(delay<start+100))
    record("joint",np.concatenate(hits))
    audit["joint"].update(event_hits=int(np.sum(types)),slices=[int(h.sum()) for h in hits])
    return dict(scores=scores,audit=audit)


if __name__=="__main__":
    sys.modules["score"] = sys.modules[__name__]
    for name in sys.argv[1:] or ["baseline"]:
        report=run(importlib.import_module(name))
        print(json.dumps(dict(model=name,**report)),flush=True)
