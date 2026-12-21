# Messy-UI unknown-region OCR & watcher escalation benchmark

Extends [../reuse/README.md](../reuse/README.md) (which tested 24 clean status messages in known bounding boxes) to cluttered 1280×720 screens with 48 background controls where status/error messages appear in **unknown locations**, on **`<canvas>` banners invisible to AX**, in **low-contrast pills**, or in **tiny 10 px monospace status bars** containing spreadsheet addresses and error codes.

## Decision

**Use AX-first event observation with pixel-diff ROI crop + Tesseract fallback (`ax_first_diff_ocr`); escalate to cropped multimodal inference only on AX-invisible low-contrast regions or ambiguous filename/address glyphs.**

On 48 cluttered Chrome frame pairs (Tesseract 5.3.4):
- **Full-screen Tesseract** collapsed to **17/48 (35.4%)** at **494.9 ms** p50 (0/12 on dark toasts and low-contrast badges).
- **Pixel-diff ROI crop + dark-background inversion + 3× upscale (`diff_crop_ocr`)** more than doubled accuracy to **35/48 (72.9%)** and halved latency to **234.4 ms** p50, reaching **12/12** on dark toasts, **12/12** on 10 px monospace status bars, and **11/12** on `<canvas>` banners.
- **AX-first + diff-crop OCR fallback (`ax_first_diff_ocr`)** reached **47/48 (97.9%)** at **0.2 ms** p50 while invoking Tesseract on only **12/48 (25%)** of transitions (exclusively `<canvas>` banners invisible to AX).

## Results by category (Chrome + Tesseract 5.3.4)

Full traces in [results.json](results.json).

| Category | `full_screen_ocr` | `diff_crop_ocr` | `ax_first + diff_crop_ocr` | OCR calls |
|---|---:|---:|---:|---:|
| `toast_unknown_pos` (dark toast, random pos) | 0/12 (476.4 ms) | 12/12 (237.5 ms) | 12/12 (0.2 ms) | 0/12 |
| `canvas_banner` (invisible to AX) | 8/12 (510.0 ms) | 11/12 (219.3 ms) | 11/12 (219.3 ms) | 12/12 |
| `low_contrast_badge` (`#9ca3af` on `#374151`) | 0/12 (489.2 ms) | 0/12 (236.1 ms) | 12/12 (0.2 ms) | 0/12 |
| `tiny_status_bar` (10 px monospace + cell refs) | 9/12 (514.1 ms) | 12/12 (232.9 ms) | 12/12 (0.2 ms) | 0/12 |
| **Overall** | **17/48 (35.4%, 494.9 ms)** | **35/48 (72.9%, 234.4 ms)** | **47/48 (97.9%, 0.2 ms)** | **12/48** |

## Residual errors justifying multimodal escalation

1. **Single `canvas_banner` miss (`1/12`):** `"Sync conflict in Q3.xlsx"` read as `"Sync conflict in Q3.xIsx"` (`l` vs. `I` sans-serif glyph ambiguity).
2. **`low_contrast_badge` (`0/12` under both OCR arms):** When AX exposes the DOM text, `ax_first_diff_ocr` gets 12/12 at 0.2 ms; if a low-contrast badge is rendered on a canvas (invisible to AX), Tesseract fails completely and cropped multimodal inference is genuinely warranted.

## Reproduce

```sh
PYTHONPATH=research/anticipation/sprint24/ocr_escalation python -B -m unittest research/anticipation/sprint24/ocr_escalation/test_ocr_escalation.py -v
python -B research/anticipation/sprint24/ocr_escalation/bench.py /tmp/ocr_escalation.json
```
