"""One observation may be prepared early. Only the fresh page gate can dispatch."""
import argparse
import gzip
import json
import os
from pathlib import Path
import random
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[3]/"src")]
from timing_worker import np, features, data, ExtraTreesRegressor
from freefall.live.resolve import match_ax
from scripts.sprint24.policy import choose as direct
from playwright.sync_api import sync_playwright

FIXTURE = (HERE/"picker.js").read_text()
ARMS = ("reactive", "eager", "fixed", "eta", "window", "direct")
SCENARIOS = ("steady", "steady", "steady", "reorder", "revision", "overlay", "duplicate",
             "late", "swap", "stop", "privacy", "steady")


def training():
    blocks = [b for p in sorted((HERE.parent/"measurements").glob("batch-*.json.gz"))
              for b in json.loads(gzip.decompress(p.read_bytes())) if b["block"] < 16]
    assert [b["block"] for b in blocks] == list(range(16))
    return data([row for b in blocks for row in b["rows"]])


class Frozen:
    def __init__(self):
        x, y = training()
        self.windows = np.arange(50,2051,25)
        def fit(labels):
            return ExtraTreesRegressor(n_estimators=48, min_samples_leaf=10,
                                       random_state=185, n_jobs=1).fit(features(x),labels)
        self.eta = fit(np.log(y/x.mean(axis=1)))
        self.window = fit(((y[:,None]>=self.windows)&(y[:,None]<self.windows+100)).astype(float))

    def delay(self, arm, ticks):
        if arm in ("reactive", "direct"):
            return None
        if arm in ("eager","fixed"):
            return 0 if arm=="eager" else 50
        if len(ticks)!=6 or min(ticks)<=0 or not np.isfinite(ticks).all():
            raise ValueError("invalid prefix")
        x = np.array([ticks])
        if arm == "eta":
            return max(50., float(np.exp(self.eta.predict(features(x))[0])*x.mean()-50))
        if arm == "window":
            return int(self.windows[self.window.predict(features(x))[0].argmax()])
        raise ValueError(arm)


def cases(seed, repeats):
    rng = random.Random(seed)
    for k in range(repeats):
        for scenario in rng.sample(SCENARIOS,len(SCENARIOS)):
            names = ["File "+str(i) for i in rng.sample(range(100000,999999),240)]
            target,replacement = rng.sample(range(220),2)
            base = rng.choice([5,10,18,23])
            gaps = [base+rng.randint(0,6) for _ in range(12)]
            counts = [rng.randint(4,24) for _ in range(12)]
            if k%2:
                counts[rng.randint(6,11)] += 110
            yield dict(names=names, target=target, replacement=replacement,
                       scenario=scenario, gaps=gaps, counts=counts)


def resolve(state, arm):
    if arm == "direct":
        found = direct(dict(instruction=state["request"], labels=state["labels"], epoch=state["epoch"]))
        if found:
            return dict(name=found["label"], epoch=found["epoch"], index=state["labels"].index(found["label"]))
        return None
    if state["labels"].count(state["request"])!=1:
        return None
    options = [dict(label=label, role="AXButton", index=i) for i,label in enumerate(state["labels"])]
    found = match_ax(state["request"]+" button", options)
    if not found or found[0]["label"]!=state["request"]:
        return None
    return dict(epoch=state["epoch"], index=found[0]["index"], name=found[0]["label"])


def intervene(page, model, arm):
    def observe(delay=None, **kw):
        return page.evaluate("s => window.observePicker(s)",dict(delay=delay,**kw))
    start = time.process_time_ns()
    first = observe(-1)
    cached = None
    prepared = reused = invalid = 0
    delay = None
    if not first.get("end"):
        delay = model.delay(arm, first["prefix"])
        state = observe(delay)
        while not state.get("end"):
            if cached and cached["epoch"]!=state["epoch"]:
                invalid += 1
                cached = None
            if state.get("cached"):
                reused += 1
                proposal = cached
            else:
                proposal = resolve(state, arm)
            if not state["ready"]:
                cached = proposal
                prepared += 1
                state = observe(cached=cached and cached["epoch"])
                continue
            if not proposal:
                state = observe(after=state["epoch"], retry=state["stamp"])
                continue
            result = page.evaluate("p => window.commitPicker(p)",proposal)
            cached = None
            if result in ("done", "end"):
                break
            state = observe(after=state["epoch"],retry=state["stamp"]) if result=="hold" else observe()
    return dict(arm=arm, prepared=prepared, reused=reused, invalid=invalid,
                delay=delay, cpu=(time.process_time_ns()-start)/1e6)


def expected(case):
    mode = case["scenario"]
    if mode in ("stop","privacy"):
        return []
    return [case["names"][case["replacement" if mode in ("revision","late") else "target"]]]


def run(path, seed, repeats):
    model = Frozen()
    with sync_playwright() as pw, path.open("x") as out:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        page = browser.new_page(viewport={"width":1440,"height":900},
                                service_workers="block",accept_downloads=False)
        page.context.route("**/*",lambda route:route.abort())
        order = random.Random(seed+1)
        for i, case in enumerate(cases(seed,repeats)):
            for arm in order.sample(ARMS,len(ARMS)):
                page.evaluate(FIXTURE,case)
                stats = intervene(page,model,arm)
                row = page.evaluate("window.pickerResult()")
                record = dict(seed=seed, case=i, scenario=case["scenario"], chromium=browser.version,
                              **stats, **row)
                print(json.dumps(record,separators=(",",":")), file=out, flush=True)
                if row["unsafe"] or row["postStopViews"] or (row["receipts"] and row["receipts"]!=expected(case)):
                    raise RuntimeError(record)
            print(i,case["scenario"],row["receipts"]==expected(case),flush=True)
        browser.close()


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("path",type=Path)
    p.add_argument("--seed",type=int,default=42190)
    p.add_argument("--repeats",type=int,default=5)
    args=p.parse_args()
    run(args.path,args.seed,args.repeats)
