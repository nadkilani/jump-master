"""Online single-threaded streaming filter for the trial03 event model.

Fits moment (baseline) and marginal-likelihood (trial01) parameters plus the
correlated-missingness temperature offline on separate unlabelled support, then
runs per-tick Bayesian filtering in pure Python with one-shot revocation and
identity-checked scope tokens matching ../event/stream.py.
"""
from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter_ns

from score import ev, np
from stress import contention
import trial01
import trial03


@dataclass(frozen=True)
class Trial03Params:
    """Offline-fitted parameters consumed by Trial03Forecast."""

    prior_a: tuple[float, float, float]
    refresh_a: float
    noise_a: float
    prior_b: tuple[float, float, float]
    refresh_b: float
    noise_b: float
    temperature: float


def fit_trial03_params(support: np.ndarray) -> Trial03Params:
    """Fit baseline + trial01 filter parameters and pool temperature on support only."""
    prior_a, refresh_a, noise_a = ev.estimate(support)
    prior_b, refresh_b, noise_b = trial01.fit(support)
    missing = support < 0
    correlated = float(missing.all(axis=2).mean() - missing.mean(axis=(0, 1)).prod())
    temperature = 1.0 / (1.0 + max(0.0, correlated) * 0.4)
    return Trial03Params(
        prior_a=tuple(float(v) for v in prior_a),
        refresh_a=float(refresh_a),
        noise_a=float(noise_a),
        prior_b=tuple(float(v) for v in prior_b),
        refresh_b=float(refresh_b),
        noise_b=float(noise_b),
        temperature=float(temperature),
    )


def _step_channel(
    post: tuple[float, float, float],
    prior: tuple[float, float, float],
    refresh: float,
    noise: float,
    flags: tuple[int, int, int],
) -> tuple[float, float, float]:
    keep = 1.0 - refresh
    out0 = post[0]
    out1 = post[1]
    out2 = post[2]
    v0, v1, v2 = flags
    if v0 != -1:
        lik = 1.0 - noise if v0 else noise
        w = out0 * lik
        out0 = w / (w + (1.0 - out0) * (1.0 - lik))
    out0 = out0 * keep + prior[0] * refresh

    if v1 != -1:
        lik = 1.0 - noise if v1 else noise
        w = out1 * lik
        out1 = w / (w + (1.0 - out1) * (1.0 - lik))
    out1 = out1 * keep + prior[1] * refresh

    if v2 != -1:
        lik = 1.0 - noise if v2 else noise
        w = out2 * lik
        out2 = w / (w + (1.0 - out2) * (1.0 - lik))
    out2 = out2 * keep + prior[2] * refresh
    return out0, out1, out2


def _outcomes(state: tuple[float, float, float]) -> tuple[float, float, float]:
    conflict, rejected, offline = state
    ok = (1.0 - rejected) * (1.0 - offline) * 0.975
    return ok * (1.0 - conflict), ok * conflict, 1.0 - ok


class Trial03Forecast:
    """One-shot online streaming filter for trial03 with strict scope/clock checks."""

    def __init__(self, token: object, deadline_ms: int, params: Trial03Params) -> None:
        if token is None or type(deadline_ms) is not int or deadline_ms <= 0:
            raise ValueError("Expected a scope token and a positive integer deadline")
        self._token: object | None = token
        self._deadline = deadline_ms
        self._params = params
        self._post_a: tuple[float, float, float] | None = params.prior_a
        self._post_b: tuple[float, float, float] | None = params.prior_b
        self._count = 0
        self._last = -1

    def revoke(self) -> None:
        """Permanently cancel this forecast instance; it cannot resume."""
        self._token = None
        self._post_a = None
        self._post_b = None
        self._count = 0
        self._last = -1

    def update(
        self,
        token: object,
        now_ms: int,
        active: bool,
        flags: tuple[int, int, int],
    ) -> tuple[float, float, float] | None:
        """Consume one synthetic tick. Returns (ready, conflict, error) once at tick 6."""
        if (
            self._token is None
            or token is not self._token
            or active is not True
            or type(now_ms) is not int
            or not self._last < now_ms < self._deadline
            or type(flags) is not tuple
            or len(flags) != 3
            or any(type(v) is not int or v not in (-1, 0, 1) for v in flags)
        ):
            self.revoke()
            return None

        self._last = now_ms
        p = self._params
        assert self._post_a is not None and self._post_b is not None
        self._post_a = _step_channel(self._post_a, p.prior_a, p.refresh_a, p.noise_a, flags)
        self._post_b = _step_channel(self._post_b, p.prior_b, p.refresh_b, p.noise_b, flags)
        self._count += 1
        if self._count < 6:
            return None

        a0, a1, a2 = _outcomes(self._post_a)
        b0, b1, b2 = _outcomes(self._post_b)
        temp = p.temperature
        p0 = ((a0 ** 0.35) * (b0 ** 0.65)) ** temp
        p1 = ((a1 ** 0.35) * (b1 ** 0.65)) ** temp
        p2 = ((a2 ** 0.35) * (b2 ** 0.65)) ** temp
        total = p0 + p1 + p2
        self.revoke()
        return p0 / total, p1 / total, p2 / total


def benchmark() -> dict[str, dict[str, float | int]]:
    """Verify exact offline parity and measure per-tick latency on event & contention."""
    train = ev.generate(ev.TRAIN, 8000, 7110)
    report: dict[str, dict[str, float | int]] = {}
    for label, profiles in (("event", ev.TEST), ("contention", [None])):
        times_ns: list[int] = []
        max_abs_err = 0.0
        total_jobs = 0
        for i, task in enumerate(profiles):
            if task is None:
                x, _ = contention(12000, 291002)
                support = contention(500, 152)[0]
            else:
                x, _, _ = ev.generate([task], 4000, 7430 + i)
                support = ev.generate([task], 500, 8000 + i)[0]
            expected = trial03.event(train[0], train[2], support, x)
            params = fit_trial03_params(support)
            token = object()
            actual = []
            for job in x.tolist():
                f = Trial03Forecast(token, 100, params)
                out = None
                for tick_idx, values in enumerate(job):
                    tick = (int(values[0]), int(values[1]), int(values[2]))
                    t0 = perf_counter_ns()
                    out = f.update(token, tick_idx, True, tick)
                    times_ns.append(perf_counter_ns() - t0)
                    assert (out is None) == (tick_idx < 5)
                assert out is not None
                # One-shot: a 7th tick must return None and remain revoked.
                assert f.update(token, 6, True, (0, 0, 0)) is None and f._token is None
                actual.append(out)
            actual_arr = np.asarray(actual)
            np.testing.assert_allclose(actual_arr, expected, rtol=0, atol=1e-12)
            max_abs_err = max(max_abs_err, float(np.abs(actual_arr - expected).max()))
            total_jobs += len(actual)
        p50, p95, p99 = np.percentile(times_ns, [50, 95, 99]) / 1000.0
        report[label] = {
            "jobs": total_jobs,
            "max_abs_err": max_abs_err,
            "p50_us": round(float(p50), 3),
            "p95_us": round(float(p95), 3),
            "p99_us": round(float(p99), 3),
        }
    return report


if __name__ == "__main__":
    stats = benchmark()
    for name, row in stats.items():
        print(
            f"{name}: {row['jobs']} jobs matched offline trial03 "
            f"(max_err={row['max_abs_err']:.2e}), update us p50/p95/p99 = "
            f"{row['p50_us']} / {row['p95_us']} / {row['p99_us']}"
        )
