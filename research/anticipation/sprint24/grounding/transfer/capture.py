"""Render separate Tabler transfer screens only after the Lucide model is frozen."""

import json
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright
from panels import install, FAMILIES
from specialist import LABELS


def run(root, out):
    out.mkdir()
    with sync_playwright() as pw, (out / "truth.jsonl").open("x") as stream:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        page = browser.new_page(
            viewport=dict(width=900, height=580), device_scale_factor=1, service_workers="block", accept_downloads=False
        )
        page.context.route("**/*", lambda route: route.abort())
        page.context.route_web_socket("**/*", lambda ws: ws.close())
        for seed in range(9132, 9156):
            for family in FAMILIES:
                boxes = install(page, root, family, seed)
                labels = [b["label"] for b in boxes if b["label"] in LABELS]
                assert 10 <= len(labels) == len(set(labels)) <= 16
                assert len(boxes) == len(labels) + 3
                name = f"{family}_{seed}.jpg"
                page.screenshot(type="jpeg", quality=90, path=out / name)
                print(json.dumps(dict(frame=name, boxes=boxes, chromium=browser.version)), file=stream, flush=True)
        browser.close()


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:3]))
