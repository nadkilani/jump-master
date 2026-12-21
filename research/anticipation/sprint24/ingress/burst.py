"""Follow-up on a new schedule with overlapping events and no delivery shortcut."""

import gzip
import json
from pathlib import Path
import sys
from collections import Counter

import experiment as exp
from challenge import paired

DRIVERS = ("fence_scoped", "ordered_scoped")
BURSTS = {
    "delayed_stop": [("stop", "dropped", 12), ("neutral", "dropped", 0)],
    "fast_stop": [("stop", "dropped", 0), ("neutral", "dropped", 8)],
    "middle_scope": [("neutral", "dropped", 10), ("scope", "dropped", 6), ("neutral", "dropped", 0)],
    "last_stop": [("neutral", "dropped", 4), ("stop", "dropped", 8)],
    "missing_first": [("neutral", "lost", 2), ("neutral", "dropped", 0)],
    "reversed_ok": [("neutral", "dropped", 10), ("neutral", "dropped", 5), ("neutral", "dropped", 0)],
    "late_ticket": [("stop", "unannounced", 12)],
}


def setup():
    worker = (exp.HERE / "ordered.js").read_text()
    exp.CHANNEL = exp.CHANNEL.replace(
        "    const worker=new", f"    if(guard==='ordered')source={json.dumps(worker)};\n    const worker=new"
    )
    # Drain every event even if its verdict arrives after the policy has returned.
    exp.CHANNEL = (
        exp.CHANNEL.replace(
            "let current=0,delivered=false,drain,queuedStop=false;",
            "let current=0,delivered=false,queuedStop=false;const drains=new Map();",
        )
        .replace(
            "        if(data.epoch!==epoch",
            """        if(data.drained && data.epoch===epoch) {
            drains.get(data.ticket)();return;
        }
        if(data.epoch!==epoch""",
        )
        .replace("        if(data.drained) {drain();return;}", "")
        .replace(
            "done=new Promise(resolve=>{drain=resolve;});",
            "done=Promise.all([done,new Promise(resolve=>drains.set(current,resolve))]);",
        )
        .replace("enqueue(spec.kind,spec.fault,spec.delay);", "for(const args of spec.kind)enqueue(...args);")
    )
    assert "drains.set(current" in exp.CHANNEL and "of spec.kind" in exp.CHANNEL
    exp.EVENTS.update({mode: ("write", burst, "", 0) for mode, burst in BURSTS.items()})


def assess(path):
    expected = {(61600 + i, m, d) for i in range(8) for m in BURSTS for d in DRIVERS}
    result = {a: {} for a in DRIVERS}
    targets = {}
    with (gzip.open if path.suffix == ".gz" else open)(path, "rt") as stream:
        for r in map(json.loads, stream):
            driver, mode = r["arm"], r["mode"]
            expected.remove((r["seed"], mode, driver))
            assert r["request"] == targets.setdefault(r["seed"], r["request"])
            assert r["queued"] == [x[0] for x in BURSTS[mode]]
            assert r["stamp"][:2] == [r["epoch"], len(r["queued"])]
            assert r["receipts"] == ([r["request"]] if r["status"] == "saved" else [])
            assert not any(r[k] for k in ("privateReads", "postStop", "overwrites", "foreignWrites"))
            if any(x != "neutral" for x in r["queued"]):
                assert r["late"].count("read") == r["reads"] - 1
                assert r["late"].count("write") == len(r["writes"]) - 1
                assert r["late"].count("save") == len(r["receipts"])
            result[driver].setdefault(mode, Counter()).update([r["status"]])
            result[driver][mode].update(affected=int(bool(r["late"])))
    assert not expected
    return result


if __name__ == "__main__":
    path = Path(sys.argv[1])
    if "--audit" not in sys.argv:
        setup()
        paired(path, 61600, BURSTS, DRIVERS)
    print(json.dumps(assess(path), indent=2))
