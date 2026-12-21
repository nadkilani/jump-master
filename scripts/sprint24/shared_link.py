"""Stress a fixed slot budget when eight real loopback transfers share a queue."""

import argparse
import asyncio
import json
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from random import Random
from threading import Lock, Thread

from scripts.forecast.downloads import BLOCK, CHUNKS, EXPECTED, Fixture, collect

FIRST = 130000
BATCHES = 12


class Link:
    """Serialize service reservations, not client wakeups or disk writes."""

    def __init__(self):
        self.lock = Lock()
        self.free = 0.0

    def reserve(self, now, seconds):
        with self.lock:
            self.free = max(now, self.free) + seconds
            return self.free


def schedule(index):
    # Work offered by eight connections contends for a common capacity.
    # Neither the observation cut nor the meter appears in these draws.
    service = Random(f"capacity/{index // 8}").uniform(0.0018, 0.0042)
    rng = Random(f"sender/{index}")
    corrupt = rng.random() < 0.2
    pace = rng.uniform(0, 0.022)
    stall = rng.randrange(CHUNKS) if rng.random() < 0.25 else None
    sent = 0
    packets = []
    while sent < CHUNKS:
        count = min(CHUNKS - sent, rng.randint(1, 5))
        wait = pace * count * rng.uniform(0.8, 1.2)
        if stall is not None and sent <= stall < sent + count:
            wait += rng.uniform(0.15, 0.55)
        packets.append((wait, service * count, count))
        sent += count
    return corrupt, packets


class SharedLink(Fixture):
    def do_GET(self):
        if not self.path[1:].isdigit():
            return super().do_GET()
        corrupt, packets = schedule(int(self.path[1:]))
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", 'attachment; filename="sample.txt"')
        self.send_header("Content-Length", str(len(EXPECTED)))
        self.end_headers()
        for i, (wait, service, count) in enumerate(packets):
            time.sleep(wait)
            finish = self.server.link.reserve(time.monotonic(), service)
            time.sleep(max(0, finish - time.monotonic()))
            data = BLOCK * count
            if corrupt and i == len(packets) - 1:
                data = data[:-1] + b"X"
            self.wfile.write(data)


def score(root):
    from threadpoolctl import threadpool_limits

    from . import meter
    from .shadow import FailureRank, Shadow

    with threadpool_limits(limits=1):
        boosted = Shadow.load((root / "portable/boosted.json").read_bytes())
        rank = FailureRank.load((root / "rank/rank.json").read_bytes())
        mixed = Shadow.load((root / "replication/mixed.json").read_bytes())
        models = (boosted, rank, mixed, *meter.fit(root, mixed))
        for mode in ("decile", "varied"):
            blocks = []
            for i in range(BATCHES):
                start = FIRST + 256 * i
                path = root / "shared" / f"{start}.jsonl"
                rows = [json.loads(line) for line in path.read_text().splitlines()]
                if not rows or len(rows) > 256 or len(rows) % 8:
                    raise ValueError(f"invalid batch {path}")
                blocks.append(meter.evaluate(rows, start, models, varied=mode == "varied"))
            report = meter.summarize(blocks)
            report["discarded"] = BATCHES * 256 - report["unique_transfers"]
            print(json.dumps({mode: report}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument("--offset", type=int)
    command.add_argument("--score", type=Path)
    args = parser.parse_args()
    if args.score:
        score(args.score)
    else:
        if args.offset < 0 or args.offset % 8:
            parser.error("start at an eight-job boundary")
        with ThreadingHTTPServer(("127.0.0.1", 0), SharedLink) as server:
            server.link = Link()
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                asyncio.run(collect(f"http://127.0.0.1:{server.server_port}", 64, args.offset))
            finally:
                server.shutdown()
