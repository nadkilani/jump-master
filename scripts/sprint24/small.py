"""Standard-library inference for a single hidden layer of 32 units.

A score ranks anonymous prefixes only. It cannot verify an outcome.
"""

import json
import math
from dataclasses import dataclass

from .blend import _vector
from .shadow import WIDTH, _features

SCHEMA = "jm-small-slot-1"
ENCODER = "robust_masked"
INPUTS = WIDTH[ENCODER]
HIDDEN = 32


def _unit(row, width):
    values = _vector(row, width + 1)
    return values[0], values[1:]


@dataclass(frozen=True)
class Tiny:
    center: tuple
    scale: tuple
    hidden: tuple
    output: tuple

    @classmethod
    def load(cls, payload: bytes):
        if len(payload) > 2**16:
            raise ValueError("oversized slot model")
        data = json.loads(payload)
        if not isinstance(data, dict) or data.get("schema") != SCHEMA:
            raise ValueError("unknown slot model")
        center = _vector(data.get("center"), INPUTS)
        scale = _vector(data.get("scale"), INPUTS)
        if min(scale) < 0.05:
            raise ValueError("invalid training scale")
        rows = data.get("hidden")
        if not isinstance(rows, list) or len(rows) != HIDDEN:
            raise ValueError("invalid hidden width")
        hidden = tuple(_unit(row, INPUTS) for row in rows)
        return cls(center, scale, hidden, _unit(data.get("output"), HIDDEN))

    def probability(self, prefix) -> float:
        x = _features(prefix, ENCODER)
        z = [max(-5.0, min(5.0, (v - c) / s)) for v, c, s in zip(x, self.center, self.scale, strict=True)]
        h = [max(0.0, b + math.sumprod(w, z)) for b, w in self.hidden]
        bias, weights = self.output
        logit = bias + math.sumprod(weights, h)
        tail = math.exp(-abs(logit))
        return (tail if logit < 0 else 1) / (1 + tail)

    def pick(self, prefixes) -> int:
        if len(prefixes) != 4:
            raise ValueError("expected four pending jobs")
        return max(range(4), key=lambda i: self.probability(prefixes[i]))
