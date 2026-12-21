"""Check a hand-computed slot predictor without loading the training environment."""

import json
import math
import unittest

from .small import Tiny


def example():
    # Only the progress column contributes. Opposite slopes test rectification.
    center, scale = [0.0] * 29, [1.0] * 29
    center[1], scale[1] = 0.5, 0.05
    hidden = [[0.0] * 30 for _ in range(32)]
    hidden[0][0], hidden[0][2], hidden[-1][2] = 1.0, 1.0, -1.0
    output = [0.0] * 33
    output[0], output[1], output[-1] = -1.0, 0.5, -1.0
    return dict(schema="jm-small-slot-1", center=center, scale=scale, hidden=hidden, output=output)


class TinyTests(unittest.TestCase):
    def test_progress_clipping_missing_readings_and_first_tie(self):
        model = Tiny.load(json.dumps(example()).encode())
        prefixes = [[(0, p, True, False, 0, False)] for p in (-1, 0.6, 1, 0.9)]
        for prefix, logit in zip(prefixes, (-6.0, 0.5, 2.0, 2.0), strict=True):
            self.assertAlmostEqual(model.probability(prefix), 1 / (1 + math.exp(-logit)))
        self.assertEqual(model.pick(prefixes), 2)
        with self.assertRaises(ValueError):
            model.pick(prefixes[:3])
        with self.assertRaises(ValueError):
            model.probability([(0, math.nan, True, False, 0, False)])

    def test_sigmoid_stays_finite_at_extreme_logits(self):
        for bias, probability in ((-1000, 0.0), (1000, 1.0)):
            data = example()
            data["output"][0] = bias
            model = Tiny.load(json.dumps(data).encode())
            self.assertEqual(model.probability([(0, 0.5, True, False, 0, False)]), probability)

    def test_invalid_shapes_scales_and_weights(self):
        for change in (
            lambda d: d.update(schema="old"),
            lambda d: d["center"].pop(),
            lambda d: d["scale"].__setitem__(4, 0.049),
            lambda d: d["hidden"].pop(),
            lambda d: d["hidden"][1].pop(),
            lambda d: d["hidden"][0].__setitem__(2, True),
            lambda d: d["output"].pop(),
            lambda d: d["output"].__setitem__(0, math.inf),
        ):
            data = example()
            change(data)
            with self.assertRaises(ValueError):
                Tiny.load(json.dumps(data).encode())
        with self.assertRaises(ValueError):
            Tiny.load(b" " * (2**16 + 1))
