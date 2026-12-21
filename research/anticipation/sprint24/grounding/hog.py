"""Strong no-neural-net baseline. Cosine nearest neighbors on gradient histograms."""

import cv2
import numpy as np
from glyphs import LABELS


def features(x):
    hog = cv2.HOGDescriptor((32, 32), (16, 16), (8, 8), (8, 8), 9)
    rows = np.stack([hog.compute(i).reshape(-1) for i in (x[:, 0] * 255).astype(np.uint8)])
    return rows / np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-6)


class Neighbor:
    def __init__(self, train, y):
        self.templates = features(train)
        self.labels = y

    def score(self, x):
        if x is None:
            return []
        sim = features(x) @ self.templates.T
        closest = np.argpartition(-sim, 4, axis=1)[:, :5]
        weights = np.take_along_axis(sim, closest, axis=1)
        classes = np.eye(len(LABELS) + 1)[self.labels[closest]]
        return (weights[:, :, None] * classes).mean(1)


class Ridge:
    def __init__(self, neighbor):
        x = neighbor.templates
        y = np.eye(len(LABELS) + 1)[neighbor.labels]
        self.coef = np.linalg.solve(x.T @ x + np.eye(x.shape[1]), x.T @ y).astype(np.float32)

    def score(self, x):
        if x is None:
            return []
        return features(x) @ self.coef


class Compact(Neighbor):
    """Quantized spherical class prototypes. No nearest-neighbor index service."""

    def __init__(self, path):
        with np.load(path, allow_pickle=False) as data:
            self.templates = data["centers"].astype(np.float32) / 255
            self.labels = data["y"]
        self.templates /= np.maximum(np.linalg.norm(self.templates, axis=1, keepdims=True), 1e-6)

    @staticmethod
    def fit(neighbor, out):
        rng = np.random.default_rng(100366)
        centers = []
        labels = []
        for i in range(len(LABELS) + 1):
            group = neighbor.templates[neighbor.labels == i]
            k = 48 if i < len(LABELS) else 160
            c = group[rng.choice(len(group), size=k, replace=False)]
            for _ in range(10):
                assignment = (group @ c.T).argmax(1)
                sums = np.zeros_like(c)
                np.add.at(sums, assignment, group)
                norm = np.linalg.norm(sums, axis=1, keepdims=True)
                c = np.where(norm > 0, sums / np.maximum(norm, 1e-6), c)
            centers.extend(c)
            labels.extend([i] * k)
        with out.open("xb") as f:
            np.savez_compressed(
                f, centers=np.rint(np.clip(centers, 0, 1) * 255).astype("uint8"), y=np.array(labels, dtype="uint8")
            )
