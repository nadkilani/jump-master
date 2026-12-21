"""Explore transferable state estimation, rate shrinkage and split UI cues."""
from score import np, ev, jt, ui, schedule
from scipy.optimize import minimize
import baseline


def fit(support):
    # Marginalize hidden binary state during fitting, sharing read noise
    # and transition rate across channels. Missing entries integrate out.
    def loss(theta):
        prior,refresh,noise = theta[:3],theta[3],theta[4]
        pos = np.broadcast_to(prior,(len(support),3))
        cost = 0.
        for flags in support.transpose(1,0,2):
            likelihood = np.where(flags==1,1-noise,noise)
            weight = pos*likelihood
            evidence = weight+(1-pos)*(1-likelihood)
            cost -= np.where(flags<0,0,np.log(evidence)).sum()
            pos = np.where(flags<0,pos,weight/evidence)*(1-refresh)+prior*refresh
        return cost
    prior,refresh,noise = ev.estimate(support)
    result = minimize(loss,[*prior,refresh,noise],method="L-BFGS-B",
                      bounds=[(.005,.995)]*3+[(.001,.99),(.005,.45)])
    if not result.success:
        return prior,refresh,noise
    return result.x[:3],result.x[3],result.x[4]


def event(train,y,support,x):
    return ev.filtered(x,fit(support))


def timing(prefix):
    # A trend should affect the extrapolation more when successive changes agree.
    diff = np.diff(prefix,axis=1)
    slope = np.median(diff,axis=1)
    agreement = abs(np.sign(diff).mean(axis=1))
    recent = prefix[:,-3:].mean(axis=1)
    adjusted = recent + agreement * np.clip(slope*3,-recent*.6,recent)
    return np.maximum(50,6*adjusted-50)


def browser(train,y,test):
    # Preserve positive semantic cues even if toggle flags disagree.
    rule = np.array([any(np.array(ui.features(r))[[0,2,3]]) for r in test])
    return baseline.browser(train,y,test) | rule


def joint(train,support,dt,obs):
    p,_ = jt.predict(train,dt,obs)
    # Use an averaged clock for the support pool and query. The prefix sample
    # spans the same stages, so a nonconstant profile can still match.
    def clock(d):
        return np.broadcast_to(d.mean(axis=1,keepdims=True),d.shape)
    return schedule(p,clock(dt),(clock(support[0]),*support[1:]))
