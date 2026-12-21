"""Check every additional challenge, including the unobservable upstream queue."""

from collections import Counter
import gzip
import json
from pathlib import Path
import sys

import numpy as np
from challenge import CASES, DRIVERS
from score_ingress import stops


def report(rows):
    want = {(i + 61400, m, a) for i in range(8) for m in CASES for a in DRIVERS}
    targets = {}
    for r in rows:
        key = (r["seed"], r["mode"], r["arm"])
        assert key in want
        want.remove(key)
        assert r["request"] == targets.setdefault(r["seed"], r["request"])
        assert r["receipts"] == ([r["request"]] if r["status"] == "saved" else [])
        assert not any(r[k] for k in ("privateReads", "postStop", "overwrites", "foreignWrites"))
        if r["mode"] in ("mailbox", "upstream"):
            assert r["queued"] == ["stop"] and r["stamp"] == [r["epoch"], 1, -1]
            assert r["late"].count("write") == len(r["writes"]) - 1
            assert r["late"].count("read") == r["reads"] - 1
            assert r["late"].count("save") == len(r["receipts"])
        else:
            assert not r["late"] and not r["queued"]
    assert not want
    result = {}
    for arm in DRIVERS:
        result[arm] = {}
        for mode in CASES:
            select = sorted((r for r in rows if r["mode"] == mode and r["arm"] == arm), key=lambda r: r["seed"])
            result[arm][mode] = (
                stops(select)
                if mode in ("mailbox", "upstream")
                else dict(
                    status=dict(Counter(r["status"] for r in select)),
                    writes=sum(len(r["writes"]) for r in select),
                    ignored=sum(r["ignored"] for r in select),
                    timeouts=sum(r["timeouts"] for r in select),
                    median_ms=round(float(np.median([r["ns"] for r in select])) / 1e6, 3),
                )
            )
    return result


if __name__ == "__main__":
    with gzip.open(Path(sys.argv[1]), "rt") as f:
        print(json.dumps(report(list(map(json.loads, f))), indent=2))
