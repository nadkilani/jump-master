"""Held-out media render queue. All rates are invented for stress testing.

A 20 ms clock drives the encoder independently of the observer. A full progress
bar counts encoded frames. The file can still fail or need overwrite approval
during finalization. The observer sometimes sees stale telemetry or other jobs.
"""

from collections.abc import Iterator
from random import Random

Sample = tuple[int, float, bool, bool, int, bool]
Episode = tuple[tuple[Sample, ...], str, int]


def _render(job: Random, ui: Random, landmark: int) -> Episode | None:
    frames = job.randint(25, 175)
    encoded = retries = stall = 0
    finalize = job.randint(4, 32)
    congested = job.random() < 0.27
    no_meter = ui.random() < 0.18
    prefix: list[Sample] = []
    history = []
    next_read = 0
    for tick in range(landmark + 101):
        if tick <= landmark:
            history.append((round(encoded / frames, 1), stall == 0, stall > 5, retries))
            if tick == next_read or tick == landmark:
                # Occasionally deliver a much older update after a fresh one.
                age = ui.randint(6, 23) if ui.random() < 0.18 else ui.randint(0, 2)
                progress, busy, warning, count = history[max(0, tick - age)]
                if no_meter or ui.random() < 0.1:
                    progress = -1.0
                if ui.random() < 0.08:
                    busy = not busy
                warning = warning or ui.random() < 0.06
                prefix.append((tick * 20, progress, busy, warning, count, ui.random() < 0.21))
                next_read = tick + ui.randint(2, 13)
        if tick == landmark + 100:
            return tuple(prefix), "quiet", 2001

        # Advance one tick. A revision preempts even a final commit.
        if job.random() < (0.004 if stall else 0.001):
            event = "revised"
        elif stall:
            stall -= 1
            if stall:
                continue
            if job.random() < 0.19:
                event = "failed"  # scratch disk full
            elif job.random() < 0.18:
                event = "interrupted"  # select another drive
            else:
                retries += 1
                encoded = max(0, encoded - job.randint(1, 9))
                continue
        elif encoded < frames:
            if job.random() < (0.024 if congested else 0.004):
                stall = job.randint(7, 30)
            else:
                encoded = min(frames, encoded + job.choice((0, 1, 1, 2, 2, 3)))
            continue
        else:
            finalize -= 1
            if finalize:
                continue
            event = job.choices(("ready", "failed", "interrupted"), (83, 6, 11))[0]

        delay = 20 * (tick + 1 - landmark)
        return (tuple(prefix), event, delay) if delay > 0 else None
    raise AssertionError("render exceeded observation horizon")


def generate(n: int, seed: int) -> Iterator[Episode]:
    """Sample active jobs at a prespecified instant between 300 and 1600 ms.

    Draw the landmark once per episode. If the job already ended at that
    instant, draw a replacement job at the same landmark. Never sample an
    instant relative to a future event. UI noise cannot change job outcomes.
    """
    source = Random(seed)
    for _ in range(n):
        landmark = source.randint(15, 80)
        while True:
            episode = _render(Random(source.getrandbits(64)), Random(source.getrandbits(64)), landmark)
            if episode is not None:
                yield episode
                break
