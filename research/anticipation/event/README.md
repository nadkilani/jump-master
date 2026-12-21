# Does remembering uncertain evidence improve next-event forecasts?

**Yes within the simulator.** Boosted trees on six observations beat a trained lookup using the latest known value of each channel by 6.66 percentage points (paired 95% interval +5.86 to +7.39). A mechanism-informed Bayesian filter matches the trees. A shortcut based on workspace appearance makes the model brittle.

Run in this directory with Python 3.12.14, NumPy 2.3.5, scikit-learn 1.8.0 and SciPy 1.17.0 in an isolated research environment.

```sh
python forecast.py
python stress.py
```

Both runs train from scratch on one CPU thread and replace their corresponding reports, [results.json](results.json) and [stress.json](stress.json). No network, user data, runtime integration or actions. The output probabilities cannot establish completion or authorize anything.

## Forecast definition

Every independently generated job has three hidden bits indicating a conflict, a resource or permission problem, and a connectivity problem. Each can refresh at each tick. The model sees noisy positive, negative or missing indicators for each bit over six ticks. A further transition and a possible surprise failure intervene before the result. Rejection or disconnection causes error, otherwise conflict triggers review, otherwise ready. This is an **event-only** forecast. No timings, pixels, cancellation, action policy or joint timing score are measured.

* Train on 8,000 synthetic jobs each for Chrome download, Drive copy, Excel export and Gmail draft sync. Score 4,000 each for Word Save As, Calendar reservation and PowerPoint publish. Names identify hypothetical profiles with distinct rates of failure, churn, missingness and noise. They share a simulator and have no measured connection to real apps.
* The snapshot table uses all 27 joint patterns from the final tick with Laplace smoothing. The last-known table carries each channel forward first. History trees use the last value, age, number of reads and number of positives per channel. Theme adds a categorical code correlated with initial risk, then the same model sees the same traces with the code reversed.
* The exploratory filter follow-up assumes the simulated transition structure and 2.5% surprise rate. It estimates prevalence, refresh and read noise from means and lagged covariances without labels. Pooled uses training traces. Adapted uses 500 separate unlabelled examples per new profile, a different information budget. Neither filter reads theme or test labels.

| Method | Accuracy | Balanced accuracy | Log loss ↓ | Top-label ECE ↓ |
| --- | ---: | ---: | ---: | ---: |
| Training prior | 51.92% | 33.33% | 1.032 | .065 |
| Snapshot table | 63.46% | 56.33% | .851 | .043 |
| Last-known table | 66.43% | 64.77% | .785 | .042 |
| History trees | 73.08% | 67.77% | .678 | .045 |
| Pooled filter | 73.44% | 67.89% | .667 | .056 |
| Adapted filter | 73.99% | 68.88% | .657 | .037 |
| Trees with theme | 74.83% | 71.09% | .657 | .037 |
| Same trees, theme reversed | 69.18% | 65.72% | .724 | .059 |

The pooled filter advantage over history trees is inconclusive (−0.03 to +0.73 pp). Intervals use 2,000 paired bootstrap resamples within the three fixed profiles. They exclude training uncertainty and variation across new tasks. ECE uses ten equal-width confidence bins. The report also includes the sum of squared probability errors per example and the coverage and precision of forecasts at confidence ≥0.90.

**Look at failures.** Of 1,194 traces with all channels missing, history trees get 47.15% correct, identical to always guessing ready. Theme accuracy collapses from 63.57% to 18.26% there after permutation. History trees at ≥0.90 confidence cover 26.33% overall with 89.81% precision, but precision is only 82.4% on Calendar. Neither global confidence nor visual context is a dependable gate.

## Transfer to a different mechanism

After the first comparison, I froze the methods and added a separate shared-folder contention simulator. Concurrent uploads drain finite capacity, name collisions persist, and outages last multiple ticks and suppress whole snapshots. A low-capacity flag warns one slot early. The same abstract interface remains. Scores below are from 12,000 new jobs (5,961 ready, 2,061 conflict, 3,978 error).

| Method | Accuracy | Balanced accuracy | Log loss ↓ | Top-label ECE ↓ |
| --- | ---: | ---: | ---: | ---: |
| Snapshot table | 67.72% | 63.15% | .727 | .030 |
| Last-known table | 74.68% | 73.72% | .652 | .053 |
| History trees | 76.78% | 73.45% | .607 | .083 |
| Pooled filter | 77.92% | 74.86% | .593 | .074 |
| Filter with 500 unlabelled support jobs | 78.35% | 75.32% | .568 | .032 |

Here the tree gain shrinks to 2.10 pp and **balanced accuracy declines** versus last-known. The pooled filter wins both accuracy metrics against last-known but calibration gets worse. Adaptation improves calibration in this example. It also halves the coverage above 90% confidence.

Next, test whether these abstract warning channels are observable in disposable apps. Compare the filter against last-known using only exposed indicators, with realistic stale reads and explicit missingness. Track minority error recall and worst-task calibration alongside accuracy. Require fresh independent confirmation of every outcome, including for high-confidence predictions.

## Portable prototype

[stream.py](stream.py) implements the pooled filter with five fitted numbers in [params.json](params.json) and a fixed simulated surprise rate. The Python standard library is sufficient for inference. Pass only synthetic three-flag observations in the order conflict, rejection, disconnection. Each is 0, 1 or −1 for missing. The filter retains three probabilities plus scope and clock bookkeeping. It yields one distribution at tick six and drops the state. If all evidence is missing the distribution is a prior, with no basis for a notification.

Run `python check_stream.py` to fit the parameters again, verify agreement within 1e−12 on all 12,000 test jobs and check cancellation, scope change, invalid input, stale ticks, expiry and one-shot behavior. Use `--export` to replace the parameter snapshot. One Linux cloud run on a Xeon Platinum 8573C took 1.318 / 1.902 / 16.209 μs per update at p50 / p95 / p99 across 72,000 calls. This times only the Python method on prepared tuples. It excludes sensing, indicator extraction, startup, queueing, a trusted watch, delivery and verification. No host integration is provided. The caller must revoke immediately on any invalidation. Clearing Python references provides no guarantee of memory zeroization.
