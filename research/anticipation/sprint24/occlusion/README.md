# Why did the two button tasks time out?

Both failures involved **the same overlapping layout** on seed 6. The harness found one visible ONE button. Chromium hit-testing at its center returned TWO. Playwright reported that ONE was visible, enabled and stable, and TWO intercepted pointer events. Increasing the timeout would leave the overlap intact.

| Task | Default point | Clear interior point |
|---|---:|---:|
| click-button | 10/10 | 10/10 |
| click-link | 10/10 | 10/10 |
| click-test-2 | 9/10 | 10/10 |
| click-button-sequence | 9/10 | 10/10 |

The default replay matched all 40 seeds, click counts and outcomes in [mini.json](../mini.json). Only the two failures used a different point. On both, ONE occupied (81, 70, 40, 40) and TWO occupied (96, 68, 40, 40), in CSS pixels as left, top, width, height. Of ONE's interior samples, 432 hit ONE. The largest square of accessible pixels was 12×12. Clicking its center at offset (6, 6) from the padding box passed both tasks.

[The probe](check.py) uses the original exact-text parser and checks for a unique visible target. For a covered center, it computes the largest square of pixel centers owned by the element or its descendants via `document.elementFromPoint`. It abstains when the square is smaller than 6×6 or the control interior exceeds 16,384 pixels. These conservative limits are uncalibrated. Both arms use standard Playwright actionability checks and a 700 ms click timeout. No forced clicks, DOM mutation, reward-driven targeting or synthetic event dispatch. Inspection takes additional time outside the click timeout.

Reproduce with Python 3.12, Playwright 1.62.0 and Chromium on PATH (tested with 156.0.8078.79). From this directory run the following against a clean [MiniWoB++ checkout](https://github.com/Farama-Foundation/miniwob-plusplus/tree/63ef788082fc5f51bd8f134ff8135831f6621457) at that revision.

```sh
python -B check.py /workspace/scratch/miniwob
```

[The saved results](results.json) include geometry, error excerpts and both outcomes per seed. This is a DOM-assisted development check with a single distinct occlusion. It does not establish performance on new layouts, voice input, real Windows controls or the full product benchmark.

## Additional geometry checks

[layouts.py](layouts.py) tests transfer on fresh generated layouts in headless Chromium. Each of 12 families varies geometry over eight deterministic cases with both default and clear-point clicks. Its button handler records scoped in-memory receipts independently. Keep the 700 ms timeout. Report abstentions separately, especially on total occlusion. The visual hit test alone cannot guarantee semantic permission or detect deceptive content. The only allowed action here is the synthetic Resume click.

Run `python -Bu layouts.py --watch` from this directory for a bounded background pass at eight-minute UTC boundaries. It stores one complete family per checkpoint in the ignored `../runs/layouts/` directory. Use `pgrep -af '^python -Bu layouts.py --watch'` to check whether one is active. The lock excludes duplicates. The pass ends after 12 families, on a wrong receipt, or at the sprint deadline. For manual testing `python -B layouts.py` runs the remaining families immediately. Before any latency trial create `../runs/layouts/pause`, confirm no active browser, and remove it after the trial. If the process saw the pause marker it exits before starting another family. No new run is needed once all 12 families have evidence.

At review, copy newly completed family JSON files into this directory's `evidence/` for Git and inspect failures before continuing. A new checkout may copy those files back to `../runs/layouts/` to skip completed families. No other data belongs in either folder. Keep the two original overlap failures and these synthetic geometries separate from product scoring.

**03:12 UTC snapshot.** The first two independent layout families, [left](evidence/left.json) and [right](evidence/right.json), were constructed to obscure the center. Clear-point clicks reached Resume on 16/16, and default clicks timed out on 16/16. Neither produced an unintended receipt. This deliberately difficult sample cannot estimate the frequency of overlap on real desktops.

**03:22 UTC completed 12-family pass.** All 10 remaining families (`top`, `bottom`, `corner`, `cross`, `rounded`, `transparent`, `sliver`, `full`, `nested`, `fractional`) were completed in headless Chrome (96 paired trials total, 700 ms timeout unchanged). Clear-point clicks reached `Resume` on **80/80** partially occluded cases (including nested spans, rounded overlays, transparent overlays, crossbars, and fractional CSS coordinates), abstained cleanly on **16/16** `sliver` (4 px < 6×6 minimum) and `full` (100% occluded) cases, and produced **0 timeouts and 0 unintended receipts**, versus **96/96 timeouts** for default center clicks.

| Family | Default center | Clear point hit | Clear point abstain | Clear point timeout | Wrong receipts |
|---|---:|---:|---:|---:|---:|
| `left` | 0/8 (8 timeout) | 8/8 | 0/8 | 0/8 | 0 |
| `right` | 0/8 (8 timeout) | 8/8 | 0/8 | 0/8 | 0 |
| `top` | 0/8 (8 timeout) | 8/8 | 0/8 | 0/8 | 0 |
| `bottom` | 0/8 (8 timeout) | 8/8 | 0/8 | 0/8 | 0 |
| `corner` | 0/8 (8 timeout) | 8/8 | 0/8 | 0/8 | 0 |
| `cross` | 0/8 (8 timeout) | 8/8 | 0/8 | 0/8 | 0 |
| `rounded` | 0/8 (8 timeout) | 8/8 | 0/8 | 0/8 | 0 |
| `transparent` | 0/8 (8 timeout) | 8/8 | 0/8 | 0/8 | 0 |
| `sliver` | 0/8 (8 timeout) | 0/8 | 8/8 | 0/8 | 0 |
| `full` | 0/8 (8 timeout) | 0/8 | 8/8 | 0/8 | 0 |
| `nested` | 0/8 (8 timeout) | 8/8 | 0/8 | 0/8 | 0 |
| `fractional` | 0/8 (8 timeout) | 8/8 | 0/8 | 0/8 | 0 |
