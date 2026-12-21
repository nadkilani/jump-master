"""Archive complete synthetic timing blocks and replay their paired scores."""
import gzip
import json
from pathlib import Path
import sys

from timing_worker import OUT, compare

SNAPSHOTS = Path(__file__).parent / "measurements"


def read(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def save():
    SNAPSHOTS.mkdir(exist_ok=True)
    count = sum(len(read(p)) for p in SNAPSHOTS.glob("batch-*.json.gz"))
    blocks = []
    for path in sorted(OUT.glob("block-*.json"))[count:]:
        b = json.loads(path.read_text())
        assert b["block"] == count + len(blocks)
        assert set(b) == {"block","hits","rows","utc"} and len(b["rows"]) == 120
        blocks.append(b)
    if blocks:
        dest = SNAPSHOTS / f"batch-{count:04}.json.gz"
        with dest.open("xb") as f:
            f.write(gzip.compress(json.dumps(blocks).encode(),mtime=0))


def replay(verify=False, restore=False):
    old = []
    total = {}
    count = 0
    for path in sorted(SNAPSHOTS.glob("batch-*.json.gz")):
        for b in read(path):
            assert b["block"] == count
            if restore:
                OUT.mkdir(exist_ok=True,parents=True)
                dest = OUT / f"block-{count:04}.json"
                if dest.exists():
                    assert json.loads(dest.read_text()) == b
                else:
                    dest.write_text(json.dumps(b))
            if verify:
                assert compare(old,b["rows"]) == b["hits"]
            old = (old+b["rows"])[-2880:]
            if count:
                for key,hits in b["hits"].items():
                    total[key] = total.get(key,0)+len(hits)
            count += 1
    print(count*120,"measured jobs,",max(0,count-1)*120,"after warm-up",total)


if __name__ == "__main__":
    if "--save" in sys.argv:
        save()
    replay("--verify" in sys.argv, "--restore" in sys.argv)
