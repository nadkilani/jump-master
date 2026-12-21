"""Measure in-memory synthetic export jobs. No file inputs or sleeps."""
import csv
import io
import json
import random
import sys
import time
import zlib

from PIL import Image

FAMILIES = ("png", "jpeg", "csv", "json", "deflate")
ORDERS = ("flat", "random", "growing", "shrinking", "late_burst")


def work():
    # Reuse a small synthetic source pool. Each call performs the encoding anew.
    rng = random.Random(991)
    blobs = [rng.randbytes(128 * 128 * 3) for _ in range(16)]
    images = [Image.frombytes("RGB", (128, 128), b) for b in blobs]
    rows = [
        [str(i), f"product-{i % 19}", str(i * 7 % 9923), f"Code-{i * 21 % 111213}"]
        for i in range(2500)
    ]
    return {
        "png": lambda i: images[i].save(io.BytesIO(), "PNG"),
        "jpeg": lambda i: images[i].save(io.BytesIO(), "JPEG", quality=90),
        "csv": lambda i: csv.writer(io.StringIO()).writerows(rows),
        "json": lambda i: json.dumps(rows),
        "deflate": lambda i: zlib.compress(blobs[i]),
    }


def batches(order, rng):
    units = [rng.randint(1, 7) for _ in range(12)]
    if order == "flat":
        units = [4] * 12
    elif order == "growing":
        units.sort()
    elif order == "shrinking":
        units.sort(reverse=True)
    elif order == "late_burst":
        units[-2:] = [14, 16]
    return units


def main():
    ops = work()
    repeats = {}
    # Calibrate a unit of compute to roughly 4 ms on this host.
    for name, op in ops.items():
        op(0)
        start = time.process_time_ns()
        for i in range(16):
            op(i)
        repeats[name] = max(1, round(64_000_000 / (time.process_time_ns() - start)))
    rng = random.Random(347)
    schedule = [(f, o) for f in FAMILIES for o in ORDERS] * 10
    rng.shuffle(schedule)
    print("work multipliers", repeats, file=sys.stderr)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["job", "family", "order", "repeat"] + [f"elapsed_us_{i+1}" for i in range(12)])
    for job, (family, order) in enumerate(schedule):
        n = repeats[family]
        units = batches(order, rng)
        op = ops[family]
        elapsed = []
        start = time.perf_counter_ns()
        for index, count in enumerate(units):
            for i in range(count * n):
                op((index + i) % 16)
            elapsed.append((time.perf_counter_ns() - start) // 1000)
        writer.writerow([job, family, order, n, *elapsed])
        sys.stdout.flush()


if __name__ == "__main__":
    main()
