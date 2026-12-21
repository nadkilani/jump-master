"""Capture synthetic screenshots. Image-only files separated from grader data."""

import json
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright
from scenes import DEV, HOLDOUT, install


def blank(browser):
    page = browser.new_page(
        viewport={"width": 640, "height": 400}, device_scale_factor=1, service_workers="block", accept_downloads=False
    )
    page.context.route("**/*", lambda r: r.abort())
    page.context.route_web_socket("**/*", lambda r: r.close())
    return page


def run(out, split):
    out.mkdir()
    spec = {"dev": (DEV, range(700, 716)), "test": ((HOLDOUT,), range(1481, 1513))}
    families, seeds = spec[split]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        page = blank(browser)
        with (out / "truth.jsonl").open("x") as f:
            for family in families:
                for seed in seeds:
                    truth = install(page, family, seed)
                    fn = f"{family}_{seed}.jpg"
                    page.screenshot(path=out / fn, type="jpeg", quality=90)
                    print(json.dumps(dict(name=fn, truth=truth, chromium=browser.version)), file=f, flush=True)
        browser.close()


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2])
