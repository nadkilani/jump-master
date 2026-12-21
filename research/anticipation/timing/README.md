# When should the local observer look more closely?

This is an offline timing test of one possible use for anticipation. A running export exposes a progress count, and a local observer can afford one 100 ms window at high cadence. Can a forecast place that window around completion with enough time to prepare?

## Method

Each job performs 12 timed batches of real CPU work on synthetic inputs. The operation writes CSV, serializes JSON, compresses bytes with DEFLATE, or encodes PNG or JPEG in memory. Batch counts are constant, random, increasing, decreasing, or end in a burst. Work per unit is roughly normalized using calibration before the randomized run. There are ten jobs per encoder and order combination. The CPU is shared, so clocks include scheduling delays. No idle sleeps simulate work.

At **batch 6** the model receives only the six elapsed wall times and the known total of 12 batches. It predicts remaining milliseconds to the end of batch 12. At batches 3 and 9 we repeat with separate models to study lead time. The primary split withholds each entire encoder in turn. The stress split also removes every training job with the test order. Workload identifiers, order, calibration repeat count, future timings and batch sizes never enter features. Inputs are normalized batch durations, their median, spread, trend and recent mean, plus log average duration. Ridge and extremely randomized trees fit log remaining time. Linear ETA multiplies mean batch duration by batches remaining. Other controls substitute median, recent three, or a training-only prior.

A hit requires completion inside the 100 ms window centered on predicted completion (start clamped to at least 50 ms from forecast), with ≥50 ms actual lead from forecast. The earliest eligible window is [50,150) ms. This fixed baseline was added after an exploratory pass because any earlier start wastes budget on events ineligible for credit. All methods get this same floor when scheduling, with ETA errors measured on raw predictions. All jobs stay in the denominator, including late forecasts with insufficient lead. This is a simulated allocation score. It assumes exact progress, instantaneous inference, and zero wakeup cost. It measures neither user-visible latency nor actual event detection. No observer runs, and there is no action path.

## Reproduce

From this folder with Python 3.12.14 on Linux, install packages in a separate environment.

```sh
python -m pip install numpy==2.3.5 scikit-learn==1.8.0 scipy==1.17.0 Pillow==13.0.0 threadpoolctl==3.6.0
python evaluate.py
python collect.py > fresh.csv
```

The first script reads the recorded `traces.csv` and should reproduce `results.txt`. To test new hardware, use a separate copy of this directory and replace its traces with `fresh.csv`. Recollection uses seeded inputs and schedule with machine-dependent calibration and elapsed times. The recorded run used a shared Xeon Platinum 8573C cloud host. Bootstrap intervals resample paired job outcomes at fixed out-of-fold predictions. They do not account for overlapping training sets or uncertainty across new encoders, workloads or hosts.

## Findings

Median total job time was 175 ms. At midpoint 192/250 jobs still had ≥50 ms remaining. The table shows mean absolute ETA error in milliseconds and number of qualifying hits out of all 250 jobs.

| Method | Unseen encoder MAE | Hits | Unseen encoder and order MAE | Hits |
| --- | ---: | ---: | ---: | ---: |
| Earliest eligible window | 82.12 | 120 | 82.12 | 120 |
| Linear | 75.86 | 110 | 75.86 | 110 |
| Recent three | 64.02 | 119 | 64.02 | 119 |
| Ridge | 61.73 | 128 | 76.21 | 110 |
| Trees | 61.56 | 128 | 79.85 | 104 |

Ridge gained 7.2 percentage points over linear extrapolation on held-out encoders (paired job interval +2.4 to +12.0). Its 3.6 point gain over the recent three was inconclusive (−0.4 to +7.6). With unfamiliar order, ridge lost 3.6 points to the recent three (−6.8 to −0.8). Shrinking batches explain much of the apparent win over linear. That slice fell from 15 hits to four when the pattern was withheld. The simulated burst score also exposes a trade-off between forecasting early enough and predicting precisely. At batch 3, the fixed window already beat ridge (126 vs 121). At batch 9, only 117 jobs retained enough lead.

Keep recent-three ETA and the earliest eligible window as cheap controls. Before funding a larger timing model, collect independent device runs with realistic asynchronous progress, plateaus, cancellation and missing updates. Test explicit phase information or progress in bytes on the late-burst failures. The present runs finish every job, use a common size distribution by design, and cannot estimate error or cancellation risk.
