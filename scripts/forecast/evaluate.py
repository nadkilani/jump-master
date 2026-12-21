"""Score one prediction per job and one speculative slot per four concurrent jobs."""

import numpy as np


def calibration(confidence, correct):
    bins = np.minimum(9, (confidence * 10).astype(int))
    return np.abs(np.bincount(bins, weights=confidence - correct)).sum() / len(bins)


def picks(p):
    # From four jobs choose one branch whose preparation would finish before expiry.
    return p[:, [1, 5, 9]].reshape(-1, 12).argmax(axis=1)


def hits(y, choice):
    row = np.arange(len(choice)) * 4 + choice // 3
    return y[row] == 4 * (choice % 3) + 1


def report(name, models, data, scores):
    """Approximate normal intervals for synthetic groups. Browser groups share load."""

    def half_width(delta):
        if name == "downloads":
            return float("nan")
        return 1.96 * delta.std(ddof=1) / np.sqrt(len(delta))

    x, y, delay = data
    if len(y) < 8 or len(y) % 4:
        raise ValueError("need complete groups of four (minimum two groups)")
    truth = y // 4
    active = delay <= 2000
    print(name, "event counts", np.bincount(truth))
    print("model event joint time(active) NLL ECE FP FN hit delta-v-table 95%half")
    probabilities = dict(scores(x, models))
    table = hits(y, picks(probabilities["table"]))
    direct = np.column_stack([m.predict_proba(x)[:, 1] for m in models["direct"]])
    boosted = hits(y, direct.reshape(-1, 12).argmax(axis=1))
    print("direct boosted hit", boosted.mean())
    oracle = np.isin(y, [1, 5, 9]).reshape(-1, 4).any(axis=1)
    eta = x[:, 7] * 4000
    distance = np.abs(eta - 50)  # assume a further 250 ms to commit
    distance[x[:, 1] == 1] = 0
    rule = hits(y, distance.reshape(-1, 4).argmin(axis=1) * 3)
    print("ready heuristic / oracle", rule.mean(), oracle.mean())
    for key, p in probabilities.items():
        cubes = p[:, :16].reshape(-1, 4, 4)
        event = np.column_stack((cubes.sum(axis=2), p[:, 16]))
        pred = event.argmax(axis=1)
        timing = cubes.sum(axis=1).argmax(axis=1)
        correct = pred == truth
        nll = -np.log(np.maximum(p[np.arange(len(y)), y], 1e-15)).mean()
        fp = ((pred == 0) & (truth != 0)).sum()
        fn = ((pred != 0) & (truth == 0)).sum()
        hit = hits(y, picks(p))
        diff = hit.astype(float) - table
        metrics = [
            correct.mean(),
            (p.argmax(axis=1) == y).mean(),
            (timing[active] == y[active] % 4).mean(),
            nll,
            calibration(event.max(axis=1), correct),
            fp,
            fn,
            hit.mean(),
            diff.mean(),
            half_width(diff),
        ]
        print(key, *(round(v, 5) for v in metrics))
        if key == "net":
            for baseline, other in [
                ("direct", boosted),
                ("linear", hits(y, picks(probabilities["linear"]))),
                ("rule", rule),
            ]:
                paired = hit.astype(float) - other
                print("net delta / half width vs", baseline, paired.mean(), half_width(paired))
            for limit in (1, 2, 3):
                # A window extension changes the optimal ranking too.
                mass = cubes[:, :3, 1 : limit + 1].sum(axis=2)
                choice = mass.reshape(-1, 12).argmax(axis=1)
                selected = y[np.arange(len(choice)) * 4 + choice // 3]
                useful = (selected // 4 == choice % 3) & (selected % 4 > 0) & (selected % 4 <= limit)
                print("usable through bin", limit, useful.mean())
            confidence = p[:, [1, 5, 9]].reshape(-1, 12).max(axis=1)
            print("slot ECE", calibration(confidence, hit), "mean predicted", confidence.mean())
            for minimum in (0.25, 0.5):
                chosen = confidence >= minimum
                print("threshold, spent, useful", minimum, chosen.sum(), (chosen & hit).sum())
            print("truth rows / predicted columns")
            print(np.bincount(truth * 5 + pred, minlength=25).reshape(5, 5))
