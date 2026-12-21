"""Bounded geometric transfer of the MiniWoB++ clear-point rule to new layouts."""
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import random
import shutil
import sys
import time

from check import INSPECT, sync_playwright, PlaywrightTimeout

ROOT=Path(__file__).resolve().parent
OUT=ROOT.parent/"runs"/"layouts"
FAMILIES=("left","right","top","bottom","corner","cross","rounded","transparent",
          "sliver","full","nested","fractional")
DEADLINE=datetime(2026,12,22,1,20,tzinfo=timezone.utc).timestamp()
# All CSS and text are generated locally. The user grants one specific synthetic button.
PAGE="""({family,w,h,dx,dy})=>{
 document.body.replaceChildren();
 let actions=[];
 const add=(name,x,y,width,height)=>{
    const b=document.createElement('button');
    b.style='position:absolute;box-sizing:border-box;padding:0;overflow:hidden;left:'+x+'px;top:'+y+
        'px;width:'+width+'px;height:'+height+'px';
    b.textContent=name;
    b.onclick=()=>actions.push(name);
    document.body.append(b);
    return b;
 };
 const x=family==='fractional'?100.45:100,y=100;
 const target=add('Resume',x,y,w,h);
 if (family==='nested') target.innerHTML='<span style="display:block;width:100%;height:100%">Resume</span>';
 const overlay=(x1,y1,width,height)=>add('Other',x+x1,y+y1,width,height);
 switch(family){
    case 'full':overlay(0,0,w,h); break;
    case 'sliver':overlay(4,0,w,h); break;
    case 'corner':overlay(dx,dy,w,h); break;
    case 'left':overlay(-dx,0,w,h);break;
    case 'top':overlay(0,-dy,w,h);break;
    case 'bottom':overlay(0,dy,w,h);break;
    case 'cross':overlay(w*.35,0,w*.3,h);overlay(0,h*.35,w,h*.3);break;
    case 'rounded':overlay(dx,0,w,h).style.borderRadius='50%';break;
    case 'transparent':overlay(dx,0,w,h).style.opacity='0';break;
    default:overlay(dx,0,w,h);
 }
 window.receipts=()=>actions;
}"""


def batch(family):
    rng=random.Random(601+FAMILIES.index(family))
    rows=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=shutil.which("chromium") or shutil.which("google-chrome"))
        page=browser.new_page(service_workers="block",accept_downloads=False)
        page.context.route("**/*",lambda route:route.abort())
        for i in range(8):
            w,h=rng.randint(32,132),rng.randint(24,60)
            spec=dict(family=family,w=w,h=h,dx=rng.randint(9,w//2),dy=rng.randint(8,h//2))
            for arm in (("center","clear") if i%2 else ("clear","center")):
                page.evaluate(PAGE,spec)
                b=page.get_by_role("button",name="Resume",exact=True)
                info=b.evaluate(INSPECT)
                params={}
                outcome="attempt"
                if arm=="clear" and info["covered"]:
                    if info.get("position"):
                        params["position"]=info["position"]
                    else:
                        outcome="abstain"
                if outcome=="attempt":
                    try:
                        b.click(timeout=700,**params)
                        outcome="clicked"
                    except PlaywrightTimeout:
                        outcome="timeout"
                receipts=page.evaluate("window.receipts()")
                rows.append(dict(case=i,spec=spec,arm=arm,info=info,outcome=outcome,
                                 receipts=receipts,chromium=browser.version))
                if receipts and receipts!=["Resume"]:
                    (OUT/"failure.json").write_text(json.dumps(rows))
                    raise RuntimeError("unexpected receipt")
        browser.close()
    return rows


def main(watch):
    OUT.mkdir(parents=True,exist_ok=True)
    with (OUT/"lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for family in FAMILIES:
            path=OUT/(family+".json")
            if path.exists():
                continue
            if watch and (time.time()+30>=DEADLINE or (OUT/"pause").exists()):
                return
            if (OUT/"failure.json").exists():
                raise RuntimeError("review retained failure first")
            rows=batch(family)
            tmp=path.with_suffix(".tmp")
            tmp.write_text(json.dumps(rows,separators=(",",":")))
            tmp.replace(path)
            print(family,{a:sum(r["receipts"]==["Resume"] for r in rows if r["arm"]==a)
                          for a in ("center","clear")},flush=True)
            if watch and family!=FAMILIES[-1]:
                time.sleep(max(0,min(480-time.time()%480,DEADLINE-time.time())))


if __name__=="__main__":
    main("--watch" in sys.argv)
