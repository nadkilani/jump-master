# Anticipation sprint journal

## 21 December 2026, first block

Main 13159a7 still reports 0.5.19. Stacked on #341 (a4f1061). Reviewed the
benchmark notes, Live wait path, #337 and two secondary Skydive sources.
See [method](README.md). Use this branch for later experiments and retain
the reference implementation. These are development results.

**Hypothesis.** Waking on a DOM change can avoid waiting for the next
50 ms observation. A scheduler trained on the probability of needing a
shared verifier could recover opportunities missed by shortest ETA.

An initial smoke run failed all 20 policy attempts. The fixture compared
a DOM dataset string to an integer. Made receipt types consistently strings
and ended the workflow timer at the last handler, excluding time until
Python noticed completion. Reran from scratch. Chromium 156.0.8078.79,
Python 3.12.14, Xeon Platinum 8573C, four CPU quota. Use README commands
with the seeds below. Labels and events are synthetic.

| Seed and policy | p95 ms | Workflow ms | Exact ≤500 ms | Revised ≤40 ms | Slot recall | Reads |
|---|---:|---:|---:|---:|---:|---:|
| 1729 poll + ETA | 56.1 | 497.7 | 52.22% | 77.50% | 415/802 | 1054 |
| 1729 event + boosted | 8.3 | 386.3 | 96.67% | 100% | 579/802 | 1099 |
| 1731 poll + ETA | 54.3 | 496.15 | 56.67% | 65.00% | 400/777 | 1059 |
| 1731 event + boosted | 9.0 | 387.05 | 97.78% | 100% | 544/777 | 1100 |

Across both seeds, p95 fell from 55.5 to 8.6 ms, a paired 95% bootstrap
interval of −48.2 to −45.7 ms for the change. Median workflow duration
fell from 496.45 to 386.55 ms (−116.95 to −104.30). Deadline success rose
from 98 to 175 of 180 (+36.11 to +49.44 percentage points). Corrected
success rose from 57 to 80 of 80 (+18.75 to +38.75 points). All 20 stops
per policy preserved the expected prefix. Zero wrong, unsafe or refused
proposals. Event used 2,199 observations versus 2,113. Keep event as the
incumbent, with a cost caveat. Timers dominate overall workflow length.

Slot recall rose from 815 to 1,123 of 1,579 opportunities. Boosting still
wasted 2,877 of 4,000 slots. Additional slots-only smoke seed 1730 gave
445 versus 548 of 777. Do not infer real transfer gains from simulations.
The separate #341 download trials favored ETA by one opportunity.

## Queue for subsequent runs

1. Reduce redundant observations while preserving the independent gate.
   Compare with event as well as poll. Check CPU and p95 on matched blocks.
2. Try better history features for missing progress, retries and conflicting
   signals. Model conditional verifier utility and keep training web-only.
   Report which profiles regress. Compare against boosted and ETA.
3. Test correction races, transient controls and noise in separate stress
   fixtures. Guard against harness artifacts. Challenge optimistic timing
   with actual loopback downloads and new synthetic byte patterns.
4. Prefer risky experimental ideas that address observed misses to more
   tuning on saturated scores. Keep raw results local, document negative
   findings and update this queue. Preserve the final blind split.

## 21 December, 02:08 UTC — empty-state coalescing

Starting revision 1f87182. The first event policy returned a Python snapshot
after each transition into waiting. Tested keeping that observer active
until a non-idle change, stop or watchdog. Browser fixture, guarded dispatch,
timers, score definitions and scheduler unchanged. Added a transient status
test with a text-only failure, pause and stop while apparently idle.

[Independent Skydive trials](https://github.com/earakely-scale/agentenv-cua-driver-bench/pull/18)
report 41/50 passes on macOS foreground with automatic review handling.
Their [G03](https://github.com/earakely-scale/agentenv-cua-driver-bench/blob/8ac2bdd371276b7253bb080e4b39d92496925348/tasks/macos-skydive-cdb-g03-foreground.json)
scored 0/5 and required distinguishing duplicate, conflicting and exact
invoice matches across three applications. No causal breakdown or applicable
reaction-time distribution. A useful future stress case is a late source
correction after two apparently matching updates. Keep all data synthetic,
use inert local records and require separate current evidence for each.

The unrelated [open-skydive PR #23](https://github.com/Yanhu007/open-skydive/pull/23)
challenges a completion claim after navigation alone. Treat this as an
implementation idea for an adversarial case. It provides no OpenAI results.

Run from the repo root with the README environment. The raw files stay local.

```sh
mkdir -p .scratch/s24
for seed in 1732 1733; do
    python -m scripts.sprint24.bench --seed "$seed" --trials 100 --raw ".scratch/s24/p$seed.json"
done
python -m scripts.sprint24.paired --base event --candidate coalesce .scratch/s24/p1732.json .scratch/s24/p1733.json
```

| Seed and observer | p95 ms | Workflow ms | Exact ≤500 ms | Revised ≤40 ms | Slot recall | Reads | Python CPU ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1732 poll + ETA | 54.6 | 499.3 | 51.11% | 65% | 432/778 | 1056 | 1694.82 |
| 1732 event + boosted | 9.1 | 398.2 | 94.44% | 100% | 582/778 | 1100 | 1300.88 |
| 1732 coalesce + boosted | 10.4 | 402.4 | 90% | 100% | 582/778 | 620 | 1086.55 |
| 1733 poll + ETA | 54.3 | 496.65 | 56.67% | 70% | 424/807 | 1064 | 1536.74 |
| 1733 event + boosted | 6.6 | 380.3 | 95.56% | 100% | 579/807 | 1100 | 1168.26 |
| 1733 coalesce + boosted | 7.9 | 381.7 | 94.44% | 100% | 579/807 | 620 | 952.45 |

All 600 trials matched, including 60 exact cancellation prefixes. No unsafe
or refused proposals. The scheduler used all 4,000 slots and wasted 2,839
(boosted) or 3,144 (ETA). Coalescing saved 4.8 Python deliveries and 2.15
driver CPU ms/job (paired 95% interval 1.75–2.59 ms). It lost 5 of 180
on-time completions versus event (−2.78 points, interval −5.56 to −0.56).
Pooled p95 changed by +0.4 ms (−0.8 to +3.1), median by +2.35 ms
(−4.35 to +10.55), correction success unchanged. Retain event. No further
optimization of empty waiting states without evidence of driver contention.

## 21 December, 02:13 UTC — progress history

Starting revision bbd5e9f. Keep the same web-only 32k training episodes,
classifier, seed and eight-sample window. Add six features describing
the last reliable reading, its age, time on the current plateau, drop from
peak, advance count and largest advance. Exclude missing meter samples
and distracted observations without a busy signal from these summaries.
Preserve all original inputs. The selector never decides an outcome.

```sh
python -m scripts.sprint24.slots 1732 1733 1734 1735 1736 1737
python -m scripts.sprint24.slots 1738 1739 1740 1741 1742 1743
```

Only the fifth measure varies. The other four remain the event rows above.
Each block spent 12,000 slots. The 95% intervals resample 6,000 matched
pairs of four-job groups 2,000 times. Each pair contains all eight profiles.

| Development seeds | Opportunities | ETA hits | Boosted hits | History hits | History gain in points |
|---|---:|---:|---:|---:|---:|
| 1732–1737 screen | 4800 | 2530 | 3486 | 3554 | +1.42 [0.65, 2.11] |
| 1738–1743 replication | 4805 | 2588 | 3467 | 3499 | +0.67 [−0.13, 1.43] |

History wasted 8,446 and 8,501 slots. The screen took roughly 12 vs 8 µs
per job in batch including feature extraction. The replication gained 189
hits but lost 157. Attributing each hit by replaying the same profile
permutations from `_jobs` gave net gains of 27 Word, 13 Gmail, 9 media,
8 PowerPoint, 5 Chrome and 2 Excel, with losses of 20 Calendar and 12
Drive. The model only sees observations. These counts describe competition
for the same slot across profiles, not independent accuracy by application.

**Decision.** Keep the original boosted scheduler. The extra history is
promising but its replication is inconclusive and its cost is higher.
Next try modeling uncertainty separately for absent meters and stale meters.
Compare against both existing models. Start with development seed 1744.
Keep the blind split sealed. The two-hour review is due around 03:25 UTC.

## 21 December, 02:20 UTC — use the time between reviews

At b5b84fe hourly starts left long gaps. The existing schedule now checks
every 15 minutes until the original deadline. A separate local worker
started at 02:21:51 UTC. Phase one isolates sparse and stale progress.
Two controls and six alternatives train on the same 32k web episodes.
Use the unchanged slot benchmark on clean data. Auxiliary stress tests
mask 35% of progress readings or replay a reading up to four samples old,
preserving times, other fields and outcomes. Each model gets one slot per
four jobs. No benchmark results have been promoted from this search.

**Worker handoff.** From the repo root, inspect
`tail .scratch/s24/pipeline/log` and the latest score files. The scheduling
helper is local in `.scratch/s24/worker.py`. If interrupted, run
`bash .scratch/s24/start.sh` to resume. A file lock prevents duplicates.
Check progress every review. If the log says complete, use results to design
and launch the next distinct workload before the next gap. Do not overwrite
existing batches or retrain identical models just to fill time. Before a
timed browser benchmark create `.scratch/s24/pipeline/pause` and wait for
the worker to finish its current batch and release the lock. Remove that
marker and resume afterwards. The launcher enforces a 00:41 UTC cutoff on
22 December, before the final blind run. Preserve the deadline if replacing it.

Reproduce individual scores with
`python -c 'from scripts.sprint24.uncertainty import experiment; print(experiment(1744))'`.
Development seeds 1744–1753 screen all variants. Rank the six alternatives
by twice clean hits plus missing and stale hits. Freeze the top two alongside
base and history for 1754–1773. Transfer to twelve batches of 64 groups
via scripts.forecast.downloads, offsets 30000 + 256 times the batch index.
Use experiment with the chosen names and transfers path for each batch.
Keep these separate from the five fixed benchmarks. No other timed
measurements during collection. Retain a record of stalls and dropped jobs.

## 02:26 UTC — first sparse-meter replication

At 94dcb34 the ten screening seeds selected masked and robust_masked.
On twenty separate development seeds, each policy spent 40,000 slots.
Of those groups 16,044 had a useful opportunity under the fixed definition.
The stress variants use the same labels and groups with altered observations.
Only the clean column counts for the fifth benchmark. No new timing claims.

| Model | Clean hits | Missing readings | Stale readings | Clean slots wasted |
|---|---:|---:|---:|---:|
| Boosted incumbent | 11465 | 10780 | 10751 | 28535 |
| History | 11676 | 11425 | 10997 | 28324 |
| Masked training | 11746 | 11525 | 11268 | 28254 |
| Masked plus robust slope | 11775 | 11565 | 11254 | 28225 |

Robust slope with masked training found 310 additional clean opportunities,
785 with missing readings and 503 with stale ones versus the incumbent.
The simpler masked model won the stale condition by 14. Keep these as
candidates pending transfer checks and independent training replications.
The first two batches of 256 loopback downloads gave 48/51 versus 46/51
for robust_masked versus base. This small partial sample cannot settle
the transfer question. Ten more batches were queued. The worker resumed
from disk after a checkpoint stop for tests. The sealed evaluation remains
untouched. Continue publishing tested milestones to draft #342.

## 21 December, 03:04 UTC — when does a verifier have time to help?

Starting revision e596e13. Finished all twelve localhost batches at
02:42:50 UTC. The logs contain 3,072 retained downloads, 768 slots, 306
groups with a possible hit and 363 usable jobs (293 ready, 70 failed).
The file verifier compared the complete bytes. All 3,072 prefixes had at
least two progress readings and every valid meter was nondecreasing.
None of the recorded jobs finished in the first 100 ms after observation.
This makes the shortest ETA an unusually strong strategy. The fixed
630 ms observation span and transfer rates omit most of the too-early
problem. This limits what this diagnostic can tell us about real workloads.

| Selector | Hits of 306 | Wasted slots of 768 | Brier score |
|---|---:|---:|---:|
| Shortest ETA | 293 | 475 | no probabilities |
| Boosted | 272 | 496 | 0.10322 |
| History | 266 | 502 | 0.10667 |
| Masked | 272 | 496 | 0.10666 |
| Robust masked | 279 | 489 | 0.10335 |

Robust masked gained seven hits on boosted, paired 95% interval −0.33
to +5.03 percentage points. ETA beat boosted by 6.86 points [4.07, 9.73].
The simulation ranking did not carry over. No model promotion.

**New challenger.** Factor the joint target into the chance of qualifying
by 500 ms times the conditional probability that at least 100 ms of
preparation fits (strictly more than 100 ms to arrival). Compare with direct
binary training on identical masked histories. Scale both to 32k, 128k and
256k web episodes. See the [commands](README.md#test-whether-the-prediction-window-should-be-split).
Development training seeds 201–203 pair with evaluation blocks 1774–1783,
1784–1793 and 1794–1803. No blind seeds. Each block spends 20,000 slots.
The comparisons use the unchanged fifth score. The four browser scores
remain the earlier event runs. No new browser timings during concurrent PC
checks. For reference the initial event runs together yielded p95 8.6 ms,
workflow median 386.55 ms, 175/180 exact by 500 ms and 80/80 corrected by
40 ms. The original boosted scheduler found 1,123/1,579 opportunities there.
There are no paired end-to-end measurements combining these experiments.

All nine fits completed at 03:06 UTC. Across 60,000 paired development
groups per configuration there were 24,195 opportunities. ETA hit 12,948
(53.52%), boosted 17,416 (71.98%) and the previous robust masked model
17,777 (73.47%). Transfer columns below rescore the same 306 opportunities
with three independently trained models.

| Web episodes | Direct hits | Factored hits | Direct transfer by seed | Factored transfer by seed |
|---|---:|---:|---|---|
| 32k | 17,667 (73.02%) | 17,696 (73.14%) | 275, 286, 284 | 276, 278, 286 |
| 128k | 17,874 (73.87%) | 17,901 (73.99%) | 290, 287, 283 | 285, 285, 284 |
| 256k | 17,907 (74.01%) | 17,954 (74.21%) | 288, 286, 287 | 289, 287, 285 |

The strongest simulation result wasted 42,046 slots. Each paired
simulation interval for factored minus direct contained zero, including
[−0.15, 0.63], [−0.31, 0.38] and [−0.05, 0.69] percentage points at 256k.
At 128k direct minus boosted was [1.24, 2.49], [1.34, 2.67] and [1.22, 2.45].
The direct fit gained only 33 additional hits from doubling 128k to 256k.
Every learned fit still lost to ETA on the original file transfers. Prefer
the cheaper 128k direct candidate for further testing. Retain the original
incumbent for now. No increase in action authority or preparation budget.

**Queue.** Run the separate variable-link diagnostic in README. Training
seed 201 and 128k are fixed before collecting the new evaluation. Pilot
offset 45000 exercised 16 jobs and stays outside those batches. Local
worker `.scratch/s24/shift.sh` waits for the Rust release check, then
collects offsets 46000–48816 inclusive in increments of 256. Inspect
`.scratch/s24/shift.log`, then score `.scratch/s24/shift`. The same pause
marker and pipeline lock apply. Avoid competing browser timing tests.
For the two-hour review at 03:25 UTC, decide whether meter reliability
can justify switching policies. Prioritize a genuinely different source
of observations and interruption stress over a larger training run.
Development simulation seeds through 1803 have been used.
