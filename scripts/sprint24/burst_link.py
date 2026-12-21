"""Development transfer shift. Coalesced writes on a synthetic loopback link."""

import argparse
import asyncio
import time
from http.server import ThreadingHTTPServer
from random import Random
from threading import Thread

from scripts.forecast.downloads import BLOCK, CHUNKS, EXPECTED, Fixture, collect


def schedule(path):
    """Each flush releases 1–8 blocks. No condition depends on the observation cut."""
    rng = Random(f"coalesced-writes/{path}")
    corrupt = rng.random() < 0.2
    mean = rng.uniform(0.012, 0.045)
    stall = rng.randrange(CHUNKS) if rng.random() < 0.25 else None
    packets = []
    sent = 0
    while sent < CHUNKS:
        count = min(CHUNKS - sent, rng.randint(1, 8))
        seconds = count * mean * rng.uniform(0.75, 1.25)
        if stall is not None and sent <= stall < sent + count:
            seconds += rng.uniform(0.1, 0.6)
        sent += count
        packets.append((seconds, count))
    return corrupt, packets


class BurstLink(Fixture):
    def do_GET(self):
        if not self.path[1:].isdigit():
            return super().do_GET()
        corrupt, packets = schedule(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", 'attachment; filename="sample.txt"')
        self.send_header("Content-Length", str(len(EXPECTED)))
        self.end_headers()
        for i, (seconds, count) in enumerate(packets):
            time.sleep(seconds)
            data = BLOCK * count
            if corrupt and i == len(packets) - 1:
                data = data[:-1] + b"X"
            self.wfile.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offset", type=int, required=True)
    args = parser.parse_args()
    if args.offset < 0:
        parser.error("expected a nonnegative development offset")
    with ThreadingHTTPServer(("127.0.0.1", 0), BurstLink) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            asyncio.run(collect(f"http://127.0.0.1:{server.server_port}", 64, args.offset))
        finally:
            server.shutdown()
