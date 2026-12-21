"""Shrink overconfident estimates and smooth only concentrated clocks."""
from score import np, ev, jt, ui
import baseline
import trial01
import trial02
from trial01 import timing


def event(train,y,support,x):
    a = baseline.event(train,y,support,x)
    b = trial01.event(train,y,support,x)
    # Geometric opinion pool with a mild temperature for correlated missingness.
    missing = support < 0
    correlated = missing.all(axis=2).mean() - missing.mean(axis=(0,1)).prod()
    p = (a**.35 * b**.65)**(1/(1+max(0,correlated)*.4))
    return p/p.sum(axis=1,keepdims=True)


def browser(train,y,test):
    # A declared toggle weakens the evidence for a dropdown but should not
    # suppress a positively identified dialog. Use the rule for named toggles.
    p = baseline.browser(train,y,test)
    for i,row in enumerate(test):
        popup,toggle,dialog,menu,missing = ui.features(row)[:5]
        if toggle and not missing:
            p[i] = popup or dialog or menu
    return p


def joint(train,support,dt,obs):
    # Dispersion of full-prefix clock ratios on the support pool diagnoses
    # gradual or delayed completion. Retain original schedule for diffuse outcomes.
    choice,start = trial02.joint(train,support,dt,obs)
    d,_,event,delay = support
    for e in range(3):
        mask = event==e
        if mask.sum()<4:
            continue
        ratio = delay[mask]/d[mask].mean(axis=1)
        if np.std(np.log(ratio))>.30:
            sub = choice==e
            if sub.any():
                p = np.eye(3)[choice[sub]]
                start[sub] = baseline.schedule(p,dt[sub],support)[1]
    return choice,start
