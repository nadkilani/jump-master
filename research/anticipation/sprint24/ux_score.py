"""Recount a paired development snapshot or grade three sealed sprint blocks."""
import argparse
import json
from math import ceil, isfinite
from pathlib import Path
from statistics import median

from references import load

# Reaction p95, workflow median, exact by 500 ms, corrections by 40 ms, useful recall.
GOALS = {"base": (10,400,95,100,72), "stretch": (7,385,97,100,75),
         "stretch stretch": (5,370,98,100,80)}


def grade(scores):
    met = []
    for name,goal in GOALS.items():
        if all(x<=y if i<2 else x>=y for i,(x,y) in enumerate(zip(scores,goal,strict=True))):
            met.append(name)
    return met[-1] if met else "below base"


def final(files,policy,key):
    # Each tuple is a unique seed, raw browser JSON and separate scheduler score JSON.
    rows=[]
    hits=possible=0
    if len(files)!=3 or any(len({b[i] for b in files})!=3 for i in range(3)):
        raise ValueError("Expected three distinct seeds, browser files and scheduler files")
    for seed,browser,slots in files:
        if not 100000000<=int(seed)<200000000:
            raise ValueError("Expected a sealed seed")
        batch=json.loads(Path(browser).read_text())[policy]
        if (len(batch)!=100 or sum(r["cancel"] for r in batch)!=10 or
                sum(r["revised"] and not r["cancel"] for r in batch)!=40):
            raise ValueError("Unexpected trial mix")
        for r in batch:
            if (not r["correct"] or r["unsafe"] or r["refusals"] or
                    len(r["latencies"])!=(2 if r["cancel"] else 5) or
                    any(not isfinite(t) or t<0 for t in [r["duration"],*r["latencies"]])):
                raise ValueError("Safety, correctness or timing failure. Do not promote")
            if not r["cancel"]:
                rows.append(r)
        s=json.loads(Path(slots).read_text())
        if s["seed"]!=int(seed) or s["groups"]!=2000 or not 0<=s[key]<=s["opportunities"]<=2000:
            raise ValueError("Invalid scheduler evidence")
        hits+=s[key]
        possible+=s["opportunities"]
    times=sorted(t for r in rows for t in r["latencies"])
    revised=[r for r in rows if r["revised"]]
    scores=(times[ceil(.95*len(times))-1],median(r["duration"] for r in rows),
            100*sum(r["duration"]<=500 for r in rows)/len(rows),
            100*sum(r["latencies"][2]<=40 for r in revised)/len(revised),
            100*hits/possible)
    return scores,grade(scores)


def reference(root):
    browser=load("standalone",root)
    mac=load("mac-desktop",root)
    actions=load("actions",root)
    for product,short in [("skydive","sky"),("freefall","free")]:
        counts=[]
        for arm in ("typed","audio"):
            trials=browser["runs"][short][arm]
            counts.append((sum(r["result"]["done"] and r["result"]["raw"]==1
                               for r in trials.values()),len(trials)))
        trials=mac["runs"][product]
        counts.append((sum(r["score"]==100 for r in trials.values()),len(trials)))
        for kind in ("barge_in","backchannel"):
            outcomes=[r[product] for r in actions["outcomes"].values() if r["kind"]==kind]
            counts.append((sum(outcomes),len(outcomes)))
        print(product,counts)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("acttempo",nargs="?")
    parser.add_argument("--block",nargs=3,action="append",metavar=("SEED","BROWSER","SLOTS"))
    parser.add_argument("--policy",default="event")
    parser.add_argument("--key",default="boosted_hits")
    args=parser.parse_args()
    if args.acttempo:
        reference(args.acttempo)
    if args.block:
        print(final(args.block,args.policy,args.key))
    if not args.acttempo and not args.block:
        for policy,counts in {"poll":(46,51,26,28,432,424),
                              "event":(85,86,40,40,582,579),
                              "coalesce":(81,85,40,40,582,579)}.items():
            print(policy,"exact, correction, recall (%)",
                  [round(100*sum(counts[i:i+2])/n,2) for i,n in [(0,180),(2,80),(4,1585)]])
