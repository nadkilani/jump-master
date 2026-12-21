# Speculative local observation pre-warming vs. event-driven cold AX query

Tests the open question from [../live_now/README.md](../live_now/README.md): whether locally pre-warming observations into Jump Master's `ElementStore` closes the unexpected-control reaction gap while preserving fresh page authority, zero wrong clicks, and zero post-stop reads.

## Decision

**Keep event-driven on-demand observation (`event_cold`) as the lean default on fast local trees; do not ship full-table speculative pre-warming on these numbers.**

Across 60 paired cases (180 trials in headless Chrome on a 240-button dynamic workspace, including 10 stop/revocation trials and 20 target-reordering trials):
- **Event wake vs. 50 ms polling** delivered a clear paired latency reduction: **−20.05 ms** median (95% CI [−32.8, −12.1 ms]), cutting p50 from 64.75 ms to 38.25 ms with the same 50 AX reads and lower CPU.
- **Full-table speculative pre-warming vs. `event_cold`** did **not** meaningfully improve median reaction time (**−1.45 ms**, 95% CI [−3.75, +1.3 ms]; p95 67.1 ms vs. 79.3 ms) while costing **2.2× AX reads** (110 vs. 50) and **1.83× driver CPU** (1,887 ms vs. 1,028.5 ms).
- All three arms achieved **50/50 exact active clicks**, **10/10 clean stops**, **0 wrong clicks**, and **0 post-stop reads**.

## Paired Chromium results

Seed `24901`, 60 cases × 3 arms in rotating order (headless Chrome, blocked network routes). Full traces in [results.json](results.json).

| Arm | Active exact | Stops | Reaction p50 | Reaction p95 | AX reads | Driver CPU | Wrong clicks | Post-stop reads |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `poll_50ms` | 50/50 | 10/10 | 64.75 ms | 99.4 ms | 50 | 1,190.2 ms | 0 | 0 |
| `event_cold` | 50/50 | 10/10 | 38.25 ms | 79.3 ms | 50 | 1,028.5 ms | 0 | 0 |
| `speculative_prewarm` | 50/50 | 10/10 | 38.30 ms | 67.1 ms | 110 | 1,887.0 ms | 0 | 0 |

## Takeaway for closing the 403 ms Live gap

Local AX extraction + `Resolver.find()` over 240 controls already finishes in ~38 ms with event wake alone. Pre-warming the full 240-control table before an unexpected control appears mostly burns reads/CPU on the initial distractors; the real 403 ms unexpected-button gap in archived Live trials is dominated by model/frame round-trip latency (or slow Windows UIA walks). Any future pre-warming experiment should test **incremental/delta mutation pushes** (newly added controls only) or **simulated slow UIA walks (100–250 ms)** rather than full-table snapshots on fast DOM trees.

## Reproduce

```sh
python -B -m unittest research/anticipation/sprint24/prewarm/test_prewarm.py -v
python -B research/anticipation/sprint24/prewarm/bench.py /tmp/prewarm_results.json
```
