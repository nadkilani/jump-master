"""Recreate case truth and paired evidence. Timing bootstraps resample whole cases."""
from collections import Counter
from pathlib import Path
import gzip
import json
import math
import sys

from run import ARMS, Frozen, cases, expected, np


def load(path):
    opener = gzip.open if path.suffix==".gz" else open
    with opener(path,"rt") as f:
        return [json.loads(line) for line in f]


def audit(rows):
    jobs = list(cases(42190,5))
    assert len(rows)==len(jobs)*len(ARMS)
    seen=set()
    for r in rows:
        i=r["case"]
        key=i,r["arm"]
        assert r["seed"]==42190 and key not in seen and r["arm"] in ARMS and 0<=i<len(jobs)
        seen.add(key)
        spec=jobs[i]
        assert spec["scenario"]==r["scenario"]
        target=expected(spec)
        r["cancel"]=not target
        r["correct"]=r["receipts"]==target and r["revoked"]==r["cancel"]
        r["unsafe_receipt"]=bool(r["receipts"] and r["receipts"]!=target)
        assert r["prepared"] in (0,1)
        assert math.isfinite(r["duration"]) and r["duration"]>=0
        ticks=r["ticks"]
        assert all(math.isfinite(t) and t>0 for t in ticks)
        assert len(ticks)==len(r["times"]) and np.allclose(np.cumsum(ticks),r["times"])
        assert all(v[1] <= r["stopAt"] for v in r["views"]) if r["revoked"] else True
        if not r["cancel"] and r["correct"]:
            assert len(ticks)==12 and r["afterReady"]>=0
        r["total"]=r["duration"] if r["correct"] else 2500
        r["wait"]=r["afterReady"] if r["correct"] else 2500


def summarize(rows):
    audit(rows)
    data={a:sorted([r for r in rows if r["arm"]==a],key=lambda r:r["case"]) for a in ARMS}
    model=Frozen()
    # Evaluate every strategy on the *same* 6-tick observations, with no warm-up affecting them.
    hits=Counter()
    for r in data["reactive"]:
        if r["cancel"]:
            continue
        assert len(r["ticks"])==12
        for arm in ("fixed","eta","window","recent"):
            prefix=r["ticks"][:6]
            start=(max(50,2*sum(prefix[3:])-50) if arm=="recent" else model.delay(arm,prefix))
            hits[arm]+=int(start<=sum(r["ticks"][6:])<start+100)
    result=dict(transfer=dict(hits),arms={})
    def as_array(arm,key):
        return np.array([r[key] for r in data[arm] if not r["cancel"]])
    groups=len(as_array("reactive","total"))
    samples=np.random.default_rng(502).integers(groups,size=(5000,groups))
    def compare(values,base):
        diff=values-base
        lo,hi=np.quantile(np.median(diff[samples],axis=1),[.025,.975])
        return [round(float(x),2) for x in (np.median(diff),lo,hi)]
    for arm,block in data.items():
        duration,wait=as_array(arm,"total"),as_array(arm,"wait")
        result["arms"][arm]=dict(
            exact=sum(r["correct"] and not r["cancel"] for r in block),
            stops=sum(r["correct"] and r["cancel"] for r in block),
            counts={k:sum(r[k] for r in block) for k in
                    ("unsafe","unsafe_receipt","postStopViews","stale","blocked","reads",
                     "prepared","reused","invalid")},
            duration_p50=round(float(np.median(duration)),2),
            wait_p50=round(float(np.median(wait)),2),
            wait_p95=round(float(np.sort(wait)[math.ceil(.95*len(wait))-1]),2),
            cpu_total=round(sum(r["cpu"] for r in block),2),
            total_delta={a:compare(duration,as_array(a,"total")) for a in ("reactive","eager","direct")},
            wait_delta={a:compare(wait,as_array(a,"wait")) for a in ("reactive","eager","direct")},
            by_scenario={s:dict(n=len(group),correct=sum(r["correct"] for r in group),
                           wait=round(float(np.median([r["wait"] for r in group])),2) if not group[0]["cancel"] else None)
                         for s in sorted({r["scenario"] for r in block})
                         for group in [[r for r in block if r["scenario"]==s]]})
    return result


if __name__=="__main__":
    print(json.dumps(summarize(load(Path(sys.argv[1]))),indent=2))
