"""Shared training and shadow features. Only the last eight observations are used."""

from scripts.forecast.predict import Sample, features


def history(prefix: tuple[Sample, ...]) -> list[float]:
    # Treat a reading with simultaneous distraction and missing busy signal
    # as unreliable. Preserve the original inputs for comparison.
    recent = prefix[-8:]
    now = recent[-1][0]
    meter = [(t, p) for t, p, b, _, _, noise in recent if p >= 0 and (b or not noise)]
    if not meter:
        return features(prefix) + [-1] * 6
    t, p = meter[-1]
    changed = t
    for previous, v in reversed(meter[:-1]):
        if v != p:
            break
        changed = previous
    advances = [v - u for (_, u), (_, v) in zip(meter, meter[1:]) if v > u]
    peak = max(v for _, v in meter)
    return features(prefix) + [p, now - t, now - changed, peak - p, len(advances), max(advances, default=0)]


def projections(meter, now):
    """Disagreement between past pairs of progress readings, in milliseconds."""
    times = sorted(
        (b - now) + (1 - q) * (b - a) / (q - p) for i, (a, p) in enumerate(meter) for b, q in meter[i + 1 :] if q > p
    )
    if not times:
        return [-1] * 5
    n = len(times)
    return [
        times[n // 4],
        times[n // 2],
        times[3 * n // 4],
        sum(t <= 100 for t in times) / n,
        sum(100 < t <= 500 for t in times) / n,
    ]


def encode(prefix, name):
    if name == "base":
        return features(prefix)
    lean = name in ("secant", "sparse_secant")
    row = features(prefix) if lean else history(prefix)
    if name in ("history", "masked"):
        return row
    recent = prefix[-8:]
    now = recent[-1][0]
    meter = [(t, p) for t, p, *_ in recent if p >= 0]
    if name == "sparse_secant":
        # Pair disjoint halves. Skip an unpaired middle reading for odd counts.
        gap = (len(meter) + 1) // 2
        slopes = sorted((q - p) * 1000 / (b - a) for (a, p), (b, q) in zip(meter, meter[gap:]))
    else:
        slopes = sorted((q - p) * 1000 / (b - a) for i, (a, p) in enumerate(meter) for b, q in meter[i + 1 :])
    speed = slopes[len(slopes) // 2] if slopes else 0
    eta = (1 - meter[-1][1]) * 1000 / speed - (now - meter[-1][0]) if speed > 0 else -1
    if lean:
        return row + [speed, eta]
    # Quantify ambiguity of progress separately from the rate estimate.
    row += [len(meter), now - meter[-1][0] if meter else -1, sum(v < 0 for v in slopes), sum(v == 0 for v in slopes)]
    if name == "quality":
        return row
    row += [speed, eta, slopes[-1] - slopes[0] if slopes else -1]
    if name in ("relative", "anchored"):
        row += projections(meter, now)
        if name == "relative":
            # Column zero is the only absolute time in the robust encoder.
            return row[1:]
        # Compare the local extrapolations with progress from a known job start.
        t, p = meter[-1] if meter else (0, -1)
        row.append(t / p - now if p > 0 and t > 0 else -1)
    if name.startswith("sequence"):
        # Right align past samples. Padding is distinct from an absent meter.
        row += [-2] * 4 * (8 - len(recent))
        for t, p, busy, warning, *_ in recent:
            row.extend((now - t, p, int(busy), int(warning)))
    return row


def temporal(prefix):
    """Right-aligned, observed changes with separate padding and missingness."""
    recent = prefix[-8:]
    now = recent[-1][0]
    seq = [0.0] * (9 * (8 - len(recent)))
    previous = None
    for t, p, busy, warning, retries, noise in recent:
        delta = 0 if p < 0 or previous is None else p - previous
        seq.extend((1, (now - t) / 1000, p >= 0, max(p, 0), delta, busy, warning, min(retries, 4) / 4, noise))
        if p >= 0:
            previous = p
    return seq
