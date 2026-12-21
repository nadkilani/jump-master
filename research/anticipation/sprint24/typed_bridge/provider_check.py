"""Offline integration test for the actual ActTempo runner and released Gemini adapter."""
import asyncio
import base64
from io import BytesIO
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch
from urllib.parse import urlparse

from PIL import Image
from playwright.async_api import async_playwright
from freefall.providers.gemini import GeminiProvider
from bridge import REV, load, sha256

HARNESS="2db1083a357251220cecc3c8b3815a5d3d5e2fe4"


def check(repo,revision):
    def git(*args):
        return subprocess.check_output(["git","-C",str(repo),*args],text=True).strip()
    if git("rev-parse","HEAD")!=revision or git("status","--porcelain"):
        raise ValueError("expected clean pinned checkout")


class LocalURL:
    """Map the verified fixture to an in-memory origin. Do not access file URLs."""
    def __init__(self,path,root):
        self.path,self.root=path,root
        self.stem=path.stem

    def as_uri(self):
        return "https://fixture.invalid/"+self.path.relative_to(self.root).as_posix()


class LocalBrowser:
    """Serve only pinned HTML assets. All other requests fail closed."""
    def __init__(self,browser,root):
        self.browser,self.root=browser,root

    async def new_page(self,**kwargs):
        page=await self.browser.new_page(**kwargs)
        async def serve(route):
            u=urlparse(route.request.url)
            target=(self.root/u.path.lstrip("/")).resolve()
            if u.scheme=="https" and u.netloc=="fixture.invalid" and target.is_relative_to(self.root) and target.is_file():
                if target.suffix==".html" and not target.read_bytes().isascii():
                    await route.fulfill(path=target,content_type="text/html; charset=utf-8")
                else:
                    await route.fulfill(path=target)
            else:
                await route.abort()
        # Page handlers take precedence over the study's context-wide file transport.
        await page.route("**/*",serve)
        return page


async def example(browser,path,reference):
    # Get a synthetic positive control from a separate episode. No product actions are replayed.
    page=await browser.new_page(viewport=dict(width=900,height=600),service_workers="block",accept_downloads=False)
    await page.context.route_web_socket("**/*",lambda ws:ws.close())
    try:
        await page.goto(path.as_uri(),timeout=12000)
        await page.wait_for_function("window.WOB_TASK_READY && window.core && core.cover_div",timeout=5000)
        await page.evaluate("Math.seedrandom(1);core.EPISODE_MAX_TIME=65000;core.startEpisodeReal();document.body.style.zoom='2'")
        assert await page.locator("#query").inner_text()==reference
        label=reference.split('"')[1]
        box=await page.get_by_role("button",name=label,exact=True).bounding_box()
        x=round((box["x"]+box["width"]/2)*1000/900)
        y=round((box["y"]+box["height"]/2)*1000/600)
        return f"click {x} {y}\n"
    finally:
        await page.context.close()


class Suite:
    """One isolated study at a time. The caller supplies a provider, never a trace."""

    def __init__(self,mini,site,study):
        check(study,HARNESS)
        check(mini,REV)
        sys.path.insert(0,str(study.resolve()))
        from acttempo import browser_trial
        if Path(browser_trial.__file__).resolve() != (study/"acttempo/browser_trial.py").resolve():
            raise ValueError("unexpected ActTempo module")
        self.trial=browser_trial
        self.root=(mini/"miniwob/html").resolve()
        data=load("standalone",site)
        self.refs={t:v["result"]["reference"] for t,v in data["runs"]["sky"]["typed"].items()}
        if len(self.refs)!=130 or self.refs.keys()!=data["html"].keys():
            raise ValueError("task inventory mismatch")
        self.assets={}
        for t,h in data["html"].items():
            path=self.root/"miniwob"/(t+".html")
            if sha256(path.read_bytes()).hexdigest()!=h:
                raise ValueError("fixture changed")
            self.assets[t]=LocalURL(path,self.root)

    async def evaluate(self,browser,task,provider):
        asset=self.assets[task]
        reference=self.refs[task]
        def check_scope(expected,actual):
            return expected==actual==asset.as_uri()
        # The synthetic origin must remain unchanged for every input event.
        with patch.object(self.trial,"same_page",check_scope):
            return await self.trial.run(LocalBrowser(browser,self.root),asset,
                dict(task=reference,reference=reference),False,live=provider)


async def run(mini,site,study):
    suite=Suite(mini,site,study)
    task="click-button"
    asset=suite.assets[task]
    reference=suite.refs[task]
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(executable_path="/usr/bin/chromium")
        local=LocalBrowser(browser,suite.root)
        script=await example(local,asset,reference)
        frames=[]
        async def offline(url,*,headers,payload,timing,base_url):
            assert base_url=="https://offline.invalid" and url.startswith(base_url+"/")
            assert not frames
            parts=[p for c in payload["contents"] for p in c["parts"]]
            assert any(reference in p.get("text","") for p in parts)
            for p in parts:
                if "inline_data" in p:
                    jpeg=base64.b64decode(p["inline_data"]["data"])
                    frames.append(Image.open(BytesIO(jpeg)).size)
            assert frames==[(900,600)]
            yield {"candidates":[{"content":{"parts":[{"text":script}]},"finishReason":"STOP"}]}
        adapter=GeminiProvider("offline","fixture","https://offline.invalid")
        with patch("freefall.providers.gemini.sse_json",offline):
            row=await suite.evaluate(browser,task,adapter)
        assert row["done"] and row["raw"]==1 and len(frames)==1 and not row["approvals"]
        print("Offline Gemini adapter, Jump Master brain and ActTempo grader wired successfully.")
        await browser.close()


if __name__=="__main__":
    asyncio.run(run(*map(Path,sys.argv[1:])))
