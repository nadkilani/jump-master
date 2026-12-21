"""Verify the frozen shadow mean against sklearn, including missing data and clipping."""

import json
import math
import unittest

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits

from .blend import Blend, pack
from .observations import encode
from .temporal import inputs, primary, train_net


class BlendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = np.random.default_rng(66)
        x = rng.normal(size=(640, 101))
        y = rng.random((640, 5)) < 0.3
        center = rng.normal(size=101)
        scale = rng.uniform(0.05, 2, size=101)
        with threadpool_limits(limits=1):
            tree = HistGradientBoostingClassifier(max_iter=4, random_state=42).fit(x[:, :29], y[:, 0])
            net, _ = train_net(x[:512], y[:512], x[512:], y[512:, 0], seed=7, epochs=2)
        cls.models = (None, None, tree, None, None, net, center, scale)
        cls.payload = pack(cls.models)

    def test_primary_output_only_matches_reference(self):
        prefixes = [
            [(0, -1, False, True, 0, False)],
            [(100 * i, i / 12, True, False, 0, False) for i in range(12)],
            [(0, 0.9, True, False, 0, False), (4000, 0.1, False, True, 1, True)],
            [(100, 1.0, True, False, 1, True), (200, -1, False, True, 2, False)],
        ]
        _, _, tree, _, _, net, center, scale = self.models
        x = np.array([encode(p, "robust_masked") for p in prefixes])
        z = np.clip((inputs(prefixes, x) - center) / scale, -5, 5)
        with threadpool_limits(limits=1):
            reference = (tree.predict_proba(x)[:, 1] + primary(net, z)) / 2
        model = Blend.load(self.payload)
        self.assertEqual(len(model.layers[-1]), 1)
        np.testing.assert_allclose([model.probability(p) for p in prefixes], reference, atol=1e-12, rtol=0)
        self.assertEqual(model.pick(prefixes), reference.argmax())
        self.assertEqual(model.pick([prefixes[0]] * 4), 0)
        with self.assertRaises(ValueError):
            model.pick(prefixes[:3])
        with self.assertRaises(ValueError):
            model.probability([(1, math.nan, True, False, 0, False)])

    def test_bad_dimensions_numbers_and_wrong_encoder(self):
        for change in (
            lambda d: d.update(schema="old"),
            lambda d: d["tree"].update(encoder="anchored"),
            lambda d: d["center"].pop(),
            lambda d: d["scale"].__setitem__(0, 0),
            lambda d: d["scale"].__setitem__(1, math.inf),
            lambda d: d["layers"].pop(),
            lambda d: d["layers"][0][0].pop(),
            lambda d: d["layers"][1][2].__setitem__(0, True),
            lambda d: d["layers"][2].append(d["layers"][2][0]),
            lambda d: d["layers"][2][0].__setitem__(1, math.nan),
        ):
            data = json.loads(self.payload)
            change(data)
            with self.assertRaises(ValueError):
                Blend.load(json.dumps(data).encode())
        with self.assertRaises(ValueError):
            Blend.load(b" " * (2**21 + 1))
