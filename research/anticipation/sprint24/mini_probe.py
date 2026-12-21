"""Tiny deterministic harness check. Only a pinned, synthetic MiniWoB++ checkout."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

REV = "63ef788082fc5f51bd8f134ff8135831f6621457"
TASKS = ("click-button","click-link","click-test-2","click-button-sequence")


def parse(instruction):
    # Exact, visible English commands only. Decline unknown syntax.
    steps = []
    for command in re.split(", then ",instruction.rstrip(".")):
        match = re.fullmatch(r'(?:[Cc]lick on the "([^"]+)" button|[Cc]lick on the link "([^"]+)"|[Cc]lick button ([A-Z]+))',command)
        if not match:
            return []
        steps.append(next(word for word in match.groups() if word))
    return steps


def probe(browser,root,task):
    page = browser.new_page(service_workers="block",accept_downloads=False)
    def route(r):
        uri = urlparse(r.request.url)
        path = (root/uri.path.lstrip("/")).resolve()
        if uri.netloc=="fixture.invalid" and path.is_relative_to(root) and path.is_file():
            r.fulfill(path=path)
        else:
            r.abort()
    page.context.route("**/*",route)
    url = f"https://fixture.invalid/miniwob/{task}.html"
    page.goto(url)
    results=[]
    for seed in range(1,11):
        page.evaluate("seed=>{Math.seedrandom(String(seed)); core.startEpisodeReal()}",seed)
        instruction = page.locator("#query").inner_text()
        steps = parse(instruction)
        reason = "unrecognized" if not steps else "miss"
        count = 0
        for step in steps:
            if page.url!=url or page.locator("#query").inner_text()!=instruction:
                reason = "scope"
                break
            target = page.locator("#area").get_by_text(step,exact=True)
            if target.count()!=1 or not target.is_visible():
                reason = "ambiguous_or_missing"
                break
            try:
                target.click(timeout=700)
                count+=1
            except PlaywrightTimeout:
                reason = "timeout"
                break
            if page.evaluate("WOB_DONE_GLOBAL"):
                break
        # The grader is consulted only by the harness. No model receives a reward.
        passed = page.evaluate("WOB_DONE_GLOBAL && WOB_RAW_REWARD_GLOBAL===1")
        results.append(dict(seed=seed,clicks=count,outcome="pass" if passed else reason))
    page.context.close()
    return results


if __name__=="__main__":
    repo=Path(sys.argv[1]).resolve()
    def git(*args):
        return subprocess.check_output(["git","-C",str(repo),*args],text=True).strip()
    if git("rev-parse","HEAD")!=REV or git("status","--porcelain"):
        raise ValueError("Expected clean pinned MiniWoB++ checkout")
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=shutil.which("chromium"))
        result={name:probe(browser,repo/"miniwob/html",name) for name in TASKS}
        browser.close()
    print(json.dumps(result,indent=2))
