"""Measure disposable artifact checks, including real process startup.

Synthetic in-memory ZIPs only. No files, application input or model calls.
Every policy receives identical new bytes and checks both identity and content.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from io import BytesIO
from itertools import permutations
import json
from math import ceil
from multiprocessing import get_context
from random import Random
from statistics import median
from time import perf_counter_ns
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

from .interrupt import Watch

OUTCOMES = ("ready", "stale", "corrupt", "truncated")
POLICIES = ("inline", "cold", "shared")


def artifact(rng, outcome, size):
    """The independent job manifest exists before the producer commits a result."""
    identity = rng.randbytes(16)
    body = rng.randbytes(size)
    expected = (identity, sha256(body).digest())
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as out:
        out.writestr("generation", bytes(16) if outcome == "stale" else identity)
        out.writestr("content", body[:-1] + bytes([body[-1] ^ 1]) if outcome == "corrupt" else body)
    data = buffer.getvalue()
    return (data[:-40] if outcome == "truncated" else data), expected


def verify(data, expected):
    """Check the entire synthetic payload, even if the generation is stale."""
    identity, digest = expected
    try:
        with ZipFile(BytesIO(data)) as doc:
            token = doc.read("generation")
            found = sha256(doc.read("content")).digest()
    except BadZipFile:
        return "truncated"
    if token != identity:
        return "stale"
    return "ready" if found == digest else "corrupt"


def pool():
    return ProcessPoolExecutor(1, mp_context=get_context("spawn"))


def measure(policy, shared, job, watch):
    ticket = watch.submit()
    if ticket is None:
        raise ValueError("watch unavailable")
    start = perf_counter_ns()
    if policy == "cold":
        with pool() as worker:
            status = worker.submit(verify, *job).result(timeout=20)
            matched = watch.consume(ticket)
            elapsed = perf_counter_ns() - start
    else:
        status = verify(*job) if policy == "inline" else shared.submit(verify, *job).result(timeout=20)
        matched = watch.consume(ticket)
        elapsed = perf_counter_ns() - start
    if not matched:
        raise RuntimeError("lost request identity")
    return status, elapsed / 1e6


def stats(samples):
    return {"p50_ms": median(samples), "p95_ms": sorted(samples)[ceil(0.95 * len(samples)) - 1]}


def run(seed, size, rounds):
    """Counterbalance all six execution orders independently for each outcome."""
    rng = Random(f"verifier/{seed}/{size}")
    orders = list(permutations(POLICIES))
    cases = [(order, outcome) for _ in range(rounds) for order in orders for outcome in OUTCOMES]
    rng.shuffle(cases)
    samples = {key: [] for key in POLICIES}
    start = perf_counter_ns()
    with pool() as shared:
        # Start and import once. No specimen, identifier or content is supplied.
        if shared.submit(int, 0).result(timeout=20) != 0:
            raise RuntimeError("failed shared startup")
        startup = (perf_counter_ns() - start) / 1e6
        for order, outcome in cases:
            job = artifact(rng, outcome, size)
            for policy in order:
                status, duration = measure(policy, shared, job, Watch())
                if status != outcome:
                    raise RuntimeError(f"incorrect {policy} check on {outcome}")
                samples[policy].append(duration)
        # Deterministic race at consumption. Every result still reaches the
        # evidence ledger, including a failed verification after cancellation.
        observed = []
        for outcome in OUTCOMES:
            watch = Watch()
            old = watch.submit()
            pending = shared.submit(verify, *artifact(rng, outcome, size))
            watch.resolve(watch.onset(), "stop")
            observed.append(pending.result(timeout=20))
            if watch.consume(old):
                raise RuntimeError("cancelled result revived")
        if tuple(observed) != OUTCOMES:
            raise RuntimeError("missing late verification")
    deltas = [a - b for a, b in zip(samples["cold"], samples["shared"], strict=True)]
    return {
        "seed": seed,
        "bytes": size,
        "per_policy": len(cases),
        "late_checks": observed,
        "shared_start_ms": startup,
        "cold_minus_shared_median_ms": median(deltas),
        **{name: stats(times) for name, times in samples.items()},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--size", type=int, choices=(65536, 1048576), required=True)
    args = parser.parse_args()
    if not 1910 <= args.seed < 100000000:
        parser.error("use a development seed")
    print(json.dumps(run(args.seed, args.size, 5)))
