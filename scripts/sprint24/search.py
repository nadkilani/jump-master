"""Reproduce the sparse-meter search and optionally collect isolated localhost transfers."""

import argparse
import fcntl
import json
import subprocess
import sys
from pathlib import Path

from .uncertainty import CANDIDATES, experiment


def run(root: Path, downloads: bool) -> None:
    def checkpoint():
        if (root / "pause").exists():
            raise SystemExit("Paused between batches")

    def trial(seed, names, transfers=None):
        path = root / f"score{seed}.json"
        if not path.exists():
            checkpoint()
            result = experiment(seed, names, transfers)
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps(result, sort_keys=True), encoding="utf-8")
            temp.replace(path)
            print("completed", seed, flush=True)
        return json.loads(path.read_text(encoding="utf-8"))

    screen = [trial(i, CANDIDATES) for i in range(1744, 1754)]

    def objective(name):
        return sum((2 if k == "clean" else 1) * m["hits"] for r in screen for k, m in r[name].items())

    best = sorted(CANDIDATES[2:], key=objective, reverse=True)[:2]
    names = ["base", "history", *best]
    validation = [trial(i, names) for i in range(1754, 1774)]
    for name in names:
        for condition in ("clean", "missing", "stale"):
            rows = [r[name][condition] for r in validation]
            print(name, condition, sum(r["hits"] for r in rows), "/", sum(r["opportunities"] for r in rows))
    if not downloads:
        return
    for i in range(12):
        path = root / f"batch{i}.jsonl"
        offset = 30000 + i * 256
        if not path.exists():
            checkpoint()
            temp = path.with_suffix(".part")
            with temp.open("w", encoding="utf-8") as out:
                subprocess.run(
                    [sys.executable, "-m", "scripts.forecast.downloads", "--groups", "64", "--offset", str(offset)],
                    stdout=out,
                    check=True,
                )
            if not temp.stat().st_size:
                raise RuntimeError("empty batch")
            temp.replace(path)
        trial(offset, names, path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="use a fresh output directory per revision or resume an unchanged run")
    parser.add_argument("--downloads", action="store_true", help="also run the Linux Chromium transfer experiment")
    args = parser.parse_args()
    args.root.mkdir(exist_ok=True, parents=True)
    with (args.root / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run(args.root, args.downloads)
