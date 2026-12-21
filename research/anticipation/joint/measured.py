"""Replay the timing adapter on independently measured synthetic exports."""
import csv
from pathlib import Path
from adapt import schedule, success, np


def main():
    with Path("../timing/traces.csv").open() as f:
        rows = list(csv.DictReader(f))
    t = np.array([[float(r[f"elapsed_us_{i}"])/1000 for i in range(1,13)] for r in rows])
    dt = np.diff(t[:,:6],axis=1,prepend=0)
    delay = t[:,-1]-t[:,5]
    # First three examples of each combination form the common calibration pool.
    keys = [(r["family"],r["order"]) for r in rows]
    pool = np.array([keys[:i].count(key)<3 for i,key in enumerate(keys)])
    test = np.where(~pool)[0]
    y = np.zeros(len(test),int)
    print("Timing only. First 3/10 per group for support, last 7/10 scored.",len(test))
    rate = dt[test,-3:].mean(axis=1)
    for name, start in [("fixed",np.full(len(test),50)),("recent",np.maximum(50,6*rate-50))]:
        print(name,round(success((y,start),y,delay[test]),2))
    for key in ["family","order","both","other order"]:
        starts = []
        for i in test:
            family, order = keys[i]
            mask = np.array([{"family": f == family, "order": o == order and f != family,
                              "both": f == family and o == order, "other order": o != order}
                             [key] for f,o in keys]) & pool
            # Only completion occurs. No warnings are used for schedule selection.
            support = dt[mask], np.zeros((mask.sum(),6,2)), np.zeros(mask.sum()), delay[mask]
            starts.append(schedule(np.ones((1,1)), dt[[i]], support)[1][0])
        print(key,round(success((y,np.array(starts)),y,delay[test]),2))


if __name__ == "__main__":
    main()
