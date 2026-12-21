"""Transfer-only stress test with a single unannounced capacity change."""

import argparse
from pathlib import Path
from random import Random

from . import cadence, refresh
from .shared_link import Link

START = {"drop": 160000, "recover": 170000}


class Switch(Link):
    """Rate changes during service affect only the unfinished part of a packet."""

    def __init__(self, after, before_rate, after_rate):
        super().__init__()
        self.after = after
        self.rates = before_rate, after_rate
        self.boundary = None

    def reserve(self, now, seconds):
        with self.lock:
            if self.boundary is None:
                self.boundary = now + self.after
            start = max(now, self.free)
            before, after = self.rates
            # seconds is work at the original rate. No capacity accumulates
            # during idle time. The boundary is common to all eight senders.
            early = min(seconds, max(0.0, self.boundary - start) * before)
            self.free = start + early / before + (seconds - early) / after
            return self.free


def link(start, regime):
    delay = Random(f"capacity-switch/{start}").uniform(0.2, 0.9)
    rates = {"drop": (1.5, 0.6), "recover": (0.6, 1.5)}
    return Switch(delay, *rates[regime])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("regime", choices=START)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--offset", type=int)
    mode.add_argument("--score", type=Path)
    args = parser.parse_args()
    first = START[args.regime]
    if args.score:
        refresh.score(args.score, first=first, folder=args.regime)
    elif args.offset not in range(first, first + cadence.BATCHES * cadence.WAVES * 8, cadence.WAVES * 8):
        parser.error("expected a whole batch in the requested regime")
    else:
        cadence.run_batch(args.offset, refresh=True, link_factory=lambda start: link(start, args.regime))
