"""Validate all retained synthetic overlap trials before summarizing."""
from collections import Counter
import json
from pathlib import Path
import sys

from layouts import FAMILIES


def audit(root):
    stats={arm:Counter() for arm in ("center","clear")}
    for name in FAMILIES:
        rows=json.loads((root/(name+".json")).read_text())
        assert len(rows)==16
        paired={(r["case"],r["arm"]):r for r in rows}
        for i in range(8):
            a,b=(paired[i,k] for k in stats)
            assert a["spec"]==b["spec"] and a["spec"]["family"]==name
            assert a["info"]==b["info"]
            for r in (a,b):
                outcome=r["outcome"]
                assert outcome in ("clicked","timeout","abstain")
                assert r["receipts"]==(["Resume"] if outcome=="clicked" else [])
                if r["arm"]=="clear" and r["info"]["covered"]:
                    assert (outcome=="abstain")==("position" not in r["info"])
                stats[r["arm"]][outcome]+=1
    return stats


if __name__=="__main__":
    print(audit(Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).with_name("evidence")))
