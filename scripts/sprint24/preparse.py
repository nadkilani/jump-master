"""Test reuse of parsed provisional bytes, with final verification in both paths.

Generated mini spreadsheets only. No filesystem, application commands or
external input. The parsed representation carries no verdict or permission.
"""

import argparse
from dataclasses import dataclass
from io import BytesIO
import json
from random import Random
from statistics import median
from time import perf_counter_ns, process_time_ns
from xml.etree import ElementTree
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo

from .interrupt import Watch
from .verifier import OUTCOMES, stats


def workbook(token, cells):
    content = "<sheet>" + "".join(f"<v>{n}</v>" for n in cells) + "</sheet>"
    buf = BytesIO()
    with ZipFile(buf, "w") as archive:
        for key, data in (("generation", token), ("sheet.xml", content)):
            archive.writestr(ZipInfo(key), data, compress_type=ZIP_DEFLATED)
    return buf.getvalue()


def sample(rng, size, event, replaced):
    """The expected manifest exists before staging. Change the last cell on corruption."""
    token = rng.randbytes(16)
    cells = tuple(rng.randrange(100000, 900000) for _ in range(size))
    actual = cells[:-1] + (cells[-1] + 1,) if event == "corrupt" else cells
    committed = workbook(bytes(16) if event == "stale" else token, actual)
    if event == "truncated":
        committed = committed[:-40]
    if replaced:
        # Either repair an initially bad file or damage an initially good one.
        staged = workbook(bytes(16) if event == "ready" else token, cells)
    else:
        staged = memoryview(committed).tobytes()
    return staged, committed, (token, cells)


def parse(data):
    try:
        with ZipFile(BytesIO(data)) as archive:
            root = ElementTree.fromstring(archive.read("sheet.xml"))
            return archive.read("generation"), tuple(int(node.text) for node in root)
    except BadZipFile:
        return None


@dataclass(frozen=True)
class Prepared:
    data: bytes
    decoded: tuple | None
    ticket: object

    @classmethod
    def build(cls, staged, ticket):
        if type(staged) is not bytes or ticket is None:
            raise ValueError("need immutable bytes and an outstanding ticket")
        return cls(staged, parse(staged), ticket)


def finish(watch, ticket, committed, expected, prepared=None):
    """Both paths independently compare the final token and every expected cell."""
    if type(committed) is not bytes:
        raise ValueError("expected immutable committed data")
    reuse = (
        prepared is not None
        and ticket is not None
        and watch.pending is ticket
        and prepared.ticket is ticket
        and prepared.data == committed
    )
    decoded = prepared.decoded if reuse else parse(committed)
    if decoded is None:
        status = "truncated"
    elif decoded[0] != expected[0]:
        status = "stale"
    else:
        status = "ready" if decoded[1] == expected[1] else "corrupt"
    # Preserve the actual outcome even if the advisory has been cancelled.
    return status, watch.consume(ticket), reuse


def timed(call, *args):
    cpu, start = process_time_ns(), perf_counter_ns()
    result = call(*args)
    return result, (perf_counter_ns() - start) / 1e6, (process_time_ns() - cpu) / 1e6


def run(seed, size, rounds):
    rng = Random(f"provisional/{seed}/{size}")
    cases = [(e, change, first) for e in OUTCOMES for change in (True, False) for first in (True, False)] * rounds
    rng.shuffle(cases)
    groups = {"identical": [], "replaced": []}
    for event, change, plain_first in cases:
        staged, committed, expected = sample(rng, size, event, change)
        watch = Watch()
        ticket = watch.submit()
        prepared, prep_ms, prep_cpu = timed(Prepared.build, staged, ticket)
        results = {}
        for plain in (plain_first, not plain_first):
            target = Watch() if plain else watch
            key = target.submit() if plain else ticket
            plan = None if plain else prepared
            outcome, wall, cpu = timed(finish, target, key, committed, expected, plan)
            if outcome != (event, True, not plain and not change):
                raise RuntimeError("incorrect verification, binding or reuse")
            results[plain] = wall, cpu
        if staged is committed:
            raise RuntimeError("identity shortcut")
        groups["replaced" if change else "identical"].append((prep_ms, prep_cpu, *results[True], *results[False]))
    summary = {}
    for name, rows in groups.items():
        prep, cpu, plain, plain_cpu, fast, fast_cpu = zip(*rows)
        delta = [a - b for a, b in zip(plain, fast, strict=True)]
        extra = [a + b - c for a, b, c in zip(cpu, fast_cpu, plain_cpu, strict=True)]
        summary[name] = dict(
            pairs=len(rows),
            preparation=stats(prep),
            over_100_ms=sum(v > 100 for v in prep),
            baseline=stats(plain),
            candidate=stats(fast),
            paired_saving_ms=stats(delta),
            median_extra_cpu_ms=median(extra),
        )
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    if not 1988 <= args.seed < 100000000:
        parser.error("use a development seed")
    for cells in (3000, 16000):
        print(json.dumps({"seed": args.seed, "cells": cells, **run(args.seed, cells, 8)}), flush=True)
