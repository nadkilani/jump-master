"""Resumable, time-limited synthetic export measurements and online comparisons."""
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import random
import sys
import time

for key in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS"):
    os.environ[key] = "1"

from score import np, ROOT
from trial01 import timing
from sklearn.ensemble import ExtraTreesRegressor

sys.path.insert(0, str(ROOT/"timing"))
import collect as jobs

OUT = ROOT/"sprint24/runs/continuous"
END = dt.datetime.fromisoformat("2026-12-22T01:20:00+00:00").timestamp()
ORDERS = (*jobs.ORDERS, "plateau", "wave", "step")
# Milliseconds per unit. Each block spans 5 encoders x 8 shapes x 3 speeds.
SPEEDS = (2, 6, 18)


def workload(order, rng):
    if order in jobs.ORDERS:
        return jobs.batches(order,rng)
    if order=="wave":
        phase = rng.randrange(6)
        return [[1,3,6,7,5,2][(phase+j)%6] for j in range(12)]
    if order=="plateau":
        units = [3]*12
        units[rng.randrange(12)] += rng.randrange(5,25)
        return units
    cut = rng.randint(3,9)
    first,second = rng.sample(range(1,9),2)
    return [first]*cut+[second]*(12-cut)


def capture(ops, block):
    rng = random.Random(147000+block)
    schedule = [(f,o,s) for f in jobs.FAMILIES for o in ORDERS for s in SPEEDS]
    rng.shuffle(schedule)
    costs = {}
    for family,op in ops.items():
        op(0)
        begin = time.process_time_ns()
        for i in range(16):
            op(i)
        costs[family] = (time.process_time_ns()-begin)/16e6
    rows = []
    for family,order,speed in schedule:
        if time.time()>=END:
            return None
        op = ops[family]
        repeats = max(1,round(speed/costs[family]))
        units = workload(order,rng)
        elapsed = []
        t = time.perf_counter_ns()
        for j,u in enumerate(units):
            for i in range(u*repeats):
                op((i+j)%16)
            elapsed.append((time.perf_counter_ns()-t)//1000)
        rows.append([family,order,speed,repeats,*elapsed])
    return rows


def data(rows):
    elapsed = np.array([r[4:] for r in rows],float)/1000
    return np.diff(elapsed[:,:6],axis=1,prepend=0),elapsed[:,-1]-elapsed[:,5]


def features(x):
    scale = x.mean(axis=1,keepdims=True)
    return np.column_stack((np.log(scale),x/scale,x.std(1)/scale[:,0]))


def compare(old, rows):
    # Every prediction uses only the six prefix durations and earlier blocks.
    x,y = data(rows)
    starts = {"fixed":np.full(len(x),50.),"recent":np.maximum(50,6*x[:,-3:].mean(1)-50),
              "trend":timing(x)}
    if old:
        a,b = data(old)
        windows = np.arange(50,2051,25)
        hits = ((b[:,None]>=windows)&(b[:,None]<windows+100)).astype(float)
        # Directly optimize a hit instead of squared ETA loss.
        model = ExtraTreesRegressor(n_estimators=48,min_samples_leaf=10,
                                    random_state=185,n_jobs=1)
        model.fit(features(a),hits)
        starts["window"] = windows[model.predict(features(x)).argmax(1)]
        model.fit(features(a),np.log(b/a.mean(1)))
        starts["eta"] = np.maximum(50,np.exp(model.predict(features(x)))*x.mean(1)-50)
    return {k:np.flatnonzero((s<=y)&(y<s+100)).tolist() for k,s in starts.items()}


def main():
    OUT.mkdir(exist_ok=True,parents=True)
    with (OUT/"lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        paths = sorted(OUT.glob("block-*.json"))
        old = [r for p in paths[-24:] for r in json.loads(p.read_text())["rows"]]
        ops = jobs.work()
        print("worker",os.getpid(),"resuming at",len(paths),flush=True)
        for i in range(len(paths),1600):
            if time.time()>=END:
                break
            rows = capture(ops,i)
            if rows is None:
                break
            result = compare(old,rows)
            tmp = OUT/"writing.tmp"
            tmp.write_text(json.dumps(dict(block=i,rows=rows,hits=result,utc=time.time())))
            tmp.replace(OUT/f"block-{i:04}.json")
            print(i,{k:len(v) for k,v in result.items()},flush=True)
            old = (old+rows)[-2880:]


if __name__=="__main__":
    main()
