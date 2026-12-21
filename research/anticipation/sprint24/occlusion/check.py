"""Compare Playwright's default action point to a visible interior point."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mini_probe import REV, TASKS, parse


INSPECT = """el => {
    const r = el.getBoundingClientRect();
    const cx = r.left + r.width/2, cy = r.top + r.height/2;
    const hit = (x,y) => document.elementFromPoint(x,y);
    const center = hit(cx,cy);
    const owns = (x,y) => el.contains(hit(x,y));
    const report = {visible:true, target:el.innerText, box:[r.x,r.y,r.width,r.height],
        centerHit:center?.innerText?.slice(0,60), covered:!owns(cx,cy)};
    if (!report.covered) return report;
    const b = center?.getBoundingClientRect();
    if (b) report.blockerBox = [b.x,b.y,b.width,b.height];
    // Largest square of hit-testable CSS pixels. Limit work on big controls.
    const w=el.clientWidth, h=el.clientHeight;
    if (!w || !h || w*h > 16384) return report;
    const left=r.left+el.clientLeft, top=r.top+el.clientTop;
    const previous = new Int32Array(w+1);
    let best=0, position=null, area=0;
    for (let y=1; y<=h; y++) {
        let diagonal=0;
        for (let x=1; x<=w; x++) {
            const above=previous[x];
            const inside = owns(left+x-.5,top+y-.5);
            if (inside) area++;
            const side = inside ? 1+Math.min(above,previous[x-1],diagonal) : 0;
            previous[x]=side;
            diagonal=above;
            if (side>best) {
                best=side;
                position={x:x-side/2,y:y-side/2};
            }
        }
    }
    report.visiblePixels=area;
    report.square=best;
    if (best>=6) report.position=position;
    return report;
}"""


def probe(browser, root, task, adjust):
    page = browser.new_page(service_workers="block", accept_downloads=False)

    def route(r):
        uri = urlparse(r.request.url)
        path = (root / uri.path.lstrip("/")).resolve()
        if uri.netloc == "fixture.invalid" and path.is_relative_to(root) and path.is_file():
            r.fulfill(path=path)
        else:
            r.abort()

    page.context.route("**/*", route)
    url = f"https://fixture.invalid/miniwob/{task}.html"
    page.goto(url)
    results = []
    for seed in range(1, 11):
        page.evaluate("seed=>{Math.seedrandom(String(seed)); core.startEpisodeReal()}", seed)
        instruction = page.locator("#query").inner_text()
        steps = parse(instruction)
        reason = "unrecognized" if not steps else "miss"
        row = dict(seed=seed, clicks=0)
        for step in steps:
            if page.url != url or page.locator("#query").inner_text() != instruction:
                reason = "scope"
                break
            target = page.locator("#area").get_by_text(step, exact=True)
            if target.count() != 1 or not target.is_visible():
                reason = "ambiguous_or_missing"
                break
            info = target.evaluate(INSPECT)
            options = {}
            if info["covered"]:
                row.setdefault("obstructions", []).append(info)
                if adjust:
                    if "position" not in info:
                        reason = "no_clear_interior"
                        break
                    options["position"] = info["position"]
            try:
                target.click(timeout=700, **options)
                row["clicks"] += 1
            except PlaywrightTimeout as exc:
                reason = "timeout"
                row["error"] = str(exc).splitlines()[:16]
                break
            if page.evaluate("WOB_DONE_GLOBAL"):
                break
        passed = page.evaluate("WOB_DONE_GLOBAL && WOB_RAW_REWARD_GLOBAL===1")
        row["outcome"] = "pass" if passed else reason
        results.append(row)
    page.context.close()
    return results


if __name__ == "__main__":
    repo = Path(sys.argv[1]).resolve()
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()
    if git("rev-parse", "HEAD") != REV or git("status", "--porcelain"):
        raise ValueError("Expected clean pinned MiniWoB++ checkout")
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=shutil.which("chromium"))
        print("Chromium", browser.version)
        result = {"chromium": browser.version, "fixture": REV}
        for arm in ["default", "interior"]:
            result[arm] = {t: probe(browser, repo/"miniwob/html", t, arm=="interior")
                           for t in TASKS}
            rows = [r for task in result[arm].values() for r in task]
            print(arm, sum(r["outcome"] == "pass" for r in rows), len(rows), flush=True)
            print([r for r in rows if r["outcome"] != "pass" or "obstructions" in r])
        browser.close()
    Path(__file__).with_name("results.json").write_text(json.dumps(result, indent=2)+"\n")
