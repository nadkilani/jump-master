"""Pixel-only multi-scale icon search. No browser or authorization interface."""

import cv2
import numpy as np

cv2.setNumThreads(1)
LABELS = (
    "search",
    "close",
    "add",
    "menu",
    "back",
    "download",
    "star",
    "more",
    "trash",
    "calendar",
    "folder",
    "check",
    "copy",
    "cut",
    "paste",
    "save",
    "print",
    "undo",
    "redo",
    "bold",
    "italic",
    "underline",
    "link",
    "filter",
)


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-6)


def encode(masks):
    hog = cv2.HOGDescriptor((32, 32), (16, 16), (8, 8), (8, 8), 9)
    gradients = []
    shapes = []
    for mask in masks:
        m = cv2.GaussianBlur(mask, (3, 3), 0.55)
        peak = m.max()
        x, y, w, h = cv2.boundingRect((m > peak * 0.35).astype("uint8"))
        side = max(w, h, 1)
        p = np.zeros((side, side), np.uint8)
        a, b = (side - h) // 2, (side - w) // 2
        p[a : a + h, b : b + w] = m[y : y + h, x : x + w]
        norm = np.zeros((32, 32), np.uint8)
        norm[4:28, 4:28] = cv2.resize(p, (24, 24))
        gradients.append(hog.compute(norm).reshape(-1))
        shapes.append(cv2.resize(norm, (16, 16), interpolation=cv2.INTER_AREA).reshape(-1))
    g = unit(np.array(gradients, np.float32))
    s = unit(np.array(shapes, np.float32))
    return unit(np.hstack((g, 0.85 * s)))


def propose(jpeg):
    gray = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        raise ValueError("unreadable image")
    gradient = cv2.morphologyEx(gray, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    points = []
    masks = []
    for threshold, size in ((43, 9), (85, 5), (60, 13)):
        binary = cv2.morphologyEx(
            (gradient > threshold).astype("uint8"), cv2.MORPH_CLOSE, np.ones((size, size), np.uint8)
        )
        for box in cv2.connectedComponentsWithStats(binary)[2][1:]:
            x, y, w, h, area = map(int, box)
            if not (10 <= max(w, h) <= 39 and min(w, h) >= 4 and area >= 60):
                continue
            center = (x + w // 2, y + h // 2)
            if any((center[0] - a) ** 2 + (center[1] - b) ** 2 < 9 for a, b in points):
                continue
            if len(points) >= 240:
                return [], []
            patch = gray[max(y - 2, 0) : y + h + 2, max(x - 2, 0) : x + w + 2]
            border = np.concatenate((patch[0], patch[-1], patch[:, 0], patch[:, -1]))
            bg = int(np.median(border))
            points.append(center)
            masks.append(cv2.absdiff(patch, bg))
    return points, masks


class Atlas:
    def __init__(self, path):
        with np.load(path, allow_pickle=False) as data:
            self.templates = unit(data["templates"].astype(np.float32))
            self.classes = data["classes"]
        assert np.array_equal(np.unique(self.classes), np.arange(len(LABELS) + 1))
        self.start = np.r_[0, np.flatnonzero(np.diff(self.classes)) + 1]

    def describe(self, masks):
        return encode(masks)

    def score(self, jpeg):
        points, masks = propose(jpeg)
        if not points:
            return [], {}
        sim = self.describe(masks) @ self.templates.T
        classes = np.maximum.reduceat(sim, self.start, axis=1)
        best = classes.argmax(1)
        confidence = classes.max(1)
        gap = confidence - np.partition(classes, -2, axis=1)[:, -2]
        found = {label: [] for label in LABELS}
        for k, (x, y), s, g in zip(best, points, confidence, gap):
            if k < len(LABELS):
                found[LABELS[k]].append((round(float(s), 6), round(float(g), 6), x, y))
        result = {}
        for label, hits in found.items():
            if not hits:
                continue
            hits.sort(reverse=True)
            s, g, x, y = hits[0]
            other = max((a for a, _, u, v in hits[1:] if (x - u) ** 2 + (y - v) ** 2 > 20**2), default=0)
            result[label] = (s, g, round(s - other, 6), x, y)
        return points, result


def accepted(pred, cutoffs):
    return bool(pred and all(p >= c for p, c in zip(pred[:3], cutoffs)))
