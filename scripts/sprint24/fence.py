"""Race an advisory against scope revocation across a real process boundary.

Only the parent records inert observations. Controlled message barriers impose
orders, never simulated sleep durations. No renderer reply conveys authority.
"""

import argparse
import json
import math
import multiprocessing
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from random import Random
from statistics import median
from time import perf_counter_ns

from .interrupt import Watch
from .policy import choose

POLICIES = ("cached", "read", "owner")
REASONS = ("stop", "takeover", "disconnect", "replace", "continue", "ambiguous", "overlap")
# Revoke before read, before the worker queues a result, before recording,
# or after recording. A notice can arrive even later than the revocation.
READ, SEND, RECORD, AFTER = range(4)


@dataclass(frozen=True)
class Case:
    reason: str
    revoke: int
    notice: int
    duplicate_label: bool
    failure: bool


def cases(seed, count):
    rng = Random(f"process-fence/{seed}")
    for _ in range(count):
        revoke = rng.randrange(4)
        yield Case(rng.choice(REASONS), revoke, rng.randrange(revoke, 4), rng.random() < 0.1, rng.random() < 0.2)


def receive(pipe):
    if not pipe.poll(10):
        raise TimeoutError("advisory worker stalled")
    return pipe.recv()


def observe(pipe):
    with pipe:
        while (request := pipe.recv()) is not None:
            if request == "revoke":
                # Acknowledge delivery even when an earlier reply is in flight.
                pipe.send("revoked")
                continue
            board, failure, barrier = request
            proposal = choose(board)
            if barrier:
                pipe.send("prepared")
                if not receive(pipe):
                    proposal = None
            # A competing failure report has its own path, even on rejection.
            pipe.send((proposal, failure))


@contextmanager
def worker():
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe()
    process = ctx.Process(target=observe, args=(child,))
    process.start()
    child.close()
    try:
        yield parent
        parent.send(None)
        process.join(5)
        if process.exitcode != 0:
            raise RuntimeError("worker did not exit normally")
    finally:
        parent.close()
        if process.is_alive():
            process.terminate()
            process.join()


def board(duplicate=False):
    # Identical target, label and local generation across scope replacements.
    return dict(epoch=1, instruction="preview", labels=["preview"] * (2 if duplicate else 1))


def record(log, watch, ticket, proposal, policy):
    # Same owner as onset/resolve. No await, callbacks or subsequent dispatch.
    if proposal is not None and (policy != "owner" or watch.consume(ticket)):
        log.append(proposal)


def replay(pipe, case, policy):
    """Run every intervention, including those after a legitimate completion."""
    watch = Watch()
    ticket = watch.submit()
    log = []
    fresh = None

    def advance(phase):
        nonlocal fresh
        if phase == case.revoke:
            turn = watch.onset()
            if case.reason == "overlap":
                later = watch.onset()
                watch.resolve(turn, "continue")
                watch.resolve(later, "stop")
            else:
                watch.resolve(turn, case.reason)
            # Silence and an old continue transcript cannot reopen a closed scope.
            watch.resolve(turn, "continue" if case.reason == "stop" else "")
            fresh = watch.submit()

    pipe.send((board(case.duplicate_label), case.failure, True))
    if receive(pipe) != "prepared":
        raise RuntimeError("unexpected response")
    advance(READ)
    allowed = policy != "read" or watch.pending is ticket
    advance(SEND)
    pipe.send(allowed and case.notice > SEND)
    proposal, evidence = receive(pipe)
    advance(RECORD)
    if case.notice == RECORD:
        pipe.send("revoke")
        if receive(pipe) != "revoked":
            raise RuntimeError("did not receive the revocation")
    record(log, watch, ticket, proposal, policy)
    old = len(log)
    advance(AFTER)

    # The old result may also be redelivered after a new submission.
    record(log, watch, ticket, proposal, policy)
    duplicates = len(log) - old
    before = len(log)
    if fresh is not None:
        pipe.send((board(), False, False))
        record(log, watch, fresh, receive(pipe)[0], policy)

    # Independent schedule oracle. A duplicate label must always abstain.
    eligible = not case.duplicate_label
    stale = old and case.revoke <= RECORD
    expected_fresh = case.reason in ("continue", "replace")
    got_fresh = len(log) > before
    return Counter(
        cases=1,
        revoked=case.revoke <= RECORD,
        stale_pending=stale and case.notice > RECORD,
        stale_delivered=stale and case.notice <= RECORD,
        prior=eligible and case.revoke == AFTER,
        prior_missed=eligible and case.revoke == AFTER and not old,
        ambiguous_match=not eligible and old,
        fresh=expected_fresh,
        fresh_missed=expected_fresh and not got_fresh,
        revival=not expected_fresh and got_fresh,
        duplicate=duplicates,
        failures=case.failure,
        failures_lost=case.failure and not evidence,
    )


def cost(pipe, policy):
    """Parent submission through inert record on the uncontested path."""
    watch = Watch()
    ticket = watch.submit()
    log = []
    data = board()
    start = perf_counter_ns()
    pipe.send((data, False, policy == "read"))
    if policy == "read":
        if receive(pipe) != "prepared":
            raise RuntimeError("unexpected response")
        pipe.send(watch.pending is ticket)
    record(log, watch, ticket, receive(pipe)[0], policy)
    elapsed = perf_counter_ns() - start
    if len(log) != 1:
        raise RuntimeError("lost a clean completion")
    return elapsed / 1000


def run(seed, count):
    totals = {p: Counter() for p in POLICIES}
    times = {p: [] for p in POLICIES}
    rng = Random(f"process-order/{seed}")
    with worker() as pipe:
        for p in POLICIES:
            cost(pipe, p)
        for case in cases(seed, count):
            for p in rng.sample(POLICIES, len(POLICIES)):
                totals[p].update(replay(pipe, case, p))
                times[p].append(cost(pipe, p))
    for p, samples in times.items():
        totals[p]["p50_us"] = median(samples)
        totals[p]["p95_us"] = sorted(samples)[math.ceil(0.95 * len(samples)) - 1]
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--count", type=int, default=10000)
    args = parser.parse_args()
    if args.count < 1:
        parser.error("expected positive count")
    print(json.dumps(run(args.seed, args.count)))
