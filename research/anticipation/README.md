# Jump Master anticipation research · first evidence review

**Recommendation.** Keep a small local belief over possible outcomes. Use application events as the primary wake-up. Forecasts may precompute a few descriptions or prioritize a local observation, always subject to the existing privacy budget. A fresh read and independent evidence decide what happened. The most valuable new data would pair a visible precursor with an independently verified outcome in a disposable application.

This directory is self-contained offline research. It changes no Windows code, releases, protocols or permissions. The trained [streaming estimator](event/stream.py) is a research reference. Its synthetic warning channels have yet to be established in real applications.

## Evidence and decisions

| Study | Main finding | Decision |
|---|---|---|
| [Event history](event/README.md) | 32k training simulations, 12k held-out profiles. A three-probability filter got 73.44% vs 66.43% carrying the last known readings forward. A different shared-folder simulator gave 77.92% vs 74.68%. | Retain uncertainty and missingness. Test actual warning availability before scaling. |
| [Measured work](timing/README.md) | 250 timed synthetic exports. With both encoder and batch ordering withheld, ridge placed 110/250 completions in a 100 ms observation window vs 119 for recent speed and 120 for a fixed window. | Include fixed timing and recent speed in every comparison. |
| [Joint forecasting](joint/README.md) | A new 32k synthetic training set and 12k test imports. The joint mode lost to independent forecasts on oscillating speed and to plain rate timing on deferred errors. Timing calibration helped on new draws from known mechanisms. | Preserve the best marginal event forecast. Evaluate a separate timing policy with and without prior synthetic runs of that task. |
| [Browser interventions](browser/README.md) | 196 distinct control activations across eight actual open-source implementations. The initial model lost to a semantic rule 50/75 vs 51/75. After inspecting failures, enclosing labels and a geometric fallback reached 63/75 vs 60/75 for the improved rule. A fresh editor tied 23/31. | Improve accessibility extraction. Measure worst-app recall and precision at a stated coverage. No advantage established on the fresh editor. |

These experiments cannot reproduce or exceed the reported +4.64 percentage points on the original benchmark. The machine-local brief, generator, weights, split and journal were unavailable here. Different event definitions, observation horizons and data distributions preclude a numerical comparison. No commercial product, Windows desktop, signed-in account, paid service or Colab session was used. No claim of 95% general visual understanding or sub-100 ms response.

## Where this fits

The cloud checkout starts at fd73a24. Read the [Windows plan and sprint findings](https://github.com/nadkilani/jump-master/blob/97805b973e32f5a71f003c618dca74bde6b3dc87/docs/windows/anticipation.md), [offline browser fixture](https://github.com/nadkilani/jump-master/tree/cce0d4b215a022bb5695196ccfac2a93e21d9d8b/scripts/anticipation_fixture), and [transient history tests](https://github.com/nadkilani/jump-master/blob/ea2468009e79a67a3db60c86fef101c5512fbb1c/tests/test_live_change_memory.py) on their respective branches. On inspected main 13159a7, ControlWatch looks for an enabled button in one process, the Rust client varies refresh frequency and Gemini Live caps images at one per second. The WPF probe in the plan caught 45/45 messages with events vs 30/45 with polling. Five invalidated Edge scenarios later showed completion text. This makes wake-up quality and trusted cancellation central to any model comparison.

See [literature and reusable implementations](literature.md), the [initial browser protocol](protocol.md) and [handoff](handoff.md). Local research ownership ends at offline model outputs.

## Roadmap and promotion criteria

| Level | Work and explicit evidence gate |
|---|---|
| Base · observable states | Recover the original experiment and freeze a common scorer. Generate fresh, disjoint document families for Chrome downloads, Gmail draft sync, Drive conflicts, Calendar collisions and Office save/export. Use mock services and disposable profiles or Windows VMs. For each precursor measure accessibility availability, crop readability, first visible change, verified receipt and disappearance. Require error attribution across capture, recognition, timing and verification. |
| Base · decision value | Randomize matched runs against event subscriptions with bounded coalescing and fallback polling, then add preparation. At equal reads and CPU, require a positive paired lower confidence bound on useful preparations and no loss of class recall or verified task success. Include no-change, abort, stale scope and unknown identity. Hold out entire implementations, versions, languages, DPI and task templates. Resample at workflow level. Keep a sealed replication set. |
| Stretch · continuous perception | Fuse bounded accessibility deltas, changed tiles and local OCR. Compare full refresh, top-k changes and small text-aware crops under animation and CPU load. Use a per-watch queue with one outstanding refresh, short-lived event summaries and no persisted content. Measure misses at 30–500 ms durations, tail latency, peak memory, idle watts and extra provider frames. Aim for ≥95% per-class recall on a declared event vocabulary, with abstentions in the denominator, and p95 <100 ms visible change to verified local feedback on named consumer hardware. |
| Stretch · learning | Train a censored competing-risks model on observable prefixes only, plus a tiny temporal encoder and a separately calibrated timing head. Test output distributions under unseen phase schedules. Evaluate frozen multimodal teachers on actual residual errors. Use existing free compute for distillation only after demonstrating a teacher advantage on a sealed synthetic set. Require cost per verified completion and cloud calls to fall without more interventions. |
| Exceptional · predictive desktop | Build a library of action-conditioned state transitions from resettable replicas of high-use applications. Predict typed deltas, regions, deadlines and invalidators for the best two futures. Compare against preparing everything and preparing nothing with identical resource caps. Distinguish similar-looking documents using trusted scope, never guessed identity. |
| Exceptional · orchestration | Coordinate read-only workers in separate disposable environments on a shared supplier comparison, spreadsheet and review task. Give each a private output area and a versioned dependency graph. Cancel descendants on upstream change. One verifier reconciles independent receipts. Leave all side effects and user consent to the app owner. Measure wall time, redundant work, stale results and cost vs one warmed worker. |

**Competition protocol.** Start with pinned ActTempo inputs and the Windows plan's 100-task suite, 20 each for transient changes, spoken corrections, forms, Office and background research. Three randomized repetitions per product, reset before each attempt. Use comparable foreground operation and disclose OS, hardware, app version, model tier, costs and unsupported tasks. Score success, timeouts, interruptions, last input after stop, unnecessary cloud calls and p50/p95 to first useful feedback and verified completion. Report paired speed on joint successes alongside all-attempt success. The within-Windows anticipation on/off comparison isolates the contribution of this work. Stop on any unauthorized action or observation.

**Safety contract.** Never collect personal desktop traces. Only the trusted host can bind an active request to an opaque document, process, window, share generation and monotonic deadline. Revoke on hold, stop, mismatch, expiry or unknown scope, discard queued and late work and require a new request. Prediction has no path to input, notification, file operations or authority. Independent verification and existing permissions remain mandatory even at probability one. Any future implementation must check again before delivery.

At each two-hour interval of active research, record the strongest counterexample, cost per useful result and the next falsifiable change in the journal. Retire proposals that fail strong controls. The first review favors observable context and timing calibration over larger models.

## Replay

Use a separate Python 3.12 environment. From this directory run

```sh
python -m pip install -r requirements.txt
python verify.py
python event/check_stream.py
```

Verification retrains and compares eight reports using the frozen synthetic features and measured traces in a temporary directory. The streaming check also measures machine-dependent inference time. Regeneration instructions live with each experiment. The browser run requires npm and Chromium only for new data. Keep changed labels and machine-dependent timings in a new snapshot. All exact numbers here refer to the checked-in snapshot.
