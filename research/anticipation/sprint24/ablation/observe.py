"""Collect one shared event baseline per case. The stock browser has no scheduler input."""
import json
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright
from scripts.sprint24 import bench

SEEDS = (1732, 1733, 62137, 62138)


def collect(path):
    with sync_playwright() as pw, path.open("x") as f:
        browser=pw.chromium.launch(executable_path="/usr/bin/chromium")
        page=browser.new_page(service_workers="block",accept_downloads=False)
        page.context.route("**/*",lambda r:r.abort())
        for seed in SEEDS:
            block=[]
            for i,case in enumerate(bench.cases(seed,100)):
                row=bench.run(page,case,"event")
                f.write(json.dumps(dict(seed=seed,index=i,chromium=browser.version,**row))+"\n")
                f.flush()
                block.append(row)
                if row["unsafe"] or row["refusals"] or not row["correct"]:
                    print("Retained failure",seed,i,flush=True)
            print(seed,bench.summary(block),flush=True)
        browser.close()


if __name__=="__main__":
    collect(Path(sys.argv[1]))
