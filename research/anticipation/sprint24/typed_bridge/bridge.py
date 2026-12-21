"""Pinned MiniWoB++ with Jump Master's released local single-click path, no provider."""
from contextlib import asynccontextmanager
import asyncio
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch
from urllib.parse import urlparse

from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout
from freefall import instant
from freefall.config import Config
from freefall.server.session import HEADER, Session

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from references import load
from mini_probe import REV

SELECTOR="button, a, [role=button], [role=link], input[type=button], input[type=submit]"
EXTRACT="""nodes=>nodes.map((el,i)=>{
  const box=el.getBoundingClientRect();
  const style=getComputedStyle(el);
  return {n:i+1,role:el.getAttribute('role') || (el.tagName==='A'?'link':'button'),
    title:(el.getAttribute('aria-label')||el.innerText||el.value||'').trim(),
    enabled:!el.disabled && el.getAttribute('aria-disabled')!=='true',
    x:Math.round(box.x),y:Math.round(box.y),w:Math.round(box.width),h:Math.round(box.height),
    visible:style.visibility==='visible' && style.opacity!=='0' && box.x>=0 && box.y>=0 &&
            box.right<=innerWidth && box.bottom<=innerHeight};
}).filter(c=>c.visible && c.w>0 && c.h>0 && c.title)"""


async def dispatch(page,url,prompt,controls):
    # The only accepted command is a single fresh element press. No ambient OS sink.
    s=Session(Config(provider="fake:scripted",decider="local",grounder="",app_notes=False,
                     log_sessions=False),ws=object())
    events=[]
    async def receive(kind,**data):
        await s.receive(json.dumps(dict(type=kind,data=data)))
    async def emit(kind,**data):
        if kind!="computer.commands":
            return
        for cmd in data["cmds"]:
            info=cmd.get("element",{})
            n=info.get("n")
            ok=False
            if (not events and cmd.get("mode")=="dry-run" and cmd.get("seq")==1 and
                info.get("table")=="t1" and isinstance(n,int) and
                cmd["line"]==f"press #{n}" and n in {c["n"] for c in controls} and
                page.url==url and page.context.pages==[page] and
                await page.locator("#query").inner_text()==prompt and
                await page.locator(SELECTOR).evaluate_all(EXTRACT)==controls and
                not await page.evaluate("WOB_DONE_GLOBAL")):
                await page.locator(SELECTOR).nth(n-1).click(timeout=700)
                ok=True
            events.append(dict(verb=cmd["line"].split()[0],n=n,accepted=ok))
            await receive("computer.command.results",results=[dict(cmd_id=cmd["cmd_id"],at=s.clock.now(),
                                                                   ok=ok,error="" if ok else "scope")])
    s.emit=emit
    try:
        await s.create(dict(mode="dry-run",platform="windows",target_app="Fixture",capture="app",
                            capabilities=["elements"],app_notes=False))
        jpg=await page.screenshot(type="jpeg",quality=90)
        s.media(HEADER.pack(1,s.clock.now(),1)+jpg)
        await receive("ax.elements",table="t1",frame_seq=1,frame=[900,600],elements=controls)
        with patch("freefall.server.session.get_provider",side_effect=AssertionError("unexpected planner")):
            await receive("input.text.append",text=prompt)
            await asyncio.wait_for(s.job,5)
        return events
    finally:
        await s.close()


async def trial(browser,root,task,reference):
    page=await browser.new_page(viewport=dict(width=900,height=600),service_workers="block",accept_downloads=False)
    async def serve(route):
        u=urlparse(route.request.url)
        path=(root/u.path.lstrip("/")).resolve()
        if u.scheme=="https" and u.netloc=="fixture.invalid" and path.is_relative_to(root) and path.is_file():
            if path.suffix==".html" and not path.read_bytes().isascii():
                await route.fulfill(path=path,content_type="text/html; charset=utf-8")
            else:
                await route.fulfill(path=path)
        else:
            await route.abort()
    await page.context.route("**/*",serve)
    await page.context.route_web_socket("**/*",lambda ws:ws.close())
    url=f"https://fixture.invalid/miniwob/{task}.html"
    row=dict(task=task,events=[],matched=False,pass_full=False)
    try:
        await page.goto(url,timeout=12000)
        await page.wait_for_function("window.WOB_TASK_READY && window.core && core.cover_div",timeout=5000)
        await page.evaluate("Math.seedrandom(1);core.EPISODE_MAX_TIME=65000;core.startEpisodeReal();document.body.style.zoom='2'")
        prompt=await page.locator("#query").inner_text(timeout=3000) or "Complete the task shown on screen."
        if prompt!=reference:
            return dict(row,status="reference_mismatch")
        row["matched"]=True
        controls=await page.locator(SELECTOR).evaluate_all(EXTRACT)
        if not instant.match_element(prompt,{c["n"]:c for c in controls}):
            return dict(row,status="defer_to_planner")
        row["events"]=await dispatch(page,url,prompt,controls)
        if page.url.split("#")[0]!=url or page.context.pages!=[page]:
            raise RuntimeError("fixture scope changed")
        done,raw=await page.evaluate("[WOB_DONE_GLOBAL,WOB_RAW_REWARD_GLOBAL]")
        return dict(row,status="attempted",pass_full=bool(done and raw==1),done=done,raw=raw if done else None)
    except PlaywrightTimeout:
        return dict(row,status="timeout")
    finally:
        await page.context.close()


@asynccontextmanager
async def AsyncOutput(path):
    with path.open("x") as f:
        yield f


async def run(repo,site,path,pilot=False):
    def git(*args):
        return subprocess.check_output(["git","-C",str(repo),*args],text=True).strip()
    if git("rev-parse","HEAD")!=REV or git("status","--porcelain"):
        raise ValueError("untrusted fixture")
    root=repo.resolve()/"miniwob/html"
    source=load("standalone",site)
    refs={t:v["result"]["reference"] for t,v in source["runs"]["sky"]["typed"].items()}
    assert len(refs)==130 and refs.keys()==source["html"].keys()
    for t,h in source["html"].items():
        assert sha256((root/"miniwob"/(t+".html")).read_bytes()).hexdigest()==h
    async with async_playwright() as pw, AsyncOutput(path) as output:
        browser=await pw.chromium.launch(executable_path="/usr/bin/chromium")
        for t in (["click-button","click-link"] if pilot else sorted(refs)):
            row=await trial(browser,root,t,refs[t])
            output.write(json.dumps(row)+"\n")
            output.flush()
            if row["status"]!="defer_to_planner":
                print(row,flush=True)
        await browser.close()
    print(Counter(json.loads(s)["status"] for s in path.read_text().splitlines()))


if __name__=="__main__":
    asyncio.run(run(*map(Path,sys.argv[1:4]),pilot="--pilot" in sys.argv))
