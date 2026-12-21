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


def encode(prefix, name):
    if name == "base":
        return features(prefix)
    row = history(prefix)
    if name in ("history", "masked"):
        return row
    recent = prefix[-8:]
    now = recent[-1][0]
    meter = [(t, p) for t, p, *_ in recent if p >= 0]
    # Quantify ambiguity of progress separately from the rate estimate.
    slopes = sorted((q - p) * 1000 / (b - a) for i, (a, p) in enumerate(meter) for b, q in meter[i + 1 :])
    row += [len(meter), now - meter[-1][0] if meter else -1, sum(v < 0 for v in slopes), sum(v == 0 for v in slopes)]
    if name == "quality":
        return row
    speed = slopes[len(slopes) // 2] if slopes else 0
    eta = (1 - meter[-1][1]) * 1000 / speed - (now - meter[-1][0]) if speed > 0 else -1
    row += [speed, eta, slopes[-1] - slopes[0] if slopes else -1]
    if name.startswith("sequence"):
        # Right align past samples. Padding is distinct from an absent meter.
        row += [-2] * 4 * (8 - len(recent))
        for t, p, busy, warning, *_ in recent:
            row.extend((now - t, p, int(busy), int(warning)))
    return row
