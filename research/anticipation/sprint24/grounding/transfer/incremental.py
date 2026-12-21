"""Single-owner descriptor reuse for authorized synthetic frame streams only."""

import hashlib
import json
from pathlib import Path

import numpy as np

from specialist import Atlas, accepted, encode

HERE = Path(__file__).resolve().parent


class Incremental(Atlas):
    def __init__(self):
        config = json.loads((HERE / "settings.json").read_text())
        weights = HERE / "vectors.npz"
        if hashlib.sha256(weights.read_bytes()).hexdigest() != config["sha256"]:
            raise ValueError("wrong weights")
        super().__init__(weights)
        self.cutoffs = config["cutoffs"]
        self.invalidate()

    def invalidate(self):
        self.previous = {}
        self.scope = None
        self.reused = self.total = 0

    def describe(self, masks):
        # Exact shape and bytes of local contrast, not an approximate hash or
        # editable location. Coordinates and competitors are always regenerated.
        keys = [(mask.shape, hashlib.sha256(mask).digest()) for mask in masks]
        fresh = {key: m for key, m in zip(keys, masks) if key not in self.previous}
        memory = {k: self.previous[k] for k in keys if k in self.previous}
        self.total = len(keys)
        self.reused = sum(k in memory for k in keys)
        if fresh:
            descriptors = encode(list(fresh.values()))
            memory.update({key: v.copy() for key, v in zip(fresh, descriptors)})
        self.previous = memory
        return np.stack([memory[k] for k in keys])

    def prepare(self, jpeg, scope, authorized):
        """authorized(scope) must consult current external privacy and ownership state."""
        if scope != self.scope:
            self.invalidate()
        try:
            if scope is None or not authorized(scope):
                self.invalidate()
                return {}
            self.scope = scope
            self.reused = self.total = 0
            _, pred = self.score(jpeg)
            if not self.total or not authorized(scope) or self.scope != scope:
                self.invalidate()
                return {}
            return {k: p[-2:] for k, p in pred.items() if accepted(p, self.cutoffs)}
        except Exception:
            self.invalidate()
            raise
