"""Handle unreliable evidence, select the timing clock from support only."""
from score import np, ev, jt, ui
import baseline
import trial01
from trial01 import timing


def event(train,y,support,x):
    # Simultaneous dropout can violate the observation independence assumed
    # in the likelihood. Retain the moment estimator when all channels vanish together.
    missing = support < 0
    if not np.any(missing.any(axis=2) & ~missing.all(axis=2)):
        return baseline.event(train,y,support,x)
    return trial01.event(train,y,support,x)


def browser(train,y,test):
    # Only combine signals when there is structural support for the menu cue.
    rule = np.array([bool(ui.features(r)[0] or ui.features(r)[3]) for r in test])
    return baseline.browser(train,y,test) | rule


def joint(train,support,dt,obs):
    p,_ = jt.predict(train,dt,obs)
    choice = p.argmax(axis=1)
    d,_,event,delay = support
    start = np.full(len(dt),50.)
    for e in range(3):
        mask = event==e
        if mask.sum()<4:
            mask = np.ones(len(event),bool)
        # Scale-free dispersion estimates reliability separately for each outcome.
        def rate(prefix,w):
            return w*prefix.mean(axis=1)+(1-w)*prefix[:,-3:].mean(axis=1)
        def scatter(w):
            return np.std(np.log(delay[mask]/rate(d[mask],w)))
        w = min([1.,.5,0.],key=scatter)
        ratios = delay[mask]/rate(d[mask],w)
        pred = ratios[None,:]*rate(dt[choice==e],w)[:,None]
        # Jitter votes to reduce sampling noise and break ties around the mode.
        hist = np.zeros((len(pred),len(jt.START)+1))
        for scale in [.92,.96,1.,1.04,1.08]:
            for delta,sign in [(-100,1),(0,-1)]:
                index = np.searchsorted(jt.START,scale*pred+delta,side="right")
                np.add.at(hist,(np.arange(len(pred))[:,None],index),sign)
        start[choice==e] = jt.START[hist[:,:-1].cumsum(axis=1).argmax(axis=1)]
    return choice,start
