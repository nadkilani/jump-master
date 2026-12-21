# Can a local icon detector transfer between drawing libraries?

**Shared commands improved by 11.07 percentage points** on an independent synthetic office test. The new model found 261/289 visible targets, up from 229/289 for the original compact model. Its confidence checks suppressed all wrong proposals observed here. It missed six entire command categories across the wider vocabulary. Keep the model read-only and require independent target checks.

This is the next experiment after [the 12-icon prototype](../). It also covers copy, cut, paste, save, print, undo, redo, bold, italic, underline, link and filter. No model or calibration data from the earlier calendar test was used. These are component tests in Chromium, without Windows or live office accounts.

## Frozen transfer test

[Plan](PLAN.md) · [Raw observations](evidence/transfer.jsonl.gz) · [Complete counts by label](evidence/results.json) · [Cutoffs](settings.json)

The [136,002-byte reference bank](vectors.npz) comes from 570 views of Lucide drawings at five sizes and two line weights, including alternatives and distractors. These are quantized image features, not a fine-tuned language model. The detector finds connected regions in a grayscale screenshot, handles either orientation of narrow icons, normalizes each region to a common scale, and matches both gradients and pixel intensity. It requires sufficient similarity, separation from the next class and a unique leading location. Only the evaluator knows the button rectangles. Raw nearest results before these checks would have found 599/612 visible targets but produced 13 wrong locations and 44 absent-target proposals.

A separate worker built [spreadsheet and editor panels](panels.py) with [Tabler](TABLER.md) icons. All 24 queries were scored on each of 48 900×580 screenshots at JPEG quality 90. Each screen had 10–16 distinct requested classes and three distractors with 16–32 pixel symbols. The two libraries share common design conventions. This measures transfer to new drawings within a related style. The model, selection and settings were frozen at 59f5606d before scoring.

| Detector and vocabulary | Correct point | Wrong point | Visible but withheld | Proposed when absent |
|---|---:|---:|---:|---:|
| Prior compact, shared 12 | 229/289 | 19 | 41 | 64/287 |
| New, shared 12 | 261/289 | 0 | 28 | 0/287 |
| New, additional 12 | 177/323 | 0 | 146 | 0/253 |
| New, all 24 | 438/612 | 0 | 174 | 0/540 |

The descriptive 95% paired interval for the shared hit-rate gain is +6.32 to +15.88 points, from 5,000 whole-screen bootstrap samples. Editor hits were 221/304 and spreadsheet hits 217/308. Zero observed errors on these screens cannot establish safety. Six labels had no accepted hits at all. Search missed 25, save 21, undo 33, redo 22, link 28 and filter 26. Regions covered 609/612 targets. Recognition and abstention are now a bigger problem than candidate generation. Keep this test closed and use new drawing families for development.

## Changed regions

[Incremental](incremental.py) reuses only the preceding frame's descriptors when the normalized contrast patch has identical shape and byte digest. It redetects candidates and scores competitors each frame. It never caches authorization or reuses a previous coordinate. The single-owner caller must provide a stable scope for a continuously authorized request and a trusted check before and after inference. Invalidate on every stop, privacy change or discontinuity. An already executing operation may finish. Treat intermediate features as sensitive and keep them in memory. This experiment grants no permission for OS actions.

[Stream test](stream.py) replays 20 Lucide development scenes with a status change, vertical scroll, horizontal icon shift, withdrawal and return. These are programmatically transformed screenshots. Both timing passes use the same 120 frames. Each uses a different random order within frame and a different control. Points were identical for both methods on every frame, including abstentions. No saved descriptor survived any of 20 revocations per pass. The 60 changed frames reused 2,984/3,054 descriptors.

| Control | Control median ms | Incremental median ms | Median paired difference ms, 95% interval |
|---|---:|---:|---:|
| [Clear cache each frame](evidence/stream.jsonl.gz) | 72.224 | 65.531 | −4.354 [−7.071, −0.673] |
| [No caching machinery](evidence/plain.jsonl.gz) | 66.071 | 59.812 | −6.909 [−8.783, −2.243] |

The CPU timings include JPEG decoding to proposed positions and exclude rendering, capture, transport and action. Intervals resample 20 source scenes as units. The two passes do not establish a speedup for the full application. Regions change much more in other workloads. This detector does more work than the earlier 12-icon model. In the separate transfer run its unadjusted median was approximately 62 ms on spreadsheets vs 25 ms previously and 32 vs 22 ms on editors. Those runs differed in vocabulary and instrumentation.

## Development failures and reproduction

The [first atlas](evidence/initial.jsonl.gz) assumed rows 50 pixels apart. Chromium used 58, so crops drifted away from labels. The development run scored 83/260, 12 wrong locations and 7/220 false proposals. We preserved that run, measured each cell and checked bounds, matching SVG identity, ink and clean borders. A peak-intensity assertion rejected a thin antialiased glyph during rebuilding, so the blank check uses total ink. The [corrected run](evidence/development.jsonl.gz) reached 258/260 with no wrong proposals. It used the same library as the references. Those results are calibration evidence only.

Use Python 3.12, the [parent requirements](../requirements.txt), system Chromium 156.0.8078.79 and Linux. Run from this folder. The evidence audit and unit tests are offline.

```sh
export PYTHONPATH="$PWD/.."
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2
python -B -m unittest test_transfer
python -B verify.py | diff -u evidence/results.json -
```

[Lucide Static 0.468.0](https://www.npmjs.com/package/lucide-static/v/0.468.0) is distributed under the [included license](LUCIDE-LICENSE.txt). The script checks the exact archive digest and renders only the selected artwork with external network access disabled. Run in a fresh directory for refitting to avoid overwriting the frozen files. Download [Tabler as documented](TABLER.md) for an independent reproduction. Run the timing commands in isolation.

```sh
work=$(mktemp -d)
curl -fsSL https://registry.npmjs.org/lucide-static/-/lucide-static-0.468.0.tgz -o "$work/lucide.tgz"
python -B atlas.py "$work/lucide.tgz" "$work/vectors.npz" "$work/dev"
cmp vectors.npz "$work/vectors.npz"
python -B stream.py "$work/dev" "$work/cleared.jsonl"
python -B stream.py "$work/dev" "$work/plain.jsonl" --plain
python -B capture.py "$TABLER_ROOT" "$work/test"
python -B assess.py "$work/test" "$work/results.jsonl"
```

For a fresh threshold fit on development only, copy assess.py, specialist.py and the rebuilt vectors.npz into a separate folder with the same parent module path. Run that copy of assess.py with the development image folder, an unused output filename and --fit. Do not update the stored settings on the transfer data.
