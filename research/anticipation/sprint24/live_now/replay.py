"""Pair the original event observer with the released Jump Master Live tool chain."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import gzip
from io import BytesIO
import json
from pathlib import Path
import platform
import sys
from importlib.metadata import version

from PIL import Image
from playwright.sync_api import sync_playwright

from freefall.config import Config
from freefall.server.session import Session
from freefall.types import Frame
from scripts.sprint24 import bench, policy


class Live:
    """Local session following tests/test_live.py, with successive fake AX tables."""

    async def start(self, refresh=True):
        self.refresh = refresh
        session = Session(Config(provider="fake:scripted", decider="local",
                                 grounder="", live_provider="fake:fixture"))
        assert session.local
        self.session = session
        session.capabilities = {"ax.query"}
        image = BytesIO()
        Image.new("RGB", (1280, 831)).save(image, "JPEG")
        session.ring.push(Frame(image.getvalue(), 1280, 831, session.clock.now()))
        self.table = []

        async def query(**kwargs):
            return self.table

        session.ax_query = query
        await session.live_start()

    async def choose(self, state):
        name = state["instruction"]
        labels = state["labels"]
        if state["stopped"] or name in {"Paused", "Waiting"} or labels.count(name) != 1:
            return None
        self.table = [dict(role="AXButton", label=label, x=100+i*160, y=70, w=140, h=30)
                      for i, label in enumerate(labels)]
        agent = self.session.live
        # Each new explicit request is a separate user turn, even on a repeated location.
        agent.user_inputs += 1
        if self.refresh:
            await agent.refresh_list(force=True)
        found = await agent.tool_find(name + " button")
        if not found.get("found") or found.get("via") != "ax":
            return None
        result = await agent.tool_act(["click @" + found["ref"]])
        if not result.get("ok") or len(result["done"]) != 1:
            return None
        click = result["done"][0].split()
        if click[0] != "click":
            return None
        x, y = map(int, click[1:3])
        hits = [c["label"] for c in self.table if c["x"] <= x < c["x"]+c["w"]
                and c["y"] <= y < c["y"]+c["h"]]
        if len(hits) != 1:
            return None
        # Return the resolved target, never substitute the instruction. The fixture
        # independently checks epoch, state, uniqueness and authorization on the page.
        return {"epoch": state["epoch"], "label": hits[0]}


def run(output, refresh=True):
    results = {}
    with sync_playwright() as pw, ThreadPoolExecutor(max_workers=1) as worker:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        page = browser.new_page(service_workers="block", accept_downloads=False)
        page.context.route("**/*", lambda route: route.abort())
        env = dict(chromium=browser.version, python=platform.python_version(),
                   playwright=version("playwright"), os=platform.system())
        for seed in (1732, 1733):
            block = results[seed] = {"event": [], "live_tools": []}
            for i, case in enumerate(bench.cases(seed, 100)):
                for arm in list(block)[::1 if i % 4 in (0, 1) else -1]:
                    if arm == "event":
                        bench.choose = policy.choose
                        row = bench.run(page, case, "event")
                    else:
                        live = Live()
                        runner = asyncio.Runner()
                        def call(coro):
                            return worker.submit(runner.run, coro).result()
                        call(live.start(refresh))
                        try:
                            bench.choose = lambda state: call(live.choose(state))
                            row = bench.run(page, case, "event")
                        finally:
                            bench.choose = policy.choose
                            call(live.session.close())
                            worker.submit(runner.close).result()
                    block[arm].append(row)
                if i % 25 == 24:
                    print(seed, i+1, {key:bench.summary(rows) for key,rows in block.items()}, flush=True)
            with gzip.GzipFile(str(output), "wb", mtime=0) as f:
                f.write(json.dumps(dict(env=env, refresh=refresh, seeds=results), separators=(",", ":")).encode())
        browser.close()


if __name__ == "__main__":
    run(Path(sys.argv[1]), refresh="--stale" not in sys.argv)
