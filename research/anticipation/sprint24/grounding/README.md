# Local icon grounding and one-frame preparation

Research component, 21 December 2026. Given a synthetic screenshot, propose the center of a named icon or return no point. The default [compact checkpoint](compact.npz) is 133,703 bytes and runs on CPU with NumPy, OpenCV and Pillow. There is also a [CNN checkpoint](icons.npz) of 203,300 bytes. Both contain numeric arrays only. Neither needs a hosted provider. Both are trained from original synthetic drawings. No Echo weights, private screens, product records or captured user behavior contributed to training.

The vocabulary is **search, close, add, menu, back, download, star, more, trash, calendar, folder, check**. Exact string keys only. This prototype cannot read documents, ground arbitrary phrases, resolve user intent or establish whether acting is safe. The task is icon localization at one scale. These numbers do not compare with Echo's real Windows targets or with ActTempo.

See the [24-command transfer experiment](transfer/) for results on independent icon artwork and changed-region processing. It is a separate development candidate.

## Read-only demo

Use Python 3.12 in an isolated environment with system Chromium at /usr/bin/chromium. Commands below start in this directory. The demo renders synthetic mail and answers all twelve requests with a single local inference. A null result means abstention. The demo never clicks.

```sh
python -m pip install -r requirements.txt
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2
python -B -m unittest test_engine test_adapter
python -B demo.py
python -B report.py | diff -u evidence/results.json -
```

[IconGrounder](adapter.py) provides the same async locate(target, frame) shape as the existing resolver plus prepare(frame) and invalidate(). Supply a trusted current(frame) callback that rejects frames with stale ownership, missing capture rights or a changed request. Scope includes request, generation and window. Only exact JPEG bytes within the same scope reuse cached positions. Call invalidate immediately on privacy withdrawal, interruption, stop or lost continuity. The adapter checks authority again after inference and discards in-flight results. A running native computation can finish. The cache retains a digest and points, never an action grant. The adapter does not register itself with the Windows runtime. The host must also invalidate its own caches and independently recheck authorization and target identity at dispatch. Never trust page attributes as evidence of user consent.

## How it works

1. [Generate](synth.py) 16,000 training and 1,600 diagnostic crops with seeded Pillow primitives, varied scale, line weight, placement, borders, light and dark colors, text, partial glyphs and unrelated symbols. Each set has 25% distractors. No screenshot label enters training.
2. [Propose](locate.py) centers from local grayscale gradients at three contrast and grouping settings. Reject excessive candidate counts. Normalize central 32×32 patches for contrast polarity. Classification is batched across candidates. No DOM or layout identifiers enter this step.
3. The [compact model](hog.py) learns 48 prototypes per icon and 160 for negatives through ten rounds of cosine clustering. Store each 324-dimensional gradient histogram as unsigned bytes. Score by similarity-weighted votes from five neighbors. The full nearest-neighbor control keeps all 16,000 templates. A separate linear ridge control fits those same features. The [CNN](model.py) uses three convolution blocks with pooling and a 64-unit hidden layer. [Ten fixed epochs](evidence/learning.jsonl) ended at 1,599/1,600 diagnostic crops. Crop recognition alone misses localization failures.
4. Score the top class at each point. Abstain below the frozen score or when another spatially distinct candidate nearly ties. Scores are model-specific, uncalibrated and never imply a probability of safety. Tune the two cutoffs on development screens only. [Plan](PLAN.md) and [frozen settings](cutoffs.json) are committed before held-out evaluation.

## Independent Chromium evaluation

Another worker drew the [browser SVGs](scenes.py) independently of the training generator. The grader requires a point inside the actual button rectangle, with no padding. Each of 32 development frames and 32 transfer frames gets all 12 queries. Each frame contains two unrelated icon distractors. Mail and drive are for calibration. Calendar has a new layout and some distinct shapes, with vocabulary, technology, styling and viewport shared. All screenshots use 640×400 at device scale 1, JPEG quality 90 in Chromium 156.0.8078.79. Query rows in a scene are correlated. This is a one-time component transfer test. Final sprint checks remain sealed.

| Frozen method | Dev hits /307 | Dev proposals on absent targets /77 | Calendar hits /293 | Wrong position on present targets | Calendar proposals on absent targets /91 |
|---|---:|---:|---:|---:|---:|
| Compact prototypes | 307 | 1 | 268 | 0 | 4 |
| CNN | 290 | 0 | 246 | 0 | 1 |
| Full nearest neighbors | 306 | 0 | 267 | 0 | 0 |
| Linear ridge | 281 | 3 | 250 | 2 | 3 |

The compact model was selected before transfer. Its one extra hit over full retrieval cost four false proposals. No overall accuracy win over the full baseline. Its main benefit is size. The full float32 template matrix alone uses 20,736,000 bytes in memory. The two models use the same proposals, which covered just 268/293 calendar targets. Every one of the 25 missed candidate sets was a “more” button. Don't train a larger classifier to fix a missing proposal. Test shape coverage on new development artwork. Do not use calendar to select another checkpoint.

[Early neural probe](evidence/pilot.jsonl.gz) · [Second exploratory comparison](evidence/round2.jsonl.gz) · [Development](evidence/dev.jsonl.gz) · [Calendar](evidence/test.jsonl.gz) · [Audit](evidence/results.json)

## Did anticipation reduce wait?

[Local profiling](evidence/profile.jsonl) measures from in-memory JPEG bytes through all twelve proposals. On 32 development frames, warmed and shuffled per frame, compact median/p95 was 17.957/26.052 ms. CNN was 26.520/47.386 ms. The environment was Linux CPU with a four-core quota, no GPU. No browser capture, cold start or language understanding is included in those numbers.

[Browser scheduling](timed.py) starts all arms with two screenshots of an already loaded synthetic page. A request arrives 40, 100 or 160 ms after the second frame. The identity of the requested icon is withheld from the model until that event. Reactive waits, eager always computes all points and stable computes them only on two byte-identical frames. The synthetic burst history is deliberately correlated with a later change, with a 25% flip probability. Stable is a heuristic. No learned prediction of request time or intent is claimed.

Each schedule pairs 48 cases in randomized arm order. The 24 positive requests include movement and theme changes. The other 24 include occlusion, ambiguity, absent targets, early cancellation, privacy withdrawal and a stop at dispatch. All arms obtain a fresh screenshot after positive requests. Generation and byte identity must match for reuse. An independent synthetic verifier checks the grant, request, unique target, stop flag and hit test before invoking the local fixture's button. The grounder sees no verifier evidence. The guard deliberately knows the target identity. On a real machine, untrusted page labels cannot grant permission.

| Strategy | Request to outcome median ms, first / second | p95 ms, first / second | Exact receipts per run | Inferences per run | Unused precomputations per run |
|---|---:|---:|---:|---:|---:|
| Reactive | 104.1 / 96.8 | 260.0 / 189.8 | 22/24 | 40 / 40 | 0 / 0 |
| Eager | 78.9 / 75.2 | 134.7 / 133.8 | 22/24 | 56 / 56 | 16 / 16 |
| Stable | 82.1 / 86.4 | 163.4 / 179.7 | 22/24 | 48 / 47 | 8 / 7 |

Timing includes two missed requests per arm in each run. Full elapsed time including acquiring the two earlier screenshots and waiting for the simulated request had medians of 308.9 / 315.0 ms for reactive, 279.0 / 338.3 ms for eager and 299.3 / 324.6 ms for stable. Aggregate driver CPU from the beginning of the lead interval across all 48 cases was 1.32 / 1.48 s for reactive, 1.73 / 1.92 s for eager and 1.58 / 1.55 s for stable. This excludes the Chromium and Playwright processes.

**Decision.** No promotion for predictive scheduling. The paired median eager minus reactive wait differences were −22.5 ms [−51.4, +5.8] and −12.6 ms [−35.1, +9.6]. Stable minus reactive differences were −21.6 ms [−45.1, +4.9] and −1.6 ms [−12.2, +20.0]. Intervals are descriptive 95% bootstrap intervals using 5,000 within-schedule resamples of the 24 paired positive requests. Stable saved work vs eager but didn't beat it on latency. Synthetic wait measures are time to a local receipt or abstention. They include screenshot acquisition, inference, verifier and browser transport, excluding speech and planner calls. No claim about general consumer PC latency follows.

Across both schedules each arm got 44/48 requested actions and no receipts in 48 challenge cases. The guard rejected covered and duplicate targets. No additional screenshot was taken after early cancellation or privacy withdrawal. Late stops were injected synchronously at the last gate. This is not evidence about delivery of queued asynchronous stops. See the separate [queue counterexample](../locality/). All [first](evidence/wait1.jsonl.gz) and [second](evidence/wait2.jsonl.gz) observations are retained.

**Failure analysis.** [Replaying all eight color-change cases](evidence/contrast.jsonl) exposed four abstentions in the drive layout under CSS inversion. The grayscale range inside the four missed boxes was 4, 46, 49 and 4 out of 255. The same specialist found all eight targets before inversion and under ordinary light/dark theme swaps. No scores were replaced. This isolated diagnostic does not establish robustness to arbitrary low contrast.

## Rebuild and audit

The default demo needs no PyTorch. For training and multi-model scoring, additionally install CPU PyTorch 2.8.0 from its official CPU wheel index. Use the CPU and thread limits above. Pillow uses its embedded font. This run's original training environment used NumPy 2.3.5. The isolated scoring environment uses 2.2.6 to satisfy OpenCV's declared dependency range. The prototype file regenerated byte-for-byte with both. Other platforms can produce numerical or font-rendering differences. Keep output paths fresh.

```sh
python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
work=$(mktemp -d)
python -B synth.py "$work/crops.npz"
python -B train.py "$work/crops.npz" "$work/icons.npz" > "$work/learning.jsonl"
python -B compress.py "$work/crops.npz" "$work/compact.npz"
python -B render.py "$work/dev" dev
python -B evaluate.py "$work/dev" "$work/crops.npz" "$work/icons.npz" "$work/compact.npz" "$work/settings.json" "$work/dev.jsonl" --fit
```

Use the stored test decisions for audits. For an independent reproduction of the fixed transfer test use the frozen model files in this folder and the recorded settings. Do not refit on those frames. Run latency commands one at a time without training or other concurrent work.

```sh
python -B render.py "$work/calendar" test
python -B evaluate.py "$work/calendar" "$work/crops.npz" icons.npz compact.npz cutoffs.json "$work/calendar.jsonl"
python -B profile_models.py "$work/dev" "$work/profile.jsonl"
python -B timed.py "$work/first.jsonl" 27400
python -B timed.py "$work/second.jsonl" 28400
python -B contrast.py
```

The deterministic score audit reads committed evidence. Timing reruns create new observations and will vary. Hardware and frame size matter. No personal data, remote inference, automated task authorization or new product dependencies are needed for the demo.
