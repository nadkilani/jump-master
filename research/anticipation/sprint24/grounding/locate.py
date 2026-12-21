"""Pixel-only icon grounding. The outputs are proposals, never actions."""

import cv2
import numpy as np


from glyphs import LABELS

cv2.setNumThreads(1)


def normalize(gray):
    # Discard the outer four pixels to reduce sensitivity to button frames.
    x = gray[:, 4:-4, 4:-4].astype(np.float32)
    center = np.median(x, axis=(1, 2), keepdims=True)
    contrast = np.abs(x - center)
    peak = np.maximum(contrast.max((1, 2), keepdims=True), 60.0)
    return (contrast / peak)[:, None]


def propose(jpeg):
    gray = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_GRAYSCALE)
    if gray is None or min(gray.shape) < 40:
        raise ValueError("invalid screenshot")
    gradient = cv2.morphologyEx(gray, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    centers = []
    for cutoff, size in ((48, 7), (95, 5), (72, 1)):
        mask = cv2.morphologyEx((gradient > cutoff).astype("uint8"), cv2.MORPH_CLOSE, np.ones((size, size), np.uint8))
        for x, y, w, h, _ in cv2.connectedComponentsWithStats(mask)[2][1:]:
            if not (10 <= w <= 34 and 4 <= h <= 34 and w * h >= 75):
                continue
            cx, cy = int(x + w // 2), int(y + h // 2)
            if any((cx - a) ** 2 + (cy - b) ** 2 < 10 for a, b in centers):
                continue
            centers.append((cx, cy))
            if len(centers) > 384:
                return [], None
    if not centers:
        return [], None
    pad = cv2.copyMakeBorder(gray, 20, 20, 20, 20, cv2.BORDER_REPLICATE)
    return centers, normalize(np.stack([pad[y : y + 40, x : x + 40] for x, y in centers]))


def ranked(centers, scores):
    # A candidate can win only its best category, never a runner-up label.
    predictions = {label: [] for label in LABELS}
    for (x, y), row in zip(centers, scores):
        best = int(row.argmax())
        if best < len(LABELS):
            predictions[LABELS[best]].append((float(row[best]), x, y))
    return {k: sorted(v, reverse=True) for k, v in predictions.items()}


class Grounder:
    def __init__(self, weights):
        import torch
        from model import load

        self.model = load(weights)
        torch.set_num_threads(1)

    def score(self, x):
        if x is None:
            return []
        import torch

        with torch.inference_mode():
            return self.model(torch.from_numpy(x)).softmax(dim=1).numpy()

    def prepare(self, jpeg):
        centers, x = propose(jpeg)
        return ranked(centers, self.score(x))
