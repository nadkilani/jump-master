"""Read-only, one-frame lookahead. The caller owns capture scope and dispatch."""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from hog import Compact
from locate import Grounder, propose, ranked
from glyphs import LABELS

HERE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Scope:
    request: int
    generation: int
    window: str
    allowed: bool = True


def choose(top, cut):
    if not top:
        return None
    s, u, v = top[0]
    alt = max((s2 for s2, a, b in top[1:] if (a - u) ** 2 + (b - v) ** 2 > 20**2), default=0.0)
    s, alt = round(s, 6), round(alt, 6)
    return (u, v) if s >= cut[0] and s - alt >= cut[1] else None


class Specialist:
    """One owner at a time. Invalidate on stop, lost scope, interruption or missing continuity."""

    def __init__(self, name, config=None):
        if name not in ("compact", "cnn"):
            raise ValueError("unknown specialist")
        config = config or json.loads((HERE / "cutoffs.json").read_text())
        path = HERE / ("icons.npz" if name == "cnn" else "compact.npz")
        key = "weights" if name == "cnn" else "compact"
        if hashlib.sha256(path.read_bytes()).hexdigest() != config["weights"][key]:
            raise ValueError("model hash mismatch")
        self.model = Grounder(path) if name == "cnn" else Compact(path)
        self.cut = config["cutoffs"][name]
        self.invalidate()
        self.calls = 0
        self.hits = 0

    def invalidate(self):
        self._key = None
        self._positions = {}

    def prepare(self, jpeg, scope):
        self.invalidate()
        if not scope.allowed or not scope.window:
            return
        digest = hashlib.sha256(jpeg).digest()
        centers, crops = propose(jpeg)
        scores = ranked(centers, self.model.score(crops))
        self.calls += 1
        self._positions = {label: choose(top, self.cut) for label, top in scores.items()}
        self._key = (scope, digest)

    def lookup(self, label, jpeg, scope):
        if not scope.allowed or not scope.window or label not in LABELS:
            self.invalidate()
            return None
        if self._key == (scope, hashlib.sha256(jpeg).digest()):
            self.hits += 1
        else:
            self.prepare(jpeg, scope)
        return self._positions.get(label)
