# Which waiting job should get one preparation slot?

**Recommendation** — First try sharing a loaded verifier across outcomes.
If preparation really is scarce, a short history helps allocate it on synthetic
workloads. Keep the predictor in shadow mode. A simple ETA rule still won
on the first Chromium transfers. [Research notes](RESEARCH.md) cover related
systems. [Windows handoff](HANDOFF.md) lists the next experiments.

This directory is standalone. No permissions, product imports, network model,
input injection or control over waits. All training observations are generated.

## Reproduce from the repository root

Use a separate Python 3.12 environment. The pins are for training and scoring.
Only the opt-in download run needs Playwright and system Chromium on Linux.
Omit both download commands and the --downloads argument for a simulator-only run.

```sh
python -m venv .scratch/forecast-venv
. .scratch/forecast-venv/bin/activate
python -m pip install -r scripts/forecast/requirements.txt
python -m unittest scripts.forecast.test_forecast
python -m scripts.forecast.train --per-app 8000
mkdir -p .scratch/forecast
python -m pip install playwright==1.62.0
python -m scripts.forecast.downloads > .scratch/forecast/first.jsonl
python -m scripts.forecast.train --final .scratch/forecast/net.json --downloads .scratch/forecast/first.jsonl
python -m scripts.forecast.downloads --groups 128 --offset 10000 > .scratch/forecast/fresh.jsonl
python -m scripts.forecast.adapt .scratch/forecast/{net.json,first.jsonl,fresh.jsonl}
```

Use Bash for brace expansion. The fixture binds only to 127.0.0.1, runs
eight temporary Chromium profiles at once and checks completed bytes. Its
timings vary. Each row contains a prefix, event and remaining delay in ms.
Keep generated data and weights local. Use new seeds for future blind tests.

## Task and scores

One pending job per episode. The last eight observations supply 16 features
including progress velocity, implied ETA, warnings, distractions and stalls.
No app ID or hidden state. Predict the first event (ready, failed, blocked,
revised including cancellation) and delay in (0,100], (100,500], (500,1000]
or (1000,2000] ms, or quiet through 2 s. Quiet has one cell. Success requires
a simulated commit even after 100% progress. Rates and correlations are
assumptions. The Office profiles share the browser simulator's transition
code. The independently written render queue has a separate observer clock
and reordered readings. Neither measures actual application behavior.

Pick one job and one of the first three branches per group of four. A hit
requires the exact branch in (100,500] ms, assuming 100 ms preparation and
expiry 500 ms from forecast. All other preparations are wasted. Prior
always picks the first job's ready branch here. The ETA rule targets a
300 ms arrival assuming 250 ms to commit, prioritizing completed meters.
The smoothed table bins progress, ETA, busy and warning. Linear uses
multinomial logistic regression. The network has two ReLU layers (32,16)
and 1,361 parameters. Direct fits three boosted binary classifiers to slot
hits. Oracle sees the future. No actual work is dispatched.

### Research journal, 21 December 2026

1. Inspected main 13159a7 and #290, #294, #295, #311 and #337. Tested
   prediction upstream of replay and wakeup. Split by whole app family.
2. Trained on Gmail, Drive, Calendar and Chrome with seed 107. Validation
   used 16k separate web episodes (208). At 8k, 32k and 128k total training
   episodes the network scored 30.44%, 40.67%, 41.38% joint accuracy and
   6.55%, 26.33%, 26.25% useful slots. Early stopping at epoch 10 hurt
   the smallest run. Scaling past 32k barely helped slot choice. Kept
   128k for lower log loss. Skipped a million examples.
3. Froze the portable network and direct challenger after a validation tie.
   Tested Office (8k per app, seed 309), render (24k, 410) and 256 actual
   synthetic downloads (Chromium 156.0.8078.79, median landmark 631 ms).
   No transfers dropped. The last block could be corrupt with no visible
   advance cue. Groups of four share load within batches of eight.

| Useful slots % | Prior | ETA | Table | Linear | Net | Direct | Oracle |
|---|---:|---:|---:|---:|---:|---:|---:|
| Web validation | 8.58 | 14.18 | 21.28 | 24.75 | 26.25 | 26.25 | 46.98 |
| Office | 6.75 | 18.02 | 22.67 | 24.33 | 26.35 | 27.38 | 46.65 |
| Render | 15.37 | 30.42 | 32.52 | 32.62 | 33.58 | 33.07 | 62.60 |
| Downloads | 10.94 | 29.69 | 23.44 | 25.00 | 28.13 | 17.19 | 43.75 |

Net minus direct was −1.03 ± 0.53 percentage points on Office and
+0.52 ± 0.66 on render (approximate paired 95% intervals over 6k groups,
one training seed). Downloads differed from ETA by just one hit in 64 groups.
No browser interval due to shared load. Even if each hit removed 100 ms
with zero contention, the Office gain over the table averages only 3.68 ms
per four-job group. Extending expiry to 1 s raises network hits to 45.85%
but occupies resources longer. No end-to-end latency claim follows.

| Network | Event % | Joint % (table) | Time % | Event ECE | Ready FP / FN |
|---|---:|---:|---:|---:|---:|
| Web validation | 56.64 | 41.38 (38.69) | 50.71 | .011 | 3348 / 725 |
| Office | 50.66 | 40.53 (39.67) | 52.58 | .096 | 4611 / 983 |
| Render | 58.37 | 33.54 (30.48) | 53.55 | .033 | 5837 / 2101 |
| Downloads | 62.11 | 39.45 (44.92) | 67.52 | .042 | 55 / 36 |

Event and timing use marginal argmax, timing only on nonquiet rows. Joint
uses the largest single cell. ECE weights absolute confidence gaps in ten
equal-width bins. FP/FN count wrong ready forecasts and missed ready events.
The network predicted ready for 921 of 4,116 Office failures and missed all
2,991 revisions as top event. Render event accuracy lost to always-ready
(62.33%). The historical six-class Windows prototype has different labels
and data, so its scores cannot serve as baselines.

Linux Xeon Platinum 8573C, Python 3.12.14, one training thread. Network fit
24.49 s. JSON 28,590 bytes, traced Python allocation peak during load 72,342
bytes excluding interpreter. Feature extraction, inference and ranking took
41 / 109 µs p50/p95 over 5k prefixes. All probabilities matched scikit-learn
within 1e-10 absolute. These are local costs only.

### Follow-up on 512 new transfers

Corruption is invisible until the final bytes. A byte verifier helps on
either outcome. We fit logistic recalibration on the first 256 transfers
and evaluated once on fresh IDs 10000–10511. Of 128 groups, only 44 had
any eligible transfer. Choosing separately between ready and failed with
the net scored 35 hits. Summing their probabilities for shared verification
scored 42. Fitting on log ETA alone scored 43. These are opportunities to
reuse work, with no evidence of a real speedup or a meaningful one-hit lead.

At a 25% minimum confidence the raw combined score never spent a slot.
Rescaling its log odds reduced per-transfer Brier loss from .0860 to .0396
and slot ECE from .288 to .062, spending 62 slots for 37 hits. ETA spent
66 for 40 hits (.0407 Brier). Fitting both scored .0395 and 37/62.
Calibrate locally before relying on confidence to allocate resources.
