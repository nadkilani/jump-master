"""Can final pixels or the accessibility tree distinguish rollback from a human clear?"""
from hashlib import sha256
import json
from playwright.sync_api import sync_playwright
from run import JS, custom
from policy import propose, repair


def run():
    evidence=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path="/usr/bin/chromium")
        page=browser.new_page(viewport={"width":900,"height":600},service_workers="block",
                              accept_downloads=False)
        page.context.route("**/*",lambda r:r.abort())
        page.context.route_web_socket("**/*",lambda ws:ws.close())
        for seed in range(53200,53207):
            request,_=custom(53000+seed%100)
            focus=list(request)[seed%100]
            observations=[]
            for mode in ("rollback","clear"):
                page.evaluate(JS,dict(request=request,prefix=7,focus=focus,mode=mode,mini=False))
                # These generated forms contain no masked or out-of-scope values.
                pixels=page.screenshot()
                tree=page.locator("body").aria_snapshot()
                current=page.locator("input").evaluate_all(
                    "nodes=>Object.fromEntries(nodes.map(n=>[n.getAttribute('aria-label'),n.value]))")
                visible=repair(dict(values=current,request=request))
                state=page.evaluate("window.recover({op:'read'})")
                trusted=propose(state,request,"scoped")
                assert visible==[focus]
                assert trusted==([focus] if mode=="rollback" else None)
                assert not page.evaluate("window.audit()")["writes"]
                observations.append(dict(pixels=sha256(pixels).hexdigest(),tree=sha256(tree.encode()).hexdigest(),
                                         visible=visible,history=trusted))
            a,b=observations
            evidence.append(dict(order=seed%100,focus=focus,rollback=a,clear=b,
                                 identical=a["pixels"]==b["pixels"] and a["tree"]==b["tree"]))
        browser.close()
    return evidence


if __name__=="__main__":
    print(json.dumps(run(),indent=2))
