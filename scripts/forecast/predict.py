"""Portable shadow inference on anonymous observations. No action or I/O interface."""

import json
import math
from collections.abc import Sequence
from pathlib import Path

Sample = tuple[int, float, bool, bool, int, bool]
EVENTS = ("ready", "failed", "interrupted", "revised", "quiet")
EDGES = (100, 500, 1000, 2000)
SCHEMA = "jm-shadow-1"


def features(prefix: Sequence[Sample]) -> list[float]:
    """Use only a short observed history, without app identity, text or target handles."""
    recent = prefix[-8:]
    now, p, busy, warn, retries, noise = recent[-1]
    known = [(t, v) for t, v, *_ in recent if v >= 0]
    speed = last = 0.0
    if len(known) > 1:
        t, v = known[-1]
        a, b = known[0]
        c, d = known[-2]
        speed = (v - b) * 1000 / (t - a)
        last = (v - d) * 1000 / (t - c)
    eta = (1 - p) / speed if speed > 0 and p >= 0 else 4.0
    return [
        min(now / 2000, 3),
        p,
        float(p < 0),
        float(busy),
        float(warn),
        min(retries, 4),
        float(noise),
        min(eta, 4) / 4,
        max(-2, min(speed, 2)),
        max(-2, min(last, 2)),
        (now - recent[0][0]) / 1000,
        len(known) / 8,
        sum(s[2] for s in recent) / len(recent),
        sum(s[3] for s in recent) / len(recent),
        sum(s[5] for s in recent) / len(recent),
        float(len(known) > 1 and last == 0),
    ]


def rank(probabilities: Sequence[float]) -> tuple[str, float]:
    """Score a single slot usable from 100 through 500 ms. Never warm a revision."""
    return max(((e, probabilities[i * 4 + 1]) for i, e in enumerate(EVENTS[:3])), key=lambda item: item[1])


class Forecast:
    """Load locally trained JSON weights once, off the critical path."""

    def __init__(self, path: Path):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["schema"] != SCHEMA:
            raise ValueError("unknown forecast schema")
        self.layers = data["layers"]
        size = 16
        for weights, biases in self.layers:
            if not biases or len(weights) != len(biases) or any(len(row) != size for row in weights):
                raise ValueError("bad layer")
            size = len(biases)
        if size != 17:
            raise ValueError("bad outcome count")

    def predict(self, prefix: Sequence[Sample]) -> list[float]:
        x = features(prefix)
        for i, (weights, biases) in enumerate(self.layers):
            x = [b + math.sumprod(w, x) for w, b in zip(weights, biases, strict=True)]
            if i + 1 < len(self.layers):
                x = [max(0, v) for v in x]
        peak = max(x)
        exps = [math.exp(v - peak) for v in x]
        total = sum(exps)
        if not math.isfinite(total):
            raise ValueError("invalid scores")
        return [v / total for v in exps]
