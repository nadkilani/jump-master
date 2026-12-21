"""Time three ways of starting the same synthetic PDF check. No desktop access."""

import argparse
import io
import multiprocessing as mp
import random
import statistics
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

CASES = ("valid", "stale", "truncated", "wrong_size", "revised", "cancelled")
MODES = ("cold", "prepared", "resident")


def fixture(marker: str, width: int = 612) -> bytes:
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(12):
        writer.add_blank_page(width, 792)
    writer.add_metadata({"/Trial": marker})
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def load() -> str:
    from pypdf import __version__

    return __version__


def verify(path: Path, expected: str) -> bool:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        pdf = PdfReader(io.BytesIO(path.read_bytes()), strict=True)
        return (
            pdf.metadata.get("/Trial") == expected
            and len(pdf.pages) == 12
            and all(tuple(page.mediabox) == (0, 0, 612, 792) for page in pdf.pages)
        )
    except PdfReadError:
        return False


def worker() -> ProcessPoolExecutor:
    return ProcessPoolExecutor(max_workers=1, mp_context=mp.get_context("spawn"))


def elapsed(start: float) -> float:
    return (time.perf_counter() - start) * 1000


def trial(pool, mode: str, path: Path, marker: str, case: str, lead_ms: int):
    # No path or marker handed to a worker before the synthetic event.
    path.write_bytes(fixture("previous"))
    output = fixture(marker, 600 if case == "wrong_size" else 612)
    if case == "truncated":
        output = output[:120]
    start = time.perf_counter()
    if mode == "prepared":
        pool = worker()
        loading = pool.submit(load)
        time.sleep(lead_ms / 1000)
    if case != "stale":
        path.write_bytes(output)
    event = time.perf_counter()
    lead = (event - start) * 1000
    try:
        if mode == "cold":
            pool = worker()
        if mode == "prepared":
            loading.result(timeout=15)
        pending = pool.submit(verify, path, marker)
        # Change the instruction after dispatch but before consuming any result.
        current = {"cancelled": None, "revised": "replacement"}.get(case, marker)
        valid = pending.result(timeout=15)
        accepted = current == marker and valid
        reaction = elapsed(event)
        if valid != (case in ("valid", "cancelled", "revised")) or accepted != (case == "valid"):
            raise AssertionError((mode, case, valid, accepted))
        return lead, reaction
    finally:
        if mode != "resident":
            pool.shutdown()


def run(rounds: int, lead_ms: int):
    rng = random.Random(43)
    results = {mode: [] for mode in MODES}
    with TemporaryDirectory() as directory, worker() as resident:
        start = time.perf_counter()
        version = resident.submit(load).result(timeout=15)
        print("pypdf", version, "resident startup ms", round(elapsed(start), 2))
        path = Path(directory) / "export.pdf"
        for i in range(rounds):
            for case in rng.sample(CASES, len(CASES)):
                for mode in rng.sample(MODES, len(MODES)):
                    marker = f"{i}-{case}-{mode}"
                    results[mode].append(trial(resident, mode, path, marker, case, lead_ms))
    print("mode trials lead_p50_ms reaction_p50_ms reaction_p95_ms under_100ms")
    for mode, rows in results.items():
        leads, times = zip(*rows)
        p95 = statistics.quantiles(times, n=100, method="inclusive")[94]
        print(
            mode,
            len(rows),
            round(statistics.median(leads), 2),
            round(statistics.median(times), 2),
            round(p95, 2),
            sum(t < 100 for t in times),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--lead-ms", type=int, default=100)
    args = parser.parse_args()
    run(args.rounds, args.lead_ms)
