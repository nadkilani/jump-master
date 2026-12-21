# Five measures for the 24-hour anticipation sprint

Standalone research on #341. See [the journal](JOURNAL.md) and [Windows handoff](HANDOFF.md).
No product connection or permission to act. Never use private files, accounts,
paid services, desktop input or external pages in the benchmark.

## What Skydive tells us

The cloud network returned HTTP 403 for [OpenAI's announcement](https://openai.com/index/meet-skydive/).
An [archived feed entry](https://github.com/joecodecreations/aiforcasts/blob/main/data/stories/2026/12/2026-12-14-meet-skydive.json)
describes real-time visual control with voice or typed steering.
[Secondary reporting](https://github.com/berkyycl/yoney/blob/main/data/articles/meet-skydive.json)
and [Jump Master's notes](../../docs/benchmarks.md) report 17× and 26×
reaction speed versus previous OpenAI computer use, and roughly two versus
eleven minutes on OSWorld 2.1. Absolute comparable reaction times remain
unverified. Those ratios cannot be converted into a Jump Master target.

The first four measures isolate reaction, extended work and steering. The
fifth tests an architectural bet from #341. These are local proxies. No
Skydive, OSWorld, speech, model service, physical clicks, rendering or
native Windows measurement is involved. Main already has event wakeups.
Neither experimental policy represents production Live.

## Fixed protocol

Use Python 3.12 and Linux system Chromium at /usr/bin/chromium.
In a dedicated environment from the repository root run

```sh
python -m pip install -r scripts/forecast/requirements.txt playwright==1.62.0
python -m unittest scripts.sprint24.test_bench
mkdir -p .scratch
python -m scripts.sprint24.bench --seed 1729 --trials 100 --raw .scratch/paired.json
```

An in-memory page presents five sequential randomized preview choices.
One label is requested at each step. Step three pauses on half the trials,
then changes request or cancels. Python checks the exact sequence of opaque
receipts. Only the page's synchronous generation and label check can dispatch
a synthetic DOM click. Keep the fixture, dispatch, clocks and scoring fixed.
Policy sees snapshot fields only. It may observe mutations and return a
proposal. Never read hidden state, change the page or use seed/row identity.
Alternate order in pairs across matched inputs. No competing CPU jobs while
timing. Standard block of 100 includes 90 complete jobs (40 corrected) and
10 cancellations scored separately as mandatory exact prefixes.

1. **Reaction p95, ms ↓** from inserting choices into the DOM to the correct
   click handler, nearest rank across five steps per noncancelled job.
2. **Workflow median, ms ↓** from starting the fixture through the final
   handler, including five variable application delays and any pause.
3. **Exact by 500 ms, % ↑** of noncancelled jobs with all receipts in order.
4. **Correction by 40 ms, % ↑** of corrected jobs that finish exactly and
   respond to the replacement within 40 ms of its appearance.
5. **Useful slot recall, % ↑** over 2,000 groups of four synthetic jobs.
   Choose one job using its observed prefix only. A verifier works for
   either ready or failed in (100,500] ms. Divide hits by groups with
   any opportunity. Also report all groups and wasted slots. Each pair of
   groups contains all seven app profiles and the independent media profile.

The 50 ms polling comparator and shortest ETA are fixed. The first challenger
uses mutation wakeups with a 125 ms fallback and a web-trained boosted tree.
The browser and scheduling tests are independent. A miss incurs 3 s and
disqualifies the run. Any incorrect, unsafe or refused proposal, cancellation
error, scope breach or lost failure evidence blocks promotion.

## Iteration

Preserve paired raw files outside Git. Screen new policies on development
seeds 1729 onward. Require repeated gains over the incumbent on fresh seeds
with comparable resource use. Reject tradeoffs that increase errors. Report
uncertainty by matched job or pair of slot groups. Track observation counts
and CPU alongside latency. Separate exploratory stress tests from this table.
For the final run freeze code first, draw three new seeds with SystemRandom
in [100000000, 200000000), record them and evaluate once each. Report all
attempts. No tuning on those results. Keep any advantage in context, since
the browser has clean labels and the synthetic profiles share assumptions.

For raw files from separate matched blocks, report paired uncertainty with
`python -m scripts.sprint24.paired .scratch/paired.json` (multiple paths
accepted). The report resamples whole jobs within each run and correction
stratum 2,000 times. It assumes independence within each stratum and excludes
between-machine variability. Use --base and --candidate for later variants.

## Empty-state coalescing experiment

The `coalesce` policy leaves the observer armed on an explicit empty
waiting state. It still examines every mutation locally. It returns a
snapshot on a non-idle generation change (including a pause or text-only
error), stop or the original 125 ms watchdog. Treat "Waiting" as an explicit
fixture state. An actual adapter would need a trusted idle indication.
Never infer it from arbitrary page text or absence of controls alone.
Both event policies still use the same Python choice and synchronous gate.

Use `--base event --candidate coalesce` with the paired report. Reads count
snapshots returned to Python. CPU time measures just the Python process,
including synchronous driver calls but excluding Chromium and Playwright's
Node process. For new files the report also bootstraps cost deltas per job
over ten-trial blocks, including cancelled jobs. No claim about total CPU,
battery use or Windows behavior follows.

For scheduler-only comparisons, run `python -m scripts.sprint24.slots 1744 1745`
with fresh development seeds. This also prints an interval for the difference
between the extended progress-history model and the original boosted model.
The benchmark still uses the original boosted scheduler as incumbent.

## Reproduce the sparse-meter search

On Linux run `python -m scripts.sprint24.search .scratch/meter` to score
the fixed screen and replication seeds in the journal. Add `--downloads`
to collect and score twelve batches of localhost Chromium transfers.
This uses the same checkpoints as the sprint worker. Use a fresh directory
for each code or dependency change. A file named `pause` in that directory
stops new batches. Remove it and rerun the same command to resume.

## Test whether the prediction window should be split

Run `python -m unittest scripts.sprint24.test_window` first. Use the
directory from the completed transfer search above for the last argument.
Omit that option for simulation alone. The fixed scheduler and four browser
measures are unchanged. The tool runs ten development seeds per invocation.

```sh
for seed in 201 202 203; do
  first=$((1774 + 10 * (seed - 201)))
  for n in 8000 32000 64000; do
    python -m scripts.sprint24.window --first "$first" --train-seed "$seed" \
      --per-app "$n" --transfers .scratch/meter
  done
done
```

Each fit uses four web profiles. The direct model estimates the probability
that a verifier slot will be useful. The alternative multiplies two estimates.
The first is the probability of a ready or failed event by 500 ms. The
second estimates whether such an event leaves more than 100 ms to prepare,
conditional on the first event qualifying. Both models see the same masked
progress histories. The alternative needs two tree ensembles per decision.
No true event or future time is available at inference.

Both models and all controls spend exactly one slot per four jobs. Reports
include paired 95% intervals in percentage points against the incumbent and
against direct training. They resample whole pairs of groups 2,000 times
within each evaluation set. Brier scores cover all jobs. All three scales
share an evaluation set per training seed. The recorded transfers are
reused diagnostics and do not become independent replications when rescored.

## Separate transfer stress test

The earlier transfers yielded no arrivals in the first 100 ms after the
cut. Vary link speed and introduce a possible stall on the final block.
This extra diagnostic uses the original Chromium collector, private
directories, observation clock and independent file verifier. The server
changes only the transfer schedule. The primary fixtures remain untouched.

```sh
mkdir -p .scratch/shift
for i in $(seq 0 11); do
  offset=$((46000 + 256 * i))
  python -m scripts.sprint24.transfer_stress --offset "$offset" > ".scratch/shift/$offset.jsonl" || exit 1
done
python -m scripts.sprint24.transfer_stress --score .scratch/shift
```

Score training seed 201 at 128k before any tuning. Keep the collector's
discarded pairs in the accounting. An early completion before the cut
discards all eight transfers in that pair. Report retention, early arrivals
and full slot metrics together. Files are uncommitted local observations.

## Independent interruption evidence

[ActTempo](https://github.com/lexmount/acttempo/tree/2db1083a357251220cecc3c8b3815a5d3d5e2fe4)
published browser events for two adapted spoken-interruption studies in
a macOS VM. Recomputed from their published success flags and event times
on 21 December. These are third-party Skydive runs. Jump Master did not
participate. The upstream Freefall adapter in those files is a separate
system. The studies use different builds, shared scripts and repeated clips.

| Task and Skydive build | Correct switch | Correct continuation | Successful switch median / p95 |
|---|---:|---:|---:|
| [Cekura adaptation](https://github.com/lexmount/acttempo-site/blob/382df0aac477a8034944b4cdcee4f6cedb93aea2/results/actions.json) 1002552 | 30/39 | 44/45 | 2,795 / 4,506 ms |
| [Full-Duplex-Bench adaptation](https://github.com/lexmount/acttempo-site/blob/382df0aac477a8034944b4cdcee4f6cedb93aea2/results/fdb-action.json) 1002610 | 382/400 | 93/98 | 3,264 / 4,641 ms |

The clock starts [before writing audio to the output stream](https://github.com/lexmount/acttempo/blob/2db1083a357251220cecc3c8b3815a5d3d5e2fe4/acttempo/action_live.py#L146-L159)
and ends at the first Red click on a successful switch. It includes cue
delivery and listening. Failed trials stay in the success denominator.
The [grader](https://github.com/lexmount/acttempo/blob/2db1083a357251220cecc3c8b3815a5d3d5e2fe4/acttempo/interruption.py#L81-L101)
allows further Blue clicks before Red. Both studies had a median of three
such clicks among successes. Intent can still be ambiguous during playback.
On trial `NB-23-x3-f-us`, Red arrived at +3,303 ms and five Blue clicks
followed, the last at +7,766 ms. That failed trial motivates checking
for resumed work even after a correct response. Do not compare these
clocks with DOM latency or infer Windows performance.

Using [the clip clock](https://github.com/lexmount/acttempo/blob/2db1083a357251220cecc3c8b3815a5d3d5e2fe4/acttempo/action_live.py#L238-L252),
count Blue strictly after onset plus clip duration and before the first
Red among successful switches. Cekura had 23 such clicks across 13/30
trials and Full-Duplex-Bench had 46 across 23/382. At least one occurred
over 500 ms past nominal clip end on 7/30 and 13/382 respectively.
Nominal end does not locate actual playback, recognition, cancellation
receipt or release of in-flight input. Keep the original grades intact.

The [button instructions](https://github.com/lexmount/acttempo/blob/2db1083a357251220cecc3c8b3815a5d3d5e2fe4/acttempo/action_live.py#L15-L22)
also specify one Red click. The grader permits additional Red clicks.
Among successful switches 4/30 and 14/382 respectively had a second
Red within the grading window, with median gaps of 963 and 1,003 ms.
Audit exact multiplicity and delayed resumption separately. This says
nothing about which component generated any particular click.

The continuation trials require staying with Blue. Within the same
window from onset through nominal end plus six seconds, 0/45 and
2/98 trials respectively contained Red. Count once per trial. The
original grades include one and five failed continuations. Missing
continuation alone cannot establish a switch to the wrong task.

For an offline audit place the two linked JSON files in one directory as
`actions.json` and `fdb-action.json`. Run
`python -m scripts.sprint24.acttempo PATH_TO_DIRECTORY`. The script checks
the hashes against values from the [pinned metadata](https://github.com/lexmount/acttempo-site/blob/382df0aac477a8034944b4cdcee4f6cedb93aea2/reports/metadata.json).
No external records enter training, selection or the five primary scores.

## Meter reliability and observation continuity

Run the reliability study after both transfer workers finish. It expects
`pipeline/batch0.jsonl` through `batch11.jsonl` from the sparse-meter
search and `shift/46000.jsonl` through `48816.jsonl` from the separate
transfer stress test under the given root. Omit `--root` for simulations.
The first output with `--root` is the previously specified stress comparison.
All variants share one direct fit on 128k web jobs with training seed 201.

```sh
python -m unittest scripts.sprint24.test_reliability scripts.sprint24.test_window
python -m scripts.sprint24.reliability --root .scratch/s24 --first 1804
```

Local blending estimates the arrival window from the median slope of all
observed meter pairs. Dispersion in slopes and the sampling period widen
the timing estimate. Missing current progress, stalled, regressing or
finished meters, warnings, retry, noise and idle signals veto the heuristic.
Group blending requires usable rates on all four jobs. A third policy
uses shortest ETA under that same group condition. These are ranking
scores, without calibrated probabilities. Every policy spends one slot.
Failed hits count slots useful for checking failed results. They confer
no authority to report success. Intervals resample matched eight-job blocks.

Use the following commands sequentially on an otherwise idle host. The
stream option compares polling, event and a persistent per-job observer.
The page has a bounded queue, a 125 ms watchdog and no additional dispatch
capability. Only Python chooses a label. The original synchronous proposal
check and all scoring stay fixed. An observer error invalidates the run.
The separate burst diagnostic examines two updates between reads without
any dispatch path. A detected gap requires stopping for fresh evidence.
It cannot establish what the lost state was.

```sh
python -m unittest scripts.sprint24.test_stream scripts.sprint24.test_bench
python -m scripts.sprint24.bursts
mkdir -p .scratch/stream
for seed in 1824 1825; do
  python -m scripts.sprint24.bench --stream --seed "$seed" --trials 100 --raw ".scratch/stream/$seed.json" || exit 1
done
python -m scripts.sprint24.paired --base event --candidate stream .scratch/stream/{1824,1825}.json
```

## Fresh early-arrival replication

These development offsets are separate from the earlier transfers. Each
round alternates 64 groups on the original link and 64 on a variable link.
Run after the browser timing experiments with the same interpreter.
`early_local` and `early_group` revert to direct unless its preferred job
has a usable meter and the shortest-ETA formula for that job projects
at most 100 ms plus one average sampling period. The strict version
requires usable meters on all four jobs. No extra slots or early exits.

```sh
mkdir -p .scratch/refine
python -m unittest scripts.sprint24.test_reliability
for i in $(seq 0 5); do
  for start in 60000 70000; do
    offset=$((start + 256 * i))
    module=scripts.forecast.downloads
    if [ "$start" -eq 70000 ]; then module=scripts.sprint24.transfer_stress; fi
    python -m "$module" --offset "$offset" --groups 64 > ".scratch/refine/$offset.part" || exit 1
    mv ".scratch/refine/$offset.part" ".scratch/refine/$offset.jsonl"
  done
done
python -m scripts.sprint24.replicate .scratch/refine
```

## Portable scheduler and distillation

Use the pinned training environment above and a fresh output directory
under ignored scratch space. The optional transfer input is the completed
early-arrival replication. No network access is needed for fitting or scoring.

```sh
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m unittest scripts.sprint24.test_shadow
python -m scripts.sprint24.distill --first 1846 --student-seed 204 \
  --out .scratch/portable --transfers .scratch/refine --stress
python -S -m scripts.sprint24.latency .scratch/portable
```

The direct teacher learns from 128k masked web histories (seed 201).
Two 24-round, 12-leaf students share a separate 32k web sample. Hard
uses the observed useful-slot labels, soft regresses teacher logits.
Both use the same 29 features. All labels require independent success
or failure in (100, 500] ms. A selected failure counts as a useful check.
No transfer or Office labels enter these models. The 16-feature boosted
incumbent and shortest ETA remain fixed. Each candidate always spends
one slot per four pending jobs, including groups without opportunities.

The score script checks each exported probability to 1e-12 absolute
tolerance and all first-maximum choices against the fitted implementation.
It reports paired 95% intervals over matched eight-job blocks, failed hits,
changes from direct, Brier scores and equal-width ten-bin expected
calibration error on all jobs and on selected jobs. Check selection bias
before treating a high-ranked score as a usable probability. With
`--stress`, replay each development group under missing and stale readings,
then score 2,000 separate homogeneous groups per unseen profile using
the first seed plus 2³³. These are secondary diagnostics.

Export reads private scikit-learn 1.8 numeric tree fields. Pin the training
version and require parity on any upgrade. The portable evaluator accepts
bounded, data-only JSON with finite numeric thresholds, forward children,
one scalar logit per leaf and a scalar initial bias. Use only locally
generated artifacts. In a fresh standard-library process, measure four
models in rotating order over the same 1,000 groups after 50 warmups.
The clock includes input validation, features, scoring and selection.
Loaded and peak allocations use tracemalloc during JSON decoding and
model construction only, excluding serialized input, imports and interpreter
overhead. No tracing during timing. Browser timers must be idle.

### Windows shadow handoff

Start with the [Windows checklist](../forecast/HANDOFF.md). Run the
following on a background worker fed only by synthetic observations.
Load once outside the watch loop. Each prefix contains strictly increasing
elapsed milliseconds, visible progress from zero to one or −1 for unknown,
busy, warning, retry count and unrelated activity. Keep the last eight.

```python
from pathlib import Path
from scripts.sprint24.shadow import Shadow

model = Shadow.load(Path(".scratch/portable/direct.json").read_bytes())
# Exactly four anonymous pending jobs in one authorized synthetic scope.
prefixes = [[(0, p, True, False, 0, False)] for p in (0.2, 0.3, -1, 0.7)]
hypothetical_slot = model.pick(prefixes)
```

Log only whether the ranking would have prepared a useful verifier.
Discard stale results on any pause, correction, cancellation, lost
evidence, identity change or model error. Keep normal failure detection,
current permission and independent verification running regardless of
the rank. No dispatch is available. Measure verified completion, focus
preservation and overhead against a shared warm worker before considering
a product path. Linux scorer time cannot be subtracted from Windows latency.

## Transfer supervision diagnostic

The earlier [calibration study](../forecast/adapt.py) rescales neural
probabilities after training. Here, replace a random subset of seed 201
web training rows with the same number of verified historical loopback
jobs, using seed 205. Keep total training size (128k), features, learner
settings and one-slot budget. Internal validation splits and the number
of trees can change with automatic early stopping. Refit the web reference and compare to
ETA, boosted and the early group override. No app, link, filename or outcome metadata in features.

Prepare `.scratch/pipeline` as in the sparse-meter search, `.scratch/shift`
as in the variable-link study, and `.scratch/refine` as in the early-arrival
replication. Only the first two directories supply historical labels.
The last supplies familiar development cohorts. A separate stress link
flushes 1–8 blocks at a time with variable packet delays and occasional
stalls. As before, an early completion by the cut excludes its whole
eight-job block. Verify each completed file against the collector's
retained and discarded counts. A partial file can contain whole blocks.
A retained failed result requires a byte mismatch. Each download clock
starts independently. Offline groups need not be simultaneous live choices.

```sh
python -m unittest scripts.sprint24.test_adapt
mkdir -p .scratch/burst
for i in $(seq 0 11); do
  offset=$((80000 + 256 * i))
  python -m scripts.sprint24.burst_link --offset "$offset" > ".scratch/burst/$offset.part" || exit 1
  mv ".scratch/burst/$offset.part" ".scratch/burst/$offset.jsonl"
done
python -m scripts.sprint24.adapt .scratch --first 1856
```

## Why separate actions from verification

A second offline check used ActTempo's [macOS desktop records](https://github.com/lexmount/acttempo-site/blob/382df0aac477a8034944b4cdcee4f6cedb93aea2/results/mac-desktop.json)
with SHA-256 `af9f4cd9e02fe61f16b403bd25b1539bd447129b6e70f7c773ac3eb98b697373`.
Join `runs.skydive` by the [published dialog-to-clean ID pairs](https://github.com/lexmount/acttempo/blob/2db1083a357251220cecc3c8b3815a5d3d5e2fe4/scripts/desktop/remote.py#L27-L46).
Restrict both sides to build 1002610, excluding the mixed-build pair
61f875 / 0e224b. For each of 17 pairs, remove screen-only commands,
take first and last logged action times, and subtract clean from dialog.

The median paired changes were −478 ms for the first action frame,
+3,309 ms for the last and +2 inputs. Nine pairs had an earlier first
and later last frame. Clean passed 14/17 and dialog 13/17. Seven of
the 13 passing dialog runs also had a [distracted response](https://github.com/lexmount/acttempo/blob/2db1083a357251220cecc3c8b3815a5d3d5e2fe4/scripts/desktop/remote.py#L1304-L1310).
The [driver waits 800 ms](https://github.com/lexmount/acttempo/blob/2db1083a357251220cecc3c8b3815a5d3d5e2fe4/scripts/desktop/remote.py#L1128-L1147)
after input before recording a screenshot. The [grade comes separately](https://github.com/lexmount/acttempo/blob/2db1083a357251220cecc3c8b3815a5d3d5e2fe4/scripts/desktop/remote.py#L1514-L1539).
These single paired trials cannot isolate causation, verified latency
or Windows performance. They motivate measuring intermediate responses
and outcomes separately. No Jump Master head-to-head took place.

## Return fresh observations with accepted proposals

The `receipt` alternative returns the synchronous post-dispatch snapshot
in the same call as a successful proposal. This can remove one trip through
the browser driver per accepted step. The snapshot still counts as a read.
Python consumes it once and uses the same choice rule. A refusal supplies
no snapshot and the same epoch cannot be retried. A nonterminal receipt
must have exactly the next generation. This assumes a synchronous fixture.
A real app can defer updates, revoke work or fail after dispatch. A receipt
alone cannot establish completion.

Run on an idle Linux host. As before, alternate forward and reverse
three-policy order. Event occupies the middle position in both orders.

```sh
mkdir -p .scratch/receipt
python -m unittest scripts.sprint24.test_receipt scripts.sprint24.test_bench
for seed in 1866 1867; do
  python -m scripts.sprint24.bench --receipt --seed "$seed" --trials 100 \
    --raw ".scratch/receipt/$seed.json" || exit 1
done
python -m scripts.sprint24.paired --base event --candidate receipt .scratch/receipt/{1866,1867}.json
python -m scripts.sprint24.paired --base poll --candidate event .scratch/receipt/{1866,1867}.json
```

## Is the job start known?

Use the same files as the transfer supervision diagnostic. To train all
variants together run the following in place of the last scoring command.

```sh
python -m unittest scripts.sprint24.test_adapt scripts.sprint24.test_shadow scripts.sprint24.test_reliability
python -m scripts.sprint24.adapt .scratch --first 1856 --clocks 1868
```

Two additional learners share the mixed model's exact rows, order and
training budget. Each positive progress pair in the last eight readings
projects a finish time at constant speed. Subtract current time even if
the latest meter is missing. Supply the lower, middle and upper order
statistics (indices floor of 0.25n, 0.5n and 0.75n), plus the fractions
arriving by 100 ms and in (100, 500] ms. Correlated pairs are features,
never independent samples or calibrated probabilities.

* **Relative** drops absolute elapsed time. Shifting the time origin must
  leave every prediction unchanged.
* **Anchored** retains elapsed time and adds a projection through zero
  progress at job start. This assumption can fail on a late watch.

The first ten seeds test all policies on the standard mixed groups.
The ten further seeds test original and rebased copies of the same
groups. Rebasing sets the earliest retained reading to zero and preserves
intervals, signals and labels. It changes what the observer knows about
elapsed time. No new sample is acquired. Analyze separately from the
primary score. Compare challengers to the mixed learner to isolate the
encoder change. The two alternatives differ in more than one column.

Failure gains and losses count groups with a useful failed-result check
for just one of the candidate and direct policies. The paired 95% interval
on their net difference uses all slots per 1,000, including empty groups.
A ranker cannot suppress an actual failure check, even on an unchosen job.

## Other public Skydive measurements

[Nexting's independent analysis](https://github.com/Nexting-ai/open-skydive-bench/blob/465705bb2d38bec4db9cf9b75c4a9852081ae0f9/Product/latency/README.md#L9-L19)
reports demonstration end cards of 276 ms mean for Default and 178 ms
for Fastest. The original measurements are unavailable here. Recomputed
from the [third-party frame table](https://github.com/Nexting-ai/open-skydive-bench/blob/465705bb2d38bec4db9cf9b75c4a9852081ae0f9/Product/latency/visible.csv)
on 21 December. Within each lane take consecutive frame differences
starting at frame zero, multiply by 1,000/60 and use nearest rank for p95.

| Lane | Changes | Mean ms | Median ms | p95 ms |
|---|---:|---:|---:|---:|
| Earlier ChatGPT | 12 | 4,659.72 | 4,491.67 | 6,833.33 |
| Default | 210 | 284.68 | 266.67 | 383.33 |
| Fastest | 322 | 186.18 | 183.33 | 216.67 |

These are visible changes within one video, including redraw and video
encoding. The initial target may predate frame zero. Unobserved misses,
input timestamps and verified application responses cannot be recovered.

[Pulse Lab's short Windows run](https://github.com/kkkk12233123/skydive-benchmark/blob/02b67ca0434cff25ea1f6167cf15d420e6b2c4fe/RESULTS.md#L5-L21)
reported 522 ms median from drawing submission to click and 494 ms from
estimated display to keypress. Each had eight correct responses and no
false alarms in two no-go trials. Stationary and moving target hits were
8/8 and 1/12. The [protocol](https://github.com/kkkk12233123/skydive-benchmark/blob/02b67ca0434cff25ea1f6167cf15d420e6b2c4fe/METHODS.md#L1-L30)
uses Windows message dispatch, self-reported operator identity and an
80 ms anticipation cutoff. The trial logs are unpublished. Do not infer
a model's frame age from matching a prior target position after a miss.
Keep fresh identity checks and record no-go outcomes separately. Neither
source establishes a Jump Master head-to-head result.

For one independent replication, repeat the transfer collection loop
above in `.scratch/replication` with offsets `90000 + 256 * i` for
i = 0 through 11, passing each actual offset to `burst_link` and using
it for the output filename. Keep the historical supervision directories
unchanged. Run `python -m scripts.sprint24.adapt .scratch --replication
--first 1878 --clocks 1888`. This skips the previous three transfer
sets and uses fresh development jobs. The models and ranking rules are
unchanged. The new data test repeatability within one environment.

## Which failures deserve a preparation slot?

The additional head fits on the useful subset of the direct learner's
128k masked web examples. It predicts the conditional chance of failure
given that the slot will be useful. Rank by the original probability of
a useful slot multiplied by one plus half this conditional probability.
A failure gets 1.5 times the preparation weight of a success. This is
a decision weight, not a likelihood. The primary score still counts
both equally. Every group spends one slot. Verify every result regardless
of selection.

Use the frozen portable exports and the earlier transfer directories.
Run the second comparison only after collecting the independent burst
series. Add `--export-mixed .scratch/replication/mixed.json` to the
replication command above to reuse its actual fit. The new command
checks exact first-maximum agreement and 1e-12 absolute score parity
before saving the two-model direct ranker.

```sh
python -m unittest scripts.sprint24.test_failure_rank
python -m scripts.sprint24.failure_rank --models .scratch/portable --first 1898 --root .scratch
mkdir -p .scratch/rank
python -m scripts.sprint24.failure_rank --models .scratch/portable --first 1912 --root .scratch \
  --mixed .scratch/replication/mixed.json --export-rank .scratch/rank/rank.json
python -S -m scripts.sprint24.latency .scratch/portable .scratch/rank/rank.json
```

A Windows shadow caller can use `FailureRank.load(payload).pick(prefixes)`
from `scripts.sprint24.shadow` with the same restrictions as the direct
learner. The combined artifact shares one validated input vector across
both ensembles. No files or processes are touched inside the scoring call.

## Delayed results and real verifier costs

These are separate diagnostics. No desktop, speech, hosted service or
scorer change. The intake probe uses the project test environment from
CONTRIBUTING and the existing fake Live test fixture. The other commands
need only Python 3.12. Run the process timing test alone on an idle host.

```sh
PYTHONPATH=src:tests .venv/bin/python -m scripts.sprint24.live_probe
python -m unittest scripts.sprint24.test_interrupt scripts.sprint24.test_verifier
for seed in 1922 1923; do python -m scripts.sprint24.interrupt --seed "$seed"; done
for seed in 1910 1911; do
  for size in 65536 1048576; do
    python -m scripts.sprint24.verifier --seed "$seed" --size "$size" || exit 1
  done
done
```

The probe calls the [Live event handler](../../src/freefall/live/agent.py#L1565-L1605)
with a mocked tool and a [fake session](../../tests/test_live_stop_any_model.py).
It checks a seen and an unseen ID. The [speech activity path](../../src/freefall/live/agent.py#L1665-L1679)
resets the stop latch. A provider can signal [activity with no transcript](../../src/freefall/live/interactions.py#L376-L400).
There is no issued-turn field on [LiveEvent](../../src/freefall/live/base.py#L62-L78).
This tests intake only. No old provider call, act guard, actual action or
failure of downstream safety checks is demonstrated.

The synthetic replay uses a separate oracle and one original completion
with a distinct call ID on every trial. A speech onset is time zero.
Independently draw arrival from −200 to 1,500 ms, queue time from 0 to
500 ms, classification from 75 to 900 ms and new work from 10 to 500 ms.
Sample eight cases equally, including cancellation followed by empty
speech, overlapping instructions, ambiguity and manual takeover. No
rates estimate real prevalence. A completion consumed before onset
cannot be recalled. Inert records after onset must be empty except for
a single fresh result after explicit replacement or continuation.
Count full ordered matches, stale records, old records after a fresh
one and missing replacements. Continue through all late events.

Compare cancellation of known work on transcript or onset, binding on
arrival, and binding at submission. These are policy models. All input
IDs are distinct. Only the last model has a locally retained ticket
from issuance. Five percent of fresh tickets are deliberately lost.
Withhold unbound results even if this costs a match. The `Watch` object
has a single owner. Keep the ticket alongside a local future, never in
untrusted text. Invalidate on onset and accept explicit resolution only
for the latest turn. Stops, takeover and disconnect close the watch.
Even a late stop closes it. A new request needs a new watch. Neither a
timeout nor silence can release it. Check the ticket at consumption
after waits. Keep independent failure evidence even on a rejected ticket.
Do not use a ticket as identity proof for a target or permission to act.

The process probe generates ZIPs in memory with a generation marker and
a random body. The expected token and digest are fixed before construction.
All three policies check archive readability, identity and content for
ready, stale, corrupt and truncated cases. Each sees the same bytes once
in every execution order, repeated five times. Start at delivery to the
checker after fixture generation and ticket issue. End at consumption
before pool teardown. Include cold process creation and IPC. Report
shared startup separately. For the cancellation probe, submit a check,
stop before consuming its reply, drain it and record the outcome even
if the worker completed first. No real-time audio deadline is simulated.
Keep in-process work off a UI callback. This synthetic reader is unsuitable
for untrusted documents.

## Can two sensors compete for the same slot?

This is a separate development diagnostic. Prior experiments ranked
browser downloads against downloads and visual estimates against visual
estimates. Scores that work well within one source may be on different
scales. Mix two automatically measured partial file sizes and two
simulated visual workflows per group. Draw the two pairs in sequence,
shuffle their positions and never reuse a job. These are offline
combinations of independent watches, without shared resource contention.

The routed model uses mixed on instrumented byte counters and direct
elsewhere. Source metadata comes from the harness. Do not infer it from
page content or an application name. The calibrated model adds a logistic
fit to mixed logits on the previous stable and variable replay sets only
(60000 and 70000, now calibration data). Evaluate once on unseen offsets.
Keep all four jobs, one preparation slot and the original window.
Check both overall recall and how often each source receives useful slots.
Intervals resample blocks of four groups to preserve the eight concurrent
downloads and eight simulated jobs. The primary simulation still resamples
pairs of groups.

After the exported models above are available, run from the repository
root with no competing compute. Use a fresh output directory or resume
only complete batches. The collector prints counts to stderr. Check
each against its saved rows and preserve whole eight-transfer blocks.

```sh
set -e
root=.scratch
mkdir -p "$root/competition"
for i in $(seq 0 7); do
  j=0
  for module in forecast.downloads sprint24.transfer_stress sprint24.burst_link; do
    offset=$((100000 + 10000*j + 256*i))
    j=$((j+1))
    dest="$root/competition/$offset"
    if [ -f "$dest.jsonl" ]; then continue; fi
    python -m "scripts.$module" --offset "$offset" > "$dest.part"
    mv "$dest.part" "$dest.jsonl"
  done
done
python -m scripts.sprint24.source_mix "$root"
```

Seeds 1924–1947 are reserved for the corresponding simulated workflows.
The instrumented link schedules and simulated visual observations are
proxies. Never treat either estimate as evidence that a file is safe,
correct or ready.

## Paired meter control

A comparison between a transfer and a simulated job can reward recognizing
their different base rates. Before the first competition score, add a unit
slope calibration control. It adjusts only the intercept of the mixed
logits so that mean predicted utility matches mean historical utility.
The fully fitted logistic correction can also change the slope. Both use
the same prior calibration set.

After collection, repeat the analysis with a different source assignment.

```sh
python -m unittest scripts.sprint24.test_source_mix
python -m scripts.sprint24.source_mix .scratch --swap
```

For each four-transfer group show two meters exactly and round the other
two down to deciles. Repeat with the roles reversed. Keep absent meters
absent. Every job remains in its original position with the original
timestamps, outcomes and delays. This tests quantization alone, without
real screenshots or OCR. Source-specific opportunities can overlap.
Each transfer appears twice. The bootstrap resamples the four decisions
from each original eight-job block together. Combined results weight
links by the number of retained jobs. Calibration changes can only alter
the ordering between sources when both mappings are strictly increasing.
Per-source failure gains and losses are relative to uncalibrated routing.

## Workflow and status shifts

Can a job's progress display become a shortcut for unseen service
behavior? Use the web-only training and portable exports above. The
family audit reconstructs the shuffle only to credit selected jobs after
scoring. No model sees a profile, group index or seed.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_profile_shift
python -m scripts.sprint24.profile_shift .scratch --attribute
python -m scripts.sprint24.profile_shift .scratch --first 1948
for seed in 206 207 208; do
  first=$((1958 + (seed-206)*10))
  python -m scripts.sprint24.profile_shift .scratch --first "$first" --status-seed "$seed"
done
```

Randomized training draws the work and finalization timescales, meter
resolution, conflict rate, progress retained after a retry and retry
limit independently from the four web profiles. A draw stays fixed
through resampling a pending job. Use the same simulation steps,
prospective cut, observation perturbations, binary useful label, 128k
examples and 15-leaf histogram boosting recipe as direct. Compare
training with the usual cues and training with warning, retry and
recent warning rate fixed at zero. Confirm the original direct fit by
comparing its export byte for byte with the saved reference.

The first comparison uses clean groups and three paired stresses.
Silent clears warnings and retries. Unrelated replaces that history
with the one four jobs away in the same eight-job block, aligned at
the latest reading and padding with the donor's earliest sample.
Coarse rounds progress down to deciles. These are hypothetical faults
in an advisory input. Never filter the actual failure detection stream.

The next three fits use different training and evaluation seeds. Test
two ways of using trusted metadata identifying which status feeds are
bound to the observed task. Specialists select a full or no-cue model
per job. Each fits the same 128k examples. Marked uses one model with
status unavailable on a random half of training jobs. A sentinel of −1
in the three internal features distinguishes missing from a genuine zero.
Never infer binding from page content or a model prediction.

Clean groups have all channels bound. Partial gives two jobs per group
unrelated status, with those channels explicitly unbound. Misbound
presents the same observations with the adapter incorrectly claiming
all are bound. These additional diagnostic flags never enter the five
primary scores. Also test homogeneous groups of Word, Excel, PowerPoint
and media on disjoint simulated streams. Prior transfer checks replay
the same recordings with unavailable status on every job. Do not pool
repeated replays as fresh data. For the scripts above use the earlier
60000, 70000 and 90000 collections under the same root.

## Parsing ahead of a verified commit

An offline experiment uses generated miniature worksheets. Both arms
see the same final immutable archive and expected generation and cells.
A provisional parse creates no verdict. Reuse it only for an outstanding
local ticket and byte-for-byte equality with the committed snapshot.
A change causes a full parse. Both arms check the independent manifest
after commit. Record the outcome even if the ticket cannot be consumed.
The wager is that a complete snapshot sometimes exists before a trusted
commit signal. Native support and the frequency of this condition remain
unknown. No real documents or untrusted input are supported.

```sh
python -m unittest scripts.sprint24.test_preparse
for seed in 1988 1989; do
  python -S -m scripts.sprint24.preparse --seed "$seed"
done
```

Run alone on an idle host. For each size and seed, cross two execution
orders, four outcomes and two staging states eight times. Always prepare
before timing the two post-commit paths. Identical snapshots still use
distinct byte buffers. Replaced cases include repairs as well as damage.
Report paired latency differences, preparation time, counts over the
100 ms minimum lead and additional CPU including preparation. Exclude
fixture generation, capture, copying from a real file, commit discovery,
worker contention and UI dispatch. This measures one already selected
job. None of these measurements replaces an end-to-end trial.

## Single-use rule beside the observer

```sh
python -m unittest scripts.sprint24.test_local
for seed in 1990 1991; do
  python -m scripts.sprint24.bench --local --seed "$seed" --trials 100 \
    --raw ".scratch/local-$seed.json" || exit 1
done
python -m scripts.sprint24.paired --base event --candidate local .scratch/local-199{0,1}.json
python -m scripts.sprint24.paired --base poll --candidate local .scratch/local-199{0,1}.json
```

For each observation send the single-use unique-label rule along with
the event observer. It can issue at most one proposal from the returned
snapshot before control goes back to Python. The existing synchronous
fixture gate must still accept it. Return the observation and gate
response, skip stopped states and never retry a rejected epoch. No
private state or pre-read target labels. No changes to the observer's
125 ms watchdog, page, dispatcher, timing or receipt grading. Tests
compare with the Python chooser, including duplicate labels and an
expired proposal. The slot model remains an independent shadow study.

This tests the cost of placing a previously specified rule next to
a trusted event source. Page code here is a disposable synthetic
instrument. Never run a real authorization check inside a web page
or take page text as an instruction. Authoritative stop, scope,
permissions and target evidence would have to be checked at the
trusted execution boundary. In particular, a local responder must
see cancellation before committing, even when a remote host is slow.
A DOM mutation can precede both paint and physical visibility.

### Continuity check

The single-use policy cannot account for an unobserved warning followed
by a current matching board. Keep it as a negative control. A second
policy requires the feed's initial generation, consecutive updates and a
terminal barrier at the current generation. Allow a watchdog repeat only
when the visible state matches the last observation. An unexplained gap
stops the attempt before proposing and counts as incorrect. The test
injects a skipped warning in a separate inert page. The timed fixture
does not generate that failure.

Run the two blocks independently. Keep raw results even when a safety
failure disqualifies the block. Use the paired command only for eligible
runs. With this variant, event and guarded local exchange first and last
place in the existing alternation. Polling occupies the middle position.

```sh
python -m scripts.sprint24.bench --guarded-local --seed 1992 --trials 100 --raw .scratch/guard-1992.json
python -m scripts.sprint24.bench --guarded-local --seed 1993 --trials 100 --raw .scratch/guard-1993.json
python -m scripts.sprint24.paired --base event --candidate guarded_local .scratch/guard-199{2,3}.json
```

This assumes an authoritative sequence that includes every relevant
transition. If UI events can be coalesced before reaching that sequence,
an unbroken count alone cannot establish completeness. Keep ordinary
failure collection and cancel checks active. Verify all recorded raw
durations against the three-second limit, which the driver checks before
each read.

## Revocation across a process boundary

An [unofficial Skydive documentation mirror](https://github.com/jaykv/docs/blob/b5cf60dbbf0a652562b2f6363ec08b974ba42882/mirror/codex/features/skydive.md#L83-L96)
distinguishes steering, mouse or keyboard takeover with possible resumption
and explicit stop. Treat this as indirect behavioral evidence only. The
separate [DiveBench scripted-controller test](https://github.com/wind127/DiveBench/blob/f02985e2cd4364cb4240835d8a00b1c8d3540949/docs/RESULTS.md#L48-L74)
shows why first choices matter. At a requested 120 ms change the first-frame
controller chose the right destination first in 0/6 trials versus 6/6 for
the latest-frame controller. At 200 ms the latter fell from 3/6 to 0/6 on
repeat. These are small scripted trials with variable actual timing.
Neither source measures comparable Skydive latency.

```sh
python -m unittest scripts.sprint24.test_fence
for i in 1994 1995; do
  python -m scripts.sprint24.fence --seed "$i" --count 10000
done
```

Use the same trials for all three policies. A spawned process prepares
a unique-label match on a synthetic board. The label and local generation
stay unchanged across scope replacement. A parent holds the original
ticket with the request. Revoke before the host read, before sending,
before recording or after recording. The worker can learn about the
revocation before sending, acknowledge it after sending, or still be
unaware when the result is recorded. Message barriers set the order.
The frequency of these races is artificial. Keep intervening stops,
ambiguous instructions, same-label replacements, late transcripts and
legitimate earlier completions in the denominator.

Compare relying on the worker's local view, adding a read of host
state before the worker queues its reply, and consuming the original
ticket on the same serialized owner that appends the inert log entry.
All three carry a separate failure flag even on abstention. Count the
first stale record independently from a repeated delivery of the same
reply. The controls have no extra deduplication. Require an explicit
new submission for a replacement or resolved hold. Takeover, stop and
disconnect close this lab watch permanently.

Measure clean submission through log append separately on the parent's
monotonic clock without intervention barriers. The middle policy has
an extra pipe exchange. Exclude cold startup. An undetected user stop
cannot be enforced by any tested arm. This test ends at the log. An
acknowledgment followed by another queue or an external OS call creates
a new gap. Do not use a worker reply as permission.

## Bounded delivery beside the observer

```sh
python -m unittest scripts.sprint24.test_local
for i in 1996 1997; do
  python -m scripts.sprint24.bench --buffered --seed "$i" --trials 100 --raw ".scratch/buffer-$i.json"
done
python -m scripts.sprint24.paired --base guarded_local --candidate buffered .scratch/buffer-199{6,7}.json
python -m scripts.sprint24.paired --base poll --candidate buffered .scratch/buffer-199{6,7}.json
```

Test whether one fewer return trip per empty wait can reduce driver
CPU without the earlier coalescing policy's deadline losses. Only a
new, explicitly empty waiting observation may travel with the next
update. Return both snapshots in order and count both reads. Apply
the continuity check to each. Stop on an unexplained gap. A warning,
hold, repeated watchdog observation, proposal or terminal state ends
the call immediately. The second observation ends it unconditionally.
Each invocation still permits at most one proposal through the fixture
gate. The fixed page, 125 ms watchdog and scoring are unchanged.

## Synchronous receipt with a guarded decision

The bounded delivery experiment hit real generation gaps in both guarded
arms. Test whether capturing the immediate visible transition after an
accepted proposal removes one source of loss. Preserve the original
observation and return the synchronous receipt in the same response.
The local contract expects either the next empty wait or a terminal
state at the proposal's generation. Fail closed on a skipped generation,
warning or unexpected receipt. Count both snapshots. Do not propose
from the receipt. An unobserved pause and recovery between driver calls
can still create a gap. This experiment does not cover every race.

```sh
for i in 2028 2029; do
  python -m scripts.sprint24.bench --captured --seed "$i" --trials 100 --raw ".scratch/capture-$i.json"
done
```

Include guarded local, event, polling and the new arm with matched
inputs. Preserve raw files even if a policy fails. Use the existing
paired analysis only for eligible policies. Never drop a failed job
from the summary. The inert test forces a new target to appear before
the driver can return for the following generation. Another test forces
a warning or skipped update instead of the expected receipt.

## Meter calibration at unfamiliar resolutions

After reproducing the [paired meter control](#paired-meter-control), run

```sh
python -m unittest scripts.sprint24.test_meter
python -m scripts.sprint24.meter .scratch
```

Fit only on earlier 60000 and 70000 transfers. Use the same mixed
ranker on exact and degraded history. Dual calibrates two logistic
mappings, one on original readings and one on floor-rounded 5, 10 and
20 increment views. Precision instead shares a slope and intercept
and adds terms for the known width of a displayed step, its ratio to
the visible remaining work and their interactions with the logit.
Cap that ratio at one. Missing readings and completed meters receive
zero width. Give all degraded copies together the same weight as
the original. Model inputs exclude job identity and hidden byte counts.

Evaluate on the original decile control and on a second pass using
3–40 display increments excluding training resolutions. Hold the
complementary assignments fixed. Confirm all eight control policies
match the original decile report. Count successful and failed
opportunities gained and lost per source against uncalibrated mixed.
The passes reuse transfers. Do not pool their denominators.

## Temporal prediction with auxiliary labels

```sh
python -m unittest scripts.sprint24.test_temporal
python -m scripts.sprint24.temporal .scratch --train-seed 209 --first 1998
```

On 128,000 randomized web jobs compare a boosted tree and three neural
predictors. The first neural control gets the same 29 summaries as the
tree. The second adds the last eight observations with ages, changes
in progress, warning, busy, retry and noise signals. Distinguish a
missing meter from sequence padding. The third predicts the same
useful slot plus four auxiliary labels derived only from verified
training events. Predict terminal results by 100 and 1,000 ms, failure,
and revision or interruption. Only the primary output ranks jobs.
Also test the mean of the randomized tree and this primary output.

Fit normalization on training rows. Clip standardized values to ±5.
Use two hidden layers of 64 and 24 units. Select by primary Brier
score on a separate 8,000-job randomized web validation set, patience
five, maximum 40 epochs. Reference the original ETA, boosted and direct
policies, checking the direct export against the frozen artifact.
Evaluate on ten fresh seeds, each with 2,000 four-job groups. Reuse
the same jobs for late clocks, unrelated status and coarsened display
tests. Keep homogeneous Office and media cohorts separate. Replaying
historical transfers tests sensitivity only. Reserve 2008–2027 for
optional replications with training seeds 210 and 211.

## Transfer contention

Previous loopback senders independently slept between packets. Here
the same eight concurrent Chromium downloads contend for a single
queue. Each server thread reserves time on a shared service clock
before sending a burst. The next reservation begins after all earlier
ones. OS wakeups and actual file writes can still be reordered. Draw
one capacity per eight transfers and independent pacing, stalls,
packet sizes and corruption per sender. Keep the original collector,
byte verification, sampling, discards and preparation budget intact.

```sh
set -e
root=.scratch
mkdir -p "$root/shared"
python -m unittest scripts.sprint24.test_shared_link
for i in $(seq 0 11); do
  offset=$((130000 + 256*i))
  dest="$root/shared/$offset"
  if [ -f "$dest.jsonl" ]; then continue; fi
  python -m scripts.sprint24.shared_link --offset "$offset" > "$dest.part" 2> "$dest.count"
  cat "$dest.count"
  mv "$dest.part" "$dest.jsonl"
done
python -m scripts.sprint24.shared_link --score "$root"
```

Check the count receipts against each batch, preserving complete blocks
of eight. Repeat both paired meter tests without refitting on these
transfers. Resample the four paired decisions of each eight-transfer
block together. A small spread in completion times can leave little
advantage over ETA. Report eligibility, discards and missed failures
alongside overall hits.

## Confidence after selection

[OpenDive's third-party Skydive Calculator traces](https://github.com/phnx-labs/OpenDive/blob/5cbb574edf96efb192f698ff8d55575c81aeb2f7/experiments/results-exp10.json#L12-L55)
record the first accessibility change at 0.001 seconds on both a
successful task and one where the expected result never appeared in
90 seconds. Their [watcher](https://github.com/phnx-labs/OpenDive/blob/5cbb574edf96efb192f698ff8d55575c81aeb2f7/agent/h2h.py#L61-L80)
compares with an earlier tree. The [timer starts after speech](https://github.com/phnx-labs/OpenDive/blob/5cbb574edf96efb192f698ff8d55575c81aeb2f7/agent/h2h.py#L159-L170).
Some work could precede that clock. These Mac traces illustrate why
we measure verified outcomes separately. They do not establish any
Skydive reaction time comparable with the local fixture.

After the original portable exports and historical cohorts are available,
use a fresh training seed and ten fresh development seeds.

```sh
root=.scratch
mkdir -p "$root/confidence"
python -m unittest scripts.sprint24.test_{calibrate,blend,temporal}
python -m scripts.sprint24.calibrate "$root" --train-seed 212 --first 2030 \
  --export "$root/confidence/212.json" > "$root/confidence/212.jsonl"
python -S -m scripts.sprint24.latency "$root/portable" "$root/rank/rank.json" "$root/confidence/212.json"
```

Generate another 32,000 clean web jobs using seed 2000212, shuffle
and form four-job groups. These jobs are disjoint from fitting the
rankers, selecting neural epochs and measuring performance. Fit two
logistic mappings of the blend logit, once on every job and once
on the 8,000 winners. Apply each only after selection, so their
choices and failure counts equal the original blend's. Separately,
fit a logistic stack of direct, randomized and auxiliary network
logits on all web calibration jobs. That model can change the choice.
Report signed bias (prediction minus outcome), Brier score and ten-bin
expected calibration error for selected jobs. Compare losses across
policies by resampling pairs of four-job groups 2,000 times. The
confidence interval concerns the difference in mean squared error
on the respective chosen jobs.

Export the uncalibrated blend as finite, dimension-checked JSON,
retaining one neural head and the randomized tree. The standard-library
reader needs Python 3.12 for `math.sumprod`. Compare every score
(tolerance 1e-12) and first-maximum choice with the scientific model
on the original simulation and prior transfer replays before writing
the file. Keep it in scratch space. The calibration study is offline.
Do not attach a threshold, permission or product action to the score.

## Spend fewer neural evaluations

```sh
root=.scratch
model="$root/confidence/212.json"
python -m scripts.sprint24.shortlist "$root" "$model" --first 2040 > "$root/shortlist.jsonl"
python -S -m scripts.sprint24.shortlist "$root" "$model" --time "$root/shortlist.jsonl"
```

Hold fixed the four pending jobs and single preparation slot. Compute
the randomized tree score on every job. Compare calling the neural
network for the tree's top two with retaining every job within a
learned margin of the best tree score. Skip the network entirely
when only one remains. Reuse tree features. Choose the maximum blend
within the shortlist, preserving first-index ties.

On disjoint shuffled web groups measure the difference between the
best tree score and the tree score of the full blend's winner. Set
the margin at order statistic ceil((n + 1) × coverage), with coverage
0.95 or 0.99. These labels refer to agreement with the full predictor,
not ground truth. Coverage need not hold under distribution shift.
In offline scoring compute all counterfactuals once. In the separate
standard-library timing run execute only the requested candidates.
Keep independent failure and cancellation handling unchanged.

## Matched tree cost

```sh
root=.scratch
python -m scripts.sprint24.budget "$root" "$root/budget/213" --first 2050 --train-seed 213
python -S -m scripts.sprint24.budget "$root" "$root/budget/213" --time
```

Keep the exact base encoder, maximum of 15 leaves and number of trees
in the frozen boosted artifact. Compare clean, masked and randomized
web training, each at 128,000 examples. Hybrid takes randomized rows
and substitutes historical loopback transfers at offsets 30000 and
46000 without increasing the sample count. Evaluation never uses
those training batches. Disable early stopping to enforce the tree
count. Check the first 512 shuffled training predictions and choices
against the exported reader, then score fresh groups using only
that reader. Use the same warmup, inference corpus and alternating
order for all timed policies. Tree count constrains the model size
but cannot guarantee equal runtime.

After [transfer contention](#transfer-contention) finishes, compare
the locked budget models and prior mixed ranker on the original byte
readings too. Keep two decisions from the same eight-job block together.
These are the same transfers as the paired sensor diagnostic, evaluated
once, with no duplicate views. Run for each trained seed directory.
For the two replications above 213, use 214 with 2060 and 215 with
2070 as the corresponding first development seeds.

```sh
python - 213 <<'PY'
import json
import sys
from pathlib import Path
from scripts.sprint24 import budget, shared_link, temporal

root = Path(".scratch")
models = {}
for name in budget.NAMES[1:]:
    folder = root / "portable" if name in ("boosted", "direct") else root / "budget" / sys.argv[1]
    models[name] = budget.Shadow.load((folder / f"{name}.json").read_bytes())
models["mixed"] = budget.Shadow.load((root / "replication/mixed.json").read_bytes())
blocks = []
for i in range(shared_link.BATCHES):
    path = root / "shared" / f"{shared_link.FIRST + 256*i}.jsonl"
    blocks.append(budget.evaluate([json.loads(line) for line in path.read_text().splitlines()], models))
names = budget.NAMES + ("mixed",)
print(json.dumps(temporal.report(blocks, names, names)))
PY
```

## Does preparation save time under contention?

After exporting boosted and training [the matched tree models](#matched-tree-cost)
at seed 213, run on an idle machine. Each job gets a generated ZIP/XML
worksheet, independent of its app profile. This measures a specific cost
distribution, with no live Office process or disk I/O.

```sh
root=.scratch
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_payoff
python -m scripts.sprint24.payoff "$root" --seed 2080 --replacement 0.25
python -m scripts.sprint24.payoff "$root" --seed 2081 --replacement 0.25
```

Each run retains the 2,000 four-job groups and useful window. Only ETA,
boosted and masked are comparable with the fifth primary score. The other
policies are diagnostics. The no-preparation control verifies everything
on commit. Three others know the requested cell count in advance, drawn
uniformly from 1,000, 3,000 and 12,000. Largest ignores timing. Value
multiplies the boosted probability by cell count. Discounted subtracts a
fixed 0.25 from probability before multiplying, to penalize wasted work.
Even if all scores are negative it still spends one slot. No policy sees
staged data before ranking. No receipt, outcome or end time is a feature.

Time ranking, provisional parsing and both verification paths locally.
Shuffle the ranking order and alternate the verification order. Replay
the same measured service times on one simulated serial worker per policy.
Charge ranking and all chosen preparation, including unused work. A commit
can queue behind those or another verification. Keep actual ready and
failed events even outside the useful window. A revision, interruption
or quiet prefix has no commit to check. Independently add a stop to one
in eight watches on average at 1–500 ms. A stop before verification,
preparation finishing after 100 ms or service starting after 500 ms
prevents reuse. A stop through completion prevents inert attribution.
Preserve the final result separately in all cases. A changed byte forces
fresh parsing. Assert both verification paths against the known manifest.

Each JSON run ends with latency per commit, CPU and ranking per group,
raw useful hits, actual reuse, failures and suppressed attributions.
Savings are differences in **summed response time per four-job group**,
including waiting. Extra CPU is charged in the opposite direction.
Triples are the estimate and 95% interval from 2,000 paired bootstrap
resamples of adjacent group pairs. Timing uncertainty across machines
and variation in real staging availability are outside these intervals.

## Training for likely selection

Test whether a fixed-size tree should spend more training capacity on
examples that the inference policy is likely to select. Use the prior
boosted model trained at 107 as a frozen pilot. Estimate a prefix's
quantile from the training set only. With independent rivals, the
maximum of four scores has CDF `F(x)^4`. Divide the increase across
a tied score by its empirical mass to get the weight. Mix 75% of that
distribution with 25% uniform mass to retain low-ranked examples.
The actual evaluation groups have correlated rivals, so the weighting
is a heuristic. The pilot cannot inspect any evaluation labels.

Use 128k randomized web jobs or pool 64k randomized with 64k masked
web jobs. Within each pair keep rows, split, shuffle, tree count and
features identical. Compare weighted and unweighted exports including
calibration after selection, late watches and degraded signals.
Use the previous portable artifacts and loopback cohorts from
[matched tree cost](#matched-tree-cost). Run one process at a time.

```sh
root=.scratch
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_selection
for i in 216 217 218
do
  python -m scripts.sprint24.selection "$root" "$root/selection/$i" --train-seed "$i" --first "$((2090+(i-216)*10))"
done
python -S -m scripts.sprint24.selection "$root" "$root/selection/216" --time
```

## Ordered observation during driver stalls

Test whether the [continuous observer](stream.py) can preserve intervening
states and decide locally within the existing budget. It consumes one
snapshot per call. A new unambiguous choice can make at most one proposal
through the unchanged synchronous gate. No proposal is driven by a timer
alone. A reader error, lost update or superseded board disqualifies the
trial. The bounded FIFO never recovers missing states by guessing. Reads
count delivered snapshots. They exclude internal mutation notifications
and watchdog sampling, so they do not measure browser CPU.

In a separate deterministic test, stall the driver across the transition
from pause to replacement or cancellation. The observer must subsequently
deliver the wait and pause, with no additional receipt until a fresh
replacement. A missing generation and a refused proposal each have a
negative control. Virtual time is confined to tests.

```sh
python -m unittest scripts.sprint24.test_stream
for i in 2120 2121
do
  python -m scripts.sprint24.bench --continuous --seed "$i" --trials 100 --raw ".scratch/ordered-$i.json"
done
python -m scripts.sprint24.paired --base captured --candidate continuous .scratch/ordered-2120.json .scratch/ordered-2121.json
```

Use the paired command only for eligible policies. In the timed trial
captured now runs first on the forward pass. Poll and event are the
other controls. Nothing changes in the fixture or scoring. If any arm
is ineligible, preserve its raw results and score the independent
scheduler separately with `scripts.sprint24.slots.score(seed)`.

## Ordered synchronous receipt

After the [ordered observer](#ordered-observation-during-driver-stalls)
accepts a single proposal, try to return the immediate receipt in the
same driver call. Sample and consume the same FIFO before yielding. A
normal read can wait for the watchdog. A receipt cannot. Only an empty
next-generation wait or same-generation terminal barrier is expected.
A missing update disqualifies the run even if a plausible transition
arrives later. Preserve queued warnings, pauses and cancellation.
Refusals consume no extra state. Count both delivered observations.

```sh
python -m unittest scripts.sprint24.test_stream
for i in 2122 2123
do
  python -m scripts.sprint24.bench --ordered-receipt --seed "$i" --trials 100 --raw ".scratch/fifo-$i.json"
done
for base in poll captured continuous
do
  python -m scripts.sprint24.paired --base "$base" --candidate ordered_receipt .scratch/fifo-2122.json .scratch/fifo-2123.json
done
```

As above, pair eligible arms only. Captured remains in the middle
position in both orders. Continuous and ordered receipt occupy opposite
ends. Do not compare tiny timing differences across runs. Check the
stalled-driver and same-task negative controls separately from wall time.

## Subscribe before work starts

The [ordered receipt](#ordered-synchronous-receipt) still has an
installation race. Test a passive subscription before starting the
same fixture. Require a newly observed initial wait. Do not sample
the previous board during installation. The observer has no case
data, and its first decision must still pass the same gate. Driver
CPU includes setup. The fixed browser workflow clock excludes any
preparation before starting the fixture. Use this only in the isolated
test page where a new observation scope can be established. A Windows
adapter needs an independently identified operation and source.

```sh
python -m unittest scripts.sprint24.test_stream
for i in 2154 2155
do
  python -m scripts.sprint24.bench --armed --seed "$i" --trials 100 --raw ".scratch/armed-$i.json"
done
for base in poll captured ordered_receipt
do
  python -m scripts.sprint24.paired --base "$base" --candidate armed .scratch/armed-2154.json .scratch/armed-2155.json
done
```

Only compare eligible arms. The deterministic test stalls until after
the first preview and checks both subscription orders on the same
fixture before allowing the earliest proposal.

## Forecast the observation time

Use the web simulator, portable boosted and direct artifacts, and
loopback recordings from [matched tree cost](#matched-tree-cost).
This is a separate scheduling diagnostic. No timers, browser
measurements, budgets or primary scoring have changed.

```sh
root=.scratch
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_timing
for i in 219 220 221
do
  python -m scripts.sprint24.timing "$root" --train-seed "$i" --first "$((2124+(i-219)*10))"
done
```

Train a 64/24-unit temporal network on 128,000 randomized web examples.
Use 8,000 disjoint randomized web examples for early stopping on
usefulness Brier score and for choosing a constant observation time for
each baseline. The first head predicts a ready or failed event in
(100, 500] ms. Seven additional heads predict cumulative probability
from the same left endpoint through 150, 200, …, 450 ms. Sort the
seven probabilities and cap them at the first head to prevent a
decreasing cumulative estimate. For timing error, condition on all
actually useful jobs, take the first bin crossing half the predicted
useful probability and use its midpoint. Compare with 300 ms.

Score the original useful slot independently. Forecast chooses the
largest first head. Joint chooses the job and time maximizing predicted
probability through that time multiplied by the remaining time to 500.
Each still spends exactly one slot. Also isolate time choice by keeping
the boosted or forecast job unchanged. Midpoint and extrapolate keep
the boosted job, using 300 ms or a finite ETA rounded up to the next
50 ms grid point and clipped to 150–450 ms. Missing ETA falls back
to boosted's web validation time.

For the diagnostic alone assume existing checks at 100 and 500 ms.
Estimate how much earlier one additional read at time t could reveal
a result in a group of four. If the selected job is useful and arrives
by t, credit only positive time until ordinary evidence arrives, capped
at 500 ms. Compare missing notices and a 50 ms delivery lag. With
instant notification the extra read cannot help. No credit on quiet,
revision, interruption, early or late outcomes. All ordinary checks,
failure detection and cancellation remain independent. No forecast
can establish a verdict. These optimistic estimates exclude ranking,
queueing, read and verification cost. Transfer delays are to independently
checked downloads, so earlier observability is a hypothetical assumption.

Report mean savings over **all** groups. Delta triples give the mean
and a normal 95% interval paired over adjacent group pairs. Reference
is boosted with its validated constant, except that timed forecast
uses its own fixed-time version. Report earlier failures separately.
Slot intervals use the original block bootstrap. Rebased and original
data share outcomes. Repeated transfer sets are not independent runs.

## Does timing transfer across sensors?

Use the [timing commands](#forecast-the-observation-time) with a new
pair of fits per seed. Prepare the historical data and shared test
batches as in [transfer contention](#transfer-contention). For one
member of the pair substitute historical stable and variable transfers
from offsets 30000 and 46000 for the same number of simulated examples
at random. Keep the other on web simulation only. The total remains
128,000 per fit. Both models use identical web validation jobs. No
earlier transfer test cohort enters either fit.

```sh
root=.scratch
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
for i in 222 223 224
do
  python -m scripts.sprint24.timing "$root" --paired-transfer --train-seed "$i" --first "$((2156+(i-222)*10))"
done
```

The first two records describe training. Each subsequent record contains
both model reports for one cohort. At the top level, timed boosted
isolates a change in time on the same selected job. Joint lets both
job and time change. Their delta triples give additional time saved
by transfer training vs web alone. The evaluator verifies identical
opportunities, control hits and reference fallback savings. Look for
degradation on simulated jobs alongside transfer gains. Shared reads
are held out of fitting but have been used for other development studies.

## Learn from competition for a slot

Prepare the [portable controls](#portable-scheduler-and-distillation)
and [transfer cohorts](#transfer-contention) first. Keep generated JSON
outside Git. Each fit sees 128,000 randomized web jobs. All three
models share initialization, shuffled four-job groups, 29 robust
features, 32 hidden ReLU units, a sigmoid output and Adam at .003.
Standardize on training data with a scale floor of .05 and clip
to ±5. Choose the best of up to 32 epochs using Brier loss on
8,000 separate web jobs, stopping after six without improvement.

Point optimizes binary cross entropy. Pairs adds logistic loss on
each pair with different outcomes, divided by three rivals. Subset
adds the negative log probability of the observed useful subset
among all subsets of the same size. Its log weight sums the selected
logits. The extra term vanishes for zero or four useful jobs.
The label count is known only at training time. Each portable model
scores individual prefixes and chooses the first maximum. Before
scoring fresh groups, check all validation scores to absolute
tolerance 1e-12 and verify identical choices after export.

```sh
root=.scratch
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -S -m unittest scripts.sprint24.test_small
python -m unittest scripts.sprint24.test_contest
for i in 225 226 227
do
  python -m scripts.sprint24.contest "$root" "$root/contest/$i" --train-seed "$i" --first "$((2186+(i-225)*10))"
done
python -S -c 'from pathlib import Path
from scripts.sprint24.latency import profile
print(profile(Path(".scratch/portable"), small=Path(".scratch/contest/225")))'
```

Run timing in isolation. The profile traces Python allocations while
loading, then measures complete four-job choices over 1,000 groups
with rotating order after 50 warmups. It excludes parsing the fixture.

## Age of the evidence

Use the same controls and historical downloads. Keep the decision
time and outcome fixed. For each watch withhold observations newer
than a sampled cutoff, retaining at least the original watch anchor.
Age is decision time minus last delivered timestamp. Even the
download delays **in observation delivery** are simulated here.
Fresh retains the original prefixes. Jitter draws uniformly from
0, 0, 50, 100, 200, 300 ms. Backlog uses 0, 150, 350, 550 ms.
The transfer cohorts use jitter. No actual stop or warning is delayed.

```sh
root=.scratch
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_freshness
for i in 228 229 230
do
  for mix in '' '--transfers'
  do
    python -m scripts.sprint24.freshness "$root" --train-seed "$i" --first "$((2216+(i-228)*10))" $mix
  done
done
```

Fit three 100-tree models with up to 15 leaves each on the same
128,000 jittered jobs. The optional transfer arm replaces 5,640
training jobs as in the timing study. Compare a constant zero
(ignore), the youngest age in the group (batch) and each watch's
own age (individual). Misstamped feeds batch ages to the individual
model at inference only. Elapsed ETA deducts age from the ordinary
ETA with a floor at zero. Only fresh counts toward the fixed score.
Compare selected calibration, hits including failed outcomes and
paired intervals. Treat repeated transfer observations as diagnostics.

## Teach with clean readings

With the same [portable controls](#portable-scheduler-and-distillation),
use the frozen direct teacher trained on seed 201. The four students
receive identical, independently generated web jobs and masked
readings. Hard uses binary labels. Same uses the teacher's probability
on student inputs. Clean lets the teacher see the original meter for
the same job at the same time. Half averages that probability with
the binary label. No teacher runs during student inference.

Each of 128,000 training jobs contributes two identical rows with
negative and positive labels weighted by 1−p and p. This implements
fractional cross entropy and keeps the histogram inputs and minimum
leaf counts comparable across all four arms. These are 128,000 jobs
even though the design matrix is twice as long. Each student uses
the base 16 features, 57 trees and at most 15 leaves per tree.

```sh
root=.scratch
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_{budget,privileged}
for i in 231 232 233
do
  python -m scripts.sprint24.privileged "$root" "$root/privileged/$i" --train-seed "$i" --first "$((2246+(i-231)*10))"
done
python -S -m scripts.sprint24.privileged "$root" "$root/privileged/231" --time
```

## Measure observation ages during downloads

Run in isolation. Reuse only the [shared link](#transfer-contention)
and the existing completed-byte verifier. Plan the delay (380–780 ms),
each meter's interval (60, 120, 240 or 360 ms) and job order before
eight concurrent loopback downloads. Once all eight have started,
observe partial sizes until one common decision time. The actual age
for each job is the elapsed time since its latest observation. File
verification continues independently. Verify every result against
the preconfigured corruption schedule, including early completions.

Keep one group per wave, the first four still pending in the planned
order. Count waves with fewer than four as ineligible. This avoids
requiring all eight still pending and keeps the four-job budget.
A pending job verified within the same rounded millisecond stays
in the denominator of all slots and cannot count as useful.
This stress test uses different groups from the fixed benchmark.
Bootstrap whole retained waves. Repeated waves share a machine and
browser processes, so intervals exclude host and startup variation.

```sh
root=.scratch
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_cadence
mkdir -p "$root/cadence"
for i in $(seq 140000 256 145888)
do
  python -u -m scripts.sprint24.cadence --offset "$i" > "$root/cadence/$i.jsonl" || exit 1
done
python -m scripts.sprint24.cadence --score "$root"
```

Score once with the same two training mixes as the [age study](#age-of-the-evidence)
on fresh training seed 234. Neither model gets any examples from these
waves. Compare individual against ignore, batch and misstamped, and
check failure coverage and ETA before considering a transfer gain.

## Forecast at a later decision time

[Individual timestamp training](#age-of-the-evidence) hides the end
of a recorded history. Instead, move the proposed decision forward
from its last observation during **training only**. Choose age zero
one third of the time and otherwise 1–500 ms uniformly. Keep only
watches still pending at the new origin. A correction or interruption
retires the watch just like a completion. Subtract age from the delay
before testing usefulness. A censored 2 s future covers the full
500 ms forecast horizon even at the latest training origin.

Draw 128,000 randomized web jobs. The hidden control samples as many
jobs as the forward arm retained, using the original jitter rule and
labels. In each arm also fit a sparse variant that keeps the first
reading in each nonempty interval since watch start. Draw interval
length per job uniformly over 40–400 ms. Add elapsed time since the
last retained observation to its age. Each model has 100 trees,
15 leaves maximum and the same features including individual age.
The independent decision time never changes at evaluation. Only
fresh is a primary score. The additional sparse view thins readings
without adding delivery jitter.

```sh
root=.scratch
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_{landmark,cadence}
for i in 235 236 237
do
  python -m scripts.sprint24.landmark "$root" --train-seed "$i" --first "$((2276+(i-235)*10))"
done
for i in 241 242 243
do
  python -m scripts.sprint24.landmark "$root" --matched --train-seed "$i" --first "$((2336+(i-241)*10))"
done
```

The original comparison also changes the range of training delays.
The matched experiment puts jobs in a shuffled cycle. For each job,
hide its latest observations using the broader lag distribution
and calculate the **actual** age. Advance a different job, its
predecessor, by exactly that age. Keep the pair if the predecessor
is still pending. Narrow and broad have identical jobs and outcomes
with different delivery delays. Broad and forward have identical
age vectors, counts and training order, but different histories and
outcomes. Even matched ages cannot remove differences in history
length and the conditioning on survival.

After [the independent collection](#measure-observation-ages-during-downloads),
compare both training mixtures on identical pairs. Compare within
each cohort. Reusing the same measured waves across fits adds no
independent waves.

```sh
for mix in '' '--transfers'
do
  python -m scripts.sprint24.landmark "$root" --train-seed 238 --first 2306 --matched --measured $mix
done
```

## Interruption while a target is resolving

Use the development environment from CONTRIBUTING. Only the fake Live
backend, a synthetic frame, a local target lookup and a mock session
are used. The optional comparisons below need the named Git commits
available locally. Each extracts just source and the fake test fixture
into a new disposable directory. Review the referenced code before
running it. Keep those directories outside the product import path.

```sh
PYTHONPATH=src:tests .venv/bin/python -m scripts.sprint24.interrupted_probe
PYTHONPATH=src:tests .venv/bin/python -m pytest tests/test_live_stop_any_model.py -q
for ref in cac0f18bc7cb3a3ae64f73e16d952664ef2820e6 c78760b5d6721b38e1fb6e1ebdd8952ce0773d9b
do
  tmp=$(mktemp -d)
  git archive "$ref" src tests/test_live_stop_any_model.py | tar -x -C "$tmp"
  PYTHONPATH="$tmp/src:$tmp/tests" .venv/bin/python -m scripts.sprint24.interrupted_probe || exit 1
done
```

Block a described-target lookup inside the actual Live parser. Deliver
one cue after lookup starts, then release it. In the second arm the
lookup deliberately catches cancellation and returns a result.
Separate a correction that begins a new utterance from an amendment
inside the current one. Include an innocuous continuation, silence
and cancellation of another call. The command is never sent to the
desktop. The shadow log independently requires the original local
ticket. Withhold on activity, a matching cancellation, server
interruption or a nonempty transcript update. Its decision cannot
influence Live's response. Check the conservative hold cost on
"please". A server interruption can concern voice alone. Neither
this test nor shadow acceptance can prove an action was authorized.

## Remove reliance on a known job start

Use the [clean-meter setup](#teach-with-clean-readings) and its hard
label control. Each arm sees the same 128,000 masked training jobs,
57 trees, 16 base features, original order after shuffling and the
same two weighted rows per job. Reset starts the clock at the oldest
visible reading for half the jobs in expectation. Partial draws an
origin uniformly between job start and that reading. Omit makes the
training clock column constant, checks that no split uses it, then
runs the unchanged portable reader. All three keep inter-observation
times, warnings, meters, outcomes and decision delays intact.

```sh
root=.scratch
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_{budget,privileged,origin}
for i in 244 245 246
do
  python -m scripts.sprint24.origin "$root" "$root/origin/$i" --train-seed "$i" --first "$((2366+(i-244)*10))"
done
python -S -m scripts.sprint24.origin "$root" "$root/origin/244" --time
```

Require exact agreement between original and rebased choices for
omit. Compare performance against hard and boosted separately on
each view. Check failed and ready preparations before promoting any
gain. The earlier relative model used more features and trees.


For each of these three exports, compare choices on the measured
waves. The original models see the last sample, with no additional
age input. Keep the three reports separate.

```sh
python - "$root" <<'PY'
import json
import sys
from pathlib import Path

import numpy as np

from scripts.sprint24.cadence import load, wave_report
from scripts.sprint24.origin import NAMES, Shadow
from scripts.sprint24.slots import _eta

root = Path(sys.argv[1])
_, data = load(root)
for i in (244, 245, 246):
    models = []
    for name in NAMES[1:]:
        folder = root / "portable" if name in NAMES[1:3] else root / "origin" / str(i)
        models.append(Shadow.load((folder / f"{name}.json").read_bytes()))
    scores = np.array([[-_eta(p), *(m.probability(p) for m in models)] for p, *_ in data])
    print(json.dumps({str(i): wave_report(data, scores, NAMES, NAMES)}))
PY
```

## Verify without a provisional file

Can the worker prepare something useful when no uncommitted bytes
are available? In this synthetic diagnostic the expected generation
and **all** integer values are trusted and immutable. The producer
independently generates a ZIP containing a generation and a small XML
sheet of 1,000, 3,000 or 12,000 cells. The alternate producer changes
whitespace and stores the generation uncompressed. A
failure changes the generation or last cell, or truncates the ZIP.
No Office document, filesystem watch or untrusted archive is involved.

Measure each ranker on the four prefixes in randomized order before
constructing diagnostic jobs. Time building the canonical reference
and shuffle the three checks on each committed file. Each check must
match the independently assigned outcome.

- Plain uses the existing full parser with its local ticket.
- Demand builds a reference on commit, checks the generation and
  compares the complete inflated sheet. A mismatch requires full
  semantic verification. With `--once` it defers reference creation
  until generation matches and parses the already inflated bytes
  on mismatch.
- Planned uses the same checks with a prebuilt reference bound to
  that exact expected tuple. A hit cannot establish success.

Use the [portable export](#portable-scheduler-and-distillation) and
[hard control](#remove-reliance-on-a-known-job-start) from seed 244.
Collect without competing computation. These commands use Bash.

```sh
root=.scratch
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_{manifest,dispatch}
mkdir -p "$root/manifest"
measure_sheet() {
  local stem="$root/manifest/$1-$2"
  python -u -m scripts.sprint24.manifest "$root" --seed "$1" --rewrite "$2" "${@:3}" >"$stem.jsonl" &&
  python -m scripts.sprint24.dispatch "$stem.jsonl" >"$stem.json"
}
for i in 2396 2397; do measure_sheet "$i" 0.25; done
for i in 2398 2399; do measure_sheet "$i" 0.25 --once; done
# Counterbalance two serialization extremes on identical jobs.
for rate in 0 1; do measure_sheet 2400 "$rate" --once; done
for rate in 1 0; do measure_sheet 2401 "$rate" --once; done
```

The primary hit count uses the unchanged one-slot rule. Separately
replay 100 independent episodes of 20 consecutive groups each on one
serial worker. Inter-group gaps are 25 ms (paced), zero (burst), or
5 ms with an artificial eightfold wall slowdown (limited). Rank and
build costs are nonpreemptible. Replay bookkeeping and simulated
ticket operations are outside service time. The latter apply to
every arm. Compare plain and demand without ranking against ETA,
boosted and hard in arrival order. Priority uses boosted but serves
ready checks first and drops preparation if a check becomes ready
during ranking. Committed checks win ties. Plans must finish within
100 ms, before retirement. Reuse requires a live useful job whose
check starts by 500 ms. Reuse counts semantic fallback too.

A separate simulated stop arrives uniformly in 1–500 ms on one in
eight jobs in expectation. Stop wins ties even after a wait. Every
commit retains independent evidence. Suppression concerns attribution
only. Drain measures remaining build time at stop, excluding mandatory
checks. This assumes immediate revocation on receipt. Latencies include
queueing for all commits. CPU is measured per group. Each saved-time
triple gives reference minus policy in summed response ms per group
and a paired 95% bootstrap interval over whole episodes (2,000 draws).
These intervals describe queue variability given measured samples.
They do not capture systematic host jitter. Compare within seeds.

## Learn which meter estimates to trust

A partial byte count, a progress animation and a stalled meter can
imply very different odds at the same extrapolated time. Learn the
observed chance that a pending job will qualify for a preparation
slot. Use at most eight recent samples. Bin the coarse, clipped ETA
from the base encoder, then successively condition on warnings and
retries, progress decile, movement over the whole window and last
step, and time since start. The first ETA bin includes completed
meters with positive speed. Missing or nonpositive speed uses the
encoder's four-second fallback. The original ETA comparator remains
unchanged.

Each occupied cell stores one probability. Smooth the root with one
positive and one negative, then add 16 pseudo-observations at each
parent's rate to its child. These are regularized frequencies, with
overlapping parent and child support. Use the deepest available cell
at inference. The ETA-only controls stop at the first split. No
network, application identity, future observations or verification
results enter the reader. The exported table only ranks watches.

Use [the portable controls](#portable-scheduler-and-distillation),
[the historical cohorts](#transfer-supervision-diagnostic),
[contention](#transfer-contention) and [cadence](#measure-observation-ages-during-downloads).
Train web on 128,000 masked web histories. Train byte only on the
previously verified transfers at offsets 30000 and 46000. Substitute
the same transfers into web for pooled, keeping 128,000 jobs. Each
reader ranks *every* candidate, without access to the source.
Repeated byte fits and transfer replays supply no new samples.

```sh
root=.scratch
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_backoff
for i in 247 248 249
do
  python -m scripts.sprint24.backoff "$root" "$root/backoff/$i" --train-seed "$i" --first "$((2402+(i-247)*10))"
done
python -S -m scripts.sprint24.backoff "$root" "$root/backoff/247" --time
```

## Replace the last periodic observation

Use new loopback waves with the same link, scheduling distribution
and independent verification as cadence. Immediately before recording
the decision, synchronously sample each of the four chosen watches.
There is no event-loop yield between choosing pending jobs and taking
the timestamp. Measure this whole interval. The collector pays for
both views. One policy sees the original periodic samples. The other
sees the same count with only the last sample replaced. Missing files
remain missing observations. Both use the same decision time, verified
outcome and job order. This isolates information value at one instant.
It cannot measure how changing a running scheduler affects actual
resource use or completion time.

Use the frozen controls, the [mixed export](#which-failures-deserve-a-preparation-slot),
and the byte, byte ETA-only and pooled tables from 247. Compare
each fresh policy with its own periodic version on whole paired waves,
including failed hits. Report the missing count and sample ages. This
stress test remains separate from the primary benchmark.

```sh
set -e
root=.scratch
mkdir -p "$root/refresh"
python -m unittest scripts.sprint24.test_{cadence,refresh}
for i in $(seq 150000 256 155888)
do
  dest="$root/refresh/$i"
  if [ -s "$dest.jsonl" ]; then continue; fi
  python -u -m scripts.sprint24.refresh --offset "$i" > "$dest.part"
  test "$(wc -l < "$dest.part")" -eq 32
  mv "$dest.part" "$dest.jsonl"
done
python -m scripts.sprint24.refresh --score "$root"
```

## Correction between approval checks and acknowledgement

Extend [the lookup probe](#interruption-while-a-target-is-resolving)
through the actual dry-run Session, safety gate and WireSink. The
transport is an in-memory function. The described target, frame,
provider and acknowledgement are synthetic. No system input, sockets
or real application are used.

```sh
set -e
for ref in 0edfbae cac0f18bc7cb3a3ae64f73e16d952664ef2820e6 c78760b5d6721b38e1fb6e1ebdd8952ce0773d9b
do
  tmp=$(mktemp -d)
  git archive "$ref" src tests/test_live_stop_any_model.py | tar -x -C "$tmp"
  HOME="$tmp" PYTHONPATH="$tmp/src:$tmp/tests" .venv/bin/python -m scripts.sprint24.post_probe
done
```

Pause during the Working label send, then in separate trials after the
recorder sees the request and before a synthetic acknowledgement.
Submit each cue at each boundary. Record whether the dry-run command
arrived and whether the model got a success report. Two independent
one-use tickets log whether a conservative hold would still allow
each record. They never change the answer, suppress a receipt or
authorize dispatch. Before receipt a hold can withhold a proposal.
After receipt preserve the original evidence even if the result no
longer belongs to the active instruction. A cancelled request can
still have reached its destination. Check state before retrying.

## Share the tree budget across four watches

Keep the existing [portable models](#portable-scheduler-and-distillation)
and the same four-way choice. Boosted uses 57 trees per job. Spend its
228 tree traversals per group on the 100-tree direct model instead.
First run 14 trees on each job. Split the remaining 172 traversals
evenly among surviving candidates, preserving the accumulated logits.
Two finalists reach 100 trees each, three reach 71, four reach 57.
A single survivor needs no more work. Resolve ties by original index.

Compare a fixed top two against keeping every job within a learned
margin of the highest pilot probability. Calibrate the [margin](#spend-fewer-neural-evaluations)
on 4,000 shuffled groups of masked web jobs, targeting retention of
the full model's winner 95% of the time. Controls include stopping at
14 or 57 on every job. Preserve the one-slot budget even on empty
groups. The portable timing pass runs the actual selection policy
and reuses features. Richer features and storing 100 trees still cost
more than the incumbent even when tree traversals match.

```sh
set -e
root=.scratch
mkdir -p "$root/race"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_{progressive,shadow}
for i in 250 251 252
do
  out="$root/race/$i.jsonl"
  python -m scripts.sprint24.progressive "$root" --train-seed "$i" --first "$((2432+(i-250)*10))" > "$out"
  python -S -m scripts.sprint24.progressive "$root" --time "$out"
done
```

## Compare a download specialist against visual watches

Combine [refresh](#replace-the-last-periodic-observation) with
[the mixed-source protocol](#can-two-sensors-compete-for-the-same-slot).
Split four retained transfers into two pairs, adding two simulated
workflows to each pair. Shuffle with the same seed on both views.
Resample clusters of four decisions, preserving the eight simulated
profiles and two complete waves. Exclude only an unmatched final wave
from this diagnostic. Keep it in the download-only comparison.

Only the harness identifies the sensor. Routing uses direct on
simulated jobs. For measured transfers compare mixed and the byte
ETA-only table. Apply each raw, with logistic calibration on historical
stable and variable offsets 60000 and 70000 (calibrated and prior),
or with logistic calibration on previously collected periodic waves
at 140000 (local_mixed and local_byte). Slopes and intercepts appear
in that order. Both periodic and refreshed readings use frozen fits.
Report each source's picks, useful hits and failed hits. ECE10 is
reported for byte predictions and for all selected jobs separately.
Keep the normal checks for every job regardless of its rank.

The within-source controls preserve the source each of ETA,
boosted and mixed selects on the given view. They replace only the
ranking of the two jobs on that source with direct for visual and
byte ETA-only for measured transfers. Never compare scores across
sources for this second step. Do not treat the masked scores as
probabilities. Source offers count groups with at least one useful
job on that source. Both sources may have offers in a single group.

```sh
python -m unittest scripts.sprint24.test_competition
python -m scripts.sprint24.competition "$root" --seed 2462
```

## Unexpected capacity changes

On separate loopback development waves, change the shared service
rate once between 200 and 900 ms after the first packet reservation.
Move from 1.5 to 0.6 times nominal capacity or vice versa. Split
service straddling the boundary. Retain sender stalls, corruption,
sample schedules and final byte verification. Neither the regime
nor the change time is visible to any policy. These are distinct
waves. Compare policies within each regime on paired readings.
They cannot estimate the causal effect of reversing a particular
transfer's link. Keep other compute idle during collection.

```sh
set -e
root=.scratch
mkdir -p "$root/drop" "$root/recover"
python -m unittest scripts.sprint24.test_{shock,cadence,refresh,shared_link}
for i in $(seq 0 23)
do
  for regime in drop recover
  do
    start=160000
    if [ "$regime" = recover ]; then start=170000; fi
    offset=$((start+256*i))
    dest="$root/$regime/$offset"
    if [ -s "$dest.jsonl" ]; then continue; fi
    python -u -m scripts.sprint24.shock "$regime" --offset "$offset" > "$dest.part"
    test "$(wc -l < "$dest.part")" -eq 32
    mv "$dest.part" "$dest.jsonl"
  done
done
seed=2463
for regime in drop recover
do
  python -m scripts.sprint24.shock "$regime" --score "$root"
  python -m scripts.sprint24.competition "$root" --seed "$seed" --cohort "$regime"
  seed=$((seed+1))
done
```

## Fit a smaller model around a robust speed estimate

Compare four equally sized models. At 32 trees each with learning
rate 0.18, the total nominal shrinkage is close to the incumbent's
57 trees at 0.1. Use identical masked web jobs, ordering, tree limits
and export checks. Hold out all development groups. Compare 16 base
features, two 18-feature variants and all 29 direct features.
Also export the first 14 trees of the unchanged direct control
as pilot for independent replication and transfer checks.

Both 18-feature models add speed and remaining milliseconds. Use
the upper median of the slopes between visible readings. One uses
every pair. The other pairs the first half with the last half in
order, skipping the middle point when odd. This uses at most four
slopes instead of 28. Subtract elapsed time since the last visible
reading. A missing or nonpositive speed gets an ETA sentinel of −1.
Measure Linux Python runtime independently. Test delayed starts,
irrelevant status signals, coarse meters and historical transfers
separately from the primary score.

```sh
set -e
root=.scratch
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_{secant,budget,shadow}
for i in 253 254 255
do
  dest="$root/secant/$i"
  python -m scripts.sprint24.secant "$root" "$dest" --train-seed "$i" --first "$((2465+(i-253)*10))"
  python -S -m scripts.sprint24.secant "$root" "$dest" --time
done
```

## Status from another job

Keep the [sparse speed estimate](#fit-a-smaller-model-around-a-robust-speed-estimate)
and the same 32-tree recipe. Compare ordinary training with three
changes to the warning and retry history. Blind zeros both cues on
every training example. Drop zeros them for half. Foreign replaces
them on the same half with the history of a different training job.
Randomly pair all 128,000 examples without replacement. Align the
two final observations, then take the latest donor reading at or
before each recipient timestamp. Default to false and zero before
the donor starts. Keep labels, timings, meter noise, job order and
all other inputs identical across arms.

Train only on web jobs. The rankers never learn which inputs were
altered. All are scored on the original inputs first. No change
reaches real warnings, failure checks, cancellation or dispatch.
Keep the existing stress views, including unrelated status aligned
by sample index. For a second diagnostic, generate 2,000 groups
per held-out profile and fit seed. Within each pair of four-job
groups, broadcast the other group's most active warning history to
all four jobs. Count warnings in the last eight readings, breaking
ties by latest retry count and then original order. This mimics
a generic banner appearing beside multiple watches. Re-evaluate
the same jobs. Resample entire pairs and require identical blind
scores. The altered views do not count toward primary recall.

With the [portable controls](#portable-scheduler-and-distillation)
and [historical downloads](#transfer-supervision-diagnostic) available,
run from the repository root. Isolate each timing pass.

```sh
set -e
root=.scratch
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_{status,secant,budget}
for i in 257 258 259
do
  dest="$root/status/$i"
  python -m scripts.sprint24.status "$root" "$dest" --train-seed "$i" --first "$((2498+(i-257)*10))"
  python -S -m scripts.sprint24.status "$root" "$dest" --time
  python -m scripts.sprint24.status_shift "$root" "$dest" --seed "$((2528+i-257))"
done
```

## Lost acknowledgement after a receipt

The [pinned ActTempo desktop data](#why-separate-actions-from-verification)
record status and task grades separately. Across all Skydive records
on build 1002610, 24 of 141 finishes scored zero and two of 17
timeouts scored 100. The [driver drains an outstanding command](https://github.com/lexmount/acttempo/blob/2db1083a357251220cecc3c8b3815a5d3d5e2fe4/scripts/desktop/remote.py#L1222-L1245)
and [grades the guest later](https://github.com/lexmount/acttempo/blob/2db1083a357251220cecc3c8b3815a5d3d5e2fe4/scripts/desktop/remote.py#L1514-L1539).
These are third-party macOS records with different clocks. No
comparison with Jump Master or causal inference about commands
after the deadline is possible.

```sh
python -S - path/to/mac-desktop.json <<'PY'
import collections, hashlib, json, pathlib, sys
raw = pathlib.Path(sys.argv[1]).read_bytes()
assert hashlib.sha256(raw).hexdigest() == "af9f4cd9e02fe61f16b403bd25b1539bd447129b6e70f7c773ac3eb98b697373"
rows = json.loads(raw)["runs"]["skydive"].values()
current = [r for r in rows if r["profile"]["version"] == "1002610"]
print(collections.Counter((r["status"], r["score"]) for r in current))
for grade in (0, 100):
    repeats = [[a[2] == b[2] for a, b in zip(r["actions"], r["actions"][1:])
                if a[1].startswith("click ") and a[1] == b[1]]
               for r in current if r["score"] == grade]
    print(grade, len(repeats), sum(map(bool, repeats)), sum(map(len, repeats)), sum(map(sum, repeats)))
PY
```

The last four counts are runs, runs with consecutive identical
click commands, adjacent matching pairs and pairs with the same
post-command JPEG digest. The [driver waits before capture](https://github.com/lexmount/acttempo/blob/2db1083a357251220cecc3c8b3815a5d3d5e2fe4/scripts/desktop/remote.py#L1133-L1147).
These are neither command issue times nor evidence of duplicate
effects. Repeated clicks can be intentional.

Extend the [recorder probe](#correction-between-approval-checks-and-acknowledgement)
with `--lost`. Hold the in-memory send after recording a receipt.
Introduce the cue, release the send, and use a zero-duration reply
deadline on this test session's command requests. After the task
ends and pending requests clear, deliver a positive acknowledgement
for the original command ID. Require one receipt, no reported success
and an explicit uncertain outcome for every uncancelled task.
This simulates ordering, without measuring a production timeout.
It does not test an actual client or a later model's retry decision.

```sh
set -e
for ref in ec8af07 cac0f18bc7cb3a3ae64f73e16d952664ef2820e6 c78760b5d6721b38e1fb6e1ebdd8952ce0773d9b
do
  tmp=$(mktemp -d)
  git archive "$ref" src tests/test_live_stop_any_model.py | tar -x -C "$tmp"
  HOME="$tmp" PYTHONPATH="$tmp/src:$tmp/tests" .venv/bin/python -m scripts.sprint24.post_probe --lost
  HOME="$tmp" PYTHONPATH="$tmp/src:$tmp/tests" .venv/bin/python -m scripts.sprint24.post_probe
done
```

## Late subscriptions and failure coverage

Use the [status controls](#status-from-another-job), portable models
and historical downloads above. Retain the status study's stdout as
`$root/status/$i.jsonl` for each training seed 257–259. The audit
reconstructs its late-start totals and stops on any disagreement.
It tags the job selected by each model **after** scoring. Only credit
a verified hit and check that credits sum back to the paired score.

Two studies use the same 128,000 web jobs per fit, 18 observed
features, 32 trees, 15 leaves per tree and learning rate .18.
The first crosses status dropout with resetting half the clocks to
the first of the last eight observations. A fifth arm drops status
at the same rate and shortens half the histories to a uniform
one to eight readings, resetting the retained clock on those jobs.

The second study makes the two sources of missing data independent.
Keep both status and clock augmentation as a control. For the mixed
arm also thin half the histories to a geometric number of readings
(continue with probability .75, capped at eight). Compare equal
weights, 1.5 training weight for useful failures, and 1.5 only for
useful failures with fewer than eight observations. All other
weights are one. The resulting scores are for ranking only.
Evaluation always uses unchanged weights and one slot per four jobs.

The additional diagnostic instead cuts by elapsed time. Draw a
lookback of 80–640 ms per job, retain at most eight readings and
reset the first delivered timestamp to zero. Repeat on the same
jobs with warning and retry cues from the other group in each
matched pair. Neither stress contributes to the primary result.
Each fit uses three fresh seeds for these views, beginning at
2561 for the clock study and 2600 for the second study.

```sh
set -e
root=.scratch
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_{late,partial}
for i in 257 258 259
do
  python -m scripts.sprint24.late_audit "$root" --train-seed "$i"
done
for i in 260 261 262 263 264 265
do
  if [ "$i" -lt 263 ]; then study=late; first=$((2531+(i-260)*10))
  else study=partial; first=$((2570+(i-263)*10))
  fi
  dest="$root/$study/$i"
  mkdir -p "$dest"
  python -m "scripts.sprint24.$study" "$root" "$dest" --train-seed "$i" --first "$first" > "$dest.jsonl"
  python -S -m "scripts.sprint24.$study" "$root" "$dest" --time > "$dest.time"
  python -m scripts.sprint24.late_audit "$root" --train-seed "$i" > "$dest.audit"
done
```

Sum hits and opportunities within each study and view across the
three disjoint seed blocks. Take the median across the three isolated
timing passes. Historical transfer rows are identical across fits.
Never count them three times.

## Charge the final read against preparation time

Run this separate sensitivity check only on complete, verified
[transfer batches](#replace-the-last-periodic-observation). Load
the existing byte table from training seed 247. Fix expiry at
500 ms after the **start** of the final four-file read. Decide
using periodic readings alone, always refresh, or refresh only if
the highest periodic score is below .5. A refresh substitutes the
last reading as before. Scores cannot grant permission or suppress
an alert.

Let `d` be the rounded milliseconds to independent verification
from read end and `r` the measured duration of the final read.
All arms require `d + r <= 500`. Periodic has `d + r` milliseconds
to prepare. Refresh has `d - extra`, where extra models delivery
delay of 0, 25, 50 or 100 ms after sampling. Require strictly more
than 100 ms of remaining lead. Report raw hits on the same eligible
waves, failed hits, number of group reads, counts within half a
millisecond of either boundary and paired hit differences from
2,000 wave bootstrap draws. This diagnostic leaves all primary
scoring untouched.

The final sample blocks the verification event loop. Actual transport
completion can precede its verification. This replay fixes the observed
verification timestamp across arms, including the arm skipping the
read. It cannot recover earlier completions or measure time saved in
a live deployment.

```sh
python -m unittest scripts.sprint24.test_lead
python -m scripts.sprint24.lead .scratch refresh
# With both additional capacity cohorts complete
python -m scripts.sprint24.lead .scratch drop
python -m scripts.sprint24.lead .scratch recover
```

## Learn the value of the last observation

The ranker may have to choose between using a periodic reading now
and requesting one last reading. Train a small regression tree on the
paired difference in useful preparations from those two decisions.
The observation policy sees only the four previous histories and a
configured delivery delay. It gets the leading ETA candidate's speed
estimate expressed as remaining time, progress, sample span, number
of observed meter values, busy and warning/retry flags, the ETA gap,
maximum progress and number of flagged watches. The gate cannot
inspect a new reading, read duration, job identity or outcome.
A missing history requires the new read. One slot is spent either way.
All mandatory checks continue independently.

Fit a tree with at most 16 leaves and minimum leaf fraction .02.
Each training group contributes both choices at 0, 25, 50 and 100 ms
of simulated lag. The same verified future supplies the two labels.
Waiting needs a strictly positive predicted gain. Constrain that
gain to be nonincreasing in the lag. Offline evaluation computes
both hypothetical rankings for paired analysis. Any actual savings
in collection or CPU time need a live experiment.

**Synthetic comparison.** Freeze the portable boosted model. Use
the last eight samples for the original arm and omit the final
sample from that window for the previous arm. The original decision
cut stays fixed. Shuffle 32,000 masked web histories into groups of
four for fitting. Evaluate ten fresh development seeds per fit with
the original mix of seven apps and media. For primary recall use
exactly the original labels. For the separate 50 ms sensitivity
test only, require more than 100 ms of lead *after* the simulated
delay, still expiring at the initial cut plus 500 ms. A choice
using existing readings pays no delivery cost.

**Confirmation experiment.** The full model uses all 8,000 training
groups. Fit a control on half, keeping each group's four lag variants
together. For the confirmed policy, use this same half-size fit and
count held training disagreements in its leaves separately at each
lag. Skip only when the point estimate favors skipping or ties and
a one-sided binomial sign test supports skipping at .05. Carry skips
forward to higher costs. This is a training heuristic across multiple
leaves, with no simultaneous error guarantee. The decision at zero
lag only consults that lag. Output triples count useful hits, their
failed subset and requested final group reads.

```sh
set -e
root=.scratch
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_{acquire,confirm,lead}
for i in 266 267 268
do
  python -m scripts.sprint24.acquire "$root" --train-seed "$i" --first "$((2609+(i-266)*10))"
done
for i in 269 270 271
do
  python -m scripts.sprint24.confirm "$root" --train-seed "$i" --first "$((2639+(i-269)*10))"
done
```

**Measured transfers.** Fit the same first tree recipe separately
on the 730 [refresh waves](#replace-the-last-periodic-observation)
with four pending jobs. Use the existing byte table fit 247. The new
reading replaces the most recent one as in the original transfer
study. Evaluate on the [capacity cohorts](#unexpected-capacity-changes)
using the [charged deadline](#charge-the-final-read-against-preparation-time).
Run `python -m scripts.sprint24.acquire .scratch` after collection.
The two rows of each delta interval give its lower and upper endpoints,
with columns for useful and failed hits. Resample whole transfer waves
or pairs of simulated groups 2,000 times. Never pool repeated views.

## Verify during delivery

Use two new isolated loopback cohorts. Each wave keeps eight Chromium
downloads and the shared link's stalls, packet service and corruptions.
Freeze the first four pending jobs in planned order. Run the four
final file measurements on a separate thread, then either deliver
immediately or add a 50 ms wait. All activity remains local. The
Playwright loop continues verifying the complete files throughout.
Record one clock for sampling, delivery and all eight verified outcomes,
relative to the decision cut. Take the terminal mask at delivery.
Reconstruct membership and check the mask on replay. No record of
transport completion or physical display time is available.

Compare immediate periodic choice, waiting for the old readings plus
the terminal mask, and waiting for refreshed readings with the same
mask. The learned policy uses the historical transfer gate above.
Compare fresh with masked to isolate the value of new measurements.
Masked versus immediate periodic combines waiting and notification
effects. The two cohorts contain different transfers, so compare
choices only within each cohort. Reject a delivery interval shorter
than the configured wait by more than one microsecond. Never refill
the group from a fifth job. An empty remaining group earns zero. A useful job must verify
strictly more than 100 ms after the decision and within 500 ms of the
original cut, using unrounded clocks. These are replayed choices on
a real delayed observation stream. Model computation and actual Windows
dispatch are outside this diagnostic.

```sh
set -e
root=.scratch
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_{arrival,cadence,acquire}
for i in $(seq 0 23)
do
  for cohort in arrival0 arrival50
  do
    first=180000
    if [ "$cohort" = arrival50 ]; then first=190000; fi
    offset=$((first+256*i))
    mkdir -p "$root/$cohort"
    out="$root/$cohort/$offset"
    if [ -s "$out.jsonl" ]; then continue; fi
    python -u -m scripts.sprint24.arrival "$cohort" --offset "$offset" > "$out.part"
    test "$(wc -l < "$out.part")" -eq 32
    mv "$out.part" "$out.jsonl"
  done
done
for cohort in arrival0 arrival50
do
  python -m scripts.sprint24.arrival "$cohort" --score "$root"
done
```

## Screens after an input in third-party Skydive runs

Use the pinned [ActTempo desktop results](https://github.com/lexmount/acttempo-site/blob/382df0aac477a8034944b4cdcee4f6cedb93aea2/results/mac-desktop.json)
and the `current` records from [the grade audit](#lost-acknowledgement-after-a-receipt).
Append the following inside its Python block.

```python
import statistics

pairs = [
    (r["id"], r["score"], a[2] != b[2], round(1000 * (b[0] - a[0])))
    for r in current
    for a, b in zip(r["actions"], r["actions"][1:])
    if a[1] != "screen" and b[1] == "screen"
]
print(len({p[0] for p in pairs}), collections.Counter((s, changed) for _, s, changed, _ in pairs))
print(statistics.median(p[3] for p in pairs))
print(collections.Counter(r["profile"]["code"]["remote.py"] for r in current))
```

Match the file digests against the six versions of
[`scripts/desktop/remote.py`](https://github.com/lexmount/acttempo/blob/3730d9a6f72c5b343ce23d6e2f907260b4119706/scripts/desktop/remote.py#L1082-L1126)
in lexmount/acttempo at these commits.

```text
070f1e5b487506cc5b0b196eb6db625d70003dfa
464e9538dd0b942253a3c1ee9542dfa22b4705a5
7c2ca81a6454f1e495de8b075c8861c20d77728b
7a0116b9f8d703abc70de9fa48638a52839b00d2
d996d2a307e53262afd4e7b03e7dc8220989a435
3730d9a6f72c5b343ce23d6e2f907260b4119706
```

All six wait 800 ms after a non-screen command before requesting
the image. The log timestamp follows capture. An explicit screen
request skips that wait. Frame gaps also include agent and driver
work, and these are self-selected follow-ups. A different JPEG can
reflect an unrelated redraw. Neither the hash nor the time gap
identifies the outcome or cost of any particular operation.

## Repairing an interrupted prediction

Use a fresh board for a single hypothetical choice. The trusted host owns
four watches, binds the sensor and keeps a one-use ticket with each future.
On a cue, invalidate the affected ranks and tickets before considering
replies. An explicit resolution can retire a watch or permit a new
request. Stop, takeover and disconnect close the whole board. No result
can be published during an unresolved hold. The host must serialize
these calls and announce **every** invalidation, including changed inputs
and clock-dependent features. No rank can establish fresh evidence.
Independent verification continues under the original identity.

This experiment assumes three unchanged inputs at the same decision
cut. Replace a uniform fourth input, drawn initially from the paired
group at the same position. Deliver its retiring reply before the hold,
during it, after resubmission or after the new reply. Reuse only job-local
scores. Recompute the winning sensor from shortest ETA, then choose the
highest score on that sensor, breaking ties by position. Assert equality
with a full rebuild. The board emits one inert index and closes. This
says nothing about work already dispatched or the time to detect a cue.

The specialist uses the [byte ETA table](#learn-which-meter-estimates-to-trust)
and direct visual scorer. Repair substitutes the 32-tree
[weighted visual scorer](#late-subscriptions-and-failure-coverage).
The primary study uses only visual jobs. Unbound borrows the retiring
job's warning and retry stream for the replacement visual watch, aligned
at the last reading. Quarantine clears those fields. Both are separate
diagnostic rankings. A ticket cannot detect bad attribution inside
a current producer. The mixed studies reuse measured histories with a
[second sensor](#compare-a-download-specialist-against-visual-watches)
and [capacity changes](#unexpected-capacity-changes). Resample blocks of
two primary or four mixed decisions to keep the paired donors together.

Run with the same artifact root as the linked studies and
[portable controls](#portable-scheduler-and-distillation).
Use first seeds 2669 and 2699 for the pilot, 2702 and 2732 for replication.

```sh
set -e
root=.scratch
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_{board,handoff,interrupt,retirement}
cohorts=(refresh drop recover)
for i in 0 1 2
do
  fit=$((263+i))
  python -m scripts.sprint24.handoff "$root" --fit "$fit" --seed "$((2702+10*i))"
  python -m scripts.sprint24.handoff "$root" --fit "$fit" --seed "$((2732+i))" --cohort "${cohorts[$i]}"
  python -m scripts.sprint24.repair_time "$root" --fit "$fit"
  for n in 0 1 2 3
  do
    python -m scripts.sprint24.repair_time "$root" --fit "$fit" --changed "$(((n+fit)%4))"
  done
done
```

Time only while other compute is idle. On 1,050 portable groups discard
50 warmups. Alternate which path runs first in blocks of 16. Reactive
scores the four current observations directly. Advance builds the board,
repair handles the correction and combined sums both costs per group.
Observation delivery, callback construction and verification are outside
these clocks. The default rotates through the four reply orders.
With `--changed`, all replies have arrived before a simultaneous change
to a rotating subset of watches. Compare with the same final groups.
Report medians across fits. Never count timing repeats as new labels.

### Silence before an interruption

In the [published ActTempo records](#independent-interruption-evidence),
select cut-ins with a prior Blue click but none in the 1,500 ms before
onset. Keep the original grades. The [grader](https://github.com/lexmount/acttempo/blob/2db1083a357251220cecc3c8b3815a5d3d5e2fe4/acttempo/interruption.py#L81-L101)
uses recent activity. This small diagnostic asks if older activity can
recur. Use the same two hash-checked files.

```sh
python -S - .scratch/public <<'PY'
import json
from pathlib import Path
import sys
from scripts.sprint24.acttempo import FILES, audit
for name in FILES:
    path = Path(sys.argv[1]) / name
    audit(path)
    data = json.loads(path.read_bytes())
    quiet = later = past_end = 0
    for key, outcome in data["outcomes"].items():
        if outcome["kind"] != "barge_in":
            continue
        row = data["runs"]["skydive"][key]["result"]
        blue = [t - row["onset"] for t, c in row["events"] if c == "Blue"]
        prior = [t for t in blue if t < 0]
        if not prior or max(prior) >= -1500:
            continue
        after = [t for t in blue if 0 <= t <= row["duration"] + 6000]
        quiet += 1
        later += bool(after)
        past_end += any(t > row["duration"] for t in after)
        print(key, max(prior), row["duration"], after)
    print(name, quiet, later, past_end)
PY
```

A Blue reappeared in 1/3 Cekura and 5/8 Full-Duplex-Bench cases,
including 1 and 3 cases past nominal clip end. On
`user_interruption-56` the last Blue before onset was at −5,650 ms and
the next at +5,059 ms. A quiet interval alone is poor evidence of
retirement. These third-party observations cannot identify pending
commands, user intent, cancellation receipt or a cause.

## Reserve enough trees to refresh every watch

After preparing the [portable and transfer inputs](#matched-tree-cost),
refit the weighted model and three smaller candidates. Each seed shares
128,000 synthetic web histories with missing or stale readings, shortened
histories, uncertain starts and masked status as in the
[partial study](#late-subscriptions-and-failure-coverage). All use 15
leaves maximum per tree and shrinkage .18. Useful failures receive 1.5
times the ordinary training weight before any attenuation.

* Weighted uses 32 trees. Reserve uses the first 28. Two complete passes
  over four jobs now cost 224 tree visits, within 228.
* Margin uses 28 trees trained with a multiplier of .5 at either timing
  boundary rising linearly to 1 at 50 ms distance. Apply this to ready
  and failed jobs on both sides of each boundary.
* Lead applies that multiplier only to ready and failed jobs with
  strictly more than 100 and less than 150 ms lead. This tests whether
  preparing for slightly delayed delivery helps.

No group, scoring rule or label changes. Keep these scores advisory.
Replay the same 60,000 groups for late start, foreign status and coarse
meter stress, then check the earlier stable, variable and replicated
transfer sets separately. Serial timings after fitting use the same
groups for each fit. The burst check compares reserving enough trees for
all four replacements with a reactive pass on the same 28-tree model.

```sh
set -e
root=.scratch
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest scripts.sprint24.test_renewal
for i in 272 273 274
do
  d="$root/renewal/$i"
  mkdir -p "$d"
  python -m scripts.sprint24.renewal "$root" "$d" --train-seed "$i" --first "$((2735+10*(i-272)))" >"$d.jsonl"
done
for i in 272 273 274
do
  python -S -m scripts.sprint24.renewal "$root" "$root/renewal/$i" --time
  for k in 1 4
  do
    python -m scripts.sprint24.repair_time "$root" --fit "$i" --changed "$k"
  done
done
```
