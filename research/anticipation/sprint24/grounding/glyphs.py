"""Seeded training crops made with original line primitives and Pillow's default font."""

from functools import lru_cache
from math import cos, pi, sin
import random

from PIL import Image, ImageDraw, ImageFont

LABELS = ("search", "close", "add", "menu", "back", "download", "star", "more", "trash", "calendar", "folder", "check")

# Render at three times the crop resolution for subpixel position and line variation.
S = 3
N = 40 * S


@lru_cache(maxsize=64)
def _font(size):
    return ImageFont.load_default(size=size)


def _icon(d, rng, label, x, y, color):
    # Draw in local units, with size, weight and cap style independent of class.
    scale = S * rng.triangular(0.57, 1.38, 0.93)
    w = max(2, round(scale * rng.triangular(1.15, 3.4, 1.85)))
    caps = rng.random() < 0.7
    solid = rng.random() < 0.28

    def p(a, b):
        return round(x + a * scale), round(y + b * scale)

    def line(*pts):
        d.line([p(*u) for u in pts], color, width=w, joint="curve")
        if caps:
            for u in (pts[0], pts[-1]):
                d.circle(p(*u), (w - 1) / 2, fill=color)

    def box(left, top, right, bottom, radius=1):
        d.rounded_rectangle(
            [p(left, top), p(right, bottom)],
            round(radius * scale),
            fill=color if solid else None,
            outline=color,
            width=w,
        )

    if label == "search":
        r = rng.uniform(6.8, 8.7)
        d.circle(p(-2, -2), r * scale, outline=color, width=w)
        b = r * 0.69 - 2.5
        line((b, b), (9, 9))
    elif label == "close":
        a = rng.uniform(6, 9)
        line((-a, -a), (a, a))
        line((-a, a), (a, -a))
    elif label == "add":
        line((0, -9), (0, 9))
        line((-9, 0), (9, 0))
    elif label == "menu":
        gap = rng.uniform(4.4, 7)
        for i in (-1, 0, 1):
            line((-10, i * gap), (10, i * gap))
    elif label == "back":
        if rng.random() < 0.25:
            line((4, -8), (-4, 0), (4, 8))
        else:
            line((-9, 0), (9, 0))
            a = rng.uniform(6, 9)
            line((-9 + a, -a), (-9, 0), (-9 + a, a))
    elif label == "download":
        line((0, -10), (0, 4))
        line((-5, -1), (0, 4), (5, -1))
        h = rng.choice([4, 6, 9])
        line((-9, h), (-9, 9), (9, 9), (9, h))
    elif label == "star":
        inner = rng.uniform(4.1, 5.9)
        pts = [p(r * sin(i * pi / 5), -r * cos(i * pi / 5)) for i, r in enumerate([10, inner] * 5)]
        if solid:
            d.polygon(pts, color)
        else:
            d.line(pts + [pts[0]], color, width=w, joint="curve")
    elif label == "more":
        vertical = rng.choice([True, False])
        r = rng.uniform(1.35, 2.2)
        gap = rng.uniform(5.6, 8.3)
        for i in (-gap, 0, gap):
            d.circle(p(0, i) if vertical else p(i, 0), r * scale, fill=color)
    elif label == "trash":
        box(-7, -6, 7, 10, 2)
        line((-9, -6), (9, -6))
        line((-3, -6), (-3, -9), (3, -9), (3, -6))
        if not solid and rng.random() < 0.85:
            for i in (-2, 2):
                line((i, -2), (i, 6))
    elif label == "calendar":
        solid = False
        box(-10, -8, 10, 10, 2)
        for i in (-5, 5):
            line((i, -10), (i, -6))
        line((-9, -3), (9, -3))
        if rng.random() < 0.7:
            for j in (1, 5):
                for i in (-5, 0, 5):
                    d.circle(p(i, j), scale, fill=color)
    elif label == "folder":
        pts = [(-10, -8), (-3, -8), (0, -5), (10, -5), (10, 8), (-10, 8), (-10, -8)]
        if solid:
            d.polygon([p(*u) for u in pts], color)
        else:
            line(*pts)
            if rng.random() < 0.45:
                line((-9, -2), (9, -2))
    elif label == "check":
        line((-9, 0), (-3, 6), (9, -6))
    elif label == "circle":
        d.circle(p(0, 0), 9 * scale, outline=color, width=w, fill=color if solid else None)
    elif label == "panel":
        box(-9, -9, 9, 9, rng.uniform(0, 5))
    elif label == "right":
        line((-9, 0), (9, 0))
        line((2, -7), (9, 0), (2, 7))
    elif label == "person":
        d.circle(p(0, -5), 4 * scale, outline=color, width=w)
        line((-8, 9), (-8, 5), (-4, 2), (4, 2), (8, 5), (8, 9))
    elif label == "edit":
        line((-9, 9), (-7, 3), (5, -9), (9, -5), (-3, 7), (-9, 9))
    elif label == "minus":
        line((-8, 0), (8, 0))
    else:
        raise ValueError(label)


def sample(rng: random.Random, label: str | None) -> Image.Image:
    """Return an RGB crop from the requested class, or a distractor for None."""
    if label is not None and label not in LABELS:
        raise ValueError(label)
    light = tuple(rng.randint(208, 255) for _ in range(3)) if rng.random() < 0.5 else (rng.randint(232, 255),) * 3
    dark = tuple(rng.randint(12, 110) for _ in range(3)) if rng.random() < 0.5 else (rng.randint(16, 110),) * 3
    bg, fg = (light, dark) if rng.random() < 0.55 else (dark, light)
    image = Image.new("RGB", (N, N), bg)
    d = ImageDraw.Draw(image)
    x, y = (S * rng.triangular(14, 26, 20) for _ in range(2))
    if rng.random() < 0.43:
        a = rng.randint(14 * S, 23 * S)
        mix = rng.uniform(0.14, 0.68)
        edge = tuple(round(u + (v - u) * mix) for u, v in zip(bg, fg))
        d.rounded_rectangle(
            (x - a, y - a, x + a, y + a), radius=rng.randint(0, a), outline=edge, width=rng.randint(2, 5)
        )
    if label is None:
        kind = rng.randrange(10)
        if kind < 4:
            label = rng.choice(("circle", "panel", "right", "person", "edit", "minus"))
        elif kind < 6:
            text = rng.choice(("a", "12", "B", "A", "9", "?", "i", "Aa", "Q", "File", "Edit", "R", "Go", "Hi", "7"))
            d.text((x, y), text, fill=fg, font=_font(rng.randint(10, 22) * S), anchor="mm")
        elif kind < 8:
            label = rng.choice(LABELS)
            if rng.random() < 0.5:
                x = rng.choice([0, N])
            else:
                y = rng.choice([0, N])
        elif kind == 8:
            d.rectangle((0, y - 2, N, y + 1), fill=fg)
            d.rectangle((x - 1, y, N, y + 2), fill=fg)
    if label:
        _icon(d, rng, label, x, y, fg)
    return image.resize((40, 40), Image.Resampling.LANCZOS)
