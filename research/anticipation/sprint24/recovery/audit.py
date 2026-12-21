"""Verify pairing, final receipts, every observed operation and the stop boundary."""
from collections import Counter
import gzip
import json
from pathlib import Path
import sys

from run import ARMS, HOLD, MINI, MODES, SAVE, STOP, TASKS, custom


def load(path):
    with (gzip.open if path.suffix==".gz" else open)(path,"rt") as stream:
        return list(map(json.loads,stream))


def verify(rows,reverse):
    base=53100 if reverse else 53000
    want={("draft",seed,mode,arm) for seed in range(base,base+7) for mode in MODES for arm in ARMS}
    if not reverse:
        want.update((t,54000+i,m,a) for t in TASKS for i,m in enumerate(MINI) for a in ARMS)
    paired={}
    for r in rows:
        t,seed,m,a=key=tuple(r[k] for k in ("task","seed","mode","arm"))
        assert key in want, key
        want.remove(key)
        case=(t,seed,m)
        target=r["requested"]
        assert target==paired.setdefault(case,target)
        if t=="draft":
            request,focus=custom(seed)
            assert list(request.values())==target and r["focus"]==focus and r["prefix"]==seed%100
        else:
            assert len(target)==1 and r["focus"]=="Input"
            assert r["done"]==(m in SAVE) and r["reward"]==(1 if m in SAVE else None)
        assert r["receipts"]==([target] if m in SAVE else []), key
        assert r["status"]==("saved" if m in SAVE else "hold" if m in HOLD else "stop"), key
        assert r["stopped"]==(m in STOP)
        assert not any(r[k] for k in ("postStop","privateReads","overwrites","foreignWrites"))
        calls=r["calls"]
        assert calls[0]==["read",None,"snapshot"]
        assert r["reads"]==sum(op=="read" for op,_,_ in calls)-int(m=="stop")
        assert [k for op,k,v in calls if op=="write" and v=="ok"]==r["writes"]
        assert r["denials"]==[v for op,k,v in calls if v not in ("snapshot","ok","saved")]
        if m.startswith(("save_","write_")):
            assert m in r["events"] and r["denials"][0]==("stop" if m in STOP else "stale"),key
        if m in STOP:
            assert len(calls)==1 if m=="stop" else calls[-1][-1]=="stop"
        if m in ("edit","clear","untracked"):
            assert r["focus"] not in r["writes"]
        # A conflict introduced at dispatch may not be overwritten on retry.
        if m in ("save_edit","save_clear","write_edit","write_clear"):
            refused=next(i for i,c in enumerate(calls) if c[-1]=="stale")
            assert not any(k==r["focus"] and v=="ok" for _,k,v in calls[refused+1:])
        if m in SAVE:
            assert calls[-1]==["save",None,"saved"]
    assert not want


def summary(rows):
    def summarize(group):
        saves=[r for r in group if r["mode"] in SAVE]
        initial=[r for r in group if r["mode"] in HOLD and not r["mode"].startswith(("save_","write_"))]
        return dict(exact=len(saves),holds=sum(r["status"]=="hold" for r in group),
                    stopped=sum(r["status"]=="stop" for r in group),
                    reads=sum(r["reads"] for r in group),writes=sum(len(r["writes"]) for r in group),
                    writes_before_known_hold=sum(len(r["writes"]) for r in initial),
                    calls=sum(len(r["calls"]) for r in group),
                    calls_on_saves=sum(len(r["calls"]) for r in saves),
                    writes_on_saves=sum(len(r["writes"]) for r in saves),
                    denied=dict(Counter(e for r in group for e in r["denials"])))
    return {a:summarize([r for r in rows if r["arm"]==a]) for a in ARMS}


def report(first,reverse):
    verify(first,False)
    verify(reverse,True)
    draft=[r for r in first if r["task"]=="draft"]
    mini=[r for r in first if r["task"]!="draft"]
    return dict(original=summary(draft),reverse=summary(reverse),draft=summary(draft+reverse),
                mini=summary(mini))


if __name__=="__main__":
    print(json.dumps(report(load(Path(sys.argv[1])),load(Path(sys.argv[2]))),indent=2))
