"""Independent development replication of the timing policy. Same workload laws."""
import csv
import random
from pathlib import Path
import sys
import time

from score import np, ROOT
import baseline
import trial03

sys.path.insert(0,str(ROOT/"timing"))
import collect as jobs


def measure(out):
    ops = jobs.work()
    rng = random.Random(271828)
    repeats = {}
    for name,op in ops.items():
        op(0)
        start = time.process_time_ns()
        for i in range(16):
            op(i)
        repeats[name]=max(1,round(64_000_000/(time.process_time_ns()-start)))
    schedule=[(f,o) for f in jobs.FAMILIES for o in jobs.ORDERS]*10
    rng.shuffle(schedule)
    with out.open("x") as f:
        writer=csv.writer(f,lineterminator="\n")
        writer.writerow(["family","order","repeat"]+[f"us_{i+1}" for i in range(12)])
        for family,order in schedule:
            op=ops[family]
            counts=jobs.batches(order,rng)
            ticks=[]
            start=time.perf_counter_ns()
            for j,count in enumerate(counts):
                for i in range(count*repeats[family]):
                    op((i+j)%16)
                ticks.append((time.perf_counter_ns()-start)//1000)
            writer.writerow([family,order,repeats[family],*ticks])


def check(path):
    with path.open() as f:
        rows=list(csv.DictReader(f))
    assert len(rows)==250
    t=np.array([[int(r[f"us_{i+1}"]) for i in range(12)] for r in rows])/1000
    prefix=np.diff(t[:,:6],axis=1,prepend=0)
    truth=t[:,-1]-t[:,5]
    starts=[baseline.timing(prefix),np.maximum(50,6*prefix[:,-3:].mean(1)-50),trial03.timing(prefix)]
    hits=np.array([(s<=truth)&(truth<s+100) for s in starts])
    print("fixed recent trial03",hits.sum(1))
    for order in jobs.ORDERS:
        print(order,hits[:,[r["order"]==order for r in rows]].sum(1))
    print("candidate only",sum(hits[2]&~hits[0]),"fixed only",sum(hits[0]&~hits[2]))


if __name__=="__main__":
    path=Path(sys.argv[1])
    if "--measure" in sys.argv:
        measure(path)
    check(path)
