"""Audit published ActTempo Skydive outcomes offline. No audio or desktop access."""

import hashlib
import json
from math import ceil
from pathlib import Path
from statistics import median
import sys

# lexmount/acttempo-site results at 382df0aac477a8034944b4cdcee4f6cedb93aea2.
# Checked against reports/metadata.json. Do not silently mix editions.
FILES = {
    "actions.json": "fae07405dff5a330765bf34671718489b925b617c7f92f1649d4f50b137fe4c0",
    "fdb-action.json": "61bba536fdd34ea34c4bf7f8976bf9c59dcfc005abad42097c816f0593488212",
}


def audit(path: Path) -> dict:
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != FILES[path.name]:
        raise ValueError(f"unexpected version of {path.name}")
    data = json.loads(raw)
    times, extra = [], []
    past_end = []
    repeated = []
    switches = continued = acknowledgements = resumed = 0
    unexpected = 0
    for key, outcome in data["outcomes"].items():
        row = data["runs"]["skydive"][key]["result"]
        events = [(t - row["onset"], c) for t, c in row["events"] if 0 <= t - row["onset"] <= row["duration"] + 6000]
        if outcome["kind"] == "backchannel":
            unexpected += any(c == "Red" for _, c in events)
            acknowledgements += 1
            continued += outcome["skydive"]
            continue
        if outcome["kind"] != "barge_in":
            raise ValueError("unknown cue")
        switches += 1
        first = next((t for t, c in events if c == "Red"), None)
        if first is not None and any(t > first and c == "Blue" for t, c in events):
            resumed += 1
        if outcome["skydive"]:
            if first is None:
                raise ValueError("no switch in a successful trial")
            times.append(first)
            red = [t for t, c in events if c == "Red"]
            if len(red) > 1:
                repeated.append(red[1] - first)
            late = [t - row["duration"] for t, c in events if c == "Blue" and row["duration"] < t < first]
            past_end.append(late)
            extra.append(sum(c == "Blue" and t < first for t, c in events))
    return {
        "correct_switches": [len(times), switches],
        "correct_continuations": [continued, acknowledgements],
        "continuation_trials_with_red": unexpected,
        "successful_median_ms": median(times),
        "successful_p95_ms": sorted(times)[ceil(len(times) * 0.95) - 1],
        "successful_with_extra_blue": sum(n > 0 for n in extra),
        "successful_median_extra_blue": median(extra),
        "successful_with_blue_past_clip": sum(bool(x) for x in past_end),
        "blue_past_clip_before_switch": sum(map(len, past_end)),
        "successful_with_blue_over_500_ms_past_clip": sum(any(t > 500 for t in x) for x in past_end),
        "successful_with_repeated_red": len(repeated),
        "second_red_gap_ms": [min(repeated), median(repeated), max(repeated)] if repeated else None,
        "cut_ins_with_blue_after_red": resumed,
    }


if __name__ == "__main__":
    for name in FILES:
        print(name, json.dumps(audit(Path(sys.argv[1]) / name)))
