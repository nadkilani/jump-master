"""Separate outcome estimation from application-specific timing calibration."""
from forecast import TRAIN, TEST, START, features, np, predict, simulate


def schedule(prob, prefix, support, specific=True):
    dt, obs, event, delay = support
    _, rate = features(dt, obs)
    choice = prob.argmax(axis=1)
    # Reuse dimensionless observed delays. No held-out labels or timings.
    time = (delay/rate)[None,:]*prefix[:, -3:].mean(axis=1)[:, None]
    match = choice[:, None] == event[None, :]
    if not specific:
        match[:] = True
    match[~match.any(axis=1)] = True
    votes = np.zeros((len(prefix), len(START)+1), int)
    for delta, sign in [(-100, 1), (0, -1)]:
        pos = np.searchsorted(START, time+delta, side="right")
        np.add.at(votes,(np.arange(len(prefix))[:,None], pos), sign*match)
    return choice, START[votes[:, :-1].cumsum(axis=1).argmax(axis=1)]


def success(model, y, delay):
    e, t = model
    return ((e == y) & (t <= delay) & (delay < t+100)).mean()*100


def main():
    train = tuple(np.concatenate(z) for z in zip(*[
        simulate(task, 8000, i+422) for i, task in enumerate(TRAIN)]))
    print("Joint accuracy (%), separate evaluation seeds. Mean and SD over support draws.")
    for i, task in enumerate(TEST):
        dt, obs, y, delay = simulate(task, 2000, i+2929)
        p, models = predict(train, dt, obs)
        print(task, {name:round(float(success(model,y,delay)),2)
                     for name,model in models.items()})
        for size in [16, 128]:
            runs = []
            for k in range(12):
                support = simulate(task, size, 5000+200*i+size+k)
                runs.append([success(schedule(p,dt,support,s),y,delay) for s in [False, True]])
            print(f" n={size:3} pooled / by predicted outcome",
                  np.round(np.mean(runs,0),2), "+/-", np.round(np.std(runs,0),2))


if __name__ == "__main__":
    main()
