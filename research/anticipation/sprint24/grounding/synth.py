"""Deterministic crop generation. Save pixels and labels, no browser data."""

from pathlib import Path
import random
import sys
import numpy as np
from glyphs import LABELS, sample


def dataset(seed, cycles):
    rng = random.Random(seed)
    labels = list(LABELS) + [None] * 4
    index = np.tile(list(range(len(LABELS))) + [len(LABELS)] * 4, cycles)
    x = np.empty((len(index), 40, 40), dtype=np.uint8)
    for i in range(len(index)):
        x[i] = np.asarray(sample(rng, labels[index[i]]).convert("L"))
    return x, index


if __name__ == "__main__":
    with Path(sys.argv[1]).open("xb") as out:
        train, y = dataset(791031, 1000)
        val, z = dataset(909121, 100)
        np.savez(out, train=train, y=y, val=val, z=z)
