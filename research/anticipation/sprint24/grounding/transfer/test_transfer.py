"""Test privacy and safety behavior using synthetic JPEG buffers."""

import unittest
from unittest.mock import patch
import cv2
import numpy as np
from incremental import Incremental
from specialist import accepted


def sample(cx=42):
    pixels = np.full((96, 140), 255, dtype=np.uint8)
    cv2.line(pixels, (cx - 9, 47), (cx + 9, 47), 0, 2)
    cv2.line(pixels, (cx, 38), (cx, 56), 0, 2)
    return cv2.imencode(".jpg", pixels, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()


class TestStream(unittest.TestCase):
    def test_fresh_location(self):
        model = Incremental()
        old = model.prepare(sample(), "draft", bool)
        new = model.prepare(sample(98), "draft", bool)
        self.assertTrue(model.reused)
        self.assertIn("add", old)
        self.assertEqual(new["add"][0] - old["add"][0], 56)
        model.prepare(sample(98), "different", bool)
        self.assertEqual(model.reused, 0)

    def test_no_authority(self):
        model = Incremental()
        with patch("specialist.propose", side_effect=AssertionError):
            self.assertEqual(model.prepare(sample(), None, bool), {})
            self.assertEqual(model.prepare(sample(), "draft", lambda _: False), {})
        flags = iter((True, False))
        self.assertEqual(model.prepare(sample(), "draft", lambda _: next(flags)), {})
        self.assertFalse(model.previous)
        self.assertIsNone(model.scope)

    def test_ambiguity(self):
        model = Incremental()
        self.assertFalse(accepted((1.0, 0.5, 0.0, 10, 15), model.cutoffs))
        self.assertFalse(accepted((1.0, 0.0, 0.5, 10, 15), model.cutoffs))
        self.assertFalse(accepted(None, model.cutoffs))


if __name__ == "__main__":
    unittest.main()
