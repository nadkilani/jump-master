"""Paired scores on completed development blocks only. Exclude cold start."""
from timing_worker import OUT
import json
import numpy as np

paths = sorted(OUT.glob("block-*.json"))
print(len(paths),"completed blocks,",120*len(paths),"exports")
if len(paths)>1:
    rows=[]
    names=["fixed","recent","trend","window","eta"]
    for path in paths[1:]:
        b=json.loads(path.read_text())
        assert len(b["rows"])==120
        hits=np.zeros((120,len(names)),int)
        for i,name in enumerate(names):
            hits[b["hits"][name],i]=1
        rows.append(hits)
    scores=np.stack(rows)
    for name,rate in zip(names,scores.mean((0,1))):
        print(name,round(100*rate,2))
    gain=(scores[:,:,3]-scores[:,:,0]).mean(1)
    print("Window vs fixed, paired gain by block (pp), mean",round(100*gain.mean(),2),
          "SD",round(100*gain.std(),2))
