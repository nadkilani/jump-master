"""Small grayscale local icon recognizer. Checkpoints are data-only NumPy arrays."""

import numpy as np
import torch
from torch import nn
from glyphs import LABELS


def net():
    layers = []
    depth = 1
    for width in (12, 24, 40):
        layers.extend(
            [nn.Conv2d(depth, width, 3, padding=1, bias=False), nn.BatchNorm2d(width), nn.ReLU(), nn.MaxPool2d(2)]
        )
        depth = width
    return nn.Sequential(
        *layers, nn.Flatten(), nn.Linear(640, 64), nn.ReLU(), nn.Dropout(0.15), nn.Linear(64, len(LABELS) + 1)
    ).to(memory_format=torch.channels_last)


def load(path):
    model = net()
    with np.load(path, allow_pickle=False) as data:
        model.load_state_dict({k: torch.from_numpy(data[k]) for k in data.files})
    return model.eval()
