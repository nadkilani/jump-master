"""Replay only tasks whose input validation failed, after specifying HTML encoding."""
import asyncio
import json
from pathlib import Path
import sys

from bridge import load, AsyncOutput as Output, async_playwright, trial, sha256, REV
import subprocess


async def retry(mini,site,out):
    source=load("standalone",site)
    original=[json.loads(line) for line in Path(__file__).with_name("first.jsonl").read_text().splitlines()]
    root=mini.resolve()/"miniwob/html"
    assert subprocess.check_output(["git","-C",str(mini),"rev-parse","HEAD"],text=True).strip()==REV
    assert not subprocess.check_output(["git","-C",str(mini),"status","--porcelain"])
    assert [r["task"] for r in original]==sorted(source["html"])
    async with async_playwright() as pw, Output(out) as f:
        browser=await pw.chromium.launch(executable_path="/usr/bin/chromium")
        for r in original:
            t=r["task"]
            content=(root/"miniwob"/(t+".html")).read_bytes()
            assert sha256(content).hexdigest()==source["html"][t]
            if r["status"]=="reference_mismatch":
                assert not r["events"] and not content.isascii()
                ref=source["runs"]["sky"]["typed"][t]["result"]["reference"]
                r=await trial(browser,root,t,ref)
                print(r)
            else:
                assert content.isascii()
            f.write(json.dumps(r)+"\n")
        await browser.close()


if __name__=="__main__":
    asyncio.run(retry(*map(Path,sys.argv[1:])))
