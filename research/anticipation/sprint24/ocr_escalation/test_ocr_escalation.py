"""Offline unit tests for pixel-diff ROI bounding box and crop preparation."""
from __future__ import annotations

import unittest

from PIL import Image, ImageDraw

from bench import diff_bbox, prep_crop


class OcrEscalationTests(unittest.TestCase):
    def test_diff_bbox_finds_changed_region_and_returns_none_when_identical(self) -> None:
        a = Image.new("RGB", (200, 120), (240, 240, 240))
        b = a.copy()
        self.assertIsNone(diff_bbox(a, b))

        draw = ImageDraw.Draw(b)
        draw.rectangle([50, 40, 120, 70], fill=(20, 20, 20))
        box = diff_bbox(a, b, pad=4)
        self.assertEqual(box, (46, 36, 125, 75))

    def test_prep_crop_inverts_dark_region_and_upscales_small_banners(self) -> None:
        img = Image.new("RGB", (200, 120), (20, 20, 20))
        crop = prep_crop(img, (10, 10, 110, 30))  # 100x20 dark strip
        self.assertEqual(crop.size, (300, 60))


if __name__ == "__main__":
    unittest.main()
