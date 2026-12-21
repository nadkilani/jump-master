# Out-of-distribution timing transfer benchmark (6 unseen workload families)

Tests whether the 48-tree `eta_forest` and `window_forest` models trained on published blocks 0–15 (1,920 measured jobs) transfer to **six workload shapes never present in `timing_worker.ORDERS`**: `thermal_throttle`, `cache_warmup`, `bimodal_stall`, `sawtooth_gc`, `late_collapse`, and `jitter_burst` (60 jobs each = 360 unseen jobs).

## Decision

**Do not ship the trained timing forests (`eta_forest` / `window_forest`); prefer simple parameter-free `trend` (`trial01.timing`) or `recent_speed` as the timing control.**

Both trained forests **underperformed even the 50 ms `fixed` baseline** on unseen workload shapes:
- **`trend`**: **206/360 (57.22%)** — **+4.17 pp** vs `recent_speed` (95% CI [+2.22, +6.67]).
- **`recent_speed`**: **191/360 (53.06%)**.
- **`fixed` (50 ms)**: **176/360 (48.89%)**.
- **`window_forest`**: **173/360 (48.06%)** — **−5.00 pp** vs `recent_speed` (95% CI [−9.17, −0.56]).
- **`eta_forest`**: **149/360 (41.39%)** — **−11.67 pp** vs `recent_speed` (95% CI [−17.22, −6.39]), collapsing to **2/60** on `sawtooth_gc` where `recent_speed` and `trend` hit **58/60**.

## Per-family hit counts (out of 60 per family)

Full outputs in [results.json](results.json).

| Unseen family | `fixed` | `recent_speed` | `trend` | `eta_forest` | `window_forest` | `blend_recent_eta` |
|---|---:|---:|---:|---:|---:|---:|
| `thermal_throttle` | 23 | 25 | **37** | 36 | 28 | 29 |
| `cache_warmup` | 25 | **40** | **40** | 20 | 28 | 35 |
| `bimodal_stall` | 34 | 34 | 34 | **41** | 38 | 37 |
| `sawtooth_gc` | 31 | **58** | **58** | 2 | 32 | 24 |
| `late_collapse` | **34** | 0 | 1 | 13 | 15 | 1 |
| `jitter_burst` | 29 | 34 | 36 | **37** | 32 | 36 |
| **Total (360)** | **176 (48.9%)** | **191 (53.1%)** | **206 (57.2%)** | **149 (41.4%)** | **173 (48.1%)** | **162 (45.0%)** |

## Reproduce

```sh
PYTHONPATH=research/anticipation/sprint24/timing_transfer python -B -m unittest research/anticipation/sprint24/timing_transfer/test_transfer.py -v
python -B research/anticipation/sprint24/timing_transfer/bench.py /tmp/timing_transfer.json
```
