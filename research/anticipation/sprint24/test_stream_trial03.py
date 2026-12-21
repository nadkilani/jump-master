"""Safety, revocation, clock, and numerical parity tests for stream_trial03."""
from __future__ import annotations

import unittest

from score import ev, np
from stress import contention
import trial03
from stream_trial03 import Trial03Forecast, fit_trial03_params


class StreamTrial03Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.support = contention(500, 152)[0]
        cls.params = fit_trial03_params(cls.support)
        cls.train = ev.generate(ev.TRAIN, 8000, 7110)

    def test_constructor_rejects_invalid_token_or_deadline(self) -> None:
        with self.assertRaises(ValueError):
            Trial03Forecast(None, 10, self.params)
        with self.assertRaises(ValueError):
            Trial03Forecast(object(), 0, self.params)
        with self.assertRaises(ValueError):
            Trial03Forecast(object(), True, self.params)  # type: ignore[arg-type]

    def test_bad_inputs_permanently_revoke_filter(self) -> None:
        token = object()
        flags = (1, 0, -1)
        bad_calls = [
            (object(), 5, True, flags),        # wrong scope token identity
            (token, 6, True, flags),           # at/past deadline
            (token, 4, True, flags),           # non-monotonic clock (duplicate)
            (token, 3, True, flags),           # backwards clock
            (token, 5, False, flags),          # inactive session
            (token, 5, None, flags),           # non-bool active
            (token, 5, True, (True, 1, 0)),    # bool instead of int flag
            (token, 5, True, (0,)),            # wrong tuple length
            (token, 5, True, (0, 0, 2)),       # out-of-range flag value
            (token, 5, True, [0, 0, 0]),       # list instead of tuple
        ]
        for bad in bad_calls:
            f = Trial03Forecast(token, 6, self.params)
            for i in range(5):
                self.assertIsNone(f.update(token, i, True, flags))
            self.assertIsNone(f.update(*bad))  # type: ignore[arg-type]
            self.assertIsNone(f._post_a)
            self.assertIsNone(f._post_b)
            # Revoked filter cannot resume even on a subsequent valid call.
            self.assertIsNone(f.update(token, 5, True, flags))
            self.assertIsNone(f._token)

    def test_explicit_revoke_blocks_output(self) -> None:
        token = object()
        f = Trial03Forecast(token, 100, self.params)
        for i in range(5):
            self.assertIsNone(f.update(token, i, True, (0, 0, 0)))
        f.revoke()
        self.assertIsNone(f.update(token, 5, True, (0, 0, 0)))

    def test_exact_parity_with_offline_trial03_on_contention_sample(self) -> None:
        x, _ = contention(200, 291002)
        expected = trial03.event(self.train[0], self.train[2], self.support, x)
        token = object()
        actual = []
        for job in x.tolist():
            f = Trial03Forecast(token, 100, self.params)
            out = None
            for i, vals in enumerate(job):
                out = f.update(token, i, True, (int(vals[0]), int(vals[1]), int(vals[2])))
                if i < 5:
                    self.assertIsNone(out)
            self.assertIsNotNone(out)
            # One-shot: cannot emit a second forecast.
            self.assertIsNone(f.update(token, 6, True, (0, 0, 0)))
            actual.append(out)
        np.testing.assert_allclose(np.asarray(actual), expected, rtol=0, atol=1e-12)


if __name__ == "__main__":
    unittest.main()
