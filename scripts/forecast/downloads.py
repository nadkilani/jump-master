"""Opt-in Linux transfer benchmark. Install playwright==1.62.0 and system Chromium.

Run python -m scripts.forecast.downloads > downloads.jsonl from the repository root.
Eight Chromium profiles run two groups of four transfers concurrently. Observations
are file sizes. Ground truth comes only from reading the finished file. Discard the
whole batch if verification already finished by the last observation.
"""

import argparse
import asyncio
import json
import sys
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.async_api import Download, Page, async_playwright

CHUNKS = 48
BLOCK = b"sample\n" * 4096
EXPECTED = BLOCK * CHUNKS


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        if self.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b'<a id="file" download>file</a>')
            return
        if not self.path[1:].isdigit():
            self.send_error(404)
            return
        rng = Random(self.path)
        corrupt = rng.random() < 0.2
        interval = rng.uniform(0.018, 0.052)
        stall = rng.randrange(CHUNKS) if rng.random() < 0.25 else None
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", 'attachment; filename="sample.txt"')
        self.send_header("Content-Length", str(len(EXPECTED)))
        self.end_headers()
        for i in range(CHUNKS):
            if i == stall:
                time.sleep(rng.uniform(0.2, 0.75))
            if i == 30:
                interval *= rng.uniform(0.6, 1.6)
            time.sleep(interval * rng.uniform(0.8, 1.2))
            self.wfile.write(b"X" * len(BLOCK) if corrupt and i == CHUNKS - 1 else BLOCK)


async def verify(download: Download) -> tuple[float, str]:
    path = await download.path()
    event = "ready" if path.read_bytes() == EXPECTED else "failed"
    return time.monotonic(), event


async def trial(page: Page, folder: Path, index: int) -> tuple[list, str, int] | None:
    """Time from the last partial file observation to independently verified completion."""
    async with page.expect_download() as pending:
        await page.evaluate("url => {const a = document.querySelector('a'); a.href=url; a.click()}", f"/{index}")
    download = await pending.value
    start = time.monotonic()
    check = asyncio.create_task(verify(download))
    prefix = []
    for tick in range(8):
        await asyncio.sleep(max(0, start + tick * 0.09 - time.monotonic()))
        if check.done():
            break
        partial = next(folder.glob("*.crdownload"), None)
        try:
            progress = partial.stat().st_size / len(EXPECTED) if partial else -1
        except FileNotFoundError:
            progress = -1  # renamed between glob and stat
        elapsed = round((time.monotonic() - start) * 1000)
        if not prefix or elapsed > prefix[-1][0]:
            prefix.append((elapsed, progress, True, False, 0, False))
    end, event = await asyncio.wait_for(check, timeout=10)
    await download.delete()
    delay = round((end - start) * 1000) - prefix[-1][0] if prefix else 0
    if not prefix or prefix[-1][0] < 630 or delay <= 0:
        return None
    return (prefix, "quiet", 2001) if delay > 2000 else (prefix, event, delay)


async def collect(url: str, groups: int, offset: int) -> None:
    counts = Counter()
    async with async_playwright() as pw, asyncio.TaskGroup() as tasks:
        ready = asyncio.Queue()

        async def worker() -> None:
            # One download per private directory at a time prevents cross-job matches.
            with TemporaryDirectory() as directory:
                folder = Path(directory)
                browser = await pw.chromium.launch(executable_path="/usr/bin/chromium", downloads_path=folder)
                page = await browser.new_page()
                await page.goto(url)
                done = asyncio.Event()
                await ready.put((page, folder, done))
                await done.wait()
                await browser.close()

        for _ in range(8):
            tasks.create_task(worker())
        workers = [await ready.get() for _ in range(8)]
        for group in range(0, groups, 2):
            rows = await asyncio.gather(
                *(
                    trial(p, f, offset + 4 * group + i)
                    for i, (p, f, _) in enumerate(workers[: 4 * min(2, groups - group)])
                )
            )
            if None in rows:
                counts["discarded"] += len(rows)
                continue
            for row in rows:
                print(json.dumps(row), flush=True)
                counts[row[1]] += 1
        for _, _, done in workers:
            done.set()
    print(counts, file=sys.stderr)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--groups", type=int, default=64)
    parser.add_argument("--offset", type=int, default=0)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            asyncio.run(collect(f"http://127.0.0.1:{server.server_port}", args.groups, args.offset))
        finally:
            server.shutdown()
