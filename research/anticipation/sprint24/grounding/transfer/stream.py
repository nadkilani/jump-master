"""Paired development microbenchmark. No file I/O, transitions or user input in latency."""

import json
from pathlib import Path
import random
import sys
from time import perf_counter_ns

import cv2
import numpy as np

from incremental import Incremental
from specialist import encode


class Plain(Incremental):
    def describe(self, masks):
        self.total = len(masks)
        return encode(masks)


def frames(path):
    screen = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    for phase in ("start", "status", "scroll", "shift", "revoke", "return"):
        if phase == "status":
            cv2.rectangle(screen, (420, 430), (685, 480), (110, 94, 38), -1)
        if phase == "scroll":
            screen[154:] = np.roll(screen[154:], 48, axis=0)
        if phase == "shift":
            screen[75:135] = np.roll(screen[75:135], 48, axis=1)
        ok, data = cv2.imencode(".jpg", screen, [cv2.IMWRITE_JPEG_QUALITY, 90])
        assert ok
        yield phase, data.tobytes()


def run(path, output, plain):
    arms = {name: Incremental() for name in ("cold", "reuse")}
    if plain:
        arms["cold"] = Plain()
    rng = random.Random(9423 if plain else 9391)
    with output.open("x") as f:
        for seed in range(20):
            for phase, jpeg in frames(path / f"dev{seed}.jpg"):
                allowed = phase != "revoke"
                row = dict(seed=seed, phase=phase)
                for arm in rng.sample(list(arms), 2):
                    worker = arms[arm]
                    if arm == "cold":
                        worker.invalidate()
                    t = perf_counter_ns()
                    points = worker.prepare(jpeg, ("dev", seed), lambda _, allowed=allowed: allowed)
                    ns = perf_counter_ns() - t
                    row[arm] = dict(ns=ns, retained=worker.reused, total=worker.total, points=points)
                print(json.dumps(row, separators=(",", ":")), file=f, flush=True)
                if not allowed:
                    assert all(not a.previous and a.scope is None for a in arms.values())
                assert row["cold"]["points"] == row["reuse"]["points"]


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]), "--plain" in sys.argv[3:])
