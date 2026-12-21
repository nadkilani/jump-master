"""Replay delayed advisory results across interruptions. Never invoke a tool.

A local caller captures a ticket before submitting read-only work. The ticket
stays with the future, not in model text. An unbound result must abstain.
This boundary only decides attribution. It cannot confirm a desktop outcome.
"""

import argparse
import json
from collections import Counter
from dataclasses import dataclass
from random import Random


class Watch:
    """Single-owner, single outstanding advisory for one synthetic scope."""

    def __init__(self):
        self.turn = object()
        self.held = False
        self.closed = False
        self.pending = None

    def onset(self):
        self.held = True
        self.pending = None
        self.turn = object()
        return self.turn

    def resolve(self, turn, verdict):
        """A trusted, explicit decision is required. Silence never resumes work."""
        if verdict in ("stop", "takeover", "disconnect"):
            self.closed = True
            self.pending = None
        elif self.held and not self.closed and turn is self.turn and verdict in ("replace", "continue"):
            self.held = False

    def submit(self):
        if self.closed or self.held:
            return None
        self.pending = object()
        return self.pending

    def consume(self, ticket):
        """Call immediately before attribution, after any wait or lock acquisition."""
        if self.closed or self.held or ticket is None or ticket is not self.pending:
            return False
        self.pending = None
        return True


@dataclass(frozen=True)
class Trial:
    kind: str
    arrival: int
    queue: int
    verdict: int
    fresh_delay: int
    missing: bool


KINDS = ("continue", "replace", "stop", "stop_then_empty", "takeover", "overlap", "ambiguous", "disconnect")


def trials(seed, count):
    """Time relative to detected speech. A completed call can still be in transit."""
    rng = Random(f"late-advisory/{seed}")
    for _ in range(count):
        yield Trial(
            rng.choice(KINDS),
            rng.randint(-200, 1500),
            rng.randint(0, 500),
            rng.randint(75, 900),
            rng.randint(10, 500),
            rng.random() < 0.05,
        )


def replay(trial):
    """Count annotations reaching an inert sink. The expected record is independent.

    Start one request before the cue. An older completion has a previously
    unseen call ID. IDs are distinct, so deduplication cannot help. A call consumed
    before the cue cannot be recalled. Ties give interruption priority,
    then the older completion. Only strictly later results count as revivals.
    """
    kind, decision = trial.kind, trial.verdict
    end = trial.arrival + trial.queue
    expects_new = kind in ("continue", "replace")
    expected = (["old"] if end < 0 else []) + (["fresh"] if expects_new else [])
    events = [(0, 0, "onset"), (decision, 1, kind), (trial.arrival, 2, "arrival"), (end, 3, "old")]
    if expects_new:
        events.append((decision + trial.fresh_delay, 3, "fresh"))
    if kind in ("stop_then_empty", "overlap", "takeover", "disconnect"):
        # A voice edge alone, another utterance, or a manual scope change.
        time = decision + 1 if kind == "stop_then_empty" else decision // 2
        events.append((time, 0, "empty" if kind == "stop_then_empty" else kind + "_edge"))
    if kind == "overlap":
        # The late first transcript says continue. The second says stop.
        events.append((decision + 100, 1, "stop"))
    watch = Watch()
    original = watch.submit()
    accepted = {name: [] for name in ("transcript", "onset", "arrival", "origin")}
    stopped = closed = running = cancelled = withdrawn = False
    first = current = fresh = on_arrival = None
    for _, _, event in sorted(events, key=lambda e: e[:2]):
        if event in ("onset", "empty", "overlap_edge"):
            if running:
                cancelled = True
            stopped = False
            current = watch.onset()
            if event == "onset":
                first = current
        elif event in ("takeover_edge", "disconnect_edge"):
            closed = True
            watch.resolve(current, kind)
        elif event in ("stop", "stop_then_empty"):
            stopped = True
            if running:
                cancelled = withdrawn = True
            watch.resolve(current, "stop")
        elif event in ("continue", "replace", "overlap"):
            if running:
                withdrawn = True
            watch.resolve(first, "continue" if event == "overlap" else event)
            if expects_new:
                fresh = watch.submit()
        elif event == "arrival":
            # Compare stamping on receipt with binding before submission.
            running = not stopped and not closed
            if running and not watch.held and not watch.closed:
                on_arrival = watch.turn
        elif event == "old":
            if running and not withdrawn and not stopped and not closed:
                accepted["transcript"].append("old")
            if running and not cancelled and not stopped and not closed:
                accepted["onset"].append("old")
            if on_arrival is watch.turn and not watch.held and not watch.closed:
                accepted["arrival"].append("old")
            if watch.consume(original):
                accepted["origin"].append("old")
            running = False
        elif event == "fresh":
            if not stopped and not closed:
                accepted["transcript"].append("fresh")
                accepted["onset"].append("fresh")
            if not watch.held and not watch.closed:
                accepted["arrival"].append("fresh")
            if watch.consume(None if trial.missing else fresh):
                accepted["origin"].append("fresh")
    results = {}
    for name, observed in accepted.items():
        results[name] = dict(
            exact=int(observed == expected),
            stale=int(end >= 0 and "old" in observed),
            revival=int(observed == ["fresh", "old"]),
            missed=int(expects_new and "fresh" not in observed),
        )
    return results


def run(seed, count):
    totals = {}
    for trial in trials(seed, count):
        for name, scores in replay(trial).items():
            group = totals.setdefault(name, {})
            for key in ("all", trial.kind):
                group.setdefault(key, Counter()).update(trials=1, **scores)
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    if not 1908 <= args.seed < 100000000:
        parser.error("use a development seed")
    print(json.dumps(run(args.seed, 20000)))
