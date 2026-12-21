# Five measures for the 24-hour anticipation sprint

Standalone research on #341. Begin with [the journal](JOURNAL.md).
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
