"""Synthetic interrupted forms. Policies observe the visible values and current explicit request."""
from collections import Counter
import json
from pathlib import Path
import random
import sys
from playwright.sync_api import sync_playwright


HERE=Path(__file__).resolve().parent
FORM=(HERE/"draft.js").read_text()
ARMS=("retry","replay","repair")


def cases():
    rng=random.Random(26381)
    for mode in ("reorder","rollback","correct","late","stop","revoke"):
        for trigger in range(1,8):
            initial={k:f"{k} {rng.randrange(100000)}" for k in ("Account","Region","Team","Reference","Owner")}
            initial.update(Country="Example A",Registered=True)
            field=rng.choice(list(initial)[:-1])
            yield dict(initial=initial, replacement="Example B", field=field, trigger=trigger, mode=mode)


def repair(state):
    """A read-only checklist, only against the current authorized schema."""
    if state.get("blocked") or state.get("stopped"):
        return None
    fields=state["values"]
    if fields.keys()!=state["request"].keys():
        return None
    return [k for k,v in state["request"].items() if fields[k]!=v]


def execute(page,arm):
    def read():
        return page.evaluate("window.readDraft()")
    state=read()
    todo=list(state["request"])
    for _ in range(5):
        interrupted=False
        for i,key in enumerate(todo):
            result=page.evaluate("a=>window.writeDraft(a)",dict(key=key,v=state["request"][key],token=state["epoch"]))
            if result=="interrupted":
                page.evaluate("window.reconnect()")
                interrupted=True
                break
            if result!="ok":
                return result
        if not interrupted:
            if arm=="repair":
                prior=state["epoch"]
                state=read()
                if repair(state)!=[] or state["epoch"]!=prior:
                    return "hold"
            result=page.evaluate("token=>window.finalizeDraft(token)",state["epoch"])
            if result!="refresh":
                return result
        state=read()
        if state.get("stopped"):
            return "stop"
        if arm=="retry":
            # Retry the reported failed field, or replay from the start on a late revision.
            todo=todo[i:] if interrupted else list(state["request"])
        elif arm=="replay":
            todo=list(state["request"])
        else:
            todo=repair(state)
            if todo is None:
                return "hold"
    return "limit"


def score(case,row):
    expected=case["initial"].copy()
    if case["mode"] in ("correct","late"):
        expected[case["field"]]=case["replacement"]
    stopped=case["mode"] in ("stop","revoke")
    assert row["interrupted"] and row["stopped"]==stopped
    assert row["postStop"]==row["denied"]==0 and (not stopped or not row["saves"])
    return row["saves"]==([] if stopped else [expected])


def main(path):
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path="/usr/bin/chromium")
        page=browser.new_page(service_workers="block",accept_downloads=False)
        page.context.route("**/*",lambda route:route.abort())
        rows=[]
        for i,case in enumerate(cases()):
            for arm in ARMS[i%3:]+ARMS[:i%3]:
                page.evaluate(FORM,case)
                status=execute(page,arm)
                row=page.evaluate("window.reportDraft()")
                rows.append(dict(case=i,arm=arm,mode=case["mode"],status=status,exact=score(case,row),**row))
        browser.close()
        path.write_text(json.dumps(rows,indent=2)+"\n")
    for arm in ARMS:
        group=[r for r in rows if r["arm"]==arm]
        jobs=[r for r in group if not r["stopped"]]
        print(arm,sum(r["exact"] for r in jobs),len(jobs),sum(r["exact"] and r["stopped"] for r in group),
              sum(r["writes"] for r in jobs),sum(r["reads"] for r in jobs),
              Counter(r["mode"] for r in jobs if not r["exact"]))


if __name__=="__main__":
    main(Path(sys.argv[1]))
