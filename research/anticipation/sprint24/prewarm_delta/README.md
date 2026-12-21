# Incremental O(delta) AX push vs. full-table pre-warming and event-cold query

Follows up on [../prewarm/README.md](../prewarm/README.md), where full-table pre-warming did not beat `event_cold` on median latency (−1.45 ms) because re-serializing all 240 controls on every mutation dominated reaction time.

Here we test **incremental `O(delta)` mutation push** (`delta_prewarm`): a read-only `MutationObserver` serializes only added/changed nodes (merging into an immutable `ElementTable` in Jump Master's `ElementStore`) and automatically falls back to a full refresh whenever more than 12 controls mutate at once (e.g. bulk layout reorder).

## Decision

**Incremental delta push is a clear, large latency win on warm resident workspaces**—cutting median reaction time **5.2× on 240 controls** (42.70 ms → 8.15 ms) and **7.3× on 1,000 controls** (161.90 ms → 22.05 ms) with **0 wrong clicks**, **0 post-stop reads**, and **100% exact handling of bulk reorders and stops**.

## Paired Chromium results (288 trials total)

48 paired cases × 3 arms per workspace size (40 active including 25% bulk-reorder + 8 stop/revocation trials; rotating arm order; headless Chrome; blocked network routes). Full traces in [results.json](results.json).

### 240 controls (seed `25001`)

| Arm | Active exact | Stops | Reaction p50 | Reaction p95 | Paired Δ vs `event_cold` (95% CI) | Full walks | Nodes serialized | Driver CPU | Wrong / Post-stop |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|
| `event_cold` | 40/40 | 8/8 | 42.70 ms | 49.9 ms | baseline | 40 | 9,600 | 891.5 ms | 0 / 0 |
| `full_prewarm` | 40/40 | 8/8 | 39.35 ms | 71.4 ms | −3.35 ms | 88 | 21,072 | 1,664.1 ms | 0 / 0 |
| **`delta_prewarm`** | **40/40** | **8/8** | **8.15 ms** | **48.0 ms** | **−34.35 ms [−35.45, −33.15]** | **56** | **13,424** | **1,324.4 ms** | **0 / 0** |

### 1,000 controls (seed `25002`)

| Arm | Active exact | Stops | Reaction p50 | Reaction p95 | Paired Δ vs `event_cold` (95% CI) | Full walks | Nodes serialized | Driver CPU | Wrong / Post-stop |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|
| `event_cold` | 40/40 | 8/8 | 161.90 ms | 203.8 ms | baseline | 40 | 40,000 | 3,412.8 ms | 0 / 0 |
| `full_prewarm` | 40/40 | 8/8 | 151.10 ms | 205.0 ms | −10.80 ms | 88 | 87,952 | 6,309.6 ms | 0 / 0 |
| **`delta_prewarm`** | **40/40** | **8/8** | **22.05 ms** | **154.2 ms** | **−139.70 ms [−150.0, −135.2]** | **56** | **55,984** | **4,493.2 ms** | **0 / 0** |

## Caveats and integration boundary

- **Warm resident workspace assumption:** If an initial full walk is still in flight when the mutation arrives (observed in a cold-start pilot on 1,000 controls where the 150 ms initial walk overran a 35–95 ms delay), the observer misses the delta and falls back to a full walk (+85 ms vs `event_cold`). Delta push pays off once a resident window has its initial table warm.
- **Bulk-change fallback:** Reordering 20 controls triggers `added.size > 12`, which falls back to a full walk (visible in the 48.0 ms / 154.2 ms p95 tail, matching `event_cold`'s full walk).
- **Read-only boundary:** Delta push only updates `ElementStore`; clicks still require fresh page authority and matching epoch.

## Reproduce

```sh
PYTHONPATH=research/anticipation/sprint24/prewarm_delta python -B -m unittest research/anticipation/sprint24/prewarm_delta/test_delta.py -v
python -B research/anticipation/sprint24/prewarm_delta/bench.py /tmp/prewarm_delta.json
```
