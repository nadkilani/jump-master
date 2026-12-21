"""Offline, single-threaded reference for the synthetic six-tick task.

There is no desktop connection or action interface. Scope tokens must come from
a trusted caller and be compared by identity. A revoked instance cannot resume.
"""
import json
from pathlib import Path


class Forecast:
    def __init__(self, token, deadline_ms, params):
        if token is None or type(deadline_ms) is not int or deadline_ms <= 0:
            raise ValueError("Expected a scope token and a positive deadline")
        self._token = token
        self._deadline = deadline_ms
        self._prior, self._refresh, self._noise = params
        self._post = tuple(self._prior)
        self._count = 0
        self._last = -1

    def revoke(self):
        self._token = self._post = None
        self._count = 0
        self._last = -1

    def update(self, token, now_ms, active, flags):
        """Supply three synthetic flags. Return (ready, conflict, error) once."""
        if (self._token is None or token is not self._token or active is not True
                or type(now_ms) is not int or not self._last < now_ms < self._deadline
                or type(flags) is not tuple or len(flags) != 3
                or any(type(v) is not int or v not in (-1, 0, 1) for v in flags)):
            self.revoke()
            return None
        self._last = now_ms
        state = []
        for p, base, v in zip(self._post, self._prior, flags):
            if v != -1:
                likelihood = 1 - self._noise if v else self._noise
                weight = p * likelihood
                p = weight / (weight + (1 - p) * (1 - likelihood))
            state.append(p * (1 - self._refresh) + base * self._refresh)
        self._post = tuple(state)
        self._count += 1
        if self._count < 6:
            return None
        conflict, rejected, offline = state
        ok = (1 - rejected) * (1 - offline) * .975
        self.revoke()
        return ok * (1 - conflict), ok * conflict, 1 - ok


def parameters():
    return json.loads(Path(__file__).with_name("params.json").read_text())
