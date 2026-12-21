"""Prospective loopback stress test with eight independently sampled meters.

One decision time per wave. Keep the first four pending in a precommitted
random order. The other jobs still compete for bandwidth and get verified.
"""

import argparse
import asyncio
from contextlib import AsyncExitStack
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from threading import Thread
import time

from playwright.async_api import async_playwright

from scripts.forecast.downloads import EXPECTED, verify

from .shared_link import Link, SharedLink, schedule

FIRST = 140000
WAVES = 32
BATCHES = 24


def plan(start):
    order = list(range(8))
    rng = Random(f"cadence/{start}")
    rng.shuffle(order)
    return order, rng.uniform(0.38, 0.78), [rng.choice((0.06, 0.12, 0.24, 0.36)) for _ in order]


def sample(folder, opened):
    partial = next(folder.glob("*.crdownload"), None)
    try:
        fraction = partial.stat().st_size / len(EXPECTED) if partial else -1
    except FileNotFoundError:
        fraction = -1
    return round(1000 * (time.monotonic() - opened)), fraction, True, False, 0, False


async def begin(page, index, tasks):
    async with page.expect_download() as request:
        await page.evaluate("n => {const a=document.querySelector('a'); a.href='/'+n; a.click()}", index)
    download = await request.value
    return time.monotonic(), download, tasks.create_task(verify(download))


def verify_wave(start, verdicts):
    for j, event in zip(range(8), verdicts, strict=True):
        if event != ("failed" if schedule(start + j)[0] else "ready"):
            raise ValueError("unexpected verified outcome")


async def wave(workers, start, *, refresh=False, observe=None):
    if refresh and observe is not None:
        raise ValueError("choose one final observation schedule")
    order, duration, intervals = plan(start)
    prefixes = [[] for _ in workers]
    async with asyncio.TaskGroup() as tasks:
        jobs = [tasks.create_task(begin(page, start + i, tasks)) for i, (page, _) in enumerate(workers)]
        transfers = await asyncio.gather(*jobs)
        deadline = time.monotonic() + duration
        due = [0.0] * len(workers)
        while time.monotonic() < deadline:
            for i, ((_, folder), (opened, _, check)) in enumerate(zip(workers, transfers, strict=True)):
                if time.monotonic() >= due[i]:
                    if not check.done():
                        prefixes[i].append(sample(folder, opened))
                    due[i] = time.monotonic() + intervals[i]
            await asyncio.sleep(max(0, min(deadline, *due) - time.monotonic()))
        # No await between the pending check and the decision timestamp.
        now = time.monotonic()
        pending = [i for i in order if not transfers[i][2].done()]
        chosen = pending[:4] if len(pending) >= 4 else []
        extra = {}
        if refresh:
            # Keep the periodic readings for paired replay. Do not yield
            # between the pending check, final reads and common decision.
            latest = [sample(workers[i][1], transfers[i][0]) for i in chosen]
            finished = time.monotonic()
            extra = dict(latest=latest, read_us=(finished - now) * 1e6)
            now = finished
        elif observe is not None:
            # Preserve the original decision time even if verification
            # overtakes this separate observation while it is in flight.
            extra = await observe(workers, transfers, chosen, now)
    if observe is not None:
        extra.update(chosen=chosen, checked_ms=[(check.result()[0] - now) * 1000 for _, _, check in transfers])
    rows = []
    for i in chosen:
        opened, _, check = transfers[i]
        end, event = check.result()
        age = round(1000 * (now - opened)) - prefixes[i][-1][0]
        rows.append((prefixes[i], event, round(1000 * (end - now)), age))
    verdicts = [check.result()[1] for _, _, check in transfers]
    verify_wave(start, verdicts)
    failed = verdicts.count("failed")
    await asyncio.gather(*(d.delete() for _, d, _ in transfers))
    return dict(start=start, pending=len(pending), failed=failed, rows=rows, **extra)


async def collect(url, offset, *, refresh=False, prepare=None, observe=None):
    async with async_playwright() as pw, AsyncExitStack() as stack:
        workers = []
        for _ in range(8):
            folder = stack.enter_context(TemporaryDirectory())
            browser = await pw.chromium.launch(executable_path="/usr/bin/chromium", downloads_path=folder)
            stack.push_async_callback(browser.close)
            page = await browser.new_page()
            await page.goto(url)
            workers.append((page, Path(folder)))
        for i in range(WAVES):
            start = offset + i * 8
            if prepare is not None:
                prepare(start)
            result = await asyncio.wait_for(wave(workers, start, refresh=refresh, observe=observe), timeout=20)
            print(json.dumps(result), flush=True)


def load(root, *, first=FIRST, folder="cadence", transform=None):
    counts = dict(waves=0, pending=0, failed=0, full=0)
    rows = []
    for b in range(BATCHES):
        offset = first + b * WAVES * 8
        lines = (root / folder / f"{offset}.jsonl").read_text().splitlines()
        for i, line in zip(range(WAVES), lines, strict=True):
            d = json.loads(line)
            start = offset + i * 8
            expected = sum(schedule(start + j)[0] for j in range(8))
            if d["start"] != start or d["failed"] != expected:
                raise ValueError("verification mismatch or wave out of order")
            if not 0 <= d["pending"] <= 8 or len(d["rows"]) != (4 if d["pending"] >= 4 else 0):
                raise ValueError("incomplete group")
            counts["waves"] += 1
            counts["pending"] += d["pending"]
            counts["failed"] += d["failed"]
            counts["full"] += d["pending"] == 8
            rows.extend(d["rows"] if transform is None else transform(d))
    return counts, rows


def wave_report(data, scores, names, references):
    """Resample one retained group per wave, including an odd final wave."""
    import numpy as np

    from .reliability import paired_report
    from .uncertainty import useful

    if not data or len(data) % 4 or scores.shape != (len(data), len(names)):
        raise ValueError("expected four scored jobs per retained wave")
    prefixes, events, delays, _ = zip(*data)
    truth = useful(zip(prefixes, events, delays, strict=True))
    failures = truth & (np.asarray(events) == "failed")
    possible = truth.reshape(-1, 4).any(1)
    chosen = scores.reshape(-1, 4, len(names)).argmax(1) + np.arange(len(possible))[:, None] * 4
    hits = np.stack([truth[chosen], failures[chosen], chosen != chosen[:, [2]]], axis=-1)
    return paired_report([(possible, hits)], names, references=references, cluster=1)


def score(root):
    import numpy as np
    from threadpoolctl import threadpool_limits

    from .freshness import NAMES, predict, train

    counts, data = load(root)
    prefixes, _, _, ages = zip(*data)
    print(json.dumps(dict(**counts, age_ms=np.percentile(ages, [0, 50, 95, 100]).tolist())))
    with threadpool_limits(limits=1):
        for transfers in (False, True):
            models = train(root, 234, transfers)
            scores = predict(prefixes, np.array(ages), *models)
            report = wave_report(data, scores, NAMES, NAMES[:6])
            print(json.dumps({"mixed" if transfers else "web": report}))


def run_batch(offset, *, refresh=False, link_factory=None, observe=None):
    with ThreadingHTTPServer(("127.0.0.1", 0), SharedLink) as server:
        server.link = Link()

        def prepare(start):
            # Called only between complete, independently verified waves.
            server.link = link_factory(start)

        Thread(target=server.serve_forever, daemon=True).start()
        try:
            asyncio.run(
                collect(
                    f"http://127.0.0.1:{server.server_port}",
                    offset,
                    refresh=refresh,
                    observe=observe,
                    prepare=prepare if link_factory else None,
                )
            )
        finally:
            server.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--offset", type=int)
    mode.add_argument("--score", type=Path)
    args = parser.parse_args()
    if args.score:
        score(args.score)
    elif args.offset not in range(FIRST, FIRST + BATCHES * WAVES * 8, WAVES * 8):
        parser.error("expected a development batch offset")
    else:
        run_batch(args.offset)
