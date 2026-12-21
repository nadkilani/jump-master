"""Standard-library shadow inference for the temporal and randomized tree mean.

Only the training-side packer imports the scientific stack. The data-only
artifact omits the auxiliary outputs. A score cannot verify an outcome.
"""

import json
import math
from dataclasses import dataclass

from .observations import temporal
from .shadow import Shadow, _features, _number

SCHEMA = "jm-temporal-blend-1"
WIDTHS = (29 + 8 * 9, 64, 24, 1)


def pack(models) -> bytes:
    """Export the fitted tuple from temporal.train, retaining only the first head."""
    from .distill import ROBUST, export

    _, _, tree, _, _, net, center, scale = models
    if net.activation != "relu" or net.out_activation_ != "logistic" or net.n_outputs_ != 5:
        raise ValueError("expected the auxiliary temporal network")
    layers = []
    for i, (weights, biases) in enumerate(zip(net.coefs_, net.intercepts_, strict=True)):
        if i == 2:
            weights, biases = weights[:, :1], biases[:1]
        layers.append([[float(b), *w.tolist()] for b, w in zip(biases, weights.T, strict=True)])
    data = dict(
        schema=SCHEMA,
        tree=json.loads(export(tree, ROBUST)),
        center=center.tolist(),
        scale=scale.tolist(),
        layers=layers,
    )
    payload = json.dumps(data, allow_nan=False, separators=(",", ":")).encode()
    Blend.load(payload)
    return payload


def _vector(values, size):
    if not isinstance(values, list) or len(values) != size or not all(map(_number, values)):
        raise ValueError("invalid temporal parameters")
    return tuple(values)


@dataclass(frozen=True)
class Blend:
    tree: Shadow
    center: tuple
    scale: tuple
    layers: tuple

    @classmethod
    def load(cls, payload: bytes):
        if len(payload) > 2**21:
            raise ValueError("oversized blend")
        data = json.loads(payload)
        if not isinstance(data, dict) or data.get("schema") != SCHEMA:
            raise ValueError("unknown blend")
        tree = Shadow.load(json.dumps(data.get("tree")).encode())
        if tree.encoder != "robust_masked":
            raise ValueError("expected the 29-feature tree")
        center = _vector(data.get("center"), WIDTHS[0])
        scale = _vector(data.get("scale"), WIDTHS[0])
        if min(scale) < 0.05:
            raise ValueError("invalid training scale")
        raw = data.get("layers")
        if not isinstance(raw, list) or len(raw) != len(WIDTHS) - 1:
            raise ValueError("invalid network depth")
        layers = []
        for i, layer in enumerate(raw):
            if not isinstance(layer, list) or len(layer) != WIDTHS[i + 1]:
                raise ValueError("invalid layer width")
            rows = [_vector(row, WIDTHS[i] + 1) for row in layer]
            layers.append(tuple((row[0], row[1:]) for row in rows))
        return cls(tree, center, scale, tuple(layers))

    def probability(self, prefix) -> float:
        """Estimate slot utility from one observed prefix. No dispatch or threshold."""
        x = _features(prefix, self.tree.encoder)
        return self.combine(prefix, x, self.tree._predict(x))

    def combine(self, prefix, x, tree_score):
        """Reuse the first stage when evaluating a subset of neural predictions."""
        z = [
            max(-5.0, min(5.0, (v - c) / s))
            for v, c, s in zip(x + temporal(prefix), self.center, self.scale, strict=True)
        ]
        first, second, output = self.layers
        for layer in (first, second):
            z = [max(0.0, b + math.sumprod(w, z)) for b, w in layer]
        bias, weights = output[0]
        logit = bias + math.sumprod(weights, z)
        tail = math.exp(-abs(logit))
        neural = (tail if logit < 0 else 1) / (1 + tail)
        return (tree_score + neural) / 2

    def pick(self, prefixes) -> int:
        if len(prefixes) != 4:
            raise ValueError("expected four pending jobs")
        return max(range(4), key=lambda i: self.probability(prefixes[i]))
