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

## 21 December, 03:23 UTC — routing and interruption study

Starting revision c25863e. The variable-link worker resumed its queue
after the Rust timing check. I verified completion of the earlier stable
cohort before designing this follow-up. The 128k direct model, seed 201,
and the original stressed comparison were fixed in the preceding entry.
No scoring of the new transfers was used to choose model parameters.

**Hypothesis.** Slopes from multiple observation pairs can estimate
uncertainty in ETA. Favor the estimated probability of arriving in the
useful window over choosing the fastest job when that fastest job would
arrive too early. Test local blending, blending only when every job has
usable rates and switching entire groups to shortest ETA. Compare against
boosted, direct and ETA on the retained transfers and two fresh simulation
blocks (1804–1813 and 1814–1823). Compare failed-result hits separately.
The stable transfers were seen during development. Do not treat them as
blind evaluation.

**Independent evidence.** Recomputed the published ActTempo Skydive
switch times from both raw files and checked their hashes against metadata.
See [sources, counts, clocks and caveats](README.md#independent-interruption-evidence).
Correction acknowledgement alone was insufficient in a documented failure
that resumed the old activity five times. A Windows adapter must invalidate
pending work at correction and reject old completions even after the first
successful replacement. These observations are independent of Jump Master
and the five fixed local metrics.

**Second hypothesis.** The current one-shot observer can miss a temporary
warning across Python calls. A persistent observer can preserve ordered
evidence during these gaps, at the cost of setup, reset and extra samples
in the renderer. The independent burst diagnostic compares both observers
plus a gap check. The new candidate rejects missed generations and
superseded choices. No new path can dispatch or override a stop. Benchmark
two matched blocks of 100 using seeds 1824 and 1825. The three-policy order
reverses within blocks as before, so event always occupies the middle
position. Keep this limitation in mind for any small timing difference.

Commands are in [README](README.md#meter-reliability-and-observation-continuity).
The local worker `.scratch/s24/check-stream.sh` waits for the same exclusive
lock after all twelve transfer batches. Check `.scratch/s24/stream.log`,
`.scratch/s24/stream/tests.log` and per-seed output before restarting.
Do not overwrite a failed or partially completed timing run.

## 03:25 UTC — two-hour review

Twelve shifted batches completed at 03:24:39 UTC. The predeclared filter
dropped 504 of 3,072 transfers (16.41%) in complete groups of eight.
This conditions the results on all eight still being active at the cut.
Among 2,568 retained, 152 arrived in the first 100 ms (previous cohort
zero). Of 890 useful jobs, 703 were verified ready and 187 verified failed.
The predeclared comparison scored ETA 353, boosted 354, robust masked 350,
direct 356 and factored 354 of 526 opportunities. The direct Brier score
deteriorated from 0.10103 on steady links to 0.27040 here. Prevalence
also changed, so the two scores alone do not measure calibration drift.

| Policy | Stable hits / 306 | Variable hits / 526 | Variable failed hits | Simulated hits / 15,990 | Simulation waste / 40,000 |
|---|---:|---:|---:|---:|---:|
| ETA | 293 | 353 | 75 | 8,562 | 31,438 |
| Boosted | 272 | 354 | 74 | 11,444 | 28,556 |
| Direct 128k | 290 | 356 | 75 | 11,766 | 28,234 |
| Local blend | 287 | 427 | 81 | 11,560 | 28,440 |
| Group blend | 282 | 423 | 80 | 11,766 | 28,234 |
| Group ETA | 288 | 355 | 75 | 11,766 | 28,234 |

Local blending spent 642 slots on variable links and wasted 215. It found
71 extra opportunities versus direct (+13.50 points, paired 95% interval
+8.67 to +17.96). On steady links it wasted 481/768 and lost three hits
versus direct [−3.59, +1.61 points]. On the two fresh simulation blocks
it lost 106 and 100 hits [−1.65, −0.99] and [−1.59, −0.96 points].
Group blending never changed a direct choice in 40,000 simulated groups.
The exact tie there is a coverage gap. On steady links it lost eight
hits [−4.87, −0.63 points]. Do not promote either rule. All models
rank slots only. A failed hit is an opportunity for the independent
verifier, not an alert.

**Reallocation.** Stop scaling the neural or boosted models for now.
The joint timing window and the kind of meter mattered more on transfers.
One more independent replication will test a narrower risk condition. Only
change the direct choice when its projected ETA is within one observed
sampling interval of the minimum useful lead or earlier. Test both local
and group support. Precommit to new transfer offsets 60000 and 70000,
six batches each with stride 256, and development seeds 1826–1845. Reject
any credible loss on steady links or failure evidence. The full claim
still needs independent app traces and measured inference overhead.

The separate two-update diagnostic exposed the one-shot observer's blind
spot. All twelve cue/recovery pairs lost their first state between Python
reads, whether the renders were in separate tasks or one. A generation
check flagged all 24 gaps. The persistent observer recovered both states
for all twelve separate-task pairs. For twelve same-task pairs it flagged
a gap and refused to continue. These are constructed coverage cases with
no clicks. The true frequency of such bursts on Windows is unknown.

## 03:30 UTC — paired browser results and handoff

Linux Chromium 156.0.8078.79, seeds 1824 and 1825, two blocks of 100
matched jobs per policy. Kept the transfer worker and all other experiment
compute idle during timing. Verified each raw receipt against a regenerated
case, including every stop prefix. The slot score is measured separately.
No model controlled any action.

| Policy | Reaction p95 ms | Workflow median ms | Exact by 500 ms | Correction by 40 ms | Useful slots |
|---|---:|---:|---:|---:|---:|
| Poll and ETA | 55.2 | 503.60 | 83/180 | 49/80 | 865/1,591 (54.37%) |
| Event and boosted | 7.9 | 389.30 | 168/180 | 80/80 | 1,169/1,591 (73.48%) |
| Stream and boosted | 9.6 | 390.30 | 167/180 | 79/80 | 1,169/1,591 (73.48%) |

All 600 workflows had the expected final state, including 20 cancels per
policy. No wrong, refused or unsafe proposals. Poll used 2,121 reads and
16.11 Python CPU ms/job, event 2,200 and 12.68, stream 2,200 and 15.35.
Reads count deliveries, excluding internal DOM samples. Of 4,000 slots,
ETA wasted 3,135 and boosted wasted 2,831.

Stream minus event paired 95% intervals were +1.7 ms [0.6, 5.5] for p95,
+1.0 ms [−3.7, 7.75] for the median, −0.56 points [−3.33, 2.22] for exact,
−1.25 points [−3.75, 0] for corrected and +2.67 ms [1.69, 3.69] for Python
CPU per job. Keep event as incumbent. In a real adapter, first test source
sequence numbers and explicit evidence gaps. Only pay the queue overhead
where full history is necessary. No blind seeds used.

**Next checkpoint.** The twelve alternating transfer batches began at
03:30:20 UTC. Inspect `.scratch/s24/refine.log` and `.scratch/s24/refine/`.
The worker holds `.scratch/s24/pipeline/lock` and honors its pause file
between batches. It will call `python -m scripts.sprint24.replicate
.scratch/s24/refine` once and save `result.jsonl`. If interrupted check for
the existing worker before using `bash .scratch/s24/start-refine.sh`.
The launcher stops by 00:41 UTC on 22 December. Never start competing
timers. After the two transfer cohorts and two fresh simulation blocks,
audit early arrivals, discarded pairs, failed hits and paired intervals.
Next open development seed 1846. Prioritize the cost of a four-job decision
and export parity over additional parameter sweeps. Next two-hour review
at 05:25 UTC.

Scoped Ruff passed. The initial Linux suite passed 18 tests, then 11
scheduler tests passed including the additional override case. The
existing Windows jobs for [c25863e](https://github.com/nadkilani/jump-master/actions/runs/50718914939)
finished before this push. The repository-wide `make ci` still stops at
the same 25 unrelated Ruff errors. Native Windows validation remains open.

## 03:46 UTC — can a compact ranker preserve useful checks?

Started at fb916e9 on #342. Continued the active collector, paused at
the boundary after 70768, ran 27 tests, then resumed at 61024. No other
experiment ran during browser measurements. The next phase holds the
same exclusive lock. See [reproduction and Windows handoff](README.md#portable-scheduler-and-distillation).

**Decision before scoring.** Compare direct, boosted and ETA to two
24-tree challengers. Give both students exactly the same 32k web jobs,
disjoint from the teacher's 128k. Compare direct supervision against
regression on teacher logits with paired intervals. Measure the whole
four-job decision in a fresh standard-library process. Prefer the smaller
model only if its cost matters and it preserves transfer and failure
coverage. Use seeds 1846–1855, plus matched meter perturbations, separate
homogeneous Office and media groups and the two transfer replications.
No changes to browser policy, score, budgets or permission boundaries.

The [independent desktop evidence](README.md#why-separate-actions-from-verification)
showed earlier first and later last input frames in 9/17 paired Skydive
trials. We checked the record hash and recomputed the comparison from
the published mapping. Preserve both latency and correctness checks.
Those timestamps do not measure Jump Master's reaction clock.

**Next test, predeclared.** Replace up to 6,144 training examples with
verified stable and variable outcomes from the earlier offsets 30000
and 46000. Reuse the 60000 and 70000 series only as development replays.
Collect a third series with clustered writes at 80000 + 256i for i
from 0 through 11. Test again on fresh mixed groups 1856–1865. Require
a gain over the direct teacher on the new transfer series and no credible
regression on simulated jobs, steady links or failure coverage. This
is a diagnostic of training on verified outcomes, outside final evaluation.

## 03:48 UTC — early-arrival replication

At 03:47:02 the last of twelve Chromium batches completed. Verified every
saved event count against the collector. All 1,536 steady jobs were
retained. On the variable link 216/1,536 jobs were dropped in eight-job
blocks under the same cut rule. Of 1,320 retained, 67 arrived within
100 ms. These are conditional transfer estimates. The independent clocks
start at each download. No claim of simultaneous live eligibility.

| Ranker | Stable / 131 | Variable / 250 | Variable failed hits | 1826–1835 / 8,142 | 1836–1845 / 7,931 |
|---|---:|---:|---:|---:|---:|
| ETA | 123 | 180 | 24 | 4,328 | 4,245 |
| Boosted | 113 | 182 | 24 | 5,914 | 5,655 |
| Direct | 120 | 180 | 24 | 6,020 | 5,859 |
| Local | 123 | 208 | 37 | 5,914 | 5,760 |
| Group | 121 | 206 | 37 | 6,020 | 5,859 |
| Early local | 120 | 204 | 33 | 6,016 | 5,854 |
| Early group | 120 | 204 | 33 | 6,020 | 5,859 |

The narrower policies both changed 118/330 variable decisions, improved
recall over direct by 9.6 points [4.37, 15.04] and wasted 126 slots.
They left all 384 steady choices unchanged (264 wasted). Early local
changed 48 simulated choices and lost nine hits. Early group changed
zero of 40,000, wasting 28,121. Both tied direct with 1,592 simulated
failed hits in aggregate. No promotion. An inactive rule cannot establish
transfer to unseen apps. Include early group as a separate comparator on
the new burst series, before collecting any burst data.

## 03:49 UTC — ranking, cost and export results

Experiment code ee7709a, with 255876d adding the next transfer test.
The optional early-group comparison was added for that next test while
the original distillation command was running. It is off for distillation.
The [commands](README.md#portable-scheduler-and-distillation) use
`.scratch/s24/{refine,portable}` in this workspace. Exported four models.
Across 274,856 observations **per model**, including repeat views under
meter stress, maximum absolute probability difference was zero and all
68,714 first-maximum choices matched the corresponding sklearn fit.
This tests serialization fidelity, not agreement between models.

| Policy | p95 reaction ms | Workflow median ms | Exact ≤500 ms | Corrected ≤40 ms | Useful slots / 8,025 |
|---|---:|---:|---:|---:|---:|
| Poll + ETA | 55.2 | 503.6 | 83/180 | 49/80 | 4,318 (53.81%) |
| Event + boosted | 7.9 | 389.30 | 168/180 | 80/80 | 5,783 (72.06%) |
| Event + direct | 7.9 | 389.30 | 168/180 | 80/80 | 5,898 (73.50%) |
| Event + hard | 7.9 | 389.30 | 168/180 | 80/80 | 5,878 (73.25%) |
| Event + soft | 7.9 | 389.30 | 168/180 | 80/80 | 5,846 (72.85%) |

The four browser columns carry forward the last isolated pair (1824–1825,
fb916e9). Only the fifth was measured again, on 20,000 fresh simulated
groups across 1846–1855. No scheduler ran in the browser. In table order
the policies wasted 15,682 / 14,217 / 14,102 / 14,122 / 14,154 slots
and captured 418 / 707 / 753 / 739 / 723 useful failure checks.

| Diagnostic hits | Opportunities | ETA | Boosted | Direct | Hard | Soft |
|---|---:|---:|---:|---:|---:|---:|
| Missing | 8,025 | 4,235 | 5,375 | 5,798 | 5,813 | 5,747 |
| Stale | 8,025 | 4,177 | 5,440 | 5,707 | 5,602 | 5,611 |
| Word only | 1,079 | 630 | 755 | 779 | 777 | 770 |
| Excel only | 547 | 348 | 434 | 439 | 439 | 441 |
| PowerPoint only | 552 | 199 | 353 | 377 | 359 | 378 |
| Media only | 1,111 | 749 | 771 | 794 | 792 | 806 |
| Stable downloads | 131 | 123 | 113 | 120 | 121 | 120 |
| Variable downloads | 250 | 180 | 182 | 180 | 183 | 182 |

| Model | Trees | JSON bytes | Traced live / peak KiB | Median / p95 µs | Median CPU µs | Clean Brier | Selected ECE |
|---|---:|---:|---:|---:|---:|---:|---:|
| Boosted | 57 | 35,896 | 173 / 329 | 80 / 168 | 81 | 0.08210 | 0.0302 |
| Direct | 100 | 63,511 | 304 / 577 | 156 / 339 | 156 | 0.07977 | 0.0231 |
| Hard | 24 | 12,112 | 62 / 108 | 89 / 186 | 89 | 0.08050 | 0.0318 |
| Soft | 24 | 12,062 | 62 / 108 | 91 / 182 | 92 | 0.08065 | 0.0247 |

Direct beat boosted on clean groups by 1.43 points [0.81, 2.08].
Soft disagreed with direct less often than hard (1,562 vs 2,023 choices)
but lost 52 hits versus direct [−1.19, −0.11 points]. Soft minus hard
was −0.40 points [−0.94, 0.15] on clean, negative on missing and positive
on PowerPoint. These exploratory intervals do not adjust for multiple
comparisons. The extra 0.16 ms at p95 for the full direct scorer over
soft leaves little reason to pursue compression for one four-job decision.
Revisit if concurrency or Windows overhead changes the cost.

Direct's selected ECE climbed to 0.279 on stable and 0.403 on variable
links. A useful ranking can still be badly calibrated. Never use this
score to clear a check. Retain boosted as the fixed incumbent, direct as
research reference. Prioritize learning from verified transfers and test
for lost failure coverage on unseen profiles. Native reaction time and
product gains remain unmeasured. No blind seeds used.

**Checks and resume.** 31 scoped Linux tests passed using
`python -m unittest scripts.sprint24.test_{shadow,adapt,reliability,uncertainty,window,bench,stream}`
in Bash. Scoped Ruff and diff checks passed. `make ci` stopped at the
same 25 unrelated Ruff errors with byte-identical output to the last
checkpoint. Both [previous Windows jobs](https://github.com/nadkilani/jump-master/actions/runs/50721728149)
passed before this push. They did not exercise these new experiments.

The exclusive worker began offset 80000 at 03:49:26. Inspect
`.scratch/s24/burst.log` and `.scratch/s24/burst/`. If absent, verify
no process holds `.scratch/s24/pipeline/lock` before
`bash .scratch/s24/start-burst.sh`. The pause file in pipeline stops it
between batches. It resumes completed offsets and stops by 00:41 UTC
on 22 December. After the twelve batches it runs
`python -m scripts.sprint24.adapt .scratch/s24 --first 1856` once.
Verify retained counts with `python .scratch/s24/check-batches.py burst`
and inspect `burst/result.jsonl`. Reserve 1856–1865, next free seed 1866.
If calibration improves but ranking does not, separate within-group
ordering from probability shifts before trying larger models. Next
two-hour review at 05:25 UTC.

## 04:03 UTC — transport and timing assumptions

At 03:56 UTC, 4e9fae2 matched remote and the download worker was making
progress. Paused it cleanly after eight batches (offset 81792) at 03:59:42.
An exclusive worker ran eight browser tests and then started two 100-job
blocks at seeds 1866–1867. [Commands](README.md#return-fresh-observations-with-accepted-proposals)
use `.scratch/s24/receipt` here. A post-proposal snapshot returned with
the gate result should reduce driver CPU without skipping observation
of failures, corrections or stops. Keep all five score definitions fixed.
No new source of permission, target choice or evidence of completion.

**Additional timing hypotheses, specified before model evaluation.**
The burst worker will resume the four remaining batches after the browser
comparison. Preserve the original training comparison and held-out
development seeds 1856–1865. Add two models trained on exactly the same
mixed rows, including prior verified transfers. Use many pairwise
extrapolations to resolve uncertainty near both edges of the useful
window. Compare a clock-independent model with one that assumes the
observer knows job start. Test a second disjoint block 1868–1877 with
and without clock origin. Require exact invariance for the relative
model. Track group-level gains and losses for failed checks separately
from net hit changes. Reject improvements that depend on assumed time
zero or reduce coverage of failures. The [commands](README.md#is-the-job-start-known)
fit once and reuse the models. No blind data used.

**External evidence.** Verified every reported interval against the
third-party [Skydive demo frame series](README.md#other-public-skydive-measurements)
(SHA-256 `97f1483baa0935407e97312d5142e3f6f16e9c69aac355c51a7c7cabb5d1bbf4`).
This provides evidence about target changes in an encoded video.
The separately published Windows study measures to input dispatch,
withholds raw logs and excludes sub-80 ms reactions from correct timing.
Neither can validate the verified-response goal for Jump Master.

## 04:05 UTC — paired results and handoff

Linux Chromium 156.0.8078.79, Python 3.12.14, seeds 1866 and 1867,
transport code d6a9e9e. At the eight-minute check the second seed was
running. Completed 04:04:39. Compared exact opaque receipts, cancellation
prefixes, latencies and revision flags against regenerated cases.
All 600 workflows matched, including 20 cancellations per policy. Zero
wrong, refused or unsafe proposals. The fifth score is an independent
simulation on the same seed numbers. No prediction controlled a click.

| Policy | Reaction p95 ms | Workflow median ms | Exact ≤500 ms | Revised ≤40 ms | Useful slots | Reads | Python CPU ms/job |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.5 | 503.35 | 87/180 | 51/80 | 865/1,650 | 2,108 | 18.18 |
| Event + boosted | 9.6 | 384.40 | 170/180 | 80/80 | 1,180/1,650 | 2,197 | 14.17 |
| Receipt + boosted | 9.9 | 382.05 | 166/180 | 79/80 | 1,180/1,650 | 2,200 | 12.01 |

ETA and boosted wasted 3,135 and 2,820 of 4,000 slots. Event minus
poll improved reaction by 45.9 ms [42.0, 47.7] and median workflow by
118.95 ms [107.05, 127.5]. Receipt minus event gave +0.3 ms [−3.4, 2.6]
p95, −2.35 ms [−10.75, 2.95] median, −2.22 points [−5, 0] exact,
−1.25 points [−3.75, 0] corrected and −2.16 ms [−2.66, −1.72] Python
CPU. All intervals paired 95%. CPU excludes Chromium and Node. The
challenger gained one on-time job and lost five. On seed 1866, zero-based
trial 11, the correct replacement took 61.1 ms. Keep event. Even if
the latency differences are noise, neither block supports a consistent
deadline improvement. Stop optimizing the number of browser calls for now.

**Validation and worker.** At 04:04:56 the worker resumed at offset 82048.
The next analysis uses revision 514e28f. After data collection, validate
all 12 burst blocks and run `python -m scripts.sprint24.adapt .scratch/s24
--first 1856 --clocks 1868` once. The worker does both automatically. Check
`.scratch/s24/burst.log`, `burst/counts.log` and `burst/result.jsonl` under
the same root. The earlier paused line records an intentional break.
If absent, check the pipeline lock before `bash .scratch/s24/start-burst.sh`.
The launcher still stops by 00:41 UTC on 22 December.

The local suite passed 38 tests with `python -m unittest
scripts.sprint24.test_{shadow,adapt,reliability,uncertainty,window,bench,stream,receipt}`.
Scoped Ruff and diff checks passed. `make ci` stopped at the same 25
unrelated lint errors, with byte-identical output to the previous run.
Native Windows, speech and real application timing remain untested.

**Next queue.** Check gains vs mixed on transfer and both clock settings,
paired failure gains and losses vs direct, and calibration on selected jobs.
A net gain of one hit in 1,000 four-job groups would save just 0.025 ms
per job under a fixed 100 ms benefit per hit and zero contention. Test
actual removable work before recommending integration. Next available
development seed 1878. Next two-hour review 05:25 UTC.

**Interruption lead.** Separately audited both linked JSONL files in
[SkydiveLab's paired study](https://github.com/ZaychikLiu/SkydiveLab/blob/9dc88cb4522dc4649a4b07a1ecaf06ab874ea542/SPEECH.md#L5-L18).
This is a third-party AppKit prototype, independent of OpenAI. For each
of 32 traces, match each dispatch and receipt by order and command ID.
Count a stale click if command one dispatched at or after the second
detected onset and returned sent. There were 18 stale clicks across 16
transcript-triggered trials and zero across 16 onset-triggered trials.
Median detected onset to local version change was 1,548 ms versus
0.02 ms. Detection itself took a median of about 91 ms from clip onset
in each condition. These clocks exclude physical input delivery. The
small synthetic study leaves false interruptions open. After the clock
study, test reversible early holds on a separate inert replay with
backchannels, noise, stop, correction and delayed completions. Never
restore an old proposal on silence or let a hold suppress failure evidence.

Existing [Live activity handling](../../src/freefall/live/agent.py#L1666-L1680)
already calls [barge-in cancellation](../../src/freefall/live/agent.py#L1743-L1760)
on speech activity. [The OpenAI adapter](../../src/freefall/live/openai.py#L241-L244)
forwards the server's speech-start event. Preserve this behavior. Focus a
future replay on what task cancellation alone cannot recall, especially
a queued completion delivered across a generation change. Compare
against the existing cancellation behavior as well as transcript-only
timing. No need to rebuild speech onset handling.

## 04:11 UTC — training on prior verified transfers

At 04:10:03 all 12 burst batches finished. Matched saved counts against
the collector. Of 3,072 jobs, 1,096 (35.68%) were excluded in whole
eight-job blocks, a large selection effect. Of the remaining 1,976 jobs,
117 completed within 100 ms, and 411 ready and 98 failed jobs were in
the useful window. Model training replaced 5,640 of 128,000 web jobs with
verified outcomes from the two distinct prior transfer series. All five
primary measures are in the preceding browser table. Only the fifth
measure was retested for these learners.

| Ranker | Stable / 131 | Variable / 250 | Burst / 344 | Burst failed hits | 1856–1865 / 7,923 | Simulated failed hits |
|---|---:|---:|---:|---:|---:|---:|
| ETA | 123 | 180 | 260 | 50 | 4,229 | 423 |
| Boosted | 113 | 182 | 244 | 48 | 5,661 | 755 |
| Direct | 120 | 180 | 258 | 52 | 5,836 | 825 |
| Mixed | 122 | 205 | 279 | 55 | 5,835 | 793 |
| Relative | 122 | 212 | 262 | 51 | 5,877 | 811 |
| Anchored | 123 | 213 | 267 | 52 | 5,906 | 842 |
| Early group | 120 | 204 | 263 | 53 | 5,836 | 825 |

Mixed beat direct on the new burst link by 6.10 points [3.04, 9.18]
and boosted by 10.17 [6.36, 14.24]. It wasted 215/494 slots vs 236 for
direct. Under the optimistic fixed benefit above that is 1.06 ms per
transfer on average. Brier fell from 0.2173 to 0.1711. Selected ECE fell
from 0.475 to 0.292, still too high to rely on. Mixed captured six new
failed checks and lost three on this link. The net gain is uncertain.

Mixed wasted 14,165/20,000 simulation slots, one more than direct.
But this near tie hides a loss of **32** simulated failure checks, gaining
37 and losing 69, paired difference −1.60 per thousand slots [−2.60, −0.60].
Do not promote it. Anchored gained 70 hits over direct on these groups
[+0.40, +1.37 points] but lost 12 to mixed on burst [−5.78, −1.42].
Relative lost 17 to mixed on burst [−8.09, −2.02]. A reliable job clock
cannot be assumed to repair an unfamiliar progress pattern.

## 04:12 UTC — hidden cost of a late watch

The disjoint 1868–1877 block finished at 04:12:30. Each column uses
20,000 groups, 8,038 opportunities and the same future labels. No new
training. All four browser measures remain the 04:05 rows.

| Ranker | Original hits | Late-watch hits | Original failed hits | Late-watch failed hits |
|---|---:|---:|---:|---:|
| ETA | 4,301 | 4,301 | 426 | 426 |
| Boosted | 5,819 | 5,810 | 751 | 747 |
| Direct | 5,992 | 5,937 | 806 | 758 |
| Mixed | 5,964 | 5,867 | 793 | 721 |
| Relative | 5,963 | 5,963 | 791 | 791 |
| Anchored | 5,965 | 5,846 | 781 | 710 |
| Early group | 5,992 | 5,937 | 806 | 758 |

The anchored gain did not replicate, losing 27 hits to direct
[−0.82, +0.14 points] on unchanged inputs. Under the late clock it
lost 91 [−1.71, −0.57]. Relative predictions stayed identical for all
80,000 jobs and recovered 96 hits over mixed [0.67, 1.74 points] under
rebasing. Its 26-hit gain over direct there was inconclusive
[−0.19, +0.83]. All export checks matched exactly. Retain event and
boosted for the five primary benchmarks. In Windows shadow tests, record
whether the trusted source supplied a job start or just first observation.

**Replication queue.** Freeze these classifiers. Collect fresh burst
offsets 90000 + 256i, i from 0 through 11. Compare mixed to direct on
burst recall, check for a repeated loss of simulation failure checks and
repeat the time-origin ablation. The [replication commands](README.md#is-the-job-start-known)
use `.scratch/s24` as root and reserve 1878–1897. Next free seed 1898.
Inspect `.scratch/s24/replication.log` and `replication/result.jsonl`
under that root. The previous burst worker has finished. If interrupted,
check that the pipeline lock is free and use
`bash .scratch/s24/start-replication.sh`. Pause between batches via
`.scratch/s24/pipeline/pause`. Keep the 00:41 UTC cutoff, and check
before starting other timers. After this replication redirect to the
interruption replay and scarce verifier economics. The prior
[Windows run](https://github.com/nadkilani/jump-master/actions/runs/50723898793)
finished both jobs successfully before the next push. It did not run
these Linux research scripts.

## 04:16 UTC — delayed advisories and the value of preparation

Base b570769 matched origin. At 04:15:52 the second transfer series was
collecting its third batch. Kept a single collector and used the existing
lock to pause it between batches for training, then for process timing.
At the eight-minute check the final size/seed timing completed. The
[reproduction commands](README.md#delayed-results-and-real-verifier-costs)
use the project test environment for the intake probe and standard
Python 3.12 for the replay and verifier. No real user input, private
document, external inference or live application action.

**Observed intake.** In a synthetic Live session the seen ID was never
started twice. An unseen check reached the mocked handler after an empty
voice event and after correction. Stop blocked the check. A subsequent
empty voice event cleared the stop latch and the unseen check reached
the mock. This narrow result replicated. There is no evidence here of
an actual stale command, downstream dispatch or a failed production gate.
A caller cannot infer the issuing instruction from a previously unseen ID.

[LiveKit tests](https://github.com/livekit/agents/blob/b30aed21afa7a38c3d35ed28e59ddb65b3ecccea/tests/test_agent_interruptions.py#L501-L559)
exercise deferred resumption, committed turns and teardown. They test
voice playback, independent of OpenAI and of our desktop scores. Along
with the earlier [SkydiveLab traces](#0405-utc--paired-results-and-handoff)
they motivated adversarial orderings with an ambiguous utterance and
a late first transcript. The simulated policies below are deliberately
simplified, with no actions. Real Live cancels identified work and also
has a server stop and hold gate. Never weaken either.

**Discarded pilot.** Seeds 1908–1909 gave the transcript comparator
knowledge of an old result after a replacement. Alphabetical ordering
also counted simultaneous arrivals as revivals. Changed that comparator
to withdraw only known work on the turn verdict, made ties favor the
earlier request after processing the interruption, and rejected arrivals
during a hold in the arrival-stamped comparator. Added regression tests
and used two new seeds. No pilot numbers enter the table.

| Policy, seeds 1922 and 1923 | Exact / 40,000 | Stale | Old after fresh | Fresh missed |
|---|---:|---:|---:|---:|
| Transcript cancellation | 19,157 | 20,843 | 5,360 | 0 |
| Onset cancellation | 21,113 | 18,887 | 5,749 | 0 |
| Stamp on arrival | 34,118 | 5,882 | 5,360 | 0 |
| Bind at submission | 39,504 | 0 | 0 | 496 |

The old request always exists in this deliberately adversarial generator.
Zero stale at submission binding is a mechanism check. Without retained
identity the old and new completion can be indistinguishable. Of 9,852
fresh requests, 496 missing tickets led to abstention, including 237/4,914
replacements and 259/4,938 continuations. The aggregate exact score hides
this roughly 5% availability cost. The 4,994 stop-then-empty trials all
stayed closed. Never release held work on a timer. A real integration
would need trusted source correlation or a new independent observation.

| In-memory ZIP | Inline p50 / p95 ms | Spawn p50 / p95 ms | Shared p50 / p95 ms | Paired median saving, spawn to shared |
|---|---:|---:|---:|---:|
| 1910, 64 KiB | 0.25 / 0.55 | 111.32 / 217.68 | 1.27 / 5.27 | 109.53 ms |
| 1910, 1 MiB | 1.96 / 8.06 | 116.08 / 186.51 | 8.28 / 17.39 | 107.31 ms |
| 1911, 64 KiB | 0.25 / 0.79 | 103.96 / 159.06 | 1.22 / 3.54 | 101.82 ms |
| 1911, 1 MiB | 1.95 / 4.59 | 110.95 / 167.60 | 9.88 / 23.59 | 102.23 ms |

Each row had 120 paired triples and 30 instances per outcome. All
1,440 checks classified ready, stale, changed and truncated artifacts
correctly. All 16 extra late outcomes were recorded without attributing
any to a stopped watch. Initial shared startup took 456, 131, 112 and
108 ms respectively, paid before timing. Spawning a new interpreter is
a hypothetical comparator. We have no evidence Windows spawns one per
verification. Reusing an already loaded worker beats trying to predict
which job needs that particular setup. First measure the existing Windows
worker's actual cost, queueing and isolation constraints. Do not subtract
these local timings from a Windows or Skydive result.

## 04:29 UTC — failure coverage at a fixed budget

Revisions b8d2884 (delayed results), 3ffb939 (process timing) and
588dc05 (ranker). See the [commands](README.md#which-failures-deserve-a-preparation-slot)
with `.scratch/s24` as root. The conditional classifier saw 13,887
useful web examples, including 2,286 failures, selected from the same
128k jobs as direct. Keep the 1.5 weighting fixed. Scoring still gives
every useful job one point. Predictions affect preparation only.

The first four columns repeat the independent 04:05 Chromium block
(1866–1867, 20/20 cancellation prefixes correct per policy). Only
column five changed in this experiment, using 20,000 fresh groups on
1898–1907. A slot hit does not establish a latency saving.

| Policy | Reaction p95 ms | Workflow median ms | Exact ≤500 ms | Revised ≤40 ms | Useful / 8,105 | Wasted / 20,000 | Useful failed |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.5 | 503.35 | 87/180 | 51/80 | 4,363 | 15,637 | 457 |
| Event + boosted | 9.6 | 384.40 | 170/180 | 80/80 | 5,816 | 14,184 | 785 |
| Event + direct | 9.6 | 384.40 | 170/180 | 80/80 | 5,972 | 14,028 | 816 |
| Event + conditional failure rank | 9.6 | 384.40 | 170/180 | 80/80 | 6,001 | 13,999 | 914 |

The ranker switched 670 choices vs direct, gaining 106 useful failed
checks and losing eight. It sacrificed 69 ready checks. Net gain 29
hits or +0.36 points [0.025, 0.681] vs direct and +2.28 points
[1.635, 2.971] vs boosted. Additional failed hits per thousand slots
vs direct +4.90 [3.95, 5.95]. Paired 95% intervals are exploratory
after multiple challengers. No actual evidence collection was dropped.

Replaying prior stable, variable and burst transfers gave 121/131,
182/250 and 258/344 vs direct at 120, 180 and 258. Failed checks
changed by +1, 0 and 0. Late corruption is independent of visible
progress in those generators. No evidence of a transferable failure
signal there. Before inspecting the second burst series, queued the
same rank adjustment on both direct and mixed, fresh groups 1912–1921,
original and late clocks, and the unchanged 90000 series. Check total
hits, failure coverage, exact export parity and extra inference cost.

## 04:33 UTC — independent burst-link and late-clock replication

All 12 new batches finished at 04:30:53. Matched saved event counts
to the collector. Excluded 1,056 of 3,072 jobs (34.38%) in whole
blocks. Of 2,016 retained, 136 completed within 100 ms and 423 ready
plus 105 failed jobs were useful. Evaluation finished at 04:33:18.
The first four scores remain the 04:29 table. Here each cell shows
hits and, in parentheses, how many were failures.

| Policy | 90000 series / 351 | 1878–1887 / 7,986 | 1888–1897 / 8,014 | Same groups, watch started late |
|---|---:|---:|---:|---:|
| ETA | 247 (54) | 4,250 (417) | 4,277 (448) | 4,277 (448) |
| Boosted | 239 (50) | 5,786 (778) | 5,742 (767) | 5,727 (776) |
| Direct | 244 (52) | 5,925 (819) | 5,931 (832) | 5,892 (795) |
| Mixed | 266 (57) | 5,886 (807) | 5,915 (820) | 5,863 (768) |
| Relative | 263 (52) | 5,911 (809) | 5,889 (826) | 5,889 (826) |
| Anchored | 263 (53) | 5,911 (810) | 5,924 (833) | 5,835 (757) |
| Early group | 250 (55) | 5,925 (819) | 5,931 (832) | 5,892 (795) |

Mixed again beat direct on burst transfers, 238 vs 260 wasted slots
of 504, +6.27 points [3.50, 9.28]. Its selected ECE was still 0.239.
On the first simulated block mixed lost 39 hits [−0.95, −0.04 points].
The loss of 12 failure checks on each original-clock block was uncertain
in isolation. The late-clock gap widened to 27 failures, −1.35 per
thousand [−2.45, −0.20]. Relative kept all predictions identical under
rebasing, beat direct by 31 failures on late observations, but had
three fewer total hits. Avoid assuming every watch knows a job's start.
No global model switch.

**Next diagnostic.** Try trusted sensor metadata to separate these
regimes. Keep direct for visual estimates. Compare unmodified mixed
and recalibrated mixed for byte counts within each four-way choice.
Require improvement against one shared learner, check failures and
retained hits on each source, and disclose rejected batches. The
[reproduction steps](README.md#can-two-sensors-compete-for-the-same-slot)
use new transfers throughout. The earlier 60000 and 70000 series can
no longer serve as holdouts for this comparison.

## 04:34 UTC — conditional ranking confirmation and costs

The locked development comparison finished at 04:34:11. Seeds
1912–1921, 20,000 groups. Each count in parentheses is the failed
subset of the total. The late clock reuses the original jobs. The
transfer data are the same independent burst replication as above.
No new browser times. Use the four 04:29 values with this fifth score.

| Policy | Original / 8,121 | Wasted / 20,000 | Late / 8,121 | Burst / 351 |
|---|---:|---:|---:|---:|
| ETA | 4,386 (468) | 15,614 | 4,386 (468) | 247 (54) |
| Boosted | 5,817 (803) | 14,183 | 5,808 (812) | 239 (50) |
| Direct | 5,982 (876) | 14,018 | 5,996 (841) | 244 (52) |
| Direct with failure weight | 6,023 (966) | 13,977 | 6,015 (900) | 243 (52) |
| Mixed | 5,975 (869) | 14,025 | 5,925 (805) | 266 (57) |
| Mixed with failure weight | 6,033 (954) | 13,967 | 5,969 (877) | 266 (57) |

Weighting direct gained 103 failed checks, lost 13 and gave up 49
ready checks for a net +41 [+0.18, +0.82 points]. With a late watch,
+59 failures [+2.05, +3.85 per thousand] but +19 overall [−0.06, +0.54
points]. On burst the conditional model lost one overall and gained
no failures. Weighting mixed lifted all-job recall on both simulated
clocks vs mixed alone. It still lost 27 to unweighted direct on late
watches. Retain event and boosted as incumbent. Investigate why the
failed-check gain comes at a cost to success cases before promotion.

The exported ranker matched fitted scores to 1e-12 and chose identical
jobs on 40,504 groups including the late replay. Isolated standard
library inference, one four-job group, on the existing latency corpus.

| Model | Trees | JSON bytes | Traced live / peak bytes | Median / p95 µs |
|---|---:|---:|---:|---:|
| Boosted | 57 | 35,896 | 177,245 / 336,616 | 81.36 / 217.25 |
| Direct | 100 | 63,511 | 311,230 / 590,649 | 160.18 / 364.34 |
| Direct with failure weight | 149 | 94,261 | 464,476 / 1,193,909 | 207.05 / 400.53 |

The extra median 47 µs vs direct is small compared with process startup.
The prediction benefit still depends on having scarce job-specific work
to prepare. Traced Python allocations exclude the interpreter and input
payload. These times are Linux measurements only.

**Validation and resumption.** The first new source test assumed fixed
ordering after a shuffle. Check exact membership of each shuffled group
instead. A second run exposed a different race in the old hold test while
a fit ran. Its first read saw Paused but a later driver round trip saw
the replacement at epoch three. Revision 9151629 advances only that test
page's clock and checks both states explicitly. The benchmark fixture,
timing, refusal rules and scoring did not change. Rechecked with the
exclusive lock and no background compute at 04:34:11.

```sh
python -m unittest scripts.sprint24.test_{source_mix,interrupt,verifier,failure_rank,shadow,adapt,bench,receipt,stream,reliability,uncertainty,window}
.tools/venv/bin/ruff check scripts/sprint24
.tools/venv/bin/ruff format --check scripts/sprint24
git diff --check
make ci
```

56 passed on Linux, scoped Ruff clean, 38 files formatted. Repository
CI stopped at the same 25 pre-existing lint findings, byte-identical to
the previous log. Both [Windows jobs on b570769](https://github.com/nadkilani/jump-master/actions/runs/50726479704)
passed before publication and do not run this harness.

The 27a34dc worker started collecting at 04:34:31. Replication and rank
workers finished. Inspect `.scratch/s24/competition.log`, the individual
`.count` files and `.scratch/s24/competition/result.jsonl`. It alternates
three link schedules across 24 batches. It checks collector counts before
renaming each partial file, then runs the source diagnostic once. If the
worker is absent and incomplete, check the pipeline lock, clear any
deliberate pause and run `bash .scratch/s24/start-competition.sh`.
Pause between batches with `touch .scratch/s24/pipeline/pause`. Wait
for the paused entry before other timings. The launcher stops by 00:41
UTC on 22 December. Next development seed 1948. Next two-hour review
05:25 UTC. Prioritize a per-family audit of the 49 lost ready checks
and an ablation of warning and retry inputs to test how much of the
gain requires reliable failure precursors. No blind seeds consumed.
