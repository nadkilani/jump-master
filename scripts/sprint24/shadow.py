"""Finite numeric tree inference for anonymous four-job shadow rankings.

No desktop access, action vocabulary, model downloads or pickle loading.
Load and validate a local training artifact once, outside the watch loop.
"""

import json
import math
from dataclasses import dataclass

from .observations import encode

SCHEMA = "jm-useful-slot-1"
WIDTH = {"base": 16, "robust_masked": 29, "relative": 33, "anchored": 35, "secant": 18, "sparse_secant": 18}


def _number(x):
    return type(x) in (int, float) and -1e100 < x < 1e100


def _tree(nodes, width):
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= 255:
        raise ValueError("invalid tree size")
    result = []
    for i, node in enumerate(nodes):
        if isinstance(node, list) and len(node) == 1 and _number(node[0]):
            result.append((-1, node[0], 0, 0))
            continue
        if not isinstance(node, list) or len(node) != 4:
            raise ValueError("invalid node")
        index, threshold, left, right = node
        if not (
            type(index) is int
            and 0 <= index < width
            and _number(threshold)
            and all(type(j) is int and i < j < len(nodes) for j in (left, right))
        ):
            raise ValueError("invalid split")
        result.append(tuple(node))
    return tuple(result)


def _features(prefix, encoder):
    if not prefix:
        raise ValueError("no observations")
    last = -1
    for t, p, busy, warning, retries, noise in prefix[-8:]:
        if not (
            type(t) is int
            and last < t < 2**53
            and type(p) in (int, float)
            and (p == -1 or 0 <= p <= 1)
            and type(busy) is type(warning) is type(noise) is bool
            and type(retries) is int
            and retries >= 0
        ):
            raise ValueError("invalid observation or clock")
        last = t
    row = encode(prefix, encoder)
    if not all(map(math.isfinite, row)):
        raise ValueError("invalid features")
    return row


@dataclass(frozen=True)
class Shadow:
    encoder: str
    bias: float
    trees: tuple

    @classmethod
    def load(cls, payload: bytes):
        if len(payload) > 2**20:
            raise ValueError("oversized model")
        data = json.loads(payload)
        if not isinstance(data, dict) or data.get("schema") != SCHEMA or data.get("encoder") not in tuple(WIDTH):
            raise ValueError("unknown model or encoder")
        trees, bias, encoder = data.get("trees"), data.get("bias"), data["encoder"]
        if not _number(bias) or not isinstance(trees, list) or not 1 <= len(trees) <= 256:
            raise ValueError("invalid model")
        return cls(encoder, bias, tuple(_tree(nodes, WIDTH[encoder]) for nodes in trees))

    def probability(self, prefix):
        """Rank utility in (100, 500] ms. This is never evidence of success."""
        return self._predict(_features(prefix, self.encoder))

    @staticmethod
    def _accumulate(x, trees, value):
        for tree in trees:
            index, v, left, right = tree[0]
            while index >= 0:
                index, v, left, right = tree[left if x[index] <= v else right]
            value += v
        return value

    def _predict(self, x):
        return self._sigmoid(self._accumulate(x, self.trees, self.bias))

    @staticmethod
    def _sigmoid(value):
        try:
            return 1 / (1 + math.exp(-value))
        except OverflowError:
            return 0.0

    def pick(self, prefixes):
        """One hypothetical slot, first index on ties. No dispatch hook."""
        if len(prefixes) != 4:
            raise ValueError("expected four pending jobs")
        return max(range(4), key=lambda i: self.probability(prefixes[i]))


@dataclass(frozen=True)
class FailureRank:
    """Combine two frozen ensembles sharing a single validated feature vector."""

    useful: Shadow
    conditional: Shadow
    schema = "jm-slot-failure-rank-1"

    @classmethod
    def load(cls, payload: bytes):
        if len(payload) > 2**21:
            raise ValueError("oversized ranker")
        data = json.loads(payload)
        if not isinstance(data, dict) or data.get("schema") != cls.schema:
            raise ValueError("unknown ranking schema")
        models = [Shadow.load(json.dumps(data.get(key)).encode()) for key in ("useful", "conditional")]
        if any(model.encoder != "robust_masked" for model in models):
            raise ValueError("ranker requires robust features")
        return cls(*models)

    def score(self, prefix):
        """This is a ranking weight, not a calibrated event probability."""
        x = _features(prefix, self.useful.encoder)
        return self.useful._predict(x) * (1 + 0.5 * self.conditional._predict(x))

    def pick(self, prefixes):
        if len(prefixes) != 4:
            raise ValueError("expected four pending jobs")
        return max(range(4), key=lambda i: self.score(prefixes[i]))
