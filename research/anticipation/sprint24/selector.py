"""Replay a strategy selected from earlier eight-minute windows only."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import statistics
import time

OUT = Path(__file__).resolve().parent/"runs/continuous"
END = datetime.fromisoformat("2026-12-22T01:20:00+00:00").timestamp()
PERIOD = 480
METHODS = ("fixed","trend","recent","window","eta")


def bucket(prefix):
    # Distinguish short, medium and long jobs and robust early speed changes.
    rate = statistics.median(prefix)
    ratio = statistics.median(prefix[3:])/statistics.median(prefix[:3])
    return (int(rate>12500)+int(rate>35000), int(ratio>.72)+int(ratio>1.4))


def accumulate(blocks):
    totals = defaultdict(Counter)
    for b in blocks:
        winners = {m:set(b["hits"][m]) for m in METHODS}
        for i,row in enumerate(b["rows"]):
            clock = [0,*row[4:10]]
            group = bucket([v-u for u,v in zip(clock,clock[1:])])
            totals[group].update(m for m in METHODS if i in winners[m])
            totals[group]["n"] += 1
    return totals


def choose(past):
    overall = sum(past.values(),Counter())
    # Pool sparse contexts with the global empirical hit rate (40 pseudo-jobs).
    return {(s,t):max(METHODS,key=lambda m:
            past.get((s,t),{}).get(m,0)+40*overall[m]/max(overall["n"],1))
            for s in range(3) for t in range(3)}


def replay(blocks):
    # Exclude the warm-up block and first model window used for calibration.
    windows = defaultdict(list)
    for b in blocks:
        if b["block"]>0:
            windows[int(b["utc"]//PERIOD)].append(b)
    history = []
    result = []
    for stamp,current in sorted(windows.items()):
        if history:
            policy = choose(accumulate(history[-24:]))
            test = accumulate(current)
            counts = sum(test.values(),Counter())
            counts["selector"] = sum(v[policy[g]] for g,v in test.items())
            result.append(dict(start=datetime.fromtimestamp(stamp*PERIOD,timezone.utc).isoformat(),
                               blocks=[b["block"] for b in current],hits=dict(counts),
                               methods={f"{s},{t}":m for (s,t),m in policy.items()}))
        history.extend(current)
    return result


def snapshot():
    paths = sorted(OUT.glob("block-*.json"))
    blocks = [json.loads(p.read_text()) for p in paths]
    assert all(b["block"]==i for i,b in enumerate(blocks))
    results = replay(blocks)
    score = sum((Counter(r["hits"]) for r in results),Counter())
    return dict(blocks=len(blocks),scored=dict(score),windows=results)


def watch():
    OUT.mkdir(parents=True,exist_ok=True)
    with (OUT/"selector.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        while time.time()<END:
            report = snapshot()
            tmp = OUT/"selector.tmp"
            tmp.write_text(json.dumps(report,indent=2))
            tmp.replace(OUT/"selector.json")
            print(datetime.now(timezone.utc).isoformat(),report["blocks"],report["scored"],flush=True)
            time.sleep(min(PERIOD-time.time()%PERIOD,max(0,END-time.time())))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--watch",action="store_true")
    if parser.parse_args().watch:
        watch()
    else:
        print(json.dumps(snapshot(),indent=2))
