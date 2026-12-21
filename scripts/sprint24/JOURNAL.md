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

## 04:36 UTC — test the dependence on workflow and sensor identity

Origin and local f212ca1 matched. The transfer collector was active on
100000 and started 110000 at 04:36:04. No second collector. Paused
between batches at 04:38:29 for the attribution and training block.
Resumed at 04:40:05, then paused again after 100256 at 04:41:48.
[Reproduction steps](README.md#workflow-and-status-shifts) use
`.scratch/s24` as root here.

**Attribution, 0f81a6c.** Reconstructed the earlier group tags from
the shuffle outside the scoring boundary and checked identities against
the independent generator streams. The 659 selection differences on
1912–1921 gave these net changes in *credited jobs* for failure weighting
vs direct. An exchange between simulated workflows could matter
even if both were useful. No app name enters inference.

| Simulated workflow | Ready | Failed |
|---|---:|---:|
| Gmail | −5 | +5 |
| Drive | −3 | +6 |
| Calendar | −21 | +5 |
| Chrome | 0 | +6 |
| Word | −12 | +33 |
| Excel | +2 | +8 |
| PowerPoint | −4 | +21 |
| Independent media | −6 | +6 |
| Total | −49 | +90 |

**Sensor control, 9f21612.** The two sensor comparison confounds source
with workload and observation time. Before collecting the remaining
competition batches or running the scoring stage, added a falsification.
Round two exact byte meters per group down to deciles, swap assignments
and repeat without changing job order, clock or outcomes. Resample the
four decisions from each eight-transfer block together. Also fit a
unit-slope intercept on the same prior examples. Preserve all original
policies. Report selected failures by source and the paired changes
against routing. Previously seen calibration data stay out of scoring.

**Public evidence.** Checked the [original event table](https://github.com/anneheartrecord/skydive-eval/blob/5ed9004d367d7ff526b0335b273bc02f4753bec7/events.csv#L6-L8)
from a third-party Skydive game trial. A last-wave marker appeared at
clip second 398. The trophy was absent at 684 and sampled at 685.
The [method](https://github.com/anneheartrecord/skydive-eval/blob/5ed9004d367d7ff526b0335b273bc02f4753bec7/README_EN.md#L65-L69)
uses whole seconds from a 5 fps recording. That 287-second separation
describes game states. It cannot establish an agent mistake or speed.
A preparation window can expire while a watch still needs to collect
evidence. Test that a provisional artifact never resolves a job.

## 04:40 UTC — randomized training and missing status

One fixed 128k web sample and one randomized 128k training sample,
each fit with and without status cues. Randomization draws parameters
independently from web profiles. This is a distribution shift, including
the distribution of job durations. It does not isolate one causal feature.
No scoring fixture changed. Fresh 1948–1957, 20,000 groups, 7,951
opportunities. Carry forward the last paired browser measures from
1866–1867. All 20 cancellation prefixes per policy matched. Only the
last column uses new data. No end-to-end gains are inferred.

| Policy | Reaction p95 ms | Workflow median ms | Exact ≤500 ms | Revised ≤40 ms | Useful / 7,951 | Wasted / 20,000 |
|---|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.5 | 503.35 | 87/180 | 51/80 | 4,236 | 15,764 |
| Event + boosted | 9.6 | 384.40 | 170/180 | 80/80 | 5,684 | 14,316 |
| Event + direct | 9.6 | 384.40 | 170/180 | 80/80 | 5,828 | 14,172 |
| Event + weighted | 9.6 | 384.40 | 170/180 | 80/80 | 5,889 | 14,111 |
| Event + randomized | 9.6 | 384.40 | 170/180 | 80/80 | 5,869 | 14,131 |

Hits with useful failure checks in parentheses. Three replays of the
same jobs preserve every underlying outcome.

| Training | Clean | Silent status | Unrelated status | Decile progress |
|---|---:|---:|---:|---:|
| ETA | 4,236 (422) | 4,236 (422) | 4,236 (422) | 4,249 (430) |
| Boosted | 5,684 (751) | 5,577 (764) | 5,500 (809) | 5,640 (742) |
| Direct | 5,828 (779) | 5,683 (736) | 5,578 (774) | 5,784 (786) |
| Weighted | 5,889 (881) | 5,695 (777) | 5,598 (808) | 5,833 (884) |
| Direct without cues | 5,719 (754) | 5,719 (754) | 5,719 (754) | 5,695 (759) |
| Randomized | 5,869 (817) | 5,733 (735) | 5,713 (787) | 5,826 (818) |
| Randomized without cues | 5,793 (806) | 5,793 (806) | 5,793 (806) | 5,748 (808) |

On clean jobs randomized gained three ready checks and 38 failed checks
vs direct, +0.52 points [−0.06, +1.09], but Brier worsened from 0.08033
to 0.08104. Weighted again gained 102 failures but lost 41 ready checks.
With unrelated warnings and retries, randomized without cues beat direct
by 215 hits [+1.96, +3.50 points]. The no-cue scores were bit-identical
across the first three columns. On silent cues, the weighted gain vs
direct shrank from 61 to 12 [−0.11, +0.41 points]. Next, test whether
an adapter can explicitly distinguish unavailable evidence from a real
zero. Reserve training seeds 206–208 and fresh mixed trials 1958–1987,
including deliberate adapter error. No promotion based on one fit.

### 04:45:55 UTC results from 43fd838, three independent training seeds

At the eight-minute checkpoint 206 was complete and 207 was running.
All three fits finished in 247 s including the targeted tests, reference
fits and scoring. Each uses 20,000 fresh four-job groups. Verify the
direct reference export against the frozen artifact. Below are sums on
the three disjoint simulated blocks. Each column has 24,164 opportunities
in 60,000 groups. Each cell shows hits and the failed subset. The same
jobs are replayed across columns.

| Policy | Original | Half of status feeds unbound | Same feeds incorrectly marked bound |
|---|---:|---:|---:|
| ETA | 12,900 (1,291) | 12,900 (1,291) | 12,900 (1,291) |
| Boosted | 17,499 (2,357) | 17,194 (2,412) | 17,194 (2,412) |
| Direct | 17,947 (2,503) | 17,548 (2,472) | 17,548 (2,472) |
| Weighted | 18,009 (2,748) | 17,628 (2,673) | 17,628 (2,673) |
| Randomized | 18,028 (2,661) | 17,750 (2,613) | 17,750 (2,613) |
| Randomized without cues | 17,780 (2,649) | 17,780 (2,649) | 17,780 (2,649) |
| Specialists | 18,028 (2,661) | 17,935 (2,636) | 17,750 (2,613) |
| Marked | 17,980 (2,631) | 17,900 (2,626) | 17,800 (2,644) |

On the original groups, randomized beat direct by 81 hits in aggregate
but lost 77 ready checks while gaining 158 failed checks. The first
block lost one hit. On partial feeds, using trusted metadata to route
between specialists gained 59, 45 and 81 hits vs randomized alone.
Paired 95% intervals in points were [0.25, 1.22], [0.06, 1.06] and
[0.50, 1.52]. Total +185, including +23 failed and +162 ready checks.
The same inputs with false binding wiped out the entire routing gain.
One marked model was within 35 hits of two specialists over all partial
groups and gained 50 on falsely bound groups. These extra capability
flags are a diagnostic assumption, never available for primary scoring.

| Homogeneous groups | Opportunities | Direct | Weighted | Randomized | Marked |
|---|---:|---:|---:|---:|---:|
| Word | 3,278 | 2,363 | 2,395 | 2,394 | 2,389 |
| Excel | 1,544 | 1,251 | 1,262 | 1,276 | 1,282 |
| PowerPoint | 1,690 | 1,162 | 1,199 | 1,176 | 1,168 |
| Media | 3,358 | 2,408 | 2,392 | 2,435 | 2,443 |

On the same earlier transfer rows, the specialists scored 116–118 vs
direct 120 on stable, 179–183 vs 180 on variable, and 241–248 vs 244 on
burst. Those ranges describe different fits on reused recordings. No
global transfer gain. Retain the incumbent. The strongest evidence here
supports recording the status feed's binding explicitly in a shadow
adapter. Scope checks remain independent.

### 04:46:32 UTC results from d91355c, provisional worksheets

See [commands and setup](README.md#parsing-ahead-of-a-verified-commit).
All 512 pairs (1,024 post-commit checks) matched independent expected
outcomes. No preparation exceeded 100 ms. The four rows each contain
64 identical and 64 replaced pairs in balanced execution orders.
Times below are paired medians in ms.

| Seed, cells | Post-commit saving on identical | Saving on replaced | Extra CPU on identical | Extra CPU on replaced |
|---|---:|---:|---:|---:|
| 1988, 3,000 | 1.346 | −0.012 | 0.039 | 1.640 |
| 1989, 3,000 | 1.374 | 0.011 | 0.017 | 1.495 |
| 1988, 16,000 | 7.087 | 0.030 | 0.041 | 8.045 |
| 1989, 16,000 | 7.477 | 0.010 | 0.028 | 8.093 |

On identical 16k archives, p95 after commit fell from 21.19 to 0.33 ms
and 10.14 to 0.19 ms. On replacements, p95 rose from 10.10 to 12.68 ms
on the first seed. Both arms paid a full parse after substitution.
The largest opportunity is identifying whether a complete snapshot is
available early enough. A better choice between near-tied rankers has
little leverage here. As an illustration, 529 extra useful choices
over boosted on 240,000 jobs, each saving 7.5 ms, would average just
0.017 ms per job if all were reusable. This estimate ignores setup
competition and is not a measured product speedup. Do not add a second
parser or copy native documents without platform evidence.

## 04:47 UTC — move one decision to the observer

Start from d91355c. Recent changes to transport alone have not improved
both speed and deadlines. The new hypothesis is to send an entire
single-use conditional proposal before observing the next state. Evaluate
the identical unique-label rule with the existing event observer, submit
at most once to the same synchronous generation gate and return control
to Python. Each new decision requires another host request. A stopped
state always returns without proposing. Do not optimize the fixture or
look up labels before the observation. No trained ranker can dispatch.

Use fresh blocks 1990 and 1991, 100 jobs each, compared in the same
alternating order as the earlier three-policy comparisons. Compare all
five metrics against polling and event. Watch for stale refusals,
correction delays and cancellation receipts. A useful proxy result
would require a smaller p95 on both blocks with no safety error or loss
of corrected deadlines. Before promotion, consider whether the adapter
can enforce all host barriers independently in the same execution turn.

### 04:54 UTC — single-use local rule, 50e09dd

[Commands](README.md#single-use-rule-beside-the-observer), Chromium
156.0.8078.79. The first format check stopped before measurement.
Formatted the new test. After the collector paused at 04:48:55 the
isolated suite passed 71 tests and the two blocks ran to completion.
At the 04:52 checkpoint the second block was underway. Independently
checked the 600 raw workflows against regenerated receipts and flags,
including all 20 cancellations per policy. No wrong, unsafe or refused
proposal. Maximum measured duration 1,010.7 ms. The fifth column uses
separate scheduling simulations on 1990–1991. The browser saw no
scheduling prediction.

| Policy | Reaction p95 ms | Workflow median ms | Exact ≤500 ms | Revised ≤40 ms | Useful / 1,580 | Reads | Python CPU ms/job |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 56.8 | 508.75 | 76/180 | 51/80 | 831 | 2,108 | 19.06 |
| Event + boosted | 11.6 | 403.85 | 165/180 | 79/80 | 1,139 | 2,198 | 15.28 |
| Local + boosted | 0.5 | 370.90 | 176/180 | 80/80 | 1,139 | 2,196 | 13.13 |

ETA and boosted wasted 3,169 and 2,861 of 4,000 slots. Local p95 was
0.5 ms on each seed vs event at 13.8 and 10.5 ms. Pooled changes vs
event with paired 95% intervals were −11.1 ms [−13.3, −9.8] p95,
−32.95 ms [−38.40, −23.05] workflow, +6.11 points [2.78, 10.00] exact
and +1.25 [0, 3.75] revised. Driver CPU fell 2.15 ms [0.10, 3.69].
This excludes renderer and Node costs. Of 900 latencies, 101 were
recorded as zero. A clock tick cannot resolve all calls, and the
handler can run before paint. The workflow change is more informative
than a ratio of sub-millisecond times.

**Counterexample.** The single-use policy will accept a current,
matching board even if an intervening failure went unseen. Do not
promote it. The independent review identified this during the first
timing block. Add a separate continuity guard and test with fresh
1992–1993. Count every unexplained gap as an incorrect trial even
when an innocuous update might explain it. To test the order effect
put poll in the middle and alternate event against guarded local at
the ends. Same number of cases, observation clock, authoritative gate,
deadline and scorer. Inspect raw timeouts independently.

**Cross-check against parallel work.** The [interruption study](https://github.com/nadkilani/jump-master/pull/359)
already covers duplicates, stops and late corrections. Reuse the cases,
but require the terminal intervention to occur. See the [handoff](HANDOFF.md)
for the early-exit counterexample and Microsoft documentation of late
callbacks after unsubscription. The [timing transfer study](https://github.com/nadkilani/jump-master/blob/78004bf55e72d8f3321da2ee79c2aedbf170eca5/research/anticipation/sprint24/timing_transfer/bench.py#L109-L138)
fits a 100 ms interval to the next six batches of one job. Its reported
trend advantage is a reason to retain a local-rate control. Those hits
are incomparable to choosing one of four jobs in our fixed 400 ms window.
The [real-PC scorecard proposal](https://github.com/nadkilani/jump-master/pull/353)
includes speech and cost. Keep that clock separate. No paid calls or
other branches' code ran.

## 04:59 UTC — guard on continuity, 4bf1f99

[Commands](README.md#continuity-check). At 04:54:07 the guard worker
acquired the lock. It ran the full suite before the 1992 and 1993
timings. Both blocks finished at 04:59:09. Compared all 600 raw
workflows with regenerated expected receipt sequences, including the
20 cancellation prefixes per policy. No unexplained gaps, errors,
refusals or unsafe proposals. Maximum duration 679.2 ms. The inert
gap regression reproduced the unguarded proposal and confirmed the
guard stopped before proposing. The real timing fixture did not lose
an event. A detected gap would disqualify the run.

| Policy | Reaction p95 ms | Workflow median ms | Exact ≤500 ms | Revised ≤40 ms | Useful / 1,625 | Reads | Python CPU ms/job |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.4 | 500.90 | 87/180 | 45/80 | 844 | 2,095 | 18.87 |
| Event + boosted | 9.6 | 389.25 | 173/180 | 80/80 | 1,168 | 2,200 | 13.90 |
| Guarded local + boosted | 0.4 | 358.20 | 177/180 | 80/80 | 1,168 | 2,200 | 12.13 |

ETA and boosted wasted 3,156 and 2,832 of 4,000 slots in the independent
simulation. The choice of observer has no effect on this fifth metric.
Guarded local p95 was 0.4 ms on each seed vs event 11.0 and 9.2 ms.
Exact jobs by 500 ms increased from 85 to 88 and 88 to 89 respectively.
Pooled differences vs event, with paired 95% intervals, were −9.2 ms
[−10.6, −8.2] reaction, −31.05 ms [−39.05, −22.00] workflow, +2.22
points [0.56, 4.44] exact, zero corrected and −1.77 ms [−2.36, −1.18]
Python CPU. Same number of observations. Of 900 reactions 78 rounded
to zero on the browser clock. These times exclude presentation, speech
and the cost of an external authority check. No Windows or Skydive
comparison can be inferred.

**Decision.** Use guarded local with boosted as the next *synthetic
benchmark* incumbent. Keep the original event and poll comparators.
The improvement in verified workflow time replicated with both orders,
subject to the page-local clock and highly constrained action vocabulary.
The safety regression is necessary because the timed fixture alone
rewarded an observer that missed an intervening failure. A native
experiment still needs separate cancellation authority, a trustworthy
sequence or resynchronization, and independent failure monitoring.
Follow [the Windows handoff](HANDOFF.md). The change has no product path.

**Validation.** All 73 lab tests passed on Linux with
`python -m unittest scripts.sprint24.test_{local,preparse,profile_shift,source_mix,interrupt,verifier,failure_rank,shadow,adapt,bench,receipt,stream,reliability,uncertainty,window}`.
Scoped Ruff passed (44 files formatted) and diff checks were clean.
`make ci` stopped at the same 25 unrelated style findings. Its log was
byte-identical to the prior run. Both [Windows jobs for f212ca1](https://github.com/nadkilani/jump-master/actions/runs/50729140738)
passed before pushing this batch. They do not execute the research lab.

**Queue.** The transfer worker resumed at 04:59:10, offset 100512.
Six of 24 batches had already completed. The earlier paused lines are
intentional. Check `.scratch/s24/competition.log` and `competition/`
under the same root. The worker now verifies the counts on disk even
on resume, then produces `result.jsonl` and `swap.jsonl`. If missing
and the pipeline lock is free, clear any intentional pause and run
`bash .scratch/s24/start-competition.sh`. Pause via
`touch .scratch/s24/pipeline/pause` and wait for the batch boundary
before any timing. The launcher retains the 00:41 UTC cutoff. At the
05:25 UTC review, compare sensor results against mixed, routed and
offset. First free development seed 1994. Prioritize stressing the new
local rule under a changing scope, gaps and coalesced input, including
a delayed out-of-process stop. Compare against a fresh authoritative
read when event continuity is unavailable. Do not weaken any gate to
preserve a latency figure. No blind seeds used.

## 05:12 UTC — put revocation and the inert record on one owner

Base 601c0af, implementation 2cdff51. The [two-process protocol](README.md#revocation-across-a-process-boundary)
builds on the local ticket replay. The [unofficial Skydive mirror](https://github.com/jaykv/docs/blob/b5cf60dbbf0a652562b2f6363ec08b974ba42882/mirror/codex/features/skydive.md#L83-L96)
distinguishes takeover and explicit cancellation. [DiveBench](https://github.com/wind127/DiveBench/blob/f02985e2cd4364cb4240835d8a00b1c8d3540949/docs/RESULTS.md#L48-L74)
shows a scripted controller can recover from a wrong initial decision.
Neither provides comparable Skydive timing. Score the first stale record
even if a replacement later succeeds. No change to the five primary
benchmarks. Use the 04:59 results for this separate diagnostic.

Ran 10,000 races each on 1994 and 1995 with the collection lock between
05:11:23 and 05:11:53 UTC. Of 20,000 matched interventions, 14,993
revoked the original before or at record time. The rest revoke after
the first record opportunity, including 4,456 legitimate prior matches.
All policies preserved these and 5,642 fresh replacements or resumptions.
No ambiguous match, closed-scope fresh submission or lost failure flag
out of 4,013 reports. Repeated delivery counts are separate.

| Policy | Stale before notice | Stale after notice | Duplicates | Clean median µs by seed | Clean p95 µs by seed |
|---|---:|---:|---:|---:|---:|
| Cached | 4,939 | 4,814 | 14,209 | 56.45 / 69.42 | 223.62 / 226.61 |
| Check before queue | 3,803 | 3,669 | 11,928 | 121.11 / 131.77 | 388.19 / 425.14 |
| Owner at append | 0 | 0 | 0 | 56.56 / 69.77 | 209.65 / 223.86 |

A late host read can still precede a stop. Serializing consumption and
the inert append avoided a second round trip and matched the oracle on
both seeds. The clean time excludes barriers and process startup. The
stress population deliberately overrepresents races. This ends at an
in-memory record and starts after detection. No external input or native
stop-latency guarantee follows. See the [handoff](HANDOFF.md#last-queue-before-recording).

## 05:18 UTC — bounded delivery exposed missing generations

Revision 516a517. [Reproduction](README.md#bounded-delivery-beside-the-observer).
Paused after 16 of 24 transfer batches. Two 100-job blocks, 1996–1997,
from 05:14:01 to 05:18:39 UTC. Both exited ineligible. Computed the
independent slot score on each seed with `scripts.sprint24.slots.score`.
All 600 jobs retained. Compared opaque receipt sequences and expected
termination against regenerated inputs. No unsafe or refused attempts.
All 20 cancellation prefixes per policy were exact. Four partial
sequences stopped on gaps after a correct prefix. Each received the
full miss penalty. No bootstrap comparisons on failed arms.

| Policy | Reaction p95 ms | Workflow median ms | Exact ≤500 ms | Corrected ≤40 ms | Useful / 1,588 | Gaps | Reads | Python CPU ms/job |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 56.7 | 509.50 | 72/180 | 56/80 | 856 | 0 | 2,085 | 19.17 |
| Guarded local + boosted | 0.5 | 365.75 | 173/180 | 79/80 | 1,147 | 1 | 2,198 | 13.34 |
| Buffered + boosted | 0.7 | 368.40 | 172/180 | 79/80 | 1,147 | 3 | 2,190 | 9.64 |

Waste 3,144 / 2,853 of 4,000 slots for ETA / boosted. At zero-based
row 37 on 1996 the previous incumbent stopped after four receipts.
Buffered stopped at row 80 after three and on 1997 at rows 62 and 97
after four and three. The final visible states were later previews.
The timing records lack a full trace of the missing state. A delayed
driver missing the empty wait is a reproducible mechanism. Do not
assume every real gap is harmless. Reject buffering and withdraw
the unqualified guarded-local promotion from 04:59. Keep event plus
boosted as the reference while testing a synchronous receipt. Require
both continuity and exact completion.

Predeclared [meter calibration](README.md#meter-calibration-at-unfamiliar-resolutions)
at 5ee74fa before inspecting competition scores. Use the [shared queue](README.md#transfer-contention)
as a subsequent unseen link condition at 130000–133071. The fixed
transfer experiments remain development diagnostics. Reserve seeds
1998–2027 for the [web-only neural challenge](README.md#temporal-prediction-with-auxiliary-labels)
at 37cb2b2. Use 2028 and 2029 for the next browser trial at c50db9b.

## 05:25 UTC — two-hour review and immediate receipt results

At c50db9b, [capture the transition](README.md#synchronous-receipt-with-a-guarded-decision)
synchronously after the only accepted proposal. Same page, clocks,
budget, gate, fallback, alternation and scoring. Ran 2028 and 2029
in isolation from 05:19:07 through 05:25:08. The 2029 command exited
ineligible because of the previous guarded arm. Scored the untouched
scheduler separately on that seed. Regenerated all 800 expected
receipt sequences. Every cancellation matched the exact two-step
prefix. Zero unsafe or refused proposals. At row 87 on 2029 guarded
local stopped on a gap after three correct receipts. Retain its full
penalty and exclude it from paired inference. The other arms completed
all 180 jobs exactly with 20 correct cancellations each.

| Policy | Reaction p95 ms | Workflow median ms | Exact ≤500 ms | Corrected ≤40 ms | Useful / 1,593 | Gaps | Reads | Python CPU ms/job |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.7 | 507.00 | 79/180 | 51/80 | 874 | 0 | 2,074 | 21.88 |
| Event + boosted | 11.3 | 402.05 | 169/180 | 79/80 | 1,198 | 0 | 2,199 | 16.05 |
| Guarded local + boosted | 0.6 | 375.90 | 178/180 | 79/80 | 1,198 | 1 | 2,196 | 13.95 |
| Captured + boosted | 0.5 | 375.25 | 178/180 | 80/80 | 1,198 | 0 | 2,200 | 9.67 |

ETA and boosted wasted 3,126 and 2,802 of 4,000 slots. Poll and event
do not detect continuity gaps. A zero in those rows means none reported.
Run `python -m scripts.sprint24.paired --base event --candidate captured .scratch/capture-202{8,9}.json`
and again with poll. On 2028 and 2029 respectively the receipt arm
took 381.05 and 371.25 ms median vs 403.15 and 400.45 for event.
Pooled deltas against event with matched 95% intervals were −10.8 ms
[−11.5, −9.4] reaction, −26.80 ms [−34.15, −22.45] workflow,
+5.00 points [2.22, 8.33] exact, +1.25 [0, 3.75] correction and
−6.38 ms [−7.38, −5.50] Python CPU per job. The driver cost excludes
Node and Chromium. Against poll the median change was −131.75 ms
[−142.75, −124.25]. No inference about a live Windows app, physical
input, rendering, speech or Skydive follows.

**Reallocation.** In six minutes of matched trials the receipt arm
recovered nine additional deadline hits vs event. It also preserved
all observations in this test. Of 900 reaction times 70 rounded to
zero. Stop spending trials on submillisecond DOM differences. A single
unexplained gap remains a veto even at lower driver cost. Retain
captured plus boosted as the provisional synthetic incumbent, with
event and poll as comparators. Prioritize independent replication
with reversed positions and a forced stall through a pause. If the
pause itself is lost, require a stop even when the latest target
matches. A complete ordered event source remains a Windows prerequisite.

Redistribute compute to the temporal model and to the shared-queue
transfer test. The 16 completed transfer batches remain intact.
The single-owner record experiment took 30 seconds and exposed a
more important race than optimizing a second RPC. Stop pursuing
pre-queue authorization. Reassess the value of additional calibration
once the paired sensor results arrive. Training and calibration
remain advisory only.

At 05:25 the independent repository scan counted 64 open PRs and six
issues. The only PR targeting this branch was [#359](https://github.com/nadkilani/jump-master/pull/359).
Rechecked 640cf5f. Accepted proposals can still end the test before
the scheduled intervention. Keep it separate. The [real-PC scorecard issue](https://github.com/nadkilani/jump-master/issues/368)
does not supply comparable timings. No merge, issue closure, CI
change or paid task. Next review due 07:25 UTC.

## 05:27 UTC — auxiliary event forecasts, first fit

[Protocol and invocation](README.md#temporal-prediction-with-auxiliary-labels)
at 37cb2b2. Ran 05:25:08–05:26:58, training seed 209, simulation
1998–2007. 128k randomized web training, 8k separate web validation.
Fit times for summary, sequence only and auxiliary sequence networks
were 10.51, 6.05 and 7.80 s on one CPU thread. Selected epochs 12, 5
and 9 by validation Brier score, with 3,505, 8,113 and 8,213 parameters.
These scores change only metric five. Use the 05:25 table for the other
four. No visual source flags or future events enter inference.

| Policy | Useful / 8,003 | Wasted / 20k | Failed hits | Selected Brier | Late | Unrelated cues | Coarse |
|---|---:|---:|---:|---:|---:|---:|---:|
| ETA | 4,276 | 15,724 | 442 | — | 4,276 | 4,276 | 4,320 |
| Boosted | 5,826 | 14,174 | 788 | .17256 | 5,783 | 5,625 | 5,764 |
| Direct | 5,976 | 14,024 | 854 | .17317 | 5,924 | 5,705 | 5,932 |
| Randomized tree | 6,021 | 13,979 | 908 | .17655 | 5,966 | 5,836 | 5,992 |
| Summary net | 5,956 | 14,044 | 860 | .17612 | 5,925 | 5,737 | 5,918 |
| Sequence net | 5,915 | 14,085 | 878 | .17487 | 5,875 | 5,678 | 5,880 |
| Auxiliary sequence | 6,015 | 13,985 | 948 | .17474 | 5,857 | 5,705 | 5,981 |
| Tree + auxiliary mean | 6,073 | 13,927 | 937 | .17598 | 5,957 | 5,809 | 6,042 |

Sequence alone lost 41 hits vs summaries. With auxiliary supervision
the same sequence inputs gained 100 vs single-task [0.62, 1.86 points].
Averaging with the randomized tree gained 52 vs that tree [0.13, 1.18]
and 247 vs boosted [2.35, 3.85], including +98 ready and +149 failures.
The blend covered 75.88% vs 72.80%. Its all-job Brier improved from
.08170 to .07932, but selected ECE10 worsened from .02773 to .05547.
Do not threshold these probabilities. It lost to the randomized tree
on late watches and unrelated cues. All stress columns reuse the
original jobs.

On homogeneous Word, Excel, PowerPoint and media groups, boosted got
747/1,078, 444/554, 360/560 and 791/1,115. The blend got 784, 463,
386 and 810. On the previous stable, variable and burst transfer
replication boosted got 113/131, 182/250 and 239/351. The blend got
117, 182 and 253. ETA still got 123 on stable. One fit cannot settle
model choice. Keep boosted. Replicate on two reserved disjoint blocks
and check inference and calibration costs before any promotion.

```sh
python -m scripts.sprint24.temporal .scratch --train-seed 210 --first 2008
python -m scripts.sprint24.temporal .scratch --train-seed 211 --first 2018
```

**Validation and worker handoff, 05:28 UTC.** At fe5e49d the deterministic
clock test on the original page confirmed the captured wait survives
a delayed driver. Both a lost correction pause and a lost cancellation
pause still stop before the next proposal. The test clock never runs
in the measured trials. Added the queue experiment at 092539e. Scoped
Ruff and format checks passed on 52 files. All 89 tests passed on Linux.

```sh
python -m unittest scripts.sprint24.test_{shared_link,temporal,fence,meter,local,preparse,profile_shift,source_mix,interrupt,verifier,failure_rank,shadow,adapt,bench,receipt,stream,reliability,uncertainty,window}
```

Diff checks passed. `make ci` still stops on the same 25 unrelated
Ruff findings with byte-identical output to the 04:59 check. Both
[Windows jobs on 601c0af](https://github.com/nadkilani/jump-master/actions/runs/50731923963)
passed before this push. They do not run the research suite.

At 05:27:29 competition resumed at offset 111280 with 16/24 batches
complete. A single waiting process holds the next work request. Both
launchers use the exclusive pipeline lock and 00:41 UTC cutoff.
Inspect `.scratch/s24/{competition,shared}.log` and running processes
before resuming. The shared worker checks both competition reports
and compares all decile controls with the original swap before running
the two replications and 12 new contention batches. Look under the
same root in `competition/{result,swap}.jsonl`, `shared/meter.jsonl`,
`temporal/{209,210,211}.jsonl` and `shared/result.jsonl`. Do not pool
overlapping recordings. No generated model or batch belongs in Git.

If absent, resume incomplete competition first with
`bash .scratch/s24/start-competition.sh`. Then queue the missing worker
with `bash .scratch/s24/start-shared.sh`. A pause during competition
will cause a queued shared worker to exit until competition is done.
Touch `.scratch/s24/pipeline/pause` before timing, wait for a boundary,
acquire the same lock and remove the intentional pause before resuming.
Use the README commands on a new machine. First free development seed
2030. No blind seeds drawn. Priorities are confirming the blend's
transfer and failure recall, checking whether chosen jobs can be
calibrated on web data alone, then testing an exported predictor's
time and memory. Preserve the browser challenge for confirmation
before the final freeze.

## 05:38 UTC — paired transfer diagnostics

Revisions 601c0af and 5ee74fa. [Mixed-source commands](README.md#can-two-sensors-compete-for-the-same-slot),
[swap](README.md#paired-meter-control) and
[resolution test](README.md#meter-calibration-at-unfamiliar-resolutions).
Completed 24 batches at 05:37:55 UTC. Of 6,144 transfers, dropped
0 stable, 336 variable and 728 burst in blocks of eight. This
conditions the results on the full block still being pending.
Verified all batch receipts and matched all eight decile controls
on hits, failed hits and choice differences. Each column below
spends 2,540 slots. The first pairs transfers with simulated jobs.
The other two use the same transfers twice under complementary meter
assignments. Do not pool these samples. Parentheses give failed hits.

| Ranker | Transfers + simulation / 1,360 | Ten steps / 1,520 | Unseen resolutions / 1,520 |
|---|---:|---:|---:|
| ETA | 922 (162) | 1,162 (244) | 1,167 (242) |
| Boosted | 814 (152) | 1,066 (215) | 1,097 (222) |
| Direct | 858 (166) | 1,156 (238) | 1,155 (242) |
| Mixed | 1,063 (204) | 1,220 (238) | 1,268 (246) |
| Routed | 1,067 (209) | 1,166 (226) | 1,167 (230) |
| Calibrated | 1,067 (207) | 1,164 (224) | 1,166 (230) |
| Offset | 1,070 (207) | 1,156 (224) | 1,159 (229) |
| Dual | — | 1,224 (245) | 1,233 (241) |
| Precision | — | 1,265 (247) | 1,261 (238) |

Routing by sensor was weak on mixed workflows and lost 54 to mixed
on deciles. The continuous precision correction gained 45 vs mixed
on deciles [1.59, 4.30 points], with +93 coarse hits offset by −48
byte hits. Failed selections changed by +22 coarse and −13 byte.
On unfamiliar widths it lost seven [−1.84, 0.93 points], including
eight failures. Coarse Brier still improved from .12411 to .10969.
An aggregate calibration gain can hide poorer competition for the
slot. Reject general promotion. Check the untouched shared queue
before changing any calibration procedure. No change to the primary
benchmarks here.

## 05:42 UTC — calibrating selected jobs and measuring inference

Revision f21340a. [Commands, clock caveats and public evidence](README.md#confidence-after-selection).
Third-party OpenDive Calculator logs showed both a timeout and a success
with a first recorded accessibility difference of 1 ms. Independently
checked the [traces](https://github.com/phnx-labs/OpenDive/blob/5cbb574edf96efb192f698ff8d55575c81aeb2f7/experiments/results-exp10.json#L12-L55)
and the harness. Its baseline predates the post-speech clock. Keep
the verified terminal event as the training target. These traces do
not establish a Skydive latency baseline.

Ran 05:40:16–05:42:21, training 212, clean web calibration 2000212,
development 2030–2039. The first four columns below carry forward
the isolated 2028–2029 browser results. The fifth uses independent
20,000-group simulation. None of these rankers controls the browser.

| Observer + scheduler | Reaction p95 ms | Workflow median ms | Exact ≤500 | Corrected ≤40 | Hits / 8,020 | Failed | Waste / 20k |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.7 | 507.00 | 79/180 | 51/80 | 4,274 | 416 | 15,726 |
| Captured + boosted | 0.5 | 375.25 | 178/180 | 80/80 | 5,737 | 747 | 14,263 |
| Captured + direct | 0.5 | 375.25 | 178/180 | 80/80 | 5,911 | 808 | 14,089 |
| Captured + randomized tree | 0.5 | 375.25 | 178/180 | 80/80 | 5,953 | 867 | 14,047 |
| Captured + auxiliary | 0.5 | 375.25 | 178/180 | 80/80 | 5,961 | 938 | 14,039 |
| Captured + blend | 0.5 | 375.25 | 178/180 | 80/80 | 6,007 | 914 | 13,993 |
| Captured + stack | 0.5 | 375.25 | 178/180 | 80/80 | 5,981 | 843 | 14,019 |

The blend gained 270 vs boosted [2.67, 4.13 points]. The stack lost
26 vs blend [−0.88, 0.19] including 71 fewer useful failure checks.
Those are lost preparation opportunities. All actual failure monitoring
remains independent. Do not replace the blend with the stack.

| Forecast on chosen job | Bias | ECE10 | Brier | Late Brier | Unrelated Brier |
|---|---:|---:|---:|---:|---:|
| Boosted | −.01015 | .02735 | .17019 | — | — |
| Blend | −.06717 | .06717 | .17786 | .17486 | .17856 |
| All web calibration | −.01318 | .02363 | .17343 | .17232 | .17567 |
| Winner calibration | −.01985 | .02144 | .17326 | .17174 | .17488 |
| Stack | −.01482 | .01539 | .17271 | .17149 | .17597 |

The blend was underconfident. On the *same choices* the winner fit
reduced Brier by .00460 [−.00519, −.00396 for corrected minus raw].
Both scalar fits preserved every choice. The small difference between
them needs replication. Brier across selectors also reflects different
job difficulty. Despite better calibration on synthetic groups, winner
Brier was .26349, .36554 and .39398 on reused stable, variable and
burst recordings. Do not use the probability for any safety decision.

For 80,000 primary and 4,872 transfer prefixes the data-only blend
matched the fitted model within 1e-12, with identical first maxima.
It retains 8,113 neural parameters and 100 trees. JSON 233,992 bytes,
traced live/peak load 588,006/1,294,087 bytes. Isolated standard-library
median/p95 per group was 684.88/1,297.71 µs vs 90.78/217.30 for boosted
and 176.67/418.71 for direct. This is Linux Python cost. For illustration
only, 270 extra hits at 7.5 ms each save 0.101 ms per group on average
even if all work is reusable. A synchronous extra 0.594 ms at the
median could erase that gain. Keep ranking off the critical path and
prioritize matching the incumbent's cost before promotion.

## 05:44 UTC — shortlists at a fixed preparation budget

Revision bcd3713. [Commands](README.md#spend-fewer-neural-evaluations).
At the eight-minute checkpoint all export and calibration tests had
passed and the fresh shortlist comparison was running. It completed
at 05:44:20. Model 212, web margin seed 3002040, test 2040–2049.
Retain the 05:42 browser columns above. Compare the fifth measure on
7,931 opportunities in 20,000 fresh groups. Late is a paired replay.

| Policy | Hits | Failed | Waste | Late hits | Full winners omitted | Neural calls/group | Median / p95 µs |
|---|---:|---:|---:|---:|---:|---:|---:|
| ETA | 4,216 | 419 | 15,784 | 4,216 | — | 0 | — |
| Boosted | 5,718 | 754 | 14,282 | 5,665 | — | 0 | 97 / 364 |
| Direct | 5,826 | 792 | 14,174 | 5,787 | — | 0 | — |
| Randomized | 5,814 | 849 | 14,186 | 5,805 | — | 0 | 165 / 500 |
| Blend | 5,882 | 872 | 14,118 | 5,818 | 0 | 4 | 767 / 2,009 |
| Top two | 5,874 | 873 | 14,126 | 5,828 | 202 | 2 | 452 / 1,302 |
| 95% margin | 5,826 | 854 | 14,174 | 5,801 | 1,234 | .165 | 169 / 637 |
| 99% margin | 5,861 | 866 | 14,139 | 5,828 | 316 | .775 | 181 / 1,002 |

The fixed pair lost eight vs full [−.27, .06 points]. Learned margins
.00604 and .03943 omitted the full winner in 6.17% and 1.58% of groups,
above their web targets. With a late clock these rose to 9.32% and
3.60%. On stable links the wider rule required 3.35 neural calls on
average. Keep top two as a cost comparator. Neither margin demonstrated
a reliable bound on shifted data. Runtime shows variability across the
two isolated runs. Compare policies within each run.

## 05:46 UTC — two independent temporal repeats

Used the 05:27 replication commands. Seed 210 ran 05:38:14–05:39:49.
Seed 211 ran 05:44:20–05:45:46. The temporal encoder moved unchanged
to observations.py at f21340a and the reporter gained optional names.
The default comparisons are unchanged. Combine disjoint development
groups from 209–211 only. Browser scores remain those at 05:25.

| Fit | Opportunities | Boosted | Randomized tree | Blend | Paired blend gain vs boosted, 95% interval in points |
|---|---:|---:|---:|---:|---:|
| 209 | 8,003 | 5,826 | 6,021 | 6,073 | [2.35, 3.85] |
| 210 | 7,978 | 5,771 | 5,978 | 6,003 | [2.19, 3.64] |
| 211 | 8,023 | 5,782 | 6,000 | 6,050 | [2.64, 4.08] |

Across 60,000 groups with 24,004 opportunities, ETA covered 12,902,
boosted 17,379 (72.40%), direct 17,853, randomized 17,999 (74.98%)
and blend 18,126 (75.51%). Wasted slots in that order were 47,098,
42,621, 42,147, 42,001 and 41,874. Blend gained 350 ready and 397
failed checks vs boosted. Its advantage vs randomized was 127 total
and 96 failed. The 210 interval vs randomized included zero. Selected
ECE10 on the three blends was .0555, .0661 and .0569 vs .0277, .0292
and .0311 on boosted before calibration.

The randomized tree beat the blend by 46 when watches started late
and by 102 when status came from an unrelated job. On coarsened
meters the blend gained 167. Homogeneous Word, Excel, PowerPoint
and media results for randomized → blend were 2,377 → 2,397 of 3,227,
1,385 → 1,394 of 1,670, 1,134 → 1,121 of 1,637, and 2,442 → 2,457
of 3,364. The three fits reused identical transfer recordings. Count
those once. The blend got 117/131 on stable, 181–182/250 on variable
and 250–255/351 on burst. The repeat gains on simulation warrant a
cheaper challenger. The full network stays experimental.

## 05:48 UTC — test a matched inference budget

Revision 7b87b68, [commands](README.md#matched-tree-cost). Seed 213,
fresh 2050–2059. Ran 05:46:16–05:48:11. Four 128k training mixes.
Every challenger used the base 16 features and exactly 57 trees,
maximum 15 leaves. Hybrid substituted 5,640 historical transfers.
Compare the fifth score on 20,000 groups. Use the 05:42 browser
columns for this independent simulation. Parentheses give the number
of useful failure preparations. Late is a replay of the original
jobs with an unknown start time.

| Policy | Hits / 7,985 | Waste | Late | Stable / 131 | Variable / 250 | Burst / 351 | Median / p95 µs |
|---|---:|---:|---:|---:|---:|---:|---:|
| ETA | 4,239 (416) | 15,761 | 4,239 | 123 | 180 | 247 | — |
| Boosted | 5,790 (767) | 14,210 | 5,755 | 113 | 182 | 239 | 79.57 / 190.98 |
| Direct, larger | 5,954 (838) | 14,046 | 5,919 | 120 | 180 | 244 | 168.76 / 369.22 |
| Clean | 5,823 (798) | 14,177 | 5,778 | 118 | 181 | 250 | 81.15 / 192.27 |
| Masked | 5,848 (802) | 14,152 | 5,779 | 118 | 181 | 250 | 79.21 / 185.99 |
| Randomized | 5,869 (859) | 14,131 | 5,798 | 117 | 182 | 248 | 80.15 / 192.87 |
| Hybrid | 5,833 (828) | 14,167 | 5,681 | 120 | 211 | 298 | 79.42 / 201.35 |

At nearly equal median cost randomized gained 79 [0.34, 1.62 points]
vs boosted, with +92 failure checks and −13 ready. Its selected ECE10
was .05937 vs .02600 on boosted. Masked gained 58 [0.14, 1.30]
including +35 failures and +23 ready, with selected ECE10 .02245.
Hybrid gained 29 and 59 vs boosted on reused variable and burst links
but lost 74 on late watches. No promotion. Require both types of
opportunity to hold up across new fits. Replicate all four challengers
with 214/2060 and 215/2070. Check transfer generalization on the
queued contention data, keeping repeated views separate.

**Validation.** Scoped Ruff passed on 59 files. 98 Linux tests passed
in 25.59 s, including finite parameters, portable prediction parity,
winner calibration, shortlist ties and the training budget. Diff
checks were clean. Repository-wide `make ci` still stops at the same
25 unrelated style errors. The output matched the earlier run byte
for byte. No checks were weakened.

```sh
python -m unittest scripts.sprint24.test_{budget,calibrate,blend,shared_link,temporal,fence,meter,local,preparse,profile_shift,source_mix,interrupt,verifier,failure_rank,shadow,adapt,bench,receipt,stream,reliability,uncertainty,window}
```

**05:50 UTC handoff.** Both [Windows jobs on 3cd658a](https://github.com/nadkilani/jump-master/actions/runs/50735463145)
passed before this push. They do not exercise this Linux lab. The shared
queue worker resumed at 05:48:11. Two of 12 batches complete at 05:50:08.
A single waiting worker will check 213 on the shared measurements,
then fit and assess 214 and 215. Look under `.scratch/s24` in
`shared.log`, `shared/result.jsonl`, `confirm-budget.log` and
`budget/{213,214,215}{.jsonl,-shared.json}`. Do not start another
worker if these are active. If missing, use `bash .scratch/s24/start-shared.sh`
first for unfinished collection and `bash .scratch/s24/start-confirm-budget.sh`
for unfinished evaluation. Both check the exclusive lock and checkpoint
between batches, with the same 00:41 UTC shutdown. A pause request
during shared collection requires resuming the waiting scorer once
collection is complete. Use the README commands on another machine.

Keep captured + boosted as provisional incumbent. Next compare failure
and ready gains for each training mix, including on the shared queue.
If the compact hybrid only wins on transfers, test whether trusted
sensor provenance justifies separate calibration before combining
ranks. Drop further model compression unless it improves total
verified time. First free development seed 2080, training seed 216.
Blind range untouched. Next scheduled two-hour review at 07:25 UTC.

## 06:04 UTC — common link and matched training replications

At the eight-minute checkpoint the 12 [contention batches](README.md#transfer-contention)
had finished at 05:59:36, the three matched fits at 06:03:26 and the
[worksheet experiment](README.md#does-preparation-save-time-under-contention)
at afdbefa was running. Used 4e6d1bc and the
[matched tree commands](README.md#matched-tree-cost) for 214/2060
and 215/2070. Same training protocol as 213. No blind data.

The original Chromium collector retained 1,664/3,072 transfers. One
short or completed observation could exclude all eight. This heavily
selects slower cohorts. Exact uses each once. The other columns each
use the same transfers twice under complementary sensor assignments.
No pooling. Count useful hits with failed hits in parentheses.

| Ranker | Exact / 347 | Deciles / 694 | Varied / 694 |
|---|---:|---:|---:|
| ETA | 271 (51) | 533 (105) | 539 (99) |
| Boosted | 239 (50) | 457 (92) | 468 (96) |
| Direct | 263 (48) | 517 (96) | 518 (93) |
| Mixed | 293 (55) | 539 (106) | 570 (105) |
| Routed | — | 529 (101) | 534 (105) |
| Dual | — | 547 (114) | 559 (107) |
| Precision | — | 572 (117) | 569 (110) |

Precision vs mixed repeated the earlier pattern. +33 [2.46, 7.02
points] on deciles but −1 [−2.07, 1.70] on unfamiliar resolutions.
Hybrid at the smaller budget got 296 (59), 291 (57), 294 (54) on
the same exact transfers across fits. All three paired intervals
against mixed include zero. No transfer superiority claim.

Across the three disjoint 20k simulated blocks 2050–2079, 24,031
opportunities, compare the smaller challengers with boosted. Keep
the first four columns from the 05:42 table. Larger direct included
for scale. These counts refer to preparation, never suppression of
independent failure detection.

| Ranker | Hits | Ready | Failed | Wasted | Selected ECE10 range |
|---|---:|---:|---:|---:|---:|
| ETA | 12,791 | 11,522 | 1,269 | 47,209 | — |
| Boosted | 17,328 | 15,021 | 2,307 | 42,672 | .023–.029 |
| Direct | 17,797 | 15,325 | 2,472 | 42,203 | .018–.022 |
| Clean | 17,403 | 15,049 | 2,354 | 42,597 | .018–.026 |
| Masked | 17,449 | 15,108 | 2,341 | 42,551 | .019–.027 |
| Randomized | 17,552 | 15,036 | 2,516 | 42,448 | .052–.059 |
| Hybrid | 17,508 | 15,032 | 2,476 | 42,492 | .051–.058 |

Randomized beat boosted on all three blocks with intervals above
zero but traded away 13 ready hits on the first. Masked lost 26
failed hits on the second and nine total hits with late clocks on
the third. Hybrid lost 74 and 58 on the first and third late blocks.
Retain boosted. Test whether shifting training weight toward likely
winners can help selected calibration without adding inference work.

**Evidence audit.** A [third-party Skydive evaluation](https://github.com/HaochengWang23/SkydivetoLab/blob/61322502a3d1b498b5aaa2c3d1dd6835c7a9e1ff/docs/evaluation/EDS_AUDIT_20261219.md#L3-L22)
retired seven invalid attempts. Mutually exclusive branches, reloads
clearing checker state and an ambiguous substring match could defeat
normal completion. Its replacement required trusted interaction and
rendered output in the same document. The [three replacement records](https://github.com/HaochengWang23/SkydivetoLab/blob/61322502a3d1b498b5aaa2c3d1dd6835c7a9e1ff/dist/research/results.json#L1145-L1224)
show three passes and 15.25 s median task time via Freefall, unknown
model ID. No comparable reaction latency or head-to-head measurement.
Keep positive and idle controls per task version and bind evidence
to the same operation even after a reload.

## 06:08 UTC — what is a useful hit worth?

Revision afdbefa. [Worksheet commands](README.md#does-preparation-save-time-under-contention),
seeds 2080 and 2081, 25% replacement, 06:03:54–06:07:32. Matched
ranking and actual parsing costs, simulated arrival and queue times.
The first four scores below are the earlier 2028–2029 browser comparison.
The fifth uses the new 4,000 groups only. The browser never consumes a
slot forecast. All three browser policies preserved 20/20 stops.

| Observer + ranker | p95 ms | Median ms | Exact ≤500 | Corrected ≤40 | Useful / 1,608 | Wasted |
|---|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.7 | 507.00 | 79/180 | 51/80 | 888 | 3,112 |
| Event + boosted | 11.3 | 402.05 | 169/180 | 79/80 | 1,189 | 2,811 |
| Captured + boosted | 0.5 | 375.25 | 178/180 | 80/80 | 1,189 | 2,811 |
| Captured + masked | 0.5 | 375.25 | 178/180 | 80/80 | 1,201 | 2,799 |

Every replay preserved all 7,727 commits including 1,801 failures.
Depending on finishing times, 823 or 824 inert attributions were
suppressed by stop. Both plain and prepared verification matched the
independent manifests. CPU includes all ranking and charged work for
each policy. Saved time is the reduction in summed commit response
times per group against plain verification. Paired values are in
2080 / 2081 order. This is a synthetic diagnostic. Largest, value
and discounted additionally use known size and cannot compete for
the primary score.

| Selector | Reused (failed) | Prep >100 ms incl. rank | Mean CPU ms/group | Saved ms/group | p95 ms/commit |
|---|---:|---:|---:|---:|---:|
| None | 0 | 0 | 6.01 / 6.41 | 0 / 0 | 7.62 / 7.82 |
| ETA | 634 (51) | 3 | 9.12 / 9.49 | .589 / .597 | 7.44 / 7.58 |
| Largest | 344 (69) | 4 | 11.35 / 11.88 | .484 / .608 | 7.43 / 7.50 |
| Boosted | 848 (111) | 3 | 8.81 / 9.26 | .829 / .838 | 7.38 / 7.48 |
| Masked | 842 (111) | 3 | 8.88 / 9.46 | .868 / .777 | 7.38 / 7.52 |
| Value | 717 (110) | 4 | 10.06 / 10.73 | .950 / .861 | 7.33 / 7.46 |
| Discounted | 790 (85) | 2 | 8.31 / 8.65 | .776 / .750 | 7.42 / 7.49 |

Masked gained 12 hits but lost six actual reuses. The value rule
gained .121 ms [.038, .234] and .023 [−.073, .090] vs boosted while
spending an extra 1.25 and 1.47 CPU ms/group. Discounting saved .50
and .61 CPU ms/group but lost .052 and .088 ms of summed response
time. No replacement. Even boosted spent 2.80 and 2.86 extra CPU ms
over no preparation. Measure staging availability before investing
in speculative parsing. Probe replacement rates 0 on 2082 and 2084,
.75 on 2083 and 2085 with the same commands and changed arguments.
These are independent blocks, not matched estimates of the rate effect.

## 06:10 UTC — test an ordered local decision

At 5567519 the observer consumes at most one queued snapshot before
returning to the driver. It preserves the existing gate and can
only propose once. [Commands and limitations](README.md#ordered-observation-during-driver-stalls).
The controlled test at 108 stalled across the third board and its
entire pause. The earlier captured policy stopped on the gap. The
ordered policy delivered the wait and the pause before the new
request. It accepted exactly the replacement on correction, retained
the two-receipt prefix on cancellation and did not retry a refusal.
Synthetic DOM events only. A same-task disappearance can still lose
a generation and must disqualify the trial.

On Linux at 06:07:32–06:08:03 all 108 tests below, scoped Ruff
lint and formatting, and diff checks passed. Repository-wide
`make ci` stopped at the same 25 unrelated Ruff errors. Verified
byte-identical output against the earlier log. Both [prior Windows jobs](https://github.com/nadkilani/jump-master/actions/runs/50738337574)
on 4e6d1bc passed. Neither runs this Linux lab.

```sh
python -m unittest scripts.sprint24.test_{selection,payoff,budget,calibrate,blend,shared_link,temporal,fence,meter,local,preparse,profile_shift,source_mix,interrupt,verifier,failure_rank,shadow,adapt,bench,receipt,stream,reliability,uncertainty,window}
```

Isolated Chromium 156.0.8078.79, 06:08:04–06:13:59 UTC. Seeds
2120 and 2121. Reconstructed all 800 expected receipt sequences from
the seeded cases. Each policy had 20/20 exact stop prefixes, zero
incorrect jobs, no refusals or unsafe proposals. Neither ordered
nor captured reported gaps. The scheduler ran independently.

| Observer + scheduler | Reaction p95 ms | Workflow median ms | Exact ≤500 | Corrected ≤40 | Useful / 1,590 | Wasted / 4,000 | Python CPU ms/job |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 56.0 | 507.10 | 72/180 | 48/80 | 892 | 3,108 | 17.73 |
| Event + boosted | 10.5 | 392.30 | 168/180 | 79/80 | 1,187 | 2,813 | 14.52 |
| Captured + boosted | 0.4 | 363.20 | 177/180 | 80/80 | 1,187 | 2,813 | 9.45 |
| Continuous + boosted | 0.4 | 362.55 | 175/180 | 80/80 | 1,187 | 2,813 | 13.72 |

Continuous vs captured, paired 95% intervals, p95 difference 0
[−.2, .2] ms, workflow −.65 [−6.65, 4.90] ms, exact −1.11
[−2.78, 0] points, correction unchanged. Both delivered 2,200
snapshots. Python CPU rose 4.28 [3.50, 5.13] ms/job. Pre-paint
timing rounded 86/900 captured and 67/900 continuous reactions to
zero. Neither establishes Windows latency. Reject promotion.
Next combine ordered delivery with returning the immediate post-click
receipt in the same call. Preserve all earlier pending states, the
one-proposal bound and fail-closed gap checks. Compare cost per
verified result and stress pauses without optimizing clock noise.

**Queue.** Commit cd46398 implements [training for likely selection](README.md#training-for-likely-selection).
The 06:12 UTC checkpoint found the second isolated Chromium run in
progress, with no training worker competing for the CPU. The first
window completed. After the second the same exclusive lock protects
the paired report, then the training and replacement sensitivity jobs.
See `.scratch/s24/continuous.log`, `order-report.log`, `selection.log`,
`selection/{216,217,218}.jsonl`, `selection/latency.json` and
`payoff/{2082,2083,2084,2085}.jsonl` under the same root. Check
`ps` for `selection.sh` and active children before restarting any work.
If absent and unfinished, `bash .scratch/s24/start-selection.sh`
resumes completed blocks, with a hard stop at 00:41 UTC. Pause via
`.scratch/s24/pipeline/pause` between blocks before any timed trials.
Read the summaries with `python .scratch/s24/sum-selection.py` and
`python .scratch/s24/sum-payoff.py`.

Use 216/2090, 217/2100, 218/2110. Evaluate weighting against its
own matched unweighted control. Drop it if it fails to improve hits
and selected calibration. Recheck ready and failed hits on shifted
sensors. Stop prioritizing parse optimization if higher replacement
eliminates the small savings. Next free training seed 219, development
seed 2122. Blind range still untouched. The next two-hour review
and repository triage are due at 07:25 UTC.

## 06:24 UTC — eight-minute checkpoint

At e7fb149 the worker was active on fit 216. It completed 216 and
217, then paused at the block boundary at 06:18:11. First two
[selection training](README.md#training-for-likely-selection) blocks
2090–2099 and 2100–2109. Both interventions reduced selected ECE10
but **lost useful checks**. Against their own matched controls, pooled
weighting lost 23 and 42 hits including 19 and 32 failed opportunities.
Randomized weighting lost 28 and 63 including 38 and 41 failed.
Effective training size by squared weight concentration fell from 128k
to about 74.3k. Stop tuning this weighting rule. Preserve the third
prespecified replication in the queue.

The [ordered receipt](README.md#ordered-synchronous-receipt) at 9fe77b6
passed 112 Linux tests and scoped Ruff checks. The unchanged repository
lint failure matched the previous log. No other worker ran during
browser measurements. Seed 2122 disqualified the new policy. The
first read saw a gap, with no outcomes and no attempted clicks,
63.8 ms elapsed at collection. The page already showed a preview.
Attaching after the page starts leaves a window where an initial
wait can disappear before subscription. This is a plausible mechanism.
The raw row does not identify why the driver stalled. Retain the
3,000 ms penalty, do not replay the seed and do not pool the failed
arm in a promotion comparison. At this checkpoint 2123 was running.
Predeclare 2154 and 2155 to test subscribing before the start.

**External check.** [OpenDyv issue 339](https://github.com/OttoOps/opendyv/issues/339)
reports a successful click at 6.6 s and the expected button exit
code but a timeout at 40 s in a Skydive session on Linux. The
[referenced handler](https://github.com/OttoOps/opendyv/blob/d20e6a4aa65302c9d6b273ebf916fc92052f1f37/crates/opendyv-app/src/mcp.rs#L369-L406)
distinguishes individual commands from task completion. Its
[deadline handling](https://github.com/OttoOps/opendyv/blob/d20e6a4aa65302c9d6b273ebf916fc92052f1f37/crates/opendyv-app/src/mcp.rs#L474-L501)
can return a timeout. This is an individual third-party report
and a source inspection, without a matched run or a verified cause.
Measure application evidence separately from acknowledgement and
final reporting. Silence cannot authorize a retry or prove success.

## 06:26 UTC — reject late subscription

Isolated Chromium 156.0.8078.79 from 06:18:38 through 06:25:48.
Seeds 2122 and 2123. Regenerated 1,000 expected receipt sequences.
All policies preserved 20/20 exact cancellations, with no unsafe or
refused proposals. The only gap was job 94 (zero-based) on 2122 in
ordered receipt. The paired tool rejected this comparison. No seed
was discarded. Used the unchanged standalone scheduler for 2122.
The fixed fifth measure is independent of the browser trials.

| Observer + scheduler | Reaction p95 ms | Workflow median ms | Exact ≤500 | Corrected ≤40 | Useful / 1,646 | Wasted / 4,000 | Python CPU ms/job |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.3 | 502.40 | 86/180 | 60/80 | 855 | 3,145 | 17.31 |
| Event + boosted | 10.3 | 393.70 | 162/180 | 80/80 | 1,181 | 2,819 | 13.62 |
| Captured + boosted | 0.4 | 372.30 | 176/180 | 80/80 | 1,181 | 2,819 | 8.67 |
| Continuous + boosted | 0.4 | 374.00 | 175/180 | 80/80 | 1,181 | 2,819 | 13.66 |
| Ordered receipt + boosted, ineligible | 0.4 | 375.55 | 173/180 | 80/80 | 1,181 | 2,819 | 11.04 |

Ordered receipt cost less driver CPU than continuous but failed the
eligibility condition. Retain captured. In these runs 111 of 900
captured latencies rounded to zero before paint.

## 06:30 UTC — arrival forecast versus the value of an earlier read

Revision 77c6ff4. [Commands](README.md#forecast-the-observation-time),
06:26:21–06:29:30. Fits 219, 220 and 221, validation seeds 1000219,
1000220 and 1000221, fresh simulated groups 2124–2153. The network
had 8,288 parameters. Epochs 11, 6 and 6 won on validation. Web
validation chose 300 ms for ETA and direct on all fits, 300/350/300
for boosted and 250/300/300 for forecast. The supervised ranker
uses only the 500 ms output. Joint maximizes expected time saved
over all four jobs and seven possible times. No new browser scores
in this subsection. Keep the 06:26 first four measures.

Across 60,000 groups and 24,012 opportunities, parentheses denote
failed outcomes. Earlier evidence assumes no notice before the
fallback at 500 ms. The final two columns are counterfactual ms
saved per group before charging inference, probe or verifier cost.
A dash retains the named job choice from the corresponding baseline.

| Ranker and time | Useful (failed) | Wasted | Earlier (failed) | No notice | Notice lag 50 ms |
|---|---:|---:|---:|---:|---:|
| ETA + validation | 12,993 (1,279) | 47,007 | 6,760 (625) | 22.53 | .768 |
| Boosted + validation | 17,283 (2,327) | 42,717 | 9,926 (1,295) | 29.94 | .987 |
| Direct + validation | 17,792 (2,441) | 42,208 | 9,528 (1,293) | 31.76 | 1.042 |
| Forecast + validation | 17,818 (2,640) | 42,182 | 8,693 (1,301) | 30.94 | 1.031 |
| Joint job and time | 17,718 (2,921) | 42,282 | 9,562 (1,531) | 31.74 | 1.075 |
| Boosted + 300 | — | — | 9,197 (1,214) | 30.66 | 1.011 |
| Boosted + extrapolation | — | — | 5,140 (1,074) | 19.80 | 1.084 |
| Boosted + learned time | — | — | 9,333 (1,230) | 30.36 | 1.061 |
| Forecast + learned time | — | — | 9,580 (1,410) | 31.25 | 1.100 |

Forecast gained 535 hits vs boosted, including 313 failed and
222 ready. The paired 95% intervals in points were [1.44, 3.06],
[.82, 2.38] and [2.09, 3.66]. Against direct the aggregate gain was
only 26 with 173 fewer ready. Late clocks reduced forecast to 17,451
vs direct at 17,637. Joint gained 594 failed but lost 159 ready
vs boosted. Its modeled savings vs boosted with missing notifications
were 1.03 [.38, 1.67], 2.95 [2.27, 3.63] and 1.41 [.75, 2.06]
ms/group. Direct with a constant tied it within .03 ms in aggregate.
With 50 ms delivery, joint gained only .061 [−.034, .157], .093
[−.011, .196] and .109 [.017, .201]. Prompt independent delivery
leaves no upside. Do not put this model in the response path.

Conditional mean absolute timing error improved from 100.87 ms at
the 300 ms midpoint to 95.21. On separate homogeneous cohorts,
midpoint → model was 102.55 → 92.66 for Word, 102.27 → 93.09 for
Excel, 100.87 → 99.45 for PowerPoint and 99.79 → 95.37 for media.
The same loopback transfers evaluated under each fit showed a reversal.
Average error was 140.49 vs 100.90 ms on variable and 143.23 vs
98.00 on burst. These are repeated measurements of the same jobs.
On variable links, changing only boosted's time lost 19.55, 24.55 and
18.49 ms/group in the missing-notice scenario. Do not generalize web
timing to downloads. At 8d692bd, queue a [paired transfer test](README.md#does-timing-transfer-across-sensors)
using fits 222–224 and 2156–2185. Preserve the matched controls and
check the same-job comparison separately from joint selection.

## 06:35 UTC — subscribe before starting work

Revision 69ff1fd. [Early subscription commands](README.md#subscribe-before-work-starts).
The controlled test on seed 109 advanced the page to its first
preview before Python returned. The late reader rejected a missing
initial wait. The early reader preserved it and returned a single
verified receipt on the next call. Another test refused to inherit
a previous job's wait in the absence of a new start. This demonstration
depends on the isolated single-source fixture.

Timed in Chromium 156.0.8078.79 in isolation from 06:29:30 through
06:35:19. At the 06:32 checkpoint 2154 had passed and 2155 started.
Regenerated all 800 expected sequences and checked each outcome,
including 20/20 exact cancellations per policy. No gaps reported,
refusals, incorrect jobs or unsafe proposals. The second set of trials
does not rehabilitate the earlier failed ordered receipt trial.

| Observer + scheduler | Reaction p95 ms | Workflow median ms | Exact ≤500 | Corrected ≤40 | Useful / 1,633 | Wasted / 4,000 | Python CPU ms/job |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.5 | 505.15 | 81/180 | 57/80 | 865 | 3,135 | 17.12 |
| Captured + boosted | 0.4 | 366.30 | 176/180 | 80/80 | 1,183 | 2,817 | 9.06 |
| Ordered receipt + boosted | 0.5 | 366.35 | 176/180 | 79/80 | 1,183 | 2,817 | 10.65 |
| Armed + boosted | 0.5 | 363.80 | 176/180 | 80/80 | 1,183 | 2,817 | 10.94 |

Armed minus captured, paired 95% intervals, reaction +.10 [−.10, .20]
ms, workflow −2.50 [−4.85, 2.75] ms, deadline unchanged [−2.22,
2.22 points] and correction unchanged. Both delivered 2,200 snapshots.
CPU increased 1.88 [1.26, 2.55] ms/job. Installation precedes the
workflow clock but is charged to Python CPU. Pre-paint timing rounded
66 armed and 127 captured reactions to zero. Keep captured as the
synthetic incumbent. Take early registration and loss detection to
a separate Windows shadow test. Stop tuning submillisecond DOM
dispatch on this fixture.

At 06:25:48–06:26:21 all 120 lab tests passed on Linux. After adding
the paired transfer diagnostic, reran the eight timing and budget
tests and the other worker's full 114-test suite. Scoped Ruff lint,
formatting and diff checks passed. `make ci` still stops on the same
25 unrelated Ruff issues. The failure log matched the earlier one
byte for byte. No CI changes.

```sh
python -m unittest scripts.sprint24.test_{timing,selection,payoff,budget,calibrate,blend,shared_link,temporal,fence,meter,local,preparse,profile_shift,source_mix,interrupt,verifier,failure_rank,shadow,adapt,bench,receipt,stream,reliability,uncertainty,window}
```

**Next checkpoint.** Inspect `.scratch/s24/pipeline` and the logs under
`.scratch/s24`. The early-subscription trials held the exclusive lock
until 06:35:22. Then `selection.sh` resumed fit
218 before worksheet seeds 2082–2085. The waiting `transfer-time.sh`
runs 222, 223 and 224 only after selection prints done. Do not
restart a waiting process. Check the process list, timestamps,
`armed.log`, `selection.log`, `transfer-time.log` and the latest
`.part` file first. If a worker is absent **and** incomplete, run
`bash .scratch/s24/start-selection.sh` or
`bash .scratch/s24/start-transfer-time.sh` as appropriate. These
resume completed blocks under the lock and stop at 00:41 UTC.
Use `.scratch/s24/pipeline/pause` between blocks before another
timed measurement. A pause can require resuming both workers in
order. Use the README for complete reproduction from scratch.

Inspect with `python .scratch/s24/sum-selection.py`,
`python .scratch/s24/sum-payoff.py`,
`python .scratch/s24/aggregate-timing.py` and
`python .scratch/s24/brief-transfer-time.py`. Check the latency
benefit of changing only time on the same selection against a
simple midpoint. Compare earlier failure checks. Drop transfer
timing if it does not recover under common queue contention or
if the benefit disappears under short delivery lag. Next free
training seed 225, development seed 2186. The blind range is intact.
Reassess and review open work at 07:25 UTC.

Both [previous Windows jobs](https://github.com/nadkilani/jump-master/actions/runs/50741351442)
on e7fb149 passed before the next push. They do not test the lab.

## 06:49 UTC — two negative replications and a new objective

At e843b2e, [selection](README.md#training-for-likely-selection)
218/2110 and [worksheet](README.md#does-preparation-save-time-under-contention)
2082–2085 completed at 06:45:08. Prior fits 216–217 were already
logged. On 8,047 opportunities in the third 20,000 groups, ETA,
boosted and direct had 4,322, 5,794 and 5,947 hits. Pooled weighting
changed 5,895 to 5,884 and randomized weighting changed 5,902 to
5,852. Across three blocks, pooled weighting lost 76 total (74 failed)
and randomized weighting lost 141 total (135 failed). Drop both
weighting rules.

| Seed | Replacement | Boosted hits | Actual reuse (failed) | Saved ms/group vs plain | Extra CPU ms/group |
|---|---:|---:|---:|---:|---:|
| 2082 | 0% | 554 | 521 (59) | .978 | 2.59 |
| 2084 | 0% | 624 | 575 (75) | .951 | 1.95 |
| 2083 | 75% | 581 | 131 (15) | .275 | 3.04 |
| 2085 | 75% | 583 | 121 (12) | .282 | 3.54 |

All policies preserved 15,524 committed outcomes including 3,702
failures. Paired intervals for the size-weighted value rule vs boosted
included zero on every block. The two replacement regimes used different
groups. The table is a sensitivity check, not a paired effect of changing
the regime. Stop optimizing early parsing without good evidence of stable
provisional content on a real adapter.

**Decision.** Compare a single 993-parameter scorer across point,
pair and subset losses. Predict one score per prefix. Use actual
competition between randomly grouped jobs only during training.
Check all label combinations against numerical loss derivatives and
require exported predictions and choices to match on disjoint validation
data before evaluation. Require consistent gains vs the identical
pointwise architecture and compare CPU to the incumbent. Reserve
225–227 for training and 2186–2215 for development.

**Source checks.** A third-party [simulated panel report](https://github.com/GehaoZhang6/skydive-car-assembly/blob/886ab5dc8fac05adb9b5c92f32e9f5b6e9676d37/README.md#L3-L7)
reports 20/20 Skydive successes, median 118 s and 56 clicks. Its
[latency analysis](https://github.com/GehaoZhang6/skydive-car-assembly/blob/886ab5dc8fac05adb9b5c92f32e9f5b6e9676d37/tools/latency_series.py#L46-L62)
uses the newest available capture per command batch. [Run logs](https://github.com/GehaoZhang6/skydive-car-assembly/blob/886ab5dc8fac05adb9b5c92f32e9f5b6e9676d37/.gitignore#L1-L2)
are excluded. Separately an [invalidated planner trial](https://github.com/colonelpanic8/freefall-sc2-benchmarks/blob/92c9e6f6e509abd70e40dc193d87533c7babc99d/automaton-le-h2h/README.md#L27-L30)
has [eight child status reports](https://github.com/colonelpanic8/freefall-sc2-benchmarks/blob/92c9e6f6e509abd70e40dc193d87533c7babc99d/automaton-le-h2h/game-2-aborted-planner-bug/tandem/conversation.txt#L72-L81)
after a hold at 331.4 s. Continuing telemetry proves neither renewed
input nor successful release. Neither source gives a comparable reaction
latency. Instrument freshness and release independently.

## 06:56 UTC — better transfer timing has limited value

[Matched timing](README.md#does-timing-transfer-across-sensors)
at 8d692bd completed 06:50:19. Seeds 222–224 used development
2156–2185. Each row below reuses the same held-out 416 groups of
shared downloads (347 opportunities). Each arrow replaces 5,640 of
128,000 web examples with historical downloads. MAE is conditional
on useful jobs, against a 98.01 ms midpoint error.

| Fit | MAE ms | Joint hits (failed) | Earlier failures before fallback | Extra ms/group saved if notice lost, same job | Extra ms/group saved with 50 ms lag, joint [paired 95%] |
|---|---:|---:|---:|---:|---:|
| 222 | 107.56 → 78.58 | 260 (48) → 282 (52) | 36 → 37 | 19.71 | .81 [−.02, 1.64] |
| 223 | 116.22 → 77.58 | 253 (48) → 281 (53) | 37 → 40 | 19.23 | .98 [.13, 1.83] |
| 224 | 104.26 → 78.64 | 262 (50) → 271 (54) | 39 → 33 | 4.57 | .06 [−1.03, 1.14] |

On variable and independent burst downloads the mixed MAEs were
78.55–85.13 and 79.58–86.71 ms, better than midpoints of 100.90
and 98.00 ms. With missing notices and both job and time changing,
shared gains were 25.00, 23.44 and 5.89 ms/group. But primary
simulation joint hits fell 5846 → 5719, 5951 → 5862 and 5809 → 5793.
The transfer correction is useful for timing that source, at the
expense of 232 simulated hits. Stop broad transfer tuning until an
adapter shows frequent notification loss. All savings are optimistic
offline estimates before compute, queues and verification.

At the eight-minute checkpoint the second contest fit was running.
Queued the [age study](README.md#age-of-the-evidence) behind the
third. Test whether individual ages beat both ignoring timestamps
and using the newest source across four jobs. Fit on jitter only.
Backlog is a stress test. Demand transfer replication and inspect
failed hits before recommending instrumentation beyond logging.

## 06:58 UTC — the additional ranking loss buys little

At 42d6647, [contest commands](README.md#learn-from-competition-for-a-slot)
ran 06:50:49–06:56:49. Three fits on independent seeds 225–227,
each with 10 new development blocks, 2186–2215. Four browser metrics
carry forward the 06:35 isolated run on 2154–2155. No additional
browser trials here. All 20 cancellations per arm were correct,
127/900 captured steps rounded to zero on the pre-paint clock.
The fifth score uses 23,875 opportunities in 60,000 new groups.
Failed hits are useful preparations for failures. Missed preparations
never turn off the existing failure check.

| Policy | p95 ms | Workflow ms | Exact ≤500 | Corrected ≤40 | Useful (recall) | Ready | Failed | Wasted | Mean selected ECE10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.5 | 505.15 | 81/180 | 57/80 | 12,842 (53.79%) | 11,524 | 1,318 | 47,158 | — |
| Captured + boosted | .4 | 366.30 | 176/180 | 80/80 | 17,228 (72.16%) | 14,963 | 2,265 | 42,772 | .0290 |
| Captured + direct | .4 | 366.30 | 176/180 | 80/80 | 17,650 (73.93%) | 15,286 | 2,364 | 42,350 | .0243 |
| Captured + point | .4 | 366.30 | 176/180 | 80/80 | 17,583 (73.65%) | 14,971 | 2,612 | 42,417 | .0646 |
| Captured + pairs | .4 | 366.30 | 176/180 | 80/80 | 17,584 (73.65%) | 14,987 | 2,597 | 42,416 | .0655 |
| Captured + subset | .4 | 366.30 | 176/180 | 80/80 | 17,583 (73.65%) | 14,965 | 2,618 | 42,417 | .0645 |

| Fit | Point minus boosted, paired 95% in points | Pairs minus point | Subset minus point |
|---|---:|---:|---:|
| 225 | [.71, 2.19] | [−.44, .10] | [−.60, .30] |
| 226 | [.84, 2.42] | [−.34, .70] | [−.26, .83] |
| 227 | [.53, 2.11] | [−.33, .30] | [−.45, .19] |

Point vs direct had 248 more failure preparations and 315 fewer
ready ones. On rebased clocks it lost 79 total, with unrelated
status it gained 76, with coarse displays it lost 31. On homogeneous
Word, Excel, PowerPoint and media it changed hits by +27, +10, −1
and −39. Reusing 351 burst opportunities, it got 253, 253 and 256
vs 244 for direct and 247 for ETA. These are diagnostic replays.
All nine exports matched all 8,000 validation scores and 2,000
choices per fit. No weights committed.

| Reader, fit 225 | File bytes | Live traced bytes | Median / p95 µs per four |
|---|---:|---:|---:|
| Boosted | 35,896 | 177,317 | 83.07 / 170.66 |
| Direct | 63,511 | 311,230 | 160.64 / 335.37 |
| Point | 21,193 | 36,440 | 160.85 / 336.63 |
| Pairs | 21,177 | 37,424 | 157.06 / 368.41 |
| Subset | 21,230 | 37,208 | 155.23 / 329.84 |

The memory saving concerns traced allocations, not process RSS.
Reject the extra objectives. The compact network costs nearly twice
boosted's median CPU per group with worse selected calibration.
Keep captured + boosted. Next, compress a stronger teacher at the
same inference budget as boosted. Compare hard and soft targets on
identical readings and vary whether the teacher sees a clean meter.
Prior logit distillation changed model size and used the same view.

## 07:03 UTC — timestamp gains reverse under a transfer shift

At f072c82 the [age study](README.md#age-of-the-evidence) ran
06:57:19–07:03:25. At the second eight-minute checkpoint four of
six fits were complete. Fits 228–230 used blocks 2216–2245. Web
and mixed arms saw the same groups and observation delays. The
first four measures carry from the 06:58 table for poll and captured
respectively. Only fresh is the fixed fifth score. Jitter and backlog
replay the very same 60,000 groups with older prefixes. Respectively
59,237 and 59,754 groups contained different ages. Counts are useful
hits (failed hits) over 24,132 opportunities per column.

| Model | Fresh | Wasted fresh | Jitter | Backlog |
|---|---:|---:|---:|---:|
| ETA | 12,918 (1,384) | 47,082 | 12,703 (1,518) | 12,170 (1,579) |
| Elapsed ETA | 12,918 (1,384) | 47,082 | 12,853 (1,545) | 12,498 (1,608) |
| Boosted | 17,329 (2,340) | 42,671 | 16,236 (2,489) | 14,523 (2,552) |
| Direct | 17,770 (2,492) | 42,230 | 16,626 (2,595) | 14,892 (2,653) |
| Web ignore | 17,452 (2,345) | 42,548 | 17,008 (2,459) | 15,703 (2,497) |
| Web batch | 17,496 (2,352) | 42,504 | 17,033 (2,449) | 15,763 (2,482) |
| Web individual | 17,791 (2,580) | 42,209 | 17,346 (2,509) | 16,516 (2,446) |
| Web misstamped | 17,791 (2,580) | 42,209 | 16,808 (2,619) | 15,452 (2,632) |
| Mixed ignore | 17,323 (2,282) | 42,677 | 16,961 (2,421) | 15,821 (2,473) |
| Mixed batch | 17,358 (2,291) | 42,642 | 17,024 (2,439) | 15,847 (2,468) |
| Mixed individual | 17,766 (2,547) | 42,234 | 17,316 (2,485) | 16,536 (2,407) |
| Mixed misstamped | 17,766 (2,547) | 42,234 | 16,961 (2,649) | 15,555 (2,599) |

Web individual vs batch on jitter gained 313 hits, 1.30 points.
Paired 95% intervals per fit were [.79, 1.98], [.71, 1.94] and
[.57, 1.76]. On backlog it gained 753 hits but lost 36 failed
preparations. The corresponding intervals for total recall were
[2.33, 3.79], [2.69, 4.24] and [2.17, 3.46]. Misstamping the
individual scorer lost 538 on jitter and 1,064 on backlog. Fresh
ages are identical, so fresh gains reflect training. Fresh web
individual's mean selected ECE10 was .0578 vs .0256 direct.

On the same jittered transfer observations across fits, web
individual vs ignore gained 4, 6 and 10 hits on variable links
but lost 8, 13 and 20 on burst and 24, 18 and 27 on shared.
Mixed training reduced the shared differences to −3, +5, −3.
No pooling repeated observations. Reject promotion. Next check
measured ages under simultaneous queueing. Log the signals on
Windows before deciding how a scorer should use them.

## 07:04 UTC — queue for the next checkpoint

[Teacher comparison](README.md#teach-with-clean-readings) at 618f737
started training at 07:03:53. Reserve 231–233 and 2246–2275. Check
clean vs same and hard, then half vs hard for overall, failed and
ready preparations, selected calibration and rebased clocks. Compare
the rotated reader times. The new [download study](README.md#measure-observation-ages-during-downloads)
at f2bf633 waits for it under the same lock. Reserve 234 and transfer
offsets 140000–146143. No measured-age or new distillation result
claimed yet. Next free training seed 235 and development seed 2276.
The three blind draws remain reserved.

Inspect the process list, latest .part timestamps, and the logs
`.scratch/s24/{privileged,cadence}.log`. The earlier contest and
freshness logs both end in done. Do not restart workers waiting on
flock. Only if absent and incomplete, resume with
`bash .scratch/s24/start-privileged.sh` then
`bash .scratch/s24/start-cadence.sh`. The latter requires the first
to finish. Both respect `.scratch/s24/pipeline/pause` between
blocks and have a 00:41 UTC hard stop. Leave the CPU free during
the time profile and Chromium collection. Verify 32 rows per
completed transfer batch and all eight file outcomes per wave.
At 07:25 reassess value per unit time and review outstanding PRs
and issues. Prioritize observed transfer and revocation gaps over
more ranking objectives. No Windows or Skydive comparison.

**Checks.** Scoped Ruff lint, format and diff passed. Linux passed
133 tests in the worker and three additional cadence tests. The
standard-library reader also passed with site packages disabled.
`make ci` stops at the same 25 unrelated errors, with output
identical to the earlier guard run. Both [Windows jobs on e843b2e](https://github.com/nadkilani/jump-master/actions/runs/50744325441)
passed before this push. They do not exercise this lab.

```sh
python -m unittest scripts.sprint24.test_{privileged,freshness,contest,small,timing,selection,payoff,budget,calibrate,blend,shared_link,temporal,fence,meter,local,preparse,profile_shift,source_mix,interrupt,verifier,failure_rank,shadow,adapt,bench,receipt,stream,reliability,uncertainty,window}
python -m unittest scripts.sprint24.test_cadence
```

## 07:14 UTC checkpoint — where the teacher helped

Started at 07:06 on 63cf986. No duplicate jobs. The
[teacher trial](README.md#teach-with-clean-readings) at 618f737
finished 07:09:20. Seeds 231–233 used 2246–2275. The clean teacher
changed 31,229, 31,109 and 30,990 of 128,000 training probabilities.
Each student made four-job choices with the same portable budget.
Fit 231 timed in isolation at 07:05:40. The first four columns carry
the 06:35 Chromium run on 2154–2155, 20/20 cancellations per arm.
The timing is pre-paint. Scheduling is independent. 60,000 groups,
24,190 opportunities.

| Observer and scheduler | p95 ms | Workflow ms | Exact ≤500 | Corrected ≤40 | Useful (failed) | Wasted | Mean selected ECE10 | Median / p95 µs per four |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.5 | 505.15 | 81/180 | 57/80 | 13,010 (1,389) | 46,990 | — | — |
| Captured + boosted | .4 | 366.30 | 176/180 | 80/80 | 17,534 (2,328) | 42,466 | .0273 | 78.95 / 176.59 |
| Captured + direct | .4 | 366.30 | 176/180 | 80/80 | 18,032 (2,476) | 41,968 | .0266 | 168.50 / 376.90 |
| Captured + hard | .4 | 366.30 | 176/180 | 80/80 | 17,762 (2,390) | 42,238 | .0283 | 80.45 / 191.28 |
| Captured + same | .4 | 366.30 | 176/180 | 80/80 | 17,731 (2,329) | 42,269 | .0283 | 82.84 / 205.87 |
| Captured + clean | .4 | 366.30 | 176/180 | 80/80 | 17,765 (2,347) | 42,235 | .0284 | 82.62 / 185.44 |
| Captured + half | .4 | 366.30 | 176/180 | 80/80 | 17,770 (2,349) | 42,230 | .0280 | 81.54 / 182.23 |

Clean gained 34 over same. Its paired 95% intervals in points were
[−.32, .28], [−.22, .29] and [.12, .69]. Against hard it gained
three, losing 43 failed preparations. Half gained eight and lost 41
failed preparations. All six intervals against hard included zero.
On unrelated status, clean lost 180 vs hard. Burst replay clean
got 254, 253, 254 vs hard 254, 253, 249 on the same 351 opportunities.
Retire both soft targets. Hard itself beat boosted by 75, 53 and
100 on fresh clocks, including 27, 2 and 33 failures. However hard
lost 45 on late clocks including 67 failed preparations. This
motivates the separate clock ablation below.

Two batches of [measured ages](README.md#measure-observation-ages-during-downloads)
completed under the exclusive lock before the first pause. Of 64
waves, only 33 had all eight pending. All 64 had four pending. All
512 results matched their independent corruption schedules, including
99 failures. Collection paused at 07:11:20 to run the first training
comparison. Fits 235 and 236 completed by 07:14:08. No simultaneous
CPU jobs during timed collection.

## 07:22 UTC checkpoint — train on watches that remain pending

[Forecast commands](README.md#forecast-at-a-later-decision-time)
at 8fdfe95. Three fits, 235–237 on 2276–2305, completed 07:15:31.
The retained counts were 119,795, 119,741 and 119,853 out of
128,000. Each fit used the same count for each arm. All five
scores use the poll or captured browser columns above. Only fresh
below is a new primary score. Other columns replay the same 60,000
groups with different histories. Denominator 23,897 opportunities,
failed preparations in parentheses.

| Policy | Fresh | Wasted | Jitter | Backlog | Sparse |
|---|---:|---:|---:|---:|---:|
| ETA | 12,743 (1,259) | 47,257 | 12,475 (1,376) | 12,110 (1,531) | 12,711 (1,463) |
| Boosted | 17,266 (2,248) | 42,734 | 16,110 (2,356) | 14,438 (2,407) | 16,705 (2,404) |
| Direct | 17,638 (2,357) | 42,362 | 16,555 (2,491) | 14,823 (2,527) | 17,014 (2,351) |
| Hidden | 17,600 (2,387) | 42,400 | 17,233 (2,356) | 16,377 (2,248) | 17,152 (2,236) |
| Hidden sparse | 17,420 (2,293) | 42,580 | 17,128 (2,287) | 16,368 (2,130) | 17,226 (2,256) |
| Forward | 17,573 (2,367) | 42,427 | 17,236 (2,337) | 16,664 (2,274) | 17,146 (2,260) |
| Forward sparse | 17,294 (2,182) | 42,706 | 17,104 (2,206) | 16,464 (2,089) | 17,169 (2,154) |

Forward vs hidden under backlog gained 106, 105 and 76 with
paired intervals [.77, 1.90], [.67, 1.98] and [.24, 1.65] points.
The third lost 14 failure preparations. Mean selected ECE10 rose
from .0563 to .0669. Fresh lost 27, jitter gained three and
sparse lost six. Exposure to longer training delays could explain
the backlog benefit. Do not credit the forward method until matched.

Collection resumed at 07:16:08 and paused at 07:18:08 after two
more batches. At the eight-minute checkpoint two matched fits
had finished, the third and the first clock ablation were running.
The two fits shared CPU only for untimed ranking. No new primary
browser timings or held-out final draws.

**Matched check.** At 3d48218, 241–243 used development 2336–2365.
Retained 118,907, 119,093 and 118,990 training pairs. Mean actual
ages for both broad and forward were 168.25, 167.08 and 168.88 ms.
Fit 243 finished 07:22:50. First four metrics as above. Fifth score
on 24,071 opportunities, 60,000 groups. All variants other than ETA
use the captured observer for reporting. Numbers in parentheses
count useful preparations for failures.

| Model | Fresh | Wasted | Jitter | Backlog | Sparse |
|---|---:|---:|---:|---:|---:|
| ETA | 12,856 (1,316) | 47,144 | 12,610 (1,420) | 12,132 (1,549) | 12,760 (1,497) |
| Boosted | 17,255 (2,259) | 42,745 | 16,173 (2,388) | 14,350 (2,434) | 16,682 (2,421) |
| Direct | 17,799 (2,467) | 42,201 | 16,653 (2,561) | 14,855 (2,563) | 17,047 (2,390) |
| Narrow | 17,803 (2,545) | 42,197 | 17,326 (2,416) | 16,443 (2,349) | 17,268 (2,317) |
| Broad | 17,709 (2,489) | 42,291 | 17,264 (2,395) | 16,569 (2,227) | 17,261 (2,368) |
| Forward | 17,710 (2,423) | 42,290 | 17,208 (2,292) | 16,514 (2,178) | 17,115 (2,177) |

The apparent advantage disappeared. On matched backlog jobs the
forward arm lost 55 vs broad, including 49 failures. Differences
of −21, 0 and −34 had paired 95% intervals [−.91, .38], [−.57, .55]
and [−1.05, .20] points. Broad gained 126 over narrow but lost 122
failed preparations. The comparison changes which jobs are eligible,
so it cannot isolate delay range as the sole cause. Drop forward as
a general challenger. Reduce the proposed six further fits to one
web and one mixed matched transfer check on seed 238. Leave 239–240
and 2316–2335 unused.

## 07:24 UTC — interruption at an unfinished utterance

[Probe](README.md#interruption-while-a-target-is-resolving) a2ff5e4.
Verified the actual parser reached the expected synthetic target.
Used separate source and test fixture imports for each PR. Each
cell counts arrivals at a mock session boundary, with cancellation
propagated / deliberately caught by the lookup. One deterministic
case each. No actual input. The last column is the stricter local
ticket result on all three branches.

| Cue | Sprint 63cf986 | #337 cac0f18 | #347 c78760b | Shadow |
|---|---:|---:|---:|---:|
| No cue | 1/1 | 1/1 | 1/1 | 1/1 |
| Different call cancelled | 1/1 | 1/1 | 1/1 | 1/1 |
| This call cancelled | 0/1 | 0/1 | 0/1 | 0/0 |
| New speech activity | 0/1 | 0/1 | 0/0 | 0/0 |
| Server interruption | 1/1 | 1/1 | 0/1 | 0/0 |
| New utterance corrects target | 1/1 | 1/1 | 0/0 | 0/0 |
| Same utterance corrects target | 1/1 | 1/1 | 1/1 | 0/0 |
| Same utterance adds "please" | 1/1 | 1/1 | 1/1 | 0/0 |

[The request check](https://github.com/nadkilani/jump-master/blob/c78760b5d6721b38e1fb6e1ebdd8952ce0773d9b/src/freefall/live/agent.py#L2579-L2585)
blocked a changed utterance count. A new fragment inside the same
utterance kept the count unchanged. The server path requested
cancellation but also left the count unchanged. This is a reason
to separate call revocation and transcript revision from utterance
count. A blanket hold also incurs a needless recheck on "please".
No production resolver has been shown to swallow cancellation.
The provider may use interruption for audio alone. The test ends
before the session gate and client. No real stale action demonstrated.

**Public evidence.** Rechecked a third-party [ActTempo table](https://github.com/lexmount/acttempo-site/blob/382df0aac477a8034944b4cdcee4f6cedb93aea2/results/miniwob.json#L2-L261).
All 130 typed Skydive scores match the corresponding raw fields
in [study.json](https://github.com/lexmount/acttempo-site/blob/382df0aac477a8034944b4cdcee4f6cedb93aea2/results/study.json#L1).
Among 56 pairs without either retry flag, 51 typed and 47 audio
scores equal one, five typed-only and one audio-only. This excludes
74 pairs. Do not infer a general speech penalty. On button-delay the
typed trial requested a one-second wait. Actions at 5,374 and 6,474 ms
were 1,100 ms apart. The [grader](https://github.com/Farama-Foundation/miniwob-plusplus/blob/63ef788082fc5f51bd8f134ff8135831f6621457/miniwob/html/miniwob/button-delay.html#L22-L45)
awards full credit under 15% timing error. The audio score was .6.
The direction of error is unknown. Intentional waits cannot be
treated as a reaction benchmark or a Jump Master head-to-head.

## 07:25 UTC — two-hour review

**Value per unit time.** No new primary browser incumbent since
05:25. An early subscription fixed a missed start in a controlled
stall and preserved 80/80 corrections. It cost 1.88 extra ms of
driver CPU per job without improving the 500 ms score. Keep early
registration as a Windows diagnostic. Do not spend more time
reducing a pre-paint measurement that often rounds to zero. The
inert Live probe above took seconds and found a counterexample to
utterance-only invalidation. Prioritize changes in instruction during
an in-flight request, particularly after the final wait in the session.

The teacher series took 327 seconds. Eight total hits over hard
labels with 41 fewer failed checks is a poor return. The forward
and matched studies took about eight minutes combined and exposed
a delay-distribution confound. Stop adding auxiliary ranking losses.
The strongest technical question is when preparation saves time
through a verified outcome. Continue measured download transfer,
then measure a fixed-budget verifier under queue contention, including
time to revoke and drain old work. Defer further architecture searches
until there is evidence that a better rank materially helps that path.

**Review queue.** 64 open PRs and six issues. Only #342 changed
among open PRs since 05:25. The [#368 update](https://github.com/nadkilani/jump-master/issues/368#issuecomment-7904084765)
is historical cost evidence. Keep the real-PC scorecard open.
[#353's cost calculation](https://github.com/nadkilani/jump-master/blob/bc205d23fd211e1730fdae9829276b82dc1e0608/benchmarks/realpc/score.py#L35-L50)
can divide known costs by all successes even with incomplete cost
coverage. Added measurement cautions to the Windows handoff.
[#359 sets stopped on acceptance](https://github.com/nadkilani/jump-master/blob/640cf5f8a1d0a8890c3de00e3ea9c9bd67e64a8d/scripts/sprint24/stress_interruption.py#L66-L75)
and [credits stopped](https://github.com/nadkilani/jump-master/blob/640cf5f8a1d0a8890c3de00e3ea9c9bd67e64a8d/scripts/sprint24/stress_interruption.py#L214-L216).
Require independent stop delivery before counting a cancellation.
Keep #337 and #347 separate until their overlapping paths are
checked together. #27 and #43 still need integration beyond
#344 and #345. #65 and #36 need PC evidence and #35 needs signing.
No closure supported. No product, CI or merge changes.

## 07:27 UTC — exact clock invariance still costs hits

[Clock ablation and transfer commands](README.md#remove-reliance-on-a-known-job-start)
at 9b646d8. Seeds 244–246, fresh blocks 2366–2395. Completed
07:26:29. Same independent browser results from the 06:35 trial,
20/20 correct cancellations in each browser arm. 24,036 opportunities
across 60,000 groups. Median and p95 per four-job choice on 244
timed alone at 07:22:50. The scores count failure preparations as
useful. All ordinary checks remain independent.

| Policy | p95 ms | Workflow ms | Exact ≤500 | Corrected ≤40 | Fresh (failed) | Waste | Late (failed) | Median / p95 µs |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.5 | 505.15 | 81/180 | 57/80 | 12,889 (1,268) | 47,111 | 12,889 (1,268) | — |
| Captured + boosted | .4 | 366.30 | 176/180 | 80/80 | 17,371 (2,310) | 42,629 | 17,293 (2,318) | 79.44 / 223.44 |
| Captured + direct | .4 | 366.30 | 176/180 | 80/80 | 17,839 (2,437) | 42,161 | 17,763 (2,303) | 165.22 / 360.21 |
| Captured + hard | .4 | 366.30 | 176/180 | 80/80 | 17,548 (2,343) | 42,452 | 17,344 (2,297) | 78.41 / 189.03 |
| Captured + reset | .4 | 366.30 | 176/180 | 80/80 | 17,472 (2,319) | 42,528 | 17,425 (2,306) | 77.21 / 182.94 |
| Captured + partial | .4 | 366.30 | 176/180 | 80/80 | 17,517 (2,334) | 42,483 | 17,427 (2,307) | 77.95 / 185.37 |
| Captured + omit | .4 | 366.30 | 176/180 | 80/80 | 17,435 (2,308) | 42,565 | 17,435 (2,308) | 79.27 / 202.60 |

All 240,000 feature vectors were checked across replays. In 142,237
the absolute clock changed. No other column changed and no omit
tree split on that clock. Hits and probability metrics were identical
in both views. Omit recovered 91 late hits vs hard, losing 113 fresh.
On the three late blocks it beat boosted by 92, 44 and 6 with
intervals [.58, 1.75], [−.05, 1.16], [−.52, .70] points. Late
selected ECE10 averaged .0255 vs boosted .0341. All clock variants
lost late failed preparations overall vs boosted. Hard gained 177
fresh hits, but lost 39 failed preparations in the third late block.
Direct gained 468 fresh hits at more than twice the median ranking
time, with 15 fewer late failures prepared. Keep captured + boosted.

**Checks and next queue.** 141 Linux lab tests including the matched
controls, plus two new origin tests in a seven-test focused rerun.
Four existing Live tests passed. The probe ran 16 cases on each of
three revisions. Use the 07:04 command adding landmark, cadence
and origin to the test list once each. Scoped Ruff lint, formatting
and diff checks passed. The full `make ci` log matched the existing
25 lint errors. No checks changed. Both [Windows jobs at 63cf986](https://github.com/nadkilani/jump-master/actions/runs/50748161539)
passed. They do not run the lab. An ad hoc smoke assertion counted
three failures in a dummy set containing one. Correcting that
expectation gave three hits including one failure for every reader.
No evidence or scorer changed.

The matched and origin workers finished. Four cadence batches
completed before the second training pause. Collection resumed
07:26:29. Inspect `.scratch/s24/pipeline`, current processes,
`cadence.log`, `future.log` and latest .part timestamps under
`.scratch/s24`. Early terminated **lock waits** were replaced to
serialize the studies. Do not duplicate a running or waiting process.
Only if absent and incomplete, run `bash .scratch/s24/start-cadence.sh`
and then `bash .scratch/s24/start-future.sh`. The latter waits
for collection, scores all three clock exports and runs seed 238
with and without transfer examples. Keep CPU free for Chromium.
Use the pause file between waves of 256 transfers, then resume in
order. Both scripts enforce 00:41 UTC. Check complete records with
`python .scratch/s24/inspect-clock.py` and
`python .scratch/s24/poolstudy.py matched`. Next training seed 247,
development 2396. Inspect coverage and measured signal ages before
drawing conclusions. Next two-hour review 09:25 UTC. Final draw
range remains untouched.

## 07:47 UTC — does preparation beat a cheaper verifier?

From fcf169a, [immutable references and shared queue](README.md#verify-without-a-provisional-file)
at 774149b, single decompression at 36be3e1. The earlier staging
experiment relied on provisional file availability. This time the
only advance information is a trusted specification of every cell.
It is deliberately favorable to speculative verification. Compare an
ordinary parse with an on-demand reference before crediting prediction.

**Five fixed scores.** Browser columns carry the isolated 06:35
2154/2155 trials. All 20 cancellations per arm were exact and 127 of
900 captured steps rounded to zero on the pre-paint clock. New paired
development seeds 2396–2399 had 3,292 opportunities in 8,000 groups.
The additional diagnostic stops do not alter these labels.

| Policy | Reaction p95 ms | Workflow median ms | Exact ≤500 | Corrected ≤40 | Useful recall | Failed hits | Wasted |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.5 | 505.15 | 81/180 | 57/80 | 1,811 (55.01%) | 203 | 6,189 |
| Captured + boosted | .4 | 366.30 | 176/180 | 80/80 | 2,397 (72.81%) | 303 | 5,603 |
| Captured + hard | .4 | 366.30 | 176/180 | 80/80 | 2,405 (73.06%) | 301 | 5,595 |

**Measured CPU, simulated queue.** Each row compares the same jobs,
with one in four producers expected to rewrite. Mean response and
failed p95 include queueing on a worker receiving groups 25 ms apart.
Time in ms. Each triple is plain / demand / boosted. Savings are
summed over committed results per group, demand minus boosted, with
paired 95% intervals. Compare each challenger with its own control.
Changes between rows confound seed, host jitter and implementation.

| Seed | Commits (failures) | Mean response | Failed p95 | CPU/group | Extra savings from boosting vs demand |
|---|---:|---:|---:|---:|---:|
| 2396 | 3,931 (893) | 4.407 / 2.481 / 2.458 | 9.681 / 9.793 / 10.015 | 7.289 / 4.064 / 4.701 | .046 [−.379, .484] |
| 2397 | 3,849 (924) | 4.377 / 2.141 / 2.097 | 8.778 / 9.385 / 9.455 | 6.917 / 3.739 / 4.315 | .084 [−.079, .181] |
| 2398 once | 3,897 (916) | 4.481 / 1.992 / 1.924 | 9.797 / 8.985 / 8.985 | 7.230 / 3.482 / 4.044 | .134 [.105, .164] |
| 2399 once | 3,972 (938) | 4.257 / 1.932 / 1.889 | 8.486 / 7.976 / 7.889 | 7.233 / 3.504 / 4.148 | .086 [−.136, .327] |

The original fallback opened the ZIP twice and failure tails regressed
on both seeds. The next version checks generation before constructing
an on-demand reference and parses the already inflated body on mismatch.
All arms retained 15,649 independent outcomes including 3,671 failures.
After stops only 541 and 576 boosted references were reused on the last
two paced blocks, out of 596 and 619 useful picks. Reuse still pays for
parsing noncanonical bodies. ETA had fewer hits but a lower mean than
boosted in three of four paced blocks. Keep captured + boosted in the
fixed protocol. Do not deploy a speculative worker for this workload.

Under artificially limited service, prioritizing committed checks over
boosted FIFO saved .632 [.395, .897], .697 [.326, 1.210],
.728 [.394, 1.162] and .748 [.445, 1.171] ms/group. Against demand
alone the same policy saved −4.217, −1.237, +1.543 and −.203.
Priority's interrupted builds continued up to 9.169 ms past simulated
stop. Attribution was revoked on receipt. Neither actual input release
nor Office verification was timed. Test queueing and the all-cells-known
assumption on disposable Windows exports before more model work here.

**Independent evidence.** At 4768253 ran
`python -S -m scripts.sprint24.acttempo .scratch/s24/public`.
[The two pinned third-party Skydive datasets](README.md#independent-interruption-evidence)
had 13/30 and 23/382 successful switches with prior-task clicks past
nominal clip end before switching. Seven and thirteen respectively had
at least one over 500 ms later. Keep separate clocks for receipt and
drain. No inference about intent, product safety or relative speed.

**Reproduce and resume.** Follow the linked commands using
`root=.scratch/s24`. Here traces are named by seed under `manifest/`.
Paused Chromium after 16 of 24 batches at 07:38:44. First paired blocks
finished 07:41:12. At the eight-minute checkpoint 2398 was finishing.
2399 completed 07:44:59. Ran the previous lab suite adding
`test_manifest` and `test_dispatch` for 153 passing tests. Scoped Ruff,
formatting and diff checks passed. The full `make ci` log matched the
previous 25 lint errors byte for byte. No checks changed.

Chromium resumed 07:45:42. Check `.scratch/s24/pipeline`, processes,
and the cadence, future and wire logs there under `.scratch/s24`.
One lock serializes all work. Only if absent and incomplete restart in
order via `bash .scratch/s24/start-cadence.sh`, then
`bash .scratch/s24/start-future.sh`, then
`bash .scratch/s24/start-wire.sh`. All stop by 00:41 UTC. Pause
between batches using the pipeline pause file before other timing.
Inspect cadence ages and the matched training reversal with
`python .scratch/s24/inspect-waves.py` after collection. Next
compare on-demand vs plain within each producer on 2400/2401 with
0% and 100% rewrites in opposite orders. Require identical choices,
labels, delays, stops and sizes. The second producer changes whitespace
and stores the generation without compression. Interpret the contrast
as a serializer change. New seeds start at 2402 and fit 247. Next
two-hour review 09:25 UTC. Locked draws remain untouched.

## 08:04 UTC checkpoint — calibrate ETA by sensor

Started from 0edfbae at 07:56. The original cadence collector finished
07:54:51. The clock and matched training worker finished 07:57:54.
No duplicate jobs. All 6,144 downloads independently verified, including
1,247 expected failures. Of 768 waves, 358 had all eight pending and
40 had fewer than four. Kept the first four pending in the predetermined
order on 728 waves. Their last signals had median age 60 ms, p95 270 ms
and maximum 377 ms. 98 of 2,912 retained jobs had fewer than two unique
meter readings. Of these 2,912 jobs, 241 finished too early.

[Cadence](README.md#measure-observation-ages-during-downloads) and
[matched commands](README.md#forecast-at-a-later-decision-time) used
seeds 234 and 238. Individual timestamps got 423/633 hits on web
training and 426 with historical transfers. Ignoring age got 427
and 432. The matched narrow, broad and forward arms got 427/416/418
on web and 433/428/429 with transfers. On primary seeds 2306–2315
the corresponding counts were 5,976/5,954/5,934 and 5,932/5,932/5,900
of 8,125. Every age variant lost to ETA on the measured transfers.
None of the clock adjustments across 244–246 exceeded 436 hits.
Focus on what ETA means on each sensor, then test observation timing.

**Format check.** [Commands](README.md#verify-without-a-provisional-file)
at 36be3e1. Verified paired choices, event, delay, size and stop
across serializers on 2400 and 2401 in opposite orders. Each producer
had the same 7,810 commits including 1,852 failures. On canonical
sheets paced mean ms for plain / demand / boosted were
4.612 / 1.183 / 1.115 and 4.293 / 1.149 / 1.091. With the alternate
producer they were 4.419 / 4.346 / 4.105 and 4.584 / 4.297 / 4.392.
Demand saved 6.681 and 6.151 ms per four-job group vs plain on
canonical sheets. Savings fell to .141 [−1.105, 1.299] and
.561 [−.655, 1.801] under rewriting. Full comparison needs a reliable
format contract. Do not optimize that shortcut further. The paired
serializers represent just 4,000 distinct groups, 1,643 opportunities
and 897 / 1,186 / 1,192 hits for ETA / boosted / hard.

**Five fixed scores.** [Sparse meter tables](README.md#learn-which-meter-estimates-to-trust)
at d9cd455. Fits 247–249 with disjoint primary development blocks
2402–2431, 60,000 groups, 24,343 opportunities. At the eight-minute
checkpoint the first two fits were complete. Third completed 08:04:45.
The first four columns carry the isolated browser evidence from
06:35 on 2154/2155. No new primary browser timing. All 20 cancellations
per browser arm exact. Pre-paint clock with 127/900 captured steps
rounding to zero. ETA-only variants use just the first table level.

| Policy | Reaction p95 ms | Workflow median ms | Exact ≤500 | Corrected ≤40 | Useful recall | Failed hits | Wasted |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.5 | 505.15 | 81/180 | 57/80 | 13,136 (53.96%) | 1,325 | 46,864 |
| Captured + boosted | .4 | 366.30 | 176/180 | 80/80 | 17,473 (71.78%) | 2,329 | 42,527 |
| Captured + direct | .4 | 366.30 | 176/180 | 80/80 | 17,985 (73.88%) | 2,471 | 42,015 |
| Captured + web ETA only | .4 | 366.30 | 176/180 | 80/80 | 14,077 (57.83%) | 2,065 | 45,923 |
| Captured + web | .4 | 366.30 | 176/180 | 80/80 | 16,854 (69.24%) | 2,298 | 43,146 |
| Captured + byte ETA only | .4 | 366.30 | 176/180 | 80/80 | 12,697 (52.16%) | 1,779 | 47,303 |
| Captured + byte | .4 | 366.30 | 176/180 | 80/80 | 12,297 (50.52%) | 2,344 | 47,703 |
| Captured + pooled | .4 | 366.30 | 176/180 | 80/80 | 16,696 (68.59%) | 2,268 | 43,304 |

Linux 247 median / p95 µs per validated choice on 1,000 groups
after 50 warmups, alternating order. Boosted 78.76 / 179.06, direct
160.32 / 339.76, web 31.82 / 65.87, byte 30.53 / 77.26, pooled
29.15 / 66.02. The byte table is 3,795 bytes with 125 cells fit on
5,640 earlier transfers. The times cover full tables only. Web lost
195, 212 and 212 primary hits vs boosted. Direct gained 191, 192
and 129 with 55, 68 and 19 more failures prepared, but still costs
twice the median ranking time. Retain captured + boosted.

**Transfer diagnostic.** One replay per cohort. Cells give useful
hits (failed hits). Byte tables use the same earlier data across
seeds. These repeated cohorts are for development only.

| Cohort | Opportunities | ETA | Boosted | Direct | Byte ETA only | Byte |
|---|---:|---:|---:|---:|---:|---:|
| Stable | 131 | 123 (30) | 113 (29) | 120 (30) | 122 (32) | 124 (34) |
| Variable | 250 | 180 (24) | 182 (24) | 180 (24) | 211 (33) | 212 (33) |
| Burst replication | 351 | 247 (54) | 239 (50) | 244 (52) | 306 (66) | 300 (65) |
| Shared | 347 | 271 (51) | 239 (50) | 263 (48) | 298 (58) | 300 (57) |
| Cadence | 633 | 438 (89) | 392 (77) | 427 (92) | 482 (97) | 475 (99) |

Byte ETA-only vs ETA on cadence gained 6.95 percentage points
[4.15, 9.88] paired by wave. Its selected ECE10 was still .236 vs
boosted .413. A read-only replay replacing every observation with
itself tied exactly across both views. Mixed got 435 (88) and the
ETA-only table's advantage over mixed was [4.35, 10.63] points.
This supports testing the transfer specialist on new waves. Its
general workflow regression rules out a universal replacement.

## 08:06 UTC — the last wait changes the interruption result

[Post probe](README.md#correction-between-approval-checks-and-acknowledgement)
8ba9b4f. Ran all 18 cases on each of 0edfbae, #337 cac0f18 and
#347 c78760b. A fake backend drove the real dry-run Session and
WireSink into an in-memory recorder. One deterministic trial per
cell. In each pair the first digit counts command receipts if the
cue arrives during the Working label wait. The second counts success
reports in a different run when it arrives after receipt but before
the acknowledgement. All latter trials had one receipt. Shadow
counts only records a more conservative ticket would retain for
the current instruction.

| Cue | Sprint | #337 | #347 | Shadow |
|---|---:|---:|---:|---:|
| No cue or different cancellation, each | 1/1 | 1/1 | 1/1 | 1/1 |
| Matching cancellation, activity or spoken stop, each | 0/0 | 0/0 | 0/0 | 0/0 |
| Server interruption | 1/1 | 1/1 | 0/0 | 0/0 |
| New utterance correction without activity | 1/1 | 1/1 | 1/1 | 0/0 |
| Same utterance correction | 1/1 | 1/1 | 1/1 | 0/0 |
| Same utterance adds “please” | 1/1 | 1/1 | 1/1 | 0/0 |

[The earlier lookup check](https://github.com/nadkilani/jump-master/blob/c78760b5d6721b38e1fb6e1ebdd8952ce0773d9b/src/freefall/live/agent.py#L2579-L2585)
on #347 held the new utterance at the earlier barrier. Moving the
same transcript-only cue into the label wait allowed the original
dry-run command through. A new activity event separately cancelled
it. Confirm real event ordering before inferring exposure. A blanket
hold also withheld a harmless continuation. No client, real input,
provider behavior or verified application response tested. Do not
close #347 on the strength of the earlier barrier alone.

**Third-party check.** Reran
`python -S -m scripts.sprint24.acttempo .scratch/s24/public` at
8ba9b4f. [The fixture asks for a single replacement click](README.md#independent-interruption-evidence).
Among successful switches 4/30 and 14/382 had another Red click,
720–1,750 ms later across both files. Count exact multiplicity
separately from earlier-task resumption. No changes to upstream
grades. No Jump Master comparison.

**Checks and continuation.** Ran the previous Linux lab list with
`test_backoff` and `test_refresh` added, 160 passed. Four Live stop
tests passed. Scoped Ruff checks including formatting and diff checks
passed. Full `make ci` produced the identical 25 pre-existing lint
findings. No changes to product, dependencies, fixtures, CI or gates.

After the wire, backoff and check756 workers finished, started the
[paired refresh collector](README.md#replace-the-last-periodic-observation)
at 08:05:22 on 8235892. First 256 transfers completed 08:06:18.
Inspect processes, `.scratch/s24/pipeline`, `.scratch/s24/refresh.log`
and timestamps under `.scratch/s24/refresh`. Only if absent and
incomplete run `bash .scratch/s24/start-refresh.sh`. It resumes
complete batches through 155888 and scores all 24. Use the pause
file only between batches. Keep the CPU free for timing. Hard stop
00:41 UTC for the worker. Local summaries are
`python .scratch/s24/summary756.py` and
`python .scratch/s24/show-backoff.py`. For reproduction above
use `root=.scratch/s24`.

Next compare byte ETA-only against ETA, mixed and boosted separately
on periodic and decision-aligned readings. Check all failure counts,
missing meters and read cost before considering a gain. Then test
whether a calibrated byte specialist can compete with simulated
workflows in the same group. Prefer trusted source metadata to
inferring the application. Use new primary seeds from 2432 and
training seeds from 250. Next two-hour review at 09:25 UTC. No
blind draws yet.

## 08:33 UTC — first checkpoint after 08:25

Started on 54ed61d. The refresh worker had resumed at 08:22:54
after two stops between complete batches for PR integration checks.
20 of 24 batches complete at 08:33:27. The next worker is waiting
on the same lock. No concurrent scoring or duplicate collection.

Before looking at labels, fixed the next comparisons. With the
incumbent's 228 tree traversals per group, test uniform depth,
full evaluation of two finalists and a variable shortlist from the
same 14-tree prefix. Keep direct as the uncapped control. Reserve
calibration seeds 250–252 and development seeds 2432–2461. Test
whether the small byte table still helps against other kinds of
work when the observation age changes. Compare calibration on the
earlier links and on earlier periodic waves, neither on refresh.
Use visual seed 2462. Precommit a subsequent stress test with a
capacity drop and a recovery separately, seeds 2463 and 2464.
The first four clocks and the locked evaluation remain untouched.

## 08:37 UTC — paired refresh on 6,144 transfers

Ran [refresh](README.md#replace-the-last-periodic-observation) through
155888 on the 8235892 collector. Later batches include the optional
capacity callback in the default disabled state. Scored at 08:37:03.
All 1,183 corrupt files verified as failed. Across 768 waves, 5,177
transfers were pending, 349 waves had all eight pending, 730 had at
least four and 647 presented an opportunity. The 38 short waves
stay outside this diagnostic. Useful hits include failed hits in
parentheses. Intervals are paired 95% bootstrap percentage points
for replacing the final reading, resampling eligible waves.

| Reader | Periodic | Refreshed | Change interval |
|---|---:|---:|---:|
| Shortest ETA | 424 (70) | 427 (81) | −1.83 to 2.76 |
| Boosted | 385 (69) | 403 (80) | −0.16 to 5.73 |
| Direct | 401 (73) | 416 (79) | −0.16 to 4.76 |
| Mixed | 433 (75) | 442 (83) | −1.23 to 3.94 |
| Pooled table | 447 (81) | 497 (97) | 4.51 to 10.96 |
| Byte ETA only | 455 (88) | 533 (110) | 8.88 to 15.34 |
| Full byte | 468 (90) | 540 (108) | 7.87 to 14.69 |

The full byte table improved from 72.33% to 83.46%. Its advantage
over refreshed ETA was 17.47 points [14.09, 21.01]. Against refreshed
byte ETA only it gained seven useful hits [−0.46, 2.52 points] and
lost two failed hits. No clear reason to prefer the larger reader.
Refreshing improved the specific predictor more than the shortest
ETA rule on these waves.

Median / p95 / maximum age fell from 60 / 277.05 / 435 ms to 0 / 1 /
9 ms. The synchronous four-watch read took 0.237 / 1.059 / 44.033 ms.
Of the retained waves 39 took over 1 ms and four over 10 ms. Periodic
readings had no missing final values. Seven refreshed readings had no
visible file, four verified ready and three failed 1–5 ms later.
Inspect each retained wave's `read_us` and zip `latest` with `rows`
where the last fraction is negative. Never infer success from absence.
Both arms paid the read delay before the same clock started. There is
no measured gain in actual reaction time here.

**Independent audit.** Reran
`python -S -m scripts.sprint24.acttempo .scratch/s24/public` on the
[two pinned community datasets](README.md#independent-interruption-evidence).
0/45 Cekura and 2/98 Full-Duplex-Bench backchannels included any Red
in the grading window. The published Skydive continuation grades
were 44/45 and 93/98. A missed continuation can happen without a
replacement. No changed grades or local comparison.

## 08:39 UTC — 228 traversals and one slot

[Progressive scoring](README.md#share-the-tree-budget-across-four-watches)
at e4492fd, 08:37:06–08:38:07. Three independent 20,000-group blocks,
calibration seeds 250–252 and fresh development seeds 2432–2461.
24,198 opportunities in 60,000 groups. First four columns carry
forward the isolated 06:35 Chromium comparison on 2154–2155. No
browser policy changes or new primary timing. Cancellations exact
20/20 in both arms. Captured had 127/900 steps rounded to zero on
the pre-paint clock. The two experiments are independent.

| Policy | Reaction p95 ms | Workflow median ms | Exact by 500 ms | Correct by 40 ms | Useful hits (recall) | Failed hits | Wasted |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.5 | 505.15 | 81/180 | 57/80 | 12,987 (53.67%) | 1,308 | 47,013 |
| Captured + boosted | .4 | 366.30 | 176/180 | 80/80 | 17,441 (72.08%) | 2,300 | 42,559 |
| Captured + direct | .4 | 366.30 | 176/180 | 80/80 | 17,922 (74.06%) | 2,424 | 42,078 |
| Captured + pilot | .4 | 366.30 | 176/180 | 80/80 | 17,728 (73.26%) | 2,325 | 42,272 |
| Captured + uniform | .4 | 366.30 | 176/180 | 80/80 | 17,929 (74.09%) | 2,411 | 42,071 |
| Captured + two | .4 | 366.30 | 176/180 | 80/80 | 17,894 (73.95%) | 2,410 | 42,106 |
| Captured + adaptive | .4 | 366.30 | 176/180 | 80/80 | 17,785 (73.50%) | 2,329 | 42,215 |

Median of three isolated Python timing summaries, µs per group
after 50 warmups and 1,000 measured groups in each pass. The same
timing corpus was reused. Paired gains compare each block to boosted.

| Model | Wall median | Wall p95 | CPU median | Extra hits in each block | Extra failures prepared |
|---|---:|---:|---:|---|---|
| Boosted | 84.34 | 223.83 | 84.88 | 0, 0, 0 | 0, 0, 0 |
| Direct | 160.51 | 520.38 | 161.10 | 140, 169, 172 | 32, 44, 48 |
| Pilot | 84.16 | 236.10 | 84.77 | 81, 105, 101 | 4, 8, 13 |
| Uniform | 122.15 | 330.49 | 122.79 | 141, 159, 188 | 32, 29, 50 |
| Two | 125.24 | 376.10 | 125.92 | 131, 159, 163 | 25, 45, 40 |
| Adaptive | 87.09 | 241.52 | 87.73 | 116, 108, 120 | 14, 5, 10 |

Uniform beat two in each block. Stop optimizing the two-finalist
rule. Adaptive stopped after 14 trees on 55,392/60,000 groups.
It missed the direct choice in 3,353 groups. These
disagreements include any later changes in rank among surviving
candidates. Shortlist retention was not measured separately. Its
gains over boosted had separate 95%
paired intervals [0.78, 2.03], [0.65, 2.04], [0.82, 2.16] points.
But the 14-tree pilot alone recovered 287/344 extra hits with a
much smaller artifact. Its intervals were [0.33, 1.61], [0.59, 1.98],
[0.61, 1.94]. Keep boosted while testing whether the pilot survives
profile changes and stale clocks. Its probabilities come from a
partially trained ensemble. Recheck calibration before routing.

## 08:39 UTC — an aggregate improvement can hide lost failure coverage

[Source comparison](README.md#compare-a-download-specialist-against-visual-watches)
at f1d06b5, visual seed 2462, no unmatched waves. Four decisions
per bootstrap cluster. 1,108 opportunities and 1,460 slots. These
are recombinations of the same 730 eligible waves. Cells give hits
and failed hits. Rightmost column shows visual picks out of all slots
on the refreshed view. Byte denotes the ETA-only specialist here.

| Policy | Periodic | Refreshed | Refreshed visual hits | Visual picks |
|---|---:|---:|---:|---:|
| ETA | 713 (124) | 746 (132) | 143 (16) | 418 |
| Boosted | 468 (87) | 549 (103) | 205 (34) | 876 |
| Direct | 513 (97) | 624 (117) | 203 (32) | 765 |
| Mixed | 584 (107) | 700 (135) | 196 (33) | 680 |
| Routed | 577 (105) | 695 (131) | 199 (32) | 690 |
| Prior mixed calibration | 571 (106) | 692 (132) | 193 (32) | 683 |
| Byte | 773 (147) | 880 (169) | 115 (17) | 393 |
| Prior byte calibration | 768 (147) | 878 (169) | 115 (17) | 408 |
| Local mixed calibration | 797 (146) | 827 (153) | 36 (4) | 77 |
| Local byte calibration | 830 (148) | 900 (169) | 39 (3) | 90 |

Refreshed raw byte beat refreshed ETA by 12.09 points [9.27, 14.95].
Local calibration lowered refreshed byte ECE10 from .203 to .112.
It moved 303 more slots to downloads, gaining 96 download hits but
losing 76 visual hits, including 14 fewer visual failures. Its net
20-hit gain over raw byte has a paired interval [−.002, 3.721] points.
Do not promote it. Selecting a watch never changes actual monitoring
or failure detection. Evaluate opportunity-normalized coverage per
source and counts of jobs that never get preparation under repeated
competition. Test explicit wait-time limits before using local odds.

## 08:41 UTC — preserve the source before reranking

Eight-minute checkpoint. The 14-tree pilot and 32-tree models are
in independent replication. Completed seed 253 at 08:40:46 with
254 running. The capacity collector is waiting on the same lock.
While the second fit ran, investigated the slot imbalance above.

Added the within-source comparison after seeing that imbalance.
Replayed seed 2462 and verified all earlier fields identical. No
new trials. Of 1,460 groups, 1,018 offered useful byte jobs (245
with a useful failure) and 316 offered useful visual jobs (78 with
a useful failure). 226 offered both kinds. The local byte policy's
three visual failure picks are just 3/78. Its highest aggregate
score would conceal that loss.

| Fixed parent source | Refreshed parent → reranked hits | Failed hits | Paired gain interval, points | Visual failed hits |
|---|---:|---:|---:|---:|
| ETA | 746 → 813 | 132 → 147 | 4.23 to 7.93 | 16 → 19 |
| Boosted | 549 → 625 | 103 → 121 | 5.18 to 8.47 | 34 → 38 |
| Mixed | 700 → 755 | 135 → 145 | 3.44 to 6.55 | 33 → 32 |

With periodic readings the ETA-controlled gain shrank to 19 hits
[0.18, 3.34 points]. Keeping the same sensor on each decision
isolates improvement within sources, without guaranteeing every
failure count increases. Replicate the ETA comparison under the two
new bandwidth regimes. No observation or action is suppressed.

## 08:43 UTC — the 14-tree pilot is undercalibrated

At ef8494e checked whether one monotone correction after selection
repairs the confidence of partial tree predictions. Optimized only
on the selected jobs in 8,000 independent web groups. Estimated
slope 1.21147 and intercept .46664. Three new blocks (2495–2497)
had 2,462 useful opportunities in 6,000 groups. For these scheduler
checks the first four fixed measurements remain as at 08:39.

| Scheduler | Useful hits | Failed hits | Wasted | Selected ECE10 by block |
|---|---:|---:|---:|---|
| ETA | 1,328 (53.94%) | 133 | 4,672 | — |
| Boosted | 1,798 (73.03%) | 229 | 4,202 | .035 / .031 / .035 |
| Pilot | 1,809 (73.48%) | 231 | 4,191 | .059 / .067 / .057 |
| Calibrated pilot | 1,809 (73.48%) | 231 | 4,191 | .032 / .028 / .032 |

Selected Brier fell on every block against raw pilot. It still
trailed boosted on 2496 (.18172 vs .17970). A scalar correction
cannot change a choice. Pilot lost four failed hits to boosted
on 2495 and nine total hits on 2497. These are small samples.

From the repository root, after fitting 253 as below, run

```sh
python - .scratch/s24 <<'PY'
import sys
from pathlib import Path
import numpy as np
from sklearn.linear_model import LogisticRegression
from scripts.sprint24.budget import evaluate
from scripts.sprint24.calibrate import winners, logits, web_rows, useful, calibration, _jobs
from scripts.sprint24.shadow import Shadow

root = Path(sys.argv[1])
pilot, boosted = (Shadow.load((root/p).read_bytes()) for p in ("secant/253/pilot.json", "portable/boosted.json"))
web = web_rows(2000256)
scores = np.array([pilot.probability(p) for p, _, _ in web])
idx = winners(scores)
fit = LogisticRegression().fit(logits(scores[idx]), useful(web)[idx])
print(fit.coef_.item(), fit.intercept_.item())
for seed in range(2495, 2498):
    (offers, hits), y, v = evaluate(list(_jobs(seed, 2000)), dict(boosted=boosted, pilot=pilot))
    b, p = winners(v[:, 1]), winners(v[:, 2])
    adjusted = fit.predict_proba(logits(v[p, 2]))[:, 1]
    print(seed, offers.sum(), hits.sum(0)[:, :2].tolist(), calibration(y[b], v[b, 1]),
          calibration(y[p], v[p, 2]), calibration(y[p], adjusted))
PY
```

## 08:44 UTC — cheaper speed estimates beat the incumbent in all three blocks

[Secant experiment](README.md#fit-a-smaller-model-around-a-robust-speed-estimate)
e4492fd. Ran 08:38:50–08:44:26. Independent masked web training
seeds 253–255 and primary development seeds 2465–2494. Each fit
used 128,000 examples. The pilot is always the same first 14 direct
trees. One slot per group. First four scores as in the 08:39 table
on the same poll and captured policies. Fifth over another 60,000
groups with 24,044 opportunities. Timings are medians of three
isolated summaries on the same 1,000 measured groups in µs.

| Scheduler | Useful hits (recall) | Failed hits | Wasted | Median CPU | Wall median / p95 |
|---|---:|---:|---:|---:|---:|
| ETA | 12,952 (53.87%) | 1,358 | 47,048 | — | — |
| Boosted | 17,387 (72.31%) | 2,370 | 42,613 | 82.35 | 81.79 / 194.95 |
| Direct | 17,787 (73.98%) | 2,497 | 42,213 | 159.75 | 159.19 / 364.64 |
| Base 32 | 17,535 (72.93%) | 2,431 | 42,465 | 57.84 | 57.32 / 146.83 |
| Sparse secant 32 | 17,592 (73.17%) | 2,488 | 42,408 | 70.13 | 69.62 / 171.80 |
| All pairs 32 | 17,604 (73.22%) | 2,461 | 42,396 | 77.09 | 76.58 / 197.89 |
| Robust 32 | 17,778 (73.94%) | 2,495 | 42,222 | 104.62 | 104.02 / 263.01 |
| Pilot | 17,698 (73.61%) | 2,404 | 42,302 | 83.27 | 82.71 / 212.66 |

Sparse secant gained 80, 53 and 72 hits over boosted, with paired
95% intervals [0.34, 1.63], [0.06, 1.32], [0.26, 1.53] points.
It picked 32, 41 and 45 additional failed jobs. Median CPU fell
14.8%. It gained 258 hits on late starts and 141 on coarse meters.
Unrelated status signals exposed a weakness. Changes in hits were
−38, +23 and +8, with −9 failed hits in the third fit. The burst
transfer replay lost three hits in the last fit. All pairs won 12
more primary hits in total but lost 43 late-start failed hits on 253.
Pilot lost eight and three failed hits on the second and third
primary blocks and lost six variable-link hits in the same replay
for each fit. The 32-tree robust model missed direct by just nine
primary hits but still cost 27% more CPU than boosted.

**Decision.** Keep the incumbent. Prioritize sparse secant with
unreliable status training over more tree allocation variants.
The 32-tree base control also improved, so do not attribute the
whole gain to estimating speed. Next hold data, shrinkage, model
size and examples fixed. Compare dropping unbound warnings, replacing
some during training and using them as delivered. Check failures in
every cohort and the actual cost before considering promotion.
Development intervals exclude model search and host variation.

**Checks.** At ef8494e all 172 Linux lab tests passed with
`python -m unittest scripts/sprint24/test_*.py`. The 1,050 timing
groups gave identical choices and all 8,400 probabilities matched
bit for bit for boosted and direct against 54ed61d. Scoped Ruff
check, format check and diff checks passed. Full `make ci` stopped
on exactly the previous 25 lint errors (byte-identical output).
Both [Windows jobs on 54ed61d](https://github.com/nadkilani/jump-master/actions/runs/50757068169)
passed. They do not run this lab.

**Continuation.** Race, check827 and secant workers completed. The
[capacity shift](README.md#unexpected-capacity-changes) worker took
the lock at 08:44:26. It alternates drop and recovery, 24 batches
each, with no other compute while timing. Inspect processes,
`.scratch/s24/pipeline`, `.scratch/s24/shock.log` and output timestamps.
Only if absent and incomplete use `bash .scratch/s24/start-shock.sh`.
A pause file under pipeline stops it between batches. Clear it
before resuming. Local hard stop 00:41 UTC. Summaries are
`python .scratch/s24/read-race.py drop recover` and
`python .scratch/s24/read-secant.py`. Use root=.scratch/s24.
The within-source replay is in race/restricted.jsonl.

Use fresh primary seeds starting at 2498 and training seeds from
257. Compare refreshed ETA and within-ETA by source per regime,
including all failure counts and missing readings. Next two-hour
review at 09:25 UTC. No locked draws yet.

## 09:03 UTC — unreliable status and a 32-tree preparation model

[Status comparison](README.md#status-from-another-job) at 5a83017
on ec8af07. Three fits on 128,000 masked web jobs each, seeds
257–259. Same examples and capacity across four variants. Fresh
development seeds 2498–2527 yielded 24,210 opportunities in 60,000
four-job groups. No new browser policy. Carry forward the isolated
06:35 Chromium trials on 2154 and 2155 for the first four measures.
20/20 cancellations exact per arm. Captured had 127/900 steps
rounded to zero on the pre-paint clock. Separate scheduler trial.

| Policy | Reaction p95 ms | Workflow median ms | Exact by 500 ms | Correct by 40 ms | Useful hits (recall) | Failed hits | Wasted |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.5 | 505.15 | 81/180 | 57/80 | 12,928 (53.40%) | 1,347 | 47,072 |
| Captured + boosted | .4 | 366.30 | 176/180 | 80/80 | 17,409 (71.91%) | 2,281 | 42,591 |
| Captured + direct | .4 | 366.30 | 176/180 | 80/80 | 17,944 (74.12%) | 2,454 | 42,056 |
| Captured + ordinary sparse | .4 | 366.30 | 176/180 | 80/80 | 17,735 (73.25%) | 2,390 | 42,265 |
| Captured + blind | .4 | 366.30 | 176/180 | 80/80 | 17,432 (72.00%) | 2,287 | 42,568 |
| Captured + drop half | .4 | 366.30 | 176/180 | 80/80 | 17,730 (73.23%) | 2,385 | 42,270 |
| Captured + foreign half | .4 | 366.30 | 176/180 | 80/80 | 17,547 (72.48%) | 2,259 | 42,453 |

The drop model gained 150, 67 and 104 useful preparations over
boosted. Paired 95% intervals by block in points were [1.20, 2.53],
[.21, 1.43] and [.65, 1.91]. Of 321 additional hits, 217 were
ready jobs and 104 failures. Compared with ordinary sparse training
it lost five hits and five failures. All three primary intervals
versus ordinary crossed zero. The evidence for dropping status during
training is resistance to unrelated signals, with gains of 146, 143
and 126 hits versus ordinary [1.29, 2.35], [1.20, 2.34] and
[1.04, 2.05] points. Selection confidence still needs work. Drop
had higher selected Brier than boosted on every primary block,
.1750/.1752/.1740 vs .1727/.1739/.1729. The policies choose
different jobs, so this comparison also reflects job difficulty.

| Scheduler | Late start | Unrelated status | Coarse meter | Median CPU µs | Wall median / p95 µs |
|---|---:|---:|---:|---:|---:|
| Boosted | 17,357 (2,318) | 16,841 (2,429) | 17,297 (2,293) | 80.63 | 80.15 / 195.83 |
| Direct | 17,842 (2,328) | 17,153 (2,386) | 17,805 (2,464) | 163.40 | 162.88 / 368.27 |
| Ordinary | 17,619 (2,264) | 16,882 (2,425) | 17,531 (2,379) | 68.94 | 68.46 / 161.30 |
| Blind | 17,330 (2,225) | 17,432 (2,287) | 17,288 (2,288) | 64.73 | 64.25 / 162.33 |
| Drop | 17,631 (2,285) | 17,297 (2,444) | 17,566 (2,391) | 65.72 | 65.27 / 158.06 |
| Foreign | 17,440 (2,188) | 17,359 (2,319) | 17,376 (2,259) | 64.14 | 63.64 / 194.95 |

Parentheses count failed hits. Each stress column reuses the
same 60,000 groups. CPU and wall columns are medians of the three
isolated 1,000-group timing summaries with 50 warmups each.
Median CPU for drop fell 18.5% versus boosted. Its late-start
advantage hid 33 fewer failed hits. On historical downloads it
gained 6/8/6 hits on stable and 3/5/8 on burst, but changed by
−1/+1/−2 on variable. No new transfer samples there.

### Shared banner counterexample

Seeds 2528–2530. Each family has 6,000 groups across fits. Every
group contains only one held-out profile. Each cell shows useful
hits with the failed subset. The broadcast pairs use the exact
same pending jobs and labels. Blind scores matched exactly per job.

| Profile | Offers | Clean boosted | Clean drop | Banner boosted | Banner drop |
|---|---:|---:|---:|---:|---:|
| Word | 3,226 | 2,349 (434) | 2,409 (456) | 2,335 (485) | 2,398 (529) |
| Excel | 1,613 | 1,325 (192) | 1,340 (192) | 1,298 (216) | 1,323 (207) |
| PowerPoint | 1,741 | 1,153 (525) | 1,190 (550) | 1,218 (595) | 1,225 (597) |
| Media | 3,341 | 2,296 (215) | 2,358 (208) | 2,250 (224) | 2,322 (228) |

The aggregate advantage over boosted in every family hides nine
fewer Excel failure preparations with a shared banner and seven
fewer media failure preparations on clean input. Keep boosted.
Drop the foreign-feed approach for now. Its primary failure count
regressed, even though its selected ECE10 looked good. No change
to actual warning handling or verification.

### 09:03 UTC — receipt, timeout and task completion

Ran the [offline status audit and dry-run probe](README.md#lost-acknowledgement-after-a-receipt)
at 9c2d304. Independently verified the pinned macOS data digest and
counted 117 full and 24 zero grades for finished trials, two full
and 15 zero grades for timeouts on Skydive build 1002610. The
third-party driver grades later. This broader slice overlaps the earlier
17 dialog pairs. The status alone cannot tell us whether the task
succeeded. No Jump Master comparison or measured Windows effect.

The new recorder probe delivered a late positive reply after a
cancelled send or expired wait in nine cases on each revision.
ec8af07 and #337 cac0f18 each produced six uncertain replies and
three cancellations. #347 c78760b produced five uncertain replies
and four cancellations, adding the server interruption. All 27
had exactly one receipt and no success attributed to the late
reply. The 18 earlier cases also passed per revision. The original
ec8af07 output matched the earlier 0edfbae output byte for byte.
This check ends after a single simulated request. It cannot rule
out a subsequent retry by a planner or establish the actual state
of a desktop.

### 09:04 UTC — eight-minute checkpoint and queue

On resumption at 08:56, 11 capacity batches had completed. Paused
after 13 at 08:58:00. Three parallel deterministic fits and scores
finished before the serial portable timings at 09:00:13–09:00:16.
The profile audit and 175 Linux lab tests passed. Scoped Ruff checks,
formatting and diff checks passed. Full `make ci` produced the same
25 unrelated lint errors, with output identical to ec8af07. No
product, fixture, primary scoring, dependency or CI changes.

Capacity collection resumed at 09:01:13. At 09:04, 15 of 48 batches
complete. Check `.scratch/s24/pipeline`, running processes and
`.scratch/s24/shock.log`. Only if absent and incomplete resume using
`bash .scratch/s24/start-shock.sh` with no pause file. Keep compute
idle while timing. Hard stop for this worker at 00:41 UTC. Read
results with `python .scratch/s24/read-race.py drop recover`.
Use `root=.scratch/s24` for commands above. The earlier 206–208
results in status are from profile_shift. Read 257–259 with
`python .scratch/s24/read856.py` and `python .scratch/s24/show856.py`.
Never add the same transfer cohort across multiple fits.

1. Keep the drop model as a challenger. Test the interaction of
   status loss with unknown start time on fresh groups. Attribute
   the late failure deficit to profiles after scoring. Check whether
   clock augmentation recovers failures without exchanging them for
   ready hits. Avoid more variants of the foreign donor sampler.
2. As capacity results arrive compare within-ETA to ETA on identical
   fresh readings per regime, including visual failures and read cost.
3. Next two-hour review at 09:25 UTC. Use development seeds from
   2531 and training seeds from 260. The locked sample is untouched.

## 09:20 UTC checkpoint — the clock and the missing readings

Resumed from 3125a54 at 09:12 UTC with the transfer worker active.
Paused at 09:13:25 after 25 complete batches. Three parallel fits
and all scores finished by 09:15:50. Timed serially through 09:15:54,
then audited until 09:17:27. Code at 874cf3b. Use the
[late subscription commands](README.md#late-subscriptions-and-failure-coverage)
with `root=.scratch/s24`. No changes to the fixture, budgets or scoring.

The earlier drop model lost 33 failure preparations on late starts.
Replayed training seeds 257–259 on 2498–2527, requiring exact
agreement on hits and failed hits before attributing the difference.
Media −32, Word −13, PowerPoint −12 and Drive −6 were partly offset
by Excel +11, Chrome +7, Calendar +6 and Gmail +6. Media has its own
generator. Group composition matters. These are net credits per
profile across competing jobs, not isolated recall per app.

**Fresh development.** Training seeds 260–262 on 2531–2560.
60,000 slots of which 23,965 could help. Every job still gets its
ordinary checks. First four columns carry the same 06:35 browser
comparison on 2154–2155 throughout both studies. The schedulers were
evaluated separately. All browser arms stopped correctly 20/20.
Captured time is before paint, with 127 of 900 steps rounded to zero.

| Policy | Reaction p95 ms | Workflow median ms | Exact by 500 ms | Correct by 40 ms | Useful hits (recall) | Failed hits | Wasted |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.5 | 505.15 | 81/180 | 57/80 | 12,958 (54.07%) | 1,305 | 47,042 |
| Captured + boosted | .4 | 366.30 | 176/180 | 80/80 | 17,364 (72.46%) | 2,298 | 42,636 |
| Captured + direct | .4 | 366.30 | 176/180 | 80/80 | 17,747 (74.05%) | 2,374 | 42,253 |
| Captured + ordinary | .4 | 366.30 | 176/180 | 80/80 | 17,481 (72.94%) | 2,336 | 42,519 |
| Captured + drop | .4 | 366.30 | 176/180 | 80/80 | 17,588 (73.39%) | 2,383 | 42,412 |
| Captured + reset | .4 | 366.30 | 176/180 | 80/80 | 17,563 (73.29%) | 2,370 | 42,437 |
| Captured + both | .4 | 366.30 | 176/180 | 80/80 | 17,530 (73.15%) | 2,380 | 42,470 |
| Captured + short | .4 | 366.30 | 176/180 | 80/80 | 17,314 (72.25%) | 2,183 | 42,686 |

**Diagnosis.** Cells show hits (failures). Late start and unrelated
status replay the 60,000 slots above. Join and collision are paired
views of 18,000 additional groups with 7,253 opportunities on
2561–2569. The first truncates by elapsed time, the second also
borrows unrelated status. Timings include validation and selection
over four jobs, medians across three 1,000-group passes.

| Model | Late start | Unrelated | Join | Collision | CPU median µs | Wall median / p95 µs |
|---|---:|---:|---:|---:|---:|---:|
| Boosted | 17,278 (2,300) | 16,680 (2,409) | 4,780 (702) | 4,663 (729) | 82.38 | 81.86 / 279.48 |
| Direct | 17,638 (2,221) | 16,939 (2,346) | 4,996 (648) | 4,896 (679) | 173.14 | 172.66 / 603.49 |
| Ordinary | 17,430 (2,204) | 16,748 (2,360) | 4,455 (703) | 4,379 (733) | 70.22 | 69.63 / 313.06 |
| Drop | 17,431 (2,239) | 17,074 (2,446) | 4,459 (697) | 4,382 (707) | 67.52 | 66.93 / 276.31 |
| Reset | 17,545 (2,360) | 16,762 (2,389) | 4,558 (759) | 4,462 (755) | 67.17 | 66.59 / 264.00 |
| Both | 17,500 (2,354) | 17,010 (2,425) | 4,537 (738) | 4,466 (752) | 67.03 | 66.51 / 296.75 |
| Short | 17,275 (2,137) | 16,813 (2,210) | 5,051 (620) | 4,973 (662) | 65.29 | 64.81 / 264.75 |

Reset alone beat boosted by 68/59/72 primary hits, with paired
95% intervals [.21, 1.50], [.10, 1.38], [.29, 1.51] points.
It gained 60 late failure hits but lost 20 with unrelated status.
Both recovered 54 late failure hits and gained 16 with unrelated
status, yet lost 243 total with short histories. Short won 271
extra hits on join while losing 82 failures, including 51 in Word
and 36 in PowerPoint. Reject replacing boosted. Next, decouple
shortening from reset and test the training loss on fresh groups.

## 09:25 UTC — two-hour review and independent history loss

**Decision.** Keep captured and boosted. The main browser clock
already rounds to zero on many steps. Across this interval the
strongest measured scheduling gain came from changing **when**
a reading arrived. The 08:37 refresh comparison gained 72 useful
full-byte checks on 647 opportunities. It still needs a test charging
read duration against the time to independent verification. Repeated
small model fits took around two minutes per three-fit study. The
last one below bought about 16 µs per four jobs. That is useful
CPU headroom for several simultaneous watches and far too small
to explain the historical Windows reaction gap. Stop the clock and
weight sweep here. Spend the next block on surprise changes in
capacity, competing work and end-to-end time to verified results.

**Follow-up at 874cf3b.** Same [recipe](README.md#late-subscriptions-and-failure-coverage)
with training seeds 263–265. Started 09:22:24. All primary and
transfer scores complete by 09:24:30, isolated portable timings
by 09:24:32. Primary development seeds 2570–2599, one slot per
group as before. The four browser measurements are carried forward
from 06:35. Useful opportunities 23,896 in 60,000 groups.

| Policy | Reaction p95 ms | Workflow median ms | Exact by 500 ms | Correct by 40 ms | Useful hits (recall) | Failed hits | Wasted |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.5 | 505.15 | 81/180 | 57/80 | 12,847 (53.76%) | 1,348 | 47,153 |
| Captured + boosted | .4 | 366.30 | 176/180 | 80/80 | 17,134 (71.70%) | 2,271 | 42,866 |
| Captured + direct | .4 | 366.30 | 176/180 | 80/80 | 17,639 (73.82%) | 2,418 | 42,361 |
| Captured + both | .4 | 366.30 | 176/180 | 80/80 | 17,397 (72.80%) | 2,407 | 42,603 |
| Captured + mixed | .4 | 366.30 | 176/180 | 80/80 | 17,295 (72.38%) | 2,314 | 42,705 |
| Captured + weighted | .4 | 366.30 | 176/180 | 80/80 | 17,395 (72.79%) | 2,560 | 42,605 |
| Captured + conditional | .4 | 366.30 | 176/180 | 80/80 | 17,293 (72.37%) | 2,353 | 42,707 |

Weighted gained 63/88/110 hits over boosted, paired bootstrap
95% intervals [.15, 1.45], [.45, 1.79] and [.67, 2.04] points
resampling pairs of groups. Net +289 failed and −28 ready.
Compared with the same mixed training without weights it gained
100 hits (+246 failed, −146 ready). Two of three intervals versus
mixed crossed zero. Compared with direct it gained 422 failed picks
and lost 280, with 244 fewer hits overall. Selected ECE10 was
.012/.010/.017 vs .028/.031/.032 for boosted. Training reweights
the target and policies select different jobs, so never interpret
these scores as calibrated probabilities of success.

**Stress.** Same column definitions as above. Join and collision
share 18,000 new groups on 2600–2608, 7,228 opportunities.

| Model | Late start | Unrelated | Join | Collision | CPU median µs | Wall median / p95 µs |
|---|---:|---:|---:|---:|---:|---:|
| Boosted | 17,098 (2,311) | 16,576 (2,445) | 4,841 (768) | 4,689 (779) | 80.45 | 79.93 / 179.09 |
| Direct | 17,511 (2,284) | 16,871 (2,396) | 5,023 (730) | 4,866 (714) | 165.80 | 165.24 / 372.11 |
| Both | 17,362 (2,353) | 16,988 (2,491) | 4,587 (768) | 4,504 (764) | 68.88 | 68.29 / 187.33 |
| Mixed | 17,241 (2,223) | 16,962 (2,399) | 5,057 (707) | 4,982 (723) | 65.13 | 64.64 / 177.81 |
| Weighted | 17,318 (2,500) | 17,023 (2,626) | 5,095 (853) | 5,012 (859) | 64.76 | 64.21 / 166.15 |
| Conditional | 17,250 (2,276) | 16,941 (2,409) | 5,079 (797) | 5,013 (807) | 63.39 | 62.89 / 163.48 |

Versus boosted, weighted gained 78/106/70 on join and 100/137/86
on collision. All six paired intervals excluded zero. Word and
PowerPoint failed hits changed by +16/+7 on join and +27/+14 on
collision. Calendar lost 13 failures on collision even though the
aggregate gained 80. Weighting short records alone lost 35 failures
on late start and 36 with unrelated status. On old stable, variable
and burst transfers weighted changed hits by +5/+7/+6, −1/−2/−1
and +1/+5/+6 across fits. Do not promote on selected averages.

### Evidence and review at this checkpoint

The [ActTempo audit](README.md#lost-acknowledgement-after-a-receipt)
at the pinned digest found adjacent identical click commands in
12/119 full grades and 9/39 zero grades on Skydive build 1002610.
Of 14 and 10 such pairs respectively, 3 and 5 had identical
post-command JPEG digests. The driver sleeps 800 ms before the
screenshot on this path. Repetition and unchanged images occur in
both outcome classes. Neither can verify a failure or justify a retry.
Third-party macOS evidence only. No head-to-head or Windows timing.

Separate review found 62 open PRs and six open issues. No new PR
was necessary. Two same-repository branches now have verified fixes.

- [#361](https://github.com/nadkilani/jump-master/pull/361) 3c2eecb
  → 2ac0e0a. Retire stale coordinates on filtered edits and reject
  conflicting updates. 54 element tests passed.
- [#359](https://github.com/nadkilani/jump-master/pull/359) 640cf5f
  → 0b07b47. Early receipts had prevented later cues. Seven red
  regressions before the fix. Five tests passed with controlled
  timers. Two isolated passes over the same 40 cases per arm
  found five guarded refusals and zero unsafe proposals. Event
  scored 39 then 40, poll 38 then 38, coalesce 40 then 40.
  Independent stress fixture only. No change to the five scores.
- [#366](https://github.com/nadkilani/jump-master/pull/366) at
  9105111 remains blocked. From clients, `cargo test --offline
  --locked -p freefall-protocol --test spec` failed two of seven
  tests on unknown base_table. A legacy Python receiver silently
  dropped a retained control in an add-only update. Require explicit
  capability agreement and full resynchronization before sending
  any deltas. No merges or protocol changes.

At 09:25:14 all 180 Linux lab tests passed via
`python -m unittest scripts/sprint24/test_*.py`. Scoped Ruff,
format and diff checks passed. Full `make ci` stopped on the same
25 lint findings, byte-identical to the previous log.

### Next checkpoint

1. Capacity worker resumed at 09:25:23 with 25/48 complete.
   Inspect `.scratch/s24/pipeline`, processes and `.scratch/s24/shock.log`.
   Resume only if absent and incomplete with
   `bash .scratch/s24/start-shock.sh`. Pause between batches with
   `touch .scratch/s24/pipeline/pause`, wait for the logged pause,
   then remove the pause file before restarting. No competing
   compute during timing. Hard stop 00:41 UTC. Read completed
   reports with `python .scratch/s24/read-race.py drop recover`.
2. Retain source assignment. Compare within-source ETA reranking
   against ETA alone under the capacity switch. Count verified
   failures, the cost of the final read and pending work overtaken
   by completion during that read. Keep uninterrupted monitoring.
3. Use development seeds from 2609 and training seeds from 266.
   Local summaries `python .scratch/s24/read922.py` and
   `python .scratch/s24/show922.py`. The blind draws are untouched.
   Next two-hour review at 11:25 UTC.

## 09:28 UTC — can the final read pay for itself?

At 62326a5 ran [lead](README.md#charge-the-final-read-against-preparation-time)
with `python -m scripts.sprint24.lead .scratch/s24 refresh`.
Reused the 730 eligible waves from 08:37 with the byte model fixed.
Expiry is now fixed at 500 ms from the beginning of the read, as a
separate counterfactual. The primary table above stands. Count
useful preparations (verified failures in parentheses). Intervals
give paired 95% bootstrap differences in hit counts versus periodic
on whole waves. Periodic scored 467 (91) in every row.

| Extra delivery ms | Always refresh | Difference interval | Refresh if best score below .5 | Difference interval |
|---:|---:|---:|---:|---:|
| 0 | 539 (108) | +51 to +95 | 480 (97) | +1 to +25 |
| 25 | 484 (94) | −7 to +42 | 478 (97) | −2 to +24 |
| 50 | 431 (82) | −63 to −7 | 472 (95) | −8 to +18 |
| 100 | 354 (65) | −143 to −84 | 465 (95) | −16 to +12 |

Selective refreshed 266/730 waves. At most four selected jobs per
cell lay within .5 ms of a boundary. The unconditional read helped
when local but lost its advantage with tens of milliseconds of
delivery delay. The selective strategy sacrificed most of the local
gain. Its simulated 50 ms result is inconclusive. The synchronous
read also blocks the verifier loop. These logs cannot tell us how
many transport completions overtook the read. The earlier queue
item needs a separate observer to establish that on Windows.

Paused after 28/48 capacity batches at 09:28:27, ran 12 targeted
tests including two new cases and scoped Ruff, format and diff
checks. Full lint log matched the previous 25 findings. Resumed
at 09:28:33. On completion repeat this diagnostic on drop and recover,
unchanged. Keep the same development seed queue and locked sample.

## 09:43 UTC — when is the last observation worth waiting for?

Started 09:35 UTC from d5b7ec2 with a clean tree and 35/48 capacity
batches complete. Observed one worker making progress. Paused at
39/48 for the [acquisition study](README.md#learn-the-value-of-the-last-observation)
at 7760250. Training seeds 266–268, development 2609–2638.
Training and scoring ran 09:39:47–09:40:30. Three fits, each on
8,000 groups of web histories. Each forecast asks whether the next
read will *change which job gets a useful preparation*. It sees the
previous group before requesting any additional information. One
boosted ranking per chosen view. All possible choices were scored
offline to preserve paired comparisons.

For this entry and the next, carry forward the matched 06:35 browser
runs 2154/2155. All 20 cancellations per arm were exact. Reaction
time is pre-paint with 127/900 captured steps rounded to zero.
Scheduling was measured separately. No browser speed gain inferred.
There were 23,974 opportunities in 60,000 fresh four-job groups.

| Policy | Reaction p95 ms | Workflow median ms | Exact by 500 ms | Correct by 40 ms | Useful hits (recall) | Failed hits | Wasted |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.5 | 505.15 | 81/180 | 57/80 | 12,892 (53.77%) | 1,256 | 47,108 |
| Captured + boosted | .4 | 366.30 | 176/180 | 80/80 | 17,241 (71.92%) | 2,245 | 42,759 |
| Captured + direct | .4 | 366.30 | 176/180 | 80/80 | 17,726 (73.94%) | 2,414 | 42,274 |
| Captured + previous | .4 | 366.30 | 176/180 | 80/80 | 16,854 (70.30%) | 2,391 | 43,146 |
| Captured + learned | .4 | 366.30 | 176/180 | 80/80 | 17,196 (71.73%) | 2,269 | 42,804 |

The gate requested the final group read on 14,377, 4,190 and
13,772 of the 20,000 groups per block. It skipped 46.1% overall.
Relative to always refreshing it gained 10, lost 68 and gained
13 hits. Paired bootstrap 95% intervals in points were [−.28, .57],
[−1.53, −.19], [−.28, .58]. Reject promotion. There is some signal.
A random gate with the same read count per block would average the
previous and latest hit totals weighted by the observed read rate.
Learned beat that expectation by 42.3, 30.0 and 59.1 hits. With
50 ms added only to the read path in sensitivity replay, it skipped
every final read. That tied the previous-only rule at 16,854 hits
vs 14,681 always refreshing. No need for a model in that case.

**Eight-minute checkpoint.** Paused again after 41 batches. Added
an independent [delivery measurement](README.md#verify-during-delivery)
at 0e88e30. Verification can now run during the final read. A
synchronized test blocked the sampler until a verifier finished.
The recorded terminal mask, fractional time boundaries and the
no-refill rule passed. All 188 lab tests passed via
`python -m unittest scripts/sprint24/test_*.py` on Linux.
Resumed at 09:43:02. Queue a second gate to address the unstable
read rates, then score the planned transfer cohorts.

## 09:45 UTC — require independent evidence before skipping

At 8c0ce79 trained on seeds 269–271 and evaluated 2639–2668 with
the [confirmation commands](README.md#learn-the-value-of-the-last-observation).
Paused after 43 batches from 09:45:04 to 09:45:37. Kept each group's
four cost variants on the same side of the training split. No
development jobs in confirmation. There were 24,108 opportunities
in the next 60,000 groups. Same independent browser measurements.

| Policy | Reaction p95 ms | Workflow median ms | Exact by 500 ms | Correct by 40 ms | Useful hits (recall) | Failed hits | Wasted |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.5 | 505.15 | 81/180 | 57/80 | 12,949 (53.71%) | 1,268 | 47,051 |
| Captured + boosted | .4 | 366.30 | 176/180 | 80/80 | 17,250 (71.55%) | 2,225 | 42,750 |
| Captured + direct | .4 | 366.30 | 176/180 | 80/80 | 17,758 (73.66%) | 2,368 | 42,242 |
| Captured + previous | .4 | 366.30 | 176/180 | 80/80 | 16,920 (70.18%) | 2,355 | 43,080 |
| Captured + full | .4 | 366.30 | 176/180 | 80/80 | 17,280 (71.68%) | 2,314 | 42,720 |
| Captured + half | .4 | 366.30 | 176/180 | 80/80 | 17,137 (71.08%) | 2,316 | 42,863 |
| Captured + confirmed | .4 | 366.30 | 176/180 | 80/80 | 17,333 (71.90%) | 2,226 | 42,667 |

Confirmed requested 48,927 final reads, 18.5% fewer than boosted.
It gained 32/51/0 total and −2/+3/0 failed preparations. Paired
95% intervals vs boosted in points [0, .81], [.21, 1.07] and
[0, 0]. The third fit read every time. Compared with its half-size
control, confirmation bought 196 hits with 32,757 extra group
reads and lost 90 failed preparations. At simulated 50 ms the full
model again chose the previous readings throughout. Confirmed spent
26,204 reads to get 16,552 hits including 2,094 failures. That
lost 368 total and 261 failed picks against previous only.
Keep boosted. Do not pay for confirmation without testing delay
and checking the failure tradeoff. The read counts are hypothetical
decisions on known traces, with no measured CPU or power savings.

Five targeted tests passed including two new sign-test cases.
Scoped Ruff, format and diff checks passed. Both lab batches
encountered the same 25 pre-existing lint findings in `make ci`
with logs identical to d5b7ec2. Both [Windows jobs at d5b7ec2](https://github.com/nadkilani/jump-master/actions/runs/50770301362)
passed. They do not run these lab experiments.

### Third-party refresh evidence

Recomputed the [screen-pair audit](README.md#screens-after-an-input-in-third-party-skydive-runs)
from the pinned macOS digest and matched **all six** driver digests
to historical source. On Skydive build 1002610 there were 41 explicit
screen requests immediately after a non-screen input across 24 of
158 runs. JPEGs changed in 34, split 17 each across full and zero
grades. Seven unchanged pairs included two in full grades. The median
frame-log gap was 1,965 ms (470–8,190). A new picture can be useful
even after the driver's built-in wait, but image equality cannot
decide whether to retry. This is descriptive third-party evidence,
with multiple pairs per run and no matched Jump Master comparison.

## 09:51 UTC checkpoint — a local refresh helps on both links

The remaining capacity batches finished at 09:50:56. The worker had
paused after 47/48 at 09:49:45. Independent review found one missing
check. Replay accepted a 40.25 ms wait labelled 50 ms. Added a red
case and rejected early delivery at 863be9f, with one microsecond
timer tolerance. Nine targeted tests passed and full lint output
matched the previous log. The worker resumed at 09:49:54. The
synchronous collector still uses its original schedule.

Ran the [capacity study](README.md#unexpected-capacity-changes)
through 165888 and 175888. Scored through 09:51:12 using the
prescribed development seeds 2463/2464 for mixed-source simulation.
Each regime had 768 waves, 6,144 verified downloads and 1,220/1,246
corrupt files respectively. The number of pending jobs was 4,567
on drop and 5,359 on recovery. Only 176 and 434 waves had all
eight still pending. The preregistered four-pending rule retained
682 and 730, with 521 and 655 useful opportunities. Compare policies
within a regime. The two regimes use different jobs.

**Paired readings at the same decision time.** Cells give useful
hits (failed hits). Last columns give paired 95% intervals in points
for refreshing versus the periodic readings on that regime.

| Ranker | Drop periodic | Drop fresh | Drop interval | Recovery periodic | Recovery fresh | Recovery interval |
|---|---:|---:|---:|---:|---:|---:|
| ETA | 358 (84) | 349 (80) | −3.91 to .40 | 426 (73) | 422 (72) | −3.16 to 2.02 |
| Boosted | 352 (85) | 351 (82) | −2.87 to 2.61 | 365 (68) | 385 (66) | 0 to 6.39 |
| Direct | 351 (86) | 347 (78) | −2.85 to 1.51 | 373 (74) | 398 (74) | .46 to 7.20 |
| Byte ETA table | 405 (84) | 443 (100) | 4.02 to 10.66 | 406 (78) | 474 (89) | 7.13 to 13.75 |
| Full byte table | 401 (86) | 442 (92) | 4.57 to 11.36 | 423 (83) | 484 (87) | 6.11 to 12.67 |

The refreshed readings had four and nine missing final file sizes.
Measurements of the whole group read in ms (median, p95, max) were
.229/1.041/250.980 on drop and .236/1.114/58.051 on recovery.
Kept the 251 ms outlier at 163528. Two jobs verified 29 and 30 ms
after that read. No transport completion time is available.

**Mixed sources.** On the refreshed view, leaving the sensor selected
by ETA unchanged but reranking its two jobs increased 615 → 675 of
917 on drop, including 116 → 127 failures. Visual failures 14 → 15
with 369 visual picks unchanged. On recovery 745 → 787 of 1,144,
including 111 → 122 failures. Visual failures 7 → 10 with 472 visual
picks. Paired 95% intervals +4.63 to +8.53 and +1.86 to +5.55
points. On the periodic view the same control gained 30 and nine
hits, with the latter interval crossing zero. Beware aggregate
rankings. Local byte calibration on the refreshed view got 722 and
871 hits but covered only one visual failure on each regime, out
of 86 and 78 visual offers with failures.

**Charged deadline.** Ran `python -m scripts.sprint24.lead "$root"
drop` and the same on recover, followed by `python -m
scripts.sprint24.acquire "$root"`. Trained only on 730 earlier
refresh waves. Baseline and always-refresh counts checked against the
independent lead report at every delay. All eligible waves remain
in scope. Expiry now runs from the beginning of the read. These
sensitivity results do not replace the primary or same-clock tables.

| Regime | Extra ms | Periodic | Always | Below .5 | Learned | Learned reads |
|---|---:|---:|---:|---:|---:|---:|
| Drop | 0 | 404 (88) | 440 (92) | 416 (90) | 438 (93) | 636/682 |
| Drop | 25 | 404 (88) | 410 (87) | 416 (90) | 408 (88) | 636/682 |
| Drop | 50 | 404 (88) | 376 (76) | 414 (90) | 404 (88) | 0/682 |
| Drop | 100 | 404 (88) | 303 (57) | 407 (89) | 404 (88) | 0/682 |
| Recovery | 0 | 425 (83) | 484 (87) | 452 (86) | 483 (89) | 670/730 |
| Recovery | 25 | 425 (83) | 421 (82) | 435 (86) | 426 (84) | 670/730 |
| Recovery | 50 | 425 (83) | 374 (74) | 421 (85) | 425 (83) | 0/730 |
| Recovery | 100 | 425 (83) | 274 (56) | 378 (77) | 425 (83) | 0/730 |

At local cost the gate avoided 106 of 1,412 final group reads for
three fewer total hits and three additional failure picks. Paired
95% intervals for its hit difference vs always were [−6, 2] and
[−6, 4]. This does not establish equivalence. The .5 rule requested
193 and 399 reads. Always-refresh vs periodic went from +36 [18, 55]
and +59 [38, 81] to −28 [−51, −3] and −51 [−77, −23] with 50 ms
additional lag. The learned policy just used old evidence in the
latter condition. Retain the simple rules for comparison. A fast
read from a source-specific meter looks more promising than another
gate sweep.

### Next experiment and worker

At 09:51:18 the [independent delivery collector](README.md#verify-during-delivery)
took over the exclusive lock. First 256 Chromium transfers complete
and their masks validated at 09:52:18. The next 256 have an added
50 ms delay. No blind seeds used. No change to production or CI.

1. Inspect `.scratch/s24/pipeline`, active processes and
   `.scratch/s24/arrive.log`. Only if absent and incomplete, resume
   with `bash .scratch/s24/start-arrive.sh`. It skips complete
   batches and validates the saved groups. Pause with
   `touch .scratch/s24/pipeline/pause`, wait for the logged pause,
   and remove the pause file before restarting. Keep other compute
   idle while timing. This worker stops before 00:41 UTC.
2. Compare fresh vs old at matched delivery and terminal mask.
   Separate the cost of waiting from the value of updated readings.
   Count lost failures, tails of observed wait and all-complete waves.
   Use `cat .scratch/s24/arrival{0,50}/report.jsonl` after 48 batches.
   The preceding checks can be reviewed with
   `python .scratch/s24/show-transfer935.py`,
   `python .scratch/s24/read935.py` and
   `python .scratch/s24/confirm/read.py`.
3. Test whether the within-source gains survive stale status during
   a handoff. A replacement must invalidate old rank results without
   changing an independent verified failure. No further weight sweep.
   Development seeds from 2669, training from 272. Next two-hour
   review at 11:25 UTC. Previous issue/PR review 09:12 UTC.

## 10:03 UTC checkpoint — retire the job, keep the evidence

[Handoff replay](README.md#repairing-an-interrupted-prediction), starting
from 66e3bbc. Three unchanged inputs, one correction, four reply orders.
The pilot used 2669–2698 with one weighted fit per ten seeds (263–265),
plus mixed cohorts 2699–2701. Of 24,156 primary opportunities in 60,000
groups, ETA got 12,938, boosted 17,384, direct 17,877, repair 17,609.
A current producer carrying a retired job's status got 17,519. Removing
that status got 17,516. Pilot repair matched full recomputation in every
case. Mixed refresh/drop/recover repair got 830/673/771 hits including
15/13/10 visual failures vs ETA's 750/616/748 including 9/12/11.
The last cohort lost one visual failure. The mixed cohorts share
previously measured byte streams with the next study.

Review exposed two limitations. The first replay lacked explicit sensor
binding. It also counted a winning lane as unchanged even when its job
was replaced. Added a rejection check for the former and separately
counted job changes. A current producer can still supply misattributed
data on the correct sensor. The negative control demonstrates that
failure. Nine asynchronous checks released synthetic ZIP verification
only after replacement, stop or disconnect. Stale, corrupt and truncated
results stayed attached to the retired watch. All nine late scores were
rejected. These checks model neither detection nor reversal of input.

### Replication and timing

The first four metrics here and in the renewal study carry forward the
matched 06:35 Linux Chromium run, seeds 2154–2155. All 20 stops per arm
were exact. This pre-paint clock rounded 127/900 captured steps to zero.
No ranker was in that timed path. The fifth measure below uses 24,083 useful
opportunities across 60,000 fresh groups, seeds 2702–2731.

| Policy | Reaction p95 ms | Workflow median ms | Exact by 500 ms | Correct by 40 ms | Useful hits (recall) | Failed hits | Wasted |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.5 | 505.15 | 81/180 | 57/80 | 13,005 (54.00%) | 1,292 | 46,995 |
| Captured + boosted | .4 | 366.30 | 176/180 | 80/80 | 17,458 (72.49%) | 2,325 | 42,542 |
| Captured + direct | .4 | 366.30 | 176/180 | 80/80 | 17,902 (74.33%) | 2,468 | 42,098 |
| Captured + repair | .4 | 366.30 | 176/180 | 80/80 | 17,730 (73.62%) | 2,590 | 42,270 |
| Captured + unbound | .4 | 366.30 | 176/180 | 80/80 | 17,645 (73.27%) | 2,605 | 42,355 |
| Captured + quarantine | .4 | 366.30 | 176/180 | 80/80 | 17,659 (73.33%) | 2,542 | 42,341 |

The winning job changed in 24,200 decisions. Only 18,074 changed
position. Reusing the original winner would target a retired job 15,087
times. All 45,085 replies delivered during or after the hold were
rejected. Repair agreed with rebuilding on all 60,000. Its 272 extra
hits vs boosted came from the weighted ranker, including 265 more failed
and seven more ready hits. Paired bootstrap 95% intervals in recall
points by fit were [.21, 1.50], [.59, 1.90], [.65, 1.91]. Both status
controls crossed zero on the first fit. Contamination changed inputs
in 38,846 cases and cost 85 hits overall despite gaining 15 failed hits.

Mixed replication on seeds 2732–2734. Count useful hits with failed
hits in parentheses. ETA and both specialists kept the same sensor.

| Cohort | Opportunities | ETA | Direct specialist | Repair | Visual failures ETA → repair |
|---|---:|---:|---:|---:|---:|
| Refresh | 1,114 | 771 (121) | 845 (141) | 844 (143) | 12 → 17 |
| Drop | 923 | 616 (106) | 682 (116) | 680 (116) | 7 → 10 |
| Recovery | 1,146 | 755 (130) | 788 (143) | 790 (142) | 17 → 23 |

No consistent advantage over the direct specialist. Keep the incumbents.
[Third-party Skydive records](README.md#silence-before-an-interruption)
also show a Blue click after 10,709 ms with no recorded Blue click
in between. Silence cannot establish which work was retired. This is
neither an attribution of that click nor a comparison with Jump Master.

### 10:07 UTC — how many changed watches justify reuse?

Isolated portable timings on the same group bank. Median of three
runs in microseconds. A single correction with variable reply order
took 28.37 median and 88.38 p95 vs 66.84 and 176.47 for direct
recomputation of the same model. Building ahead took 89.27 median,
combined median CPU rose from 67.29 to 119.29. The reduction on the
critical path is under 0.04 ms, too small to explain a Windows
reaction improvement. These are advisory costs only.

| Already scored watches replaced together | Rebuild median | Repair median | Repair p95 | Combined CPU | Faster repairs across 3 × 1,000 |
|---|---:|---:|---:|---:|---:|
| 0 | 67.45 | 5.42 | 7.99 | 96.23 | 2,981 |
| 1 | 67.62 | 29.53 | 89.96 | 120.59 | 2,857 |
| 2 | 67.26 | 52.50 | 163.42 | 147.85 | 2,550 |
| 3 | 66.93 | 72.63 | 155.21 | 162.60 | 656 |

At three changes repair usually lost. Four changes would take 256
tree visits, so this version closes and makes no speculative choice
in the separate stress test. No primary group was dropped. This
motivated reserving enough capacity for a full replacement.

## 10:11 UTC — can we afford complete replacement?

Both studies above and this [training comparison](README.md#reserve-enough-trees-to-refresh-every-watch)
are reproducible at b389cf1. Shared root here is `.scratch/s24`.
Three independent web draws of 128,000 jobs, training seeds 272–274,
four fits per draw. Verified identical first 28 trees and bias between
weighted and reserve on each draw. All four exports per seed passed
the reader parity check. Development seeds 2735–2764 supplied 24,208
opportunities in 60,000 new groups. Same four browser controls as above.

| Policy | Reaction p95 ms | Workflow median ms | Exact by 500 ms | Correct by 40 ms | Useful hits (recall) | Failed hits | Wasted |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poll + ETA | 55.5 | 505.15 | 81/180 | 57/80 | 12,860 (53.12%) | 1,208 | 47,140 |
| Captured + boosted | .4 | 366.30 | 176/180 | 80/80 | 17,417 (71.95%) | 2,266 | 42,583 |
| Captured + direct | .4 | 366.30 | 176/180 | 80/80 | 17,888 (73.89%) | 2,427 | 42,112 |
| Captured + weighted | .4 | 366.30 | 176/180 | 80/80 | 17,623 (72.80%) | 2,487 | 42,377 |
| Captured + reserve | .4 | 366.30 | 176/180 | 80/80 | 17,640 (72.87%) | 2,469 | 42,360 |
| Captured + margin | .4 | 366.30 | 176/180 | 80/80 | 17,621 (72.79%) | 2,487 | 42,379 |
| Captured + lead | .4 | 366.30 | 176/180 | 80/80 | 17,609 (72.74%) | 2,444 | 42,391 |

Reserve vs weighted gained 21, lost one and lost three total hits by
fit. Paired 95% intervals in points were [.075, .443], [−.261, .227],
[−.251, .174]. It lost 18 failed hits overall. Compared with boosted,
it gained 223 total hits, including 203 additional failure hits and
20 additional ready hits. Selected ECE10 was .020/.018/.014 vs
.030/.024/.030. Different selected samples and failure weighting
limit the calibration comparison. Versus direct, reserve gained 359
failure hits but lost 317 others, with 248 fewer hits overall.

Replayed views of the same groups. Parentheses count failed hits.
Timings for four current inputs are medians of three isolated runs.

| Model | Late start | Unrelated status | Coarse | CPU µs | Wall median / p95 µs |
|---|---:|---:|---:|---:|---:|
| Boosted | 17,315 (2,250) | 16,736 (2,421) | 17,239 (2,258) | 80.24 | 79.76 / 212.84 |
| Direct | 17,728 (2,261) | 17,092 (2,388) | 17,725 (2,440) | 164.87 | 164.25 / 425.75 |
| Weighted | 17,596 (2,419) | 17,214 (2,535) | 17,482 (2,473) | 67.19 | 66.69 / 170.88 |
| Reserve | 17,590 (2,417) | 17,207 (2,505) | 17,493 (2,464) | 60.94 | 60.45 / 177.70 |
| Margin | 17,622 (2,475) | 17,187 (2,526) | 17,477 (2,480) | 61.18 | 60.67 / 153.97 |
| Lead | 17,580 (2,399) | 17,218 (2,509) | 17,448 (2,428) | 60.48 | 60.03 / 137.59 |

Margin captured 56 more late-start failures than weighted but lost
nine under unrelated status. Lead lost 43 primary failures and 45
coarse-meter failures. Drop both as general replacements. On the
same earlier transfers, reserve vs ETA changed hits by −4/−3/−5
on stable, +2/0/+1 on variable and −3/−3/−1 on replication.
Replication lost 0/2/2 failures. Do not promote.

The complete replacement now fits (224 visits). One changed watch
took 28.41 vs 63.67 µs median, faster on 2,881 of 3,000 timing
pairs. Four changes took 92.19 vs 64.09, faster on only 348.
Combined CPU was 115.42 and 181.41 µs respectively. All choices
matched fresh computation. The main value of selective repair is
correct attribution under sparse changes. Avoid precomputing a
board when most inputs are about to expire.

### Checks and next work

* The first masking attempt used an empty donor and failed before
  scoring. Explicitly zeroed both status fields. Bound loop variables
  in the test and callback. The first burst timer launch without site
  packages failed importing the ETA helper. The standalone board uses
  the standard library. Run the timer with normal lab dependencies.
* Linux `python -m unittest scripts/sprint24/test_*.py` passed 204
  tests. Scoped Ruff checks and formatting passed. `make ci` stopped
  at 25 pre-existing lint findings with output identical to the prior
  checkpoint. No CI changes, generated models, raw traces or locked
  evaluation draws included.
* Worker resumed at 10:11:47 UTC after 15 validated batches and isolated
  timings. Inspect `.scratch/s24/pipeline`, processes and
  `.scratch/s24/arrive.log`. Only when absent and incomplete, resume
  with `bash .scratch/s24/start-arrive.sh`. To pause, touch
  `.scratch/s24/pipeline/pause`, wait for logged pause, remove the flag
  before restarting. Deadline for this worker is 00:41 UTC.
* First analyze `.scratch/s24/arrival{0,50}/report.jsonl` after all
  48 batches. Separate terminal notifications from read freshness and
  charge the entire observed delivery time. Next test whether preparing
  only cheap observation metadata can avoid stale work while preserving
  the same independently verified decisions. Stop tuning score weights.
  Local summaries use `python .scratch/s24/read1002.py`,
  `python .scratch/s24/burst.py` and `python .scratch/s24/read-renewal.py`.
  Next development seed 2765, training 275. Next issue and PR inventory
  due 11:12 UTC and two-hour direction review 11:25 UTC.
