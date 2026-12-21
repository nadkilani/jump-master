"""Fit from synthetic inputs only. No raster evaluation data."""

from pathlib import Path
import sys
import numpy as np
from locate import normalize
from hog import Compact, Neighbor


if __name__ == "__main__":
    with np.load(sys.argv[1], allow_pickle=False) as data:
        Compact.fit(Neighbor(normalize(data["train"]), data["y"]), Path(sys.argv[2]))
