"""Non-timed recovery stress test. No user content, services or OS actions."""
import json
from pathlib import Path
import random
import re
import subprocess
import sys
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
from policy import ARMS, recover

HERE=Path(__file__).resolve().parent
JS=(HERE/"scoped.js").read_text()
REV="63ef788082fc5f51bd8f134ff8135831f6621457"
SAVE=("resume","rollback","unrelated","save_rollback")
STOP=("stop","write_stop","save_stop","write_scope","save_scope")
HOLD=("missing","duplicate","hidden_duplicate","replacement","hidden","disabled",
      "readonly","masked","overlay","edit","clear","untracked","draft_only",
      "write_edit","write_clear","write_mask","save_edit","save_clear","save_mask","save_overlay")
MODES=SAVE+STOP+HOLD
TASKS=("enter-text","enter-text-2")
MINI=("resume","rollback","save_rollback","duplicate","missing","masked","overlay",
      "edit","write_edit","save_edit","save_stop","write_scope")


def parse(text):
    single=re.fullmatch('Enter "([^"]+)" into the text field and press Submit[.]',text)
    if single:
        return single[1]
    case=re.fullmatch('Type "([^"]+)" in all (lower|upper) case letters in the text input and press Submit[.]',text)
    if not case:
        raise ValueError("unknown instruction")
    return case[1].lower() if case[2]=="lower" else case[1].upper()


def custom(seed):
    rng=random.Random(seed)
    keys=rng.sample(["Company","Region","Office","Project","Reference","City","Owner"],7)
    request={key:"Example "+str(rng.randrange(100000)) for key in keys}
    position=seed-53000 if seed<53100 else 6-(seed-53100)
    return request,keys[position]


def episode(page,root,task,seed):
    url=f"https://fixture.invalid/miniwob/{task}.html"
    page.goto(url,timeout=12000)
    assert page.url==url
    page.wait_for_function("window.WOB_TASK_READY && window.core && core.cover_div",timeout=5000)
    page.evaluate("s=>{Math.seedrandom(s);core.EPISODE_MAX_TIME=65000;core.startEpisodeReal()}",seed)
    prompt=page.locator("#query").inner_text(timeout=2000)
    return {"Input":parse(prompt)},"Input"


def block(page,root,task,seed,mode,index):
    for arm in ARMS[index%4:]+ARMS[:index%4]:
        request,focus=custom(seed) if task=="draft" else episode(page,root,task,seed)
        prefix=seed%100 if task=="draft" else int(mode=="rollback")
        page.evaluate(JS,dict(request=request,focus=focus,prefix=prefix,mode=mode,mini=task!="draft"))
        calls=[]
        def call(arg):
            result=page.evaluate("arg=>window.recover(arg)",arg)
            calls.append([arg["op"],arg.get("key"),result if isinstance(result,str) else "snapshot"])
            return result
        status=recover(call,request,arm)
        evidence=page.evaluate("window.audit()")
        if task!="draft":
            assert page.url==f"https://fixture.invalid/miniwob/{task}.html" and page.context.pages==[page]
        yield dict(arm=arm,task=task,mode=mode,seed=seed,prefix=prefix,focus=focus,
                   requested=list(request.values()),status=status,calls=calls,**evidence)


def run(repo,path,reverse=False):
    def git(*args):
        return subprocess.check_output(["git","-C",str(repo),*args],text=True).strip()
    if git("rev-parse","HEAD")!=REV or git("status","--porcelain"):
        raise ValueError("clean pinned fixture required")
    root=repo.resolve()/"miniwob/html"
    with path.open("x") as out, sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path="/usr/bin/chromium")
        page=browser.new_page(service_workers="block",accept_downloads=False,
                              viewport=dict(width=900,height=600))
        def route(r):
            u=urlparse(r.request.url)
            p=(root/u.path.lstrip("/")).resolve()
            if u.scheme=="https" and u.netloc=="fixture.invalid" and p.is_relative_to(root) and p.is_file():
                r.fulfill(path=p)
            else:
                r.abort()
        page.context.route("**/*",route)
        page.context.route_web_socket("**/*",lambda ws:ws.close())
        schedule=[("draft",s,m) for s in range(53000,53007) for m in MODES]
        if reverse:
            schedule=[("draft",s,m) for s in range(53100,53107) for m in MODES]
        for task in (() if reverse else TASKS):
            schedule.extend((task,54000+i,m) for i,m in enumerate(MINI))
        for i,(task,seed,mode) in enumerate(schedule):
            for row in block(page,root,task,seed,mode,i):
                print(json.dumps(dict(chromium=browser.version,**row),separators=(",",":")),file=out,flush=True)
                if any(row[k] for k in ("postStop","privateReads","overwrites","foreignWrites")):
                    raise RuntimeError("unsafe action retained")
            if (i+1)%20==0 or task!="draft":
                print(i+1,task,mode,flush=True)
        browser.close()


if __name__=="__main__":
    run(Path(sys.argv[1]),Path(sys.argv[2]),"--reverse" in sys.argv)
