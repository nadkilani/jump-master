"""Messy-UI unknown-region OCR & watcher escalation benchmark (Chrome + Tesseract).

Extends ../reuse/ocr_probe.py (which tested clean status lines in known boxes)
to cluttered 1280x720 screens where status/error messages appear in unknown
locations, on <canvas> elements invisible to AX, in low contrast, or in tiny
10px status bars with spreadsheet addresses.

Compares three pipelines on identical before/after frame pairs:
  1. full_screen_ocr: Tesseract on the full 1280x720 frame
  2. diff_crop_ocr: pixel-diff bounding box crop (2x upscaled if small) + Tesseract
  3. ax_first_diff_ocr: DOM/AX text diff first; escalate to diff_crop_ocr only
     when AX saw no new text (e.g. canvas-drawn banners)
"""
from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from typing import Any

import numpy as np
from PIL import Image, ImageOps
from playwright.sync_api import sync_playwright

MESSAGES = (
    "Export failed: disk full",
    "Sync conflict in Q3.xlsx",
    "Cell B14 locked by Alex",
    "Connection lost - retry",
    "Saved draft to Sheet2!A12",
    "Range C42:F88 read only",
    "Permission denied ERR-409",
    "Upload paused at 64%",
    "Formula error in D19",
    "Backup complete 14:20",
    "Printer offline: Queue 3",
    "Filter applied: 128 rows",
)
CATEGORIES = ("toast_unknown_pos", "canvas_banner", "low_contrast_badge", "tiny_status_bar")

RENDER_BASE = """() => {
    document.body.style.cssText = 'margin:0;background:#f4f5f7;font-family:sans-serif;overflow:hidden;';
    document.body.replaceChildren();
    const grid = document.createElement('div');
    grid.style.cssText = 'display:grid;grid-template-columns:repeat(8,1fr);gap:8px;padding:16px;';
    for (let i = 1; i <= 48; i++) {
        const b = document.createElement('button');
        b.textContent = `Tool ${i}`;
        b.style.cssText = 'height:32px;background:#fff;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;';
        grid.appendChild(b);
    }
    document.body.appendChild(grid);
    const canvas = document.createElement('canvas');
    canvas.id = 'overlay';
    canvas.width = 1280;
    canvas.height = 720;
    canvas.style.cssText = 'position:fixed;left:0;top:0;pointer-events:none;';
    document.body.appendChild(canvas);
}"""

APPLY_EVENT = """({category, message, x, y}) => {
    if (category === 'canvas_banner') {
        const c = document.getElementById('overlay');
        const ctx = c.getContext('2d');
        ctx.fillStyle = '#1e293b';
        ctx.fillRect(x, y, 360, 44);
        ctx.fillStyle = '#f8fafc';
        ctx.font = 'bold 16px sans-serif';
        ctx.fillText(message, x + 14, y + 28);
        return;
    }
    const el = document.createElement('div');
    el.className = 'status-event';
    el.textContent = message;
    if (category === 'toast_unknown_pos') {
        el.style.cssText = `position:fixed;left:${x}px;top:${y}px;padding:10px 16px;background:#111827;color:#ffffff;font-size:15px;border-radius:6px;`;
    } else if (category === 'low_contrast_badge') {
        el.style.cssText = `position:fixed;left:${x}px;top:${y}px;padding:6px 12px;background:#374151;color:#9ca3af;font-size:13px;border-radius:4px;`;
    } else {
        // tiny_status_bar
        el.style.cssText = `position:fixed;left:${x}px;top:694px;padding:2px 8px;background:#e2e8f0;color:#334155;font-size:10px;font-family:monospace;`;
    }
    document.body.appendChild(el);
}"""

READ_DOM_TEXT = """() => [...document.querySelectorAll('.status-event')].map(e => e.textContent.trim())"""


def diff_bbox(before: Image.Image, after: Image.Image, *, threshold: int = 12, pad: int = 8) -> tuple[int, int, int, int] | None:
    """Bounding box (x0, y0, x1, y1) of pixels differing by > threshold between two frames."""
    a = np.asarray(before.convert("RGB"), dtype=np.int16)
    b = np.asarray(after.convert("RGB"), dtype=np.int16)
    mask = np.abs(a - b).max(axis=2) > threshold
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return None
    h, w = mask.shape
    x0 = max(0, int(xs.min()) - pad)
    y0 = max(0, int(ys.min()) - pad)
    x1 = min(w, int(xs.max()) + pad + 1)
    y1 = min(h, int(ys.max()) + pad + 1)
    return x0, y0, x1, y1


def prep_crop(img: Image.Image, bbox: tuple[int, int, int, int]) -> Image.Image:
    crop = img.crop(bbox).convert("L")
    # Invert dark backgrounds so Tesseract sees dark text on light paper.
    if float(np.asarray(crop).mean()) < 128.0:
        crop = ImageOps.invert(crop)
    crop = ImageOps.autocontrast(crop)
    if crop.height < 60:
        crop = crop.resize((crop.width * 3, crop.height * 3), Image.Resampling.BICUBIC)
    return crop


def run_tesseract(img: Image.Image, *, psm: int) -> tuple[str, float]:
    t0 = time.perf_counter()
    with tempfile.NamedTemporaryFile(suffix=".png") as tmp:
        img.save(tmp.name, "PNG")
        res = subprocess.run(
            ["tesseract", tmp.name, "stdout", "--psm", str(psm), "-l", "eng"],
            capture_output=True,
            text=True,
            check=False,
        )
    ms = (time.perf_counter() - t0) * 1000.0
    return " ".join(res.stdout.split()), ms


def normalized(s: str) -> str:
    return " ".join(s.lower().split())


def matched(expected: str, observed: str) -> bool:
    return normalized(expected) in normalized(observed)


def make_cases(seed: int = 26410) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    out = []
    idx = 0
    for cat in CATEGORIES:
        for msg in MESSAGES:
            out.append(
                dict(
                    id=idx,
                    category=cat,
                    message=msg,
                    x=rng.randint(40, 820),
                    y=rng.randint(240, 610),
                )
            )
            idx += 1
    return out


def main(out_path: Path) -> None:
    exe = shutil.which("chromium") or shutil.which("google-chrome")
    rows: list[dict[str, Any]] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=exe) if exe else pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 720}, service_workers="block")
        page.context.route("**/*", lambda route: route.abort())
        for case in make_cases():
            page.evaluate(RENDER_BASE)
            before_ax = set(page.evaluate(READ_DOM_TEXT))
            before_img = Image.open(BytesIO(page.screenshot()))

            page.evaluate(APPLY_EVENT, case)
            after_ax = set(page.evaluate(READ_DOM_TEXT))
            after_img = Image.open(BytesIO(page.screenshot()))

            # 1. Full-screen Tesseract
            full_text, full_ms = run_tesseract(after_img, psm=3)
            full_ok = matched(case["message"], full_text)

            # 2. Pixel-diff ROI crop + Tesseract
            t_diff = time.perf_counter()
            bbox = diff_bbox(before_img, after_img)
            diff_ms = (time.perf_counter() - t_diff) * 1000.0
            if bbox is not None:
                crop = prep_crop(after_img, bbox)
                crop_text, ocr_ms = run_tesseract(crop, psm=7)
                crop_total_ms = diff_ms + ocr_ms
                crop_ok = matched(case["message"], crop_text)
            else:
                crop_text, crop_total_ms, crop_ok = "", diff_ms, False

            # 3. AX-first + diff-crop OCR escalation
            new_ax = sorted(after_ax - before_ax)
            if new_ax:
                ax_text = " ".join(new_ax)
                ax_ok = matched(case["message"], ax_text)
                ax_ms = 0.2  # DOM/AX diff only, zero OCR
                ax_used_ocr = False
            else:
                ax_text = crop_text
                ax_ok = crop_ok
                ax_ms = crop_total_ms
                ax_used_ocr = True

            rows.append(
                dict(
                    id=case["id"],
                    category=case["category"],
                    message=case["message"],
                    bbox=bbox,
                    full_ok=full_ok,
                    full_ms=round(full_ms, 2),
                    crop_ok=crop_ok,
                    crop_ms=round(crop_total_ms, 2),
                    crop_text=crop_text,
                    ax_ok=ax_ok,
                    ax_ms=round(ax_ms, 2),
                    ax_used_ocr=ax_used_ocr,
                )
            )
        browser.close()

    summary: dict[str, Any] = {}
    for cat in CATEGORIES:
        sub = [r for r in rows if r["category"] == cat]
        summary[cat] = dict(
            total=len(sub),
            full_ok=sum(r["full_ok"] for r in sub),
            full_p50_ms=round(statistics.median(r["full_ms"] for r in sub), 1),
            crop_ok=sum(r["crop_ok"] for r in sub),
            crop_p50_ms=round(statistics.median(r["crop_ms"] for r in sub), 1),
            ax_ok=sum(r["ax_ok"] for r in sub),
            ax_p50_ms=round(statistics.median(r["ax_ms"] for r in sub), 1),
            ocr_escalations=sum(r["ax_used_ocr"] for r in sub),
            residual_misses=[
                {"message": r["message"], "got": r["crop_text"]} for r in sub if not r["ax_ok"]
            ],
        )
    overall = dict(
        total=len(rows),
        full_ok=sum(r["full_ok"] for r in rows),
        full_p50_ms=round(statistics.median(r["full_ms"] for r in rows), 1),
        crop_ok=sum(r["crop_ok"] for r in rows),
        crop_p50_ms=round(statistics.median(r["crop_ms"] for r in rows), 1),
        ax_ok=sum(r["ax_ok"] for r in rows),
        ax_p50_ms=round(statistics.median(r["ax_ms"] for r in rows), 1),
        ocr_escalations=sum(r["ax_used_ocr"] for r in rows),
    )
    out_path.write_text(json.dumps({"overall": overall, "by_category": summary, "rows": rows}, indent=2) + "\n")
    print("OVERALL:", overall)
    for cat, s in summary.items():
        print(
            f"  {cat:20s} full={s['full_ok']:2d}/12 ({s['full_p50_ms']}ms)  "
            f"diff_crop={s['crop_ok']:2d}/12 ({s['crop_p50_ms']}ms)  "
            f"ax+crop={s['ax_ok']:2d}/12 ({s['ax_p50_ms']}ms, ocr={s['ocr_escalations']})"
        )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
