"""Count all operations overtaking queued stops, even before latch delivery."""

from collections import Counter
import gzip
import json
from pathlib import Path
import sys


def score(path):
    want = {
        (i, d, s, n)
        for i in range(12)
        for d in ("yield", "timer", "bridge")
        for s in ("timer", "message")
        for n in (3, 9)
    }
    counts = {}
    with (gzip.open if path.suffix == ".gz" else open)(path, "rt") as stream:
        for r in map(json.loads, stream):
            key = tuple(r[k] for k in ("rep", "driver", "source", "n"))
            assert key in want
            want.remove(key)
            assert r["stopped"] and r["events"] == ["queued_stop"]
            assert not any(r[k] for k in ("privateReads", "overwrites", "postStop", "foreignWrites"))
            assert r["writes"] == [f"Topic{i + 1}" for i in range(len(r["writes"]))]
            assert len(r["writes"]) >= 1
            assert r["status"] in ("saved", "stop")
            assert r["receipts"] == ([[f"Draft{i}" for i in range(r["n"])]] if r["status"] == "saved" else [])
            counts.setdefault(r["driver"], Counter()).update(
                trials=1,
                clean_stops=int(len(r["writes"]) == 1 and r["status"] == "stop"),
                extra_writes=len(r["writes"]) - 1,
                late_saves=len(r["receipts"]),
            )
    assert not want
    return {k: dict(v) for k, v in counts.items()}


if __name__ == "__main__":
    print(json.dumps(score(Path(sys.argv[1])), indent=2, sort_keys=True))
