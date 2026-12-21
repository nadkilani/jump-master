"""Use missingness to select a filter. Blend temporal evidence by support reliability."""
from score import np, jt, schedule
import trial01
import trial03
from trial01 import timing
from trial03 import browser


def event(train,y,support,x):
    missing = support<0
    excess = missing.all(axis=2).mean() - missing.mean(axis=(0,1)).prod()
    method = trial03 if excess>.05 else trial01
    return method.event(train,y,support,x)


def joint(train,support,dt,obs):
    p,_ = jt.predict(train,dt,obs)
    choice,start = schedule(p,dt,support)
    d,_,event,delay = support
    # For a concentrated outcome, compare the two clocks on disjoint
    # support folds using median absolute log error with no test times.
    for e in range(3):
        mask = event==e
        if mask.sum()<8:
            continue
        def residual(w):
            rate = w*d[mask].mean(1)+(1-w)*d[mask,-3:].mean(1)
            ratio = np.log(delay[mask]/rate)
            return np.concatenate([ratio[k::2]-np.median(ratio[1-k::2]) for k in range(2)])
        weights = [1.,.5,0.]
        w = min(weights,key=lambda a: np.median(np.abs(residual(a))))
        if np.median(np.abs(residual(w)))>.2:
            continue
        def clock(z):
            rate = w*z.mean(1)+(1-w)*z[:,-3:].mean(1)
            return np.broadcast_to(rate[:,None],z.shape)
        sub = choice==e
        if sub.any():
            start[sub] = schedule(p[sub],clock(dt[sub]),(clock(d),*support[1:]))[1]
    return choice,start
