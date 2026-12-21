"""Learn asymmetric state transitions and outage-dependent observation dropout."""

from score import np, contention
from scipy.optimize import minimize
import trial01
import trial03
from trial03 import browser, joint, timing


def forward(theta, x):
    """Log evidence and next-state posterior. Risk states need not be stationary."""
    initial, turn_on, clear = theta[:3], theta[3:6], theta[6:9]
    noise, drop_ok, drop_bad = theta[9:]
    probability = np.broadcast_to(initial, (len(x), 3))
    loss = 0.
    for flags in x.transpose(1, 0, 2):
        positive = np.where(flags == 1, 1-noise, noise)
        high = np.where(flags == -1, 1., positive)
        low = np.where(flags == -1, 1., 1-positive)
        # Synchronized read failure is evidence about the connection only.
        high[:, 2] *= np.where(flags[:, 2] == -1, drop_bad, 1-drop_bad)
        low[:, 2] *= np.where(flags[:, 2] == -1, drop_ok, 1-drop_ok)
        evidence = probability*high + (1-probability)*low
        loss -= np.log(evidence).sum()
        posterior = probability*high/evidence
        probability = posterior*(1-clear) + (1-posterior)*turn_on
    return loss, probability


def fit(support):
    prior, refresh, noise = trial01.fit(support)
    dropout = (support[:, :, 2] < 0).mean()
    start = np.r_[prior, prior*refresh, (1-prior)*refresh, noise, dropout, .5]

    def objective(theta):
        # Weak shrinkage against degenerate emission and transition probabilities.
        return forward(theta, support)[0] - .25*np.log(theta*(1-theta)).sum()

    result = minimize(objective, start, method="L-BFGS-B",
                      bounds=[(.001, .999)]*9 + [(.005, .4)] + [(.01, .99)]*2)
    if not result.success:
        raise RuntimeError(result.message)
    return result.x


def event(train, y, support, x):
    for batch in (support, x):
        if (batch.ndim != 3 or batch.shape[1:] != (6, 3)
                or batch.dtype.kind != "i" or not np.isin(batch, [-1, 0, 1]).all()):
            raise ValueError("Expected six signed ternary observations per channel")
    # Use stationary filtering unless missingness is predominantly synchronized.
    missing = support < 0
    if not missing.any() or missing.all(axis=2).mean() < .8*missing.mean():
        return trial01.event(train, y, support, x)
    p = trial03.event(train, y, support, x)
    _, risk = forward(fit(support), x)
    accepted = (1-risk[:, 1])*(1-risk[:, 2])*.975
    q = np.column_stack([accepted*(1-risk[:, 0]), accepted*risk[:, 0], 1-accepted])
    return .5*(p + q)


if __name__ == "__main__":
    support = contention(500, 39451)[0]
    x = contention(50, 9292)[0]
    copy = x.copy()
    p = event(None, None, support, x)
    np.testing.assert_allclose(p.sum(axis=1), 1.)
    np.testing.assert_array_equal(copy, x)
    np.testing.assert_allclose(event(None, None, support, x[::-2]), p[::-2])
    for invalid in (x[:, :5], x.astype(bool), x + 4):
        try:
            event(None, None, support, invalid)
        except ValueError:
            continue
        raise AssertionError("Invalid observations accepted")
    print("Passed probability, input immutability, batch isolation and schema checks")
