"""Frozen prior methods, with separate synthetic support for each profile."""
from score import np, ev, jt, ui, schedule


def event(train,y,support,x):
    return ev.filtered(x,ev.estimate(support))


def browser(train,y,test):
    x = np.array([ui.features(r) for r in train+test],float)
    def fit(z):
        model = ui.make_pipeline(ui.StandardScaler(),ui.LogisticRegression(C=.5))
        return model.fit(z[:len(y)],y).predict_proba(z[len(y):])[:,1]
    return np.where(x[len(y):,4],fit(x[:,5:]),fit(x))>=.5


def timing(prefix):
    return np.full(len(prefix),50.)


def joint(train,support,dt,obs):
    p,_ = jt.predict(train,dt,obs)
    return schedule(p,dt,support)
