"""New development stress. Is a missing snapshot really evidence of an outage?"""
from score import np, ev
import trial03
import trial05


def simulate(n,seed,drop):
    rng=np.random.default_rng(seed)
    state=rng.random((n,3)) < [.16,.08,.14]
    history=[]
    for _ in range(6):
        noisy=state ^ (rng.random(state.shape)<.06)
        # Same outcomes across interventions. Only visibility changes.
        absent=rng.random(n)<np.where(state[:,2],drop[1],drop[0])
        history.append(np.where(absent[:,None],-1,noisy))
        state=np.where(state,rng.random(state.shape)>[.03,.12,.30],
                       rng.random(state.shape)<[.06,.04,.08])
    error=state[:,1:].any(axis=1)|(rng.random(n)<.025)
    return np.stack(history,axis=1),np.where(error,2,state[:,0].astype(int))


def main():
    for label,drop in [('outage_hidden',(.18,.72)),('independent',(.29,.29)),
                       ('outage_visible',(.35,.05))]:
        support,_=simulate(500,83315,drop)
        x,y=simulate(6000,38131,drop)
        for model in (trial03,trial05):
            p=model.event(None,None,support,x)
            audit=ev.score(p,y)
            print(label,model.__name__,int(sum(p.argmax(1)==y)),audit['balanced_accuracy'],
                  audit['log_loss'],audit['ece'])


if __name__=='__main__':
    main()
