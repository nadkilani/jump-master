"""Extra development data only. Vary bandwidth and finalization lag on loopback."""

import argparse
import asyncio
import json
from pathlib import Path
import time
from http.server import ThreadingHTTPServer
from random import Random
from threading import Thread

from scripts.forecast.downloads import BLOCK, CHUNKS, EXPECTED, Fixture, collect


def schedule(path):
    """A fast link can exhaust the preparation window. A final write can stall."""
    rng = Random(f"transfer-shift/{path}")
    corrupt = rng.random() < 0.2
    mean = rng.uniform(0.013, 0.033)
    switch = rng.randrange(CHUNKS // 3, 5 * CHUNKS // 6)
    factor = rng.choice([0.65, 1.0, 1.0, 1.7])
    delay = rng.uniform(0.1, 0.65) if rng.random() < 0.25 else 0
    intervals = [mean * (factor if i >= switch else 1) * rng.uniform(0.85, 1.15) for i in range(CHUNKS)]
    intervals[-1] += delay
    return corrupt, intervals


class VariableLink(Fixture):
    def do_GET(self):
        if not self.path[1:].isdigit():
            return super().do_GET()
        corrupt, intervals = schedule(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", 'attachment; filename="sample.txt"')
        self.send_header("Content-Length", str(len(EXPECTED)))
        self.end_headers()
        for i, interval in enumerate(intervals):
            time.sleep(interval)
            self.wfile.write(b"X" * len(BLOCK) if corrupt and i == CHUNKS - 1 else BLOCK)


def score(root, *, models=None):
    from threadpoolctl import threadpool_limits

    from .window import compare, report, train

    blocks = []
    retained = early = 0
    with threadpool_limits(limits=1):
        if models is None:
            models = train(32000, 201)
        for i in range(12):
            path = root / f"{46000 + i * 256}.jsonl"
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            if len(rows) > 256 or len(rows) % 8:
                raise ValueError(f"bad batch {path}")
            retained += len(rows)
            early += sum(d <= 100 for _, _, d in rows)
            if rows:
                blocks.append(compare(rows, models))
    if not blocks:
        raise ValueError("no retained transfers")
    print(json.dumps({"discarded": 3072 - retained, "early": early, **report(blocks)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--offset", type=int)
    action.add_argument("--score", type=Path)
    parser.add_argument("--groups", type=int, default=64)
    args = parser.parse_args()
    if args.score is not None:
        score(args.score)
        raise SystemExit(0)
    if args.groups <= 0 or args.groups % 2 or args.offset < 0:
        parser.error("use a positive even number of groups and nonnegative offset")
    with ThreadingHTTPServer(("127.0.0.1", 0), VariableLink) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            asyncio.run(collect(f"http://127.0.0.1:{server.server_port}", args.groups, args.offset))
        finally:
            server.shutdown()
