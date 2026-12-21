"""Evaluate the shared browser control and separately randomized verifier slot groups."""
import gzip
import json
from pathlib import Path
import sys

import numpy as np
from threadpoolctl import threadpool_limits
from scripts.sprint24 import slots
from observe import SEEDS, bench


def browser(rows):
    assert len(rows)==400
    result={}
    for seed in SEEDS:
        block=[r for r in rows if r["seed"]==seed]
        for i,(case,r) in enumerate(zip(bench.cases(seed,100),block,strict=True)):
            assert r["index"]==i and r["cancel"]==case["revoke"]
            assert r["revised"]==case["steps"][2]["interrupt"]
            wanted=[s["values"][s["alternate"] if s["interrupt"] else s["request"]]
                    for s in case["steps"][:2 if case["revoke"] else 5]]
            assert r["correct"]==(r["outcomes"]==wanted and
                                  r["reason"]==("cancelled" if case["revoke"] else "complete"))
            assert len(r["latencies"])==len(r["outcomes"])
        result[seed]=stats(block)
    result["pooled"]=stats(rows)
    jobs=[r for r in rows if not r["cancel"]]
    # Whole jobs, preserving correction strata within each seed.
    duration=np.array([r["duration"] if r["correct"] else 3000 for r in jobs])
    rng=np.random.default_rng(37)
    ix=np.hstack([rng.choice(s,size=(4000,len(s))) for seed in SEEDS for flag in (False,True)
                  for s in [[i for i,r in enumerate(jobs) if r["seed"]==seed and r["revised"]==flag]]])
    result["browser_95pct"]={
        "on_time":bounds(100*(duration[ix]<=500).mean(axis=1)),
        "median_ms":bounds(np.median(duration[ix],axis=1))}
    return result


def bounds(values):
    return np.quantile(values,[.025,.975]).round(3).tolist()


def stats(rows):
    return dict(**bench.summary(rows),on_time=sum(not r["cancel"] and r["correct"] and
                r["duration"]<=500 for r in rows),
                driver_ms=round(sum(r["driver_cpu_ns"] for r in rows)/1e6,2))


def picks(model,seed):
    # Only elapsed progress prefixes reach either ranking policy.
    jobs=list(slots._jobs(seed,2000))
    prefixes=[p for p,_,_ in jobs]
    eta=np.array([slots._eta(p) for p in prefixes]).reshape(-1,4).argmin(axis=1)
    boosted=model.predict_proba([slots.features(p) for p in prefixes])[:,1].reshape(-1,4).argmax(axis=1)
    eligible=np.array([event in ("ready","failed") and 100<delay<=500 for _,event,delay in jobs]).reshape(-1,4)
    i=np.arange(len(eligible))
    return np.stack([eligible.any(axis=1),eligible[i,eta],eligible[i,boosted]],axis=1)


def simulate():
    rng=np.random.default_rng(6655)
    with threadpool_limits(limits=1):
        model=slots._model(False)
        groups=np.stack([picks(model,s) for s in SEEDS])
    out={}
    for tag,group in [*zip(SEEDS,groups),("fresh",groups[2:]),("pooled",groups)]:
        # Each two successive groups share the same shuffled app inventory.
        pairs=group.reshape(-1,1000,2,3).sum(axis=2)
        eligible,eta,boosted=map(int,pairs.sum(axis=(0,1)))
        draws=sum(b[rng.integers(1000,size=(2000,1000))].sum(axis=1) for b in pairs)
        out[tag]=dict(groups=int(group.size//3),opportunities=eligible,off=0,eta=eta,boosted=boosted,
                      eta_only=int((group[...,1]&~group[...,2]).sum()),
                      boosted_only=int((group[...,2]&~group[...,1]).sum()),
                      paired_difference_pp=round(100*(boosted-eta)/eligible,3),
                      paired_95pct=bounds(100*(draws[:,2]-draws[:,1])/draws[:,0]))
    return out


if __name__=="__main__":
    with gzip.open(Path(sys.argv[1]),"rt") as f:
        rows=[json.loads(line) for line in f]
    print(json.dumps(dict(event=browser(rows),slots=simulate()),indent=2))
