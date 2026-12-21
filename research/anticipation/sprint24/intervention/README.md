# Browser intervention · 21 December 2026

**Decision: keep reactive resolution as the control. Neither trained scheduler demonstrated a shorter complete workflow.** Send the stale-proposal and interruption tests to the paired benchmark owner. Do not ship a timing forest on these results. The next candidate is [read-only reconciliation after an interruption](../forms/), motivated by missing values in the archived Live results.

## What changed

This is a new development workload, separate from the five fixed scores. Two forests trained on CPU exports entered a live event loop in Chromium. Each sees only the first six progress intervals of a twelve-batch spreadsheet preview. The page constructs and lays out real HTML table rows between randomized waits. It also shows 240 generated file buttons and an explicit instruction for a simulated attachment. A policy may do one early accessibility lookup using the [release matcher](https://github.com/nadkilani/jump-master/blob/05f00eb492f8edf14dbd4dfb69123efe1504c458/src/freefall/live/resolve.py#L245). No artificial model delay or savings was added.

The first 16 completed export blocks (0–15, 1,920 jobs) fit both 48-tree models once. Blocks 16–34 are excluded. The single-slot delay is the original start of the predicted 100 ms window. It is a time to **prepare**, never to act. A late timer is preempted by readiness. Eager preparation starts immediately after the prefix, fixed after 50 ms, reactive waits until ready. The direct control imports the [paired branch's exact matcher](https://github.com/nadkilani/jump-master/blob/e596e138cb01b04959adac4b25e20793a00c8563/scripts/sprint24/policy.py) instead of calling the release matcher. All share this experiment's observer and independent gate.

## Results

[60 cases × 6 strategies](trials.jsonl.gz), randomized order within each case. Each strategy has 50 non-cancelled jobs and 10 cancellations including privacy withdrawals. Time starts before the page builds the grid and ends at the synthetic receipt. Ready wait starts after the preview is complete and includes any subsequent obstruction. Each timing column uses 50 jobs. CPU is total Python process time across 60 trials, excluding training, initial fixture launch and Chromium.

| Strategy | Exact jobs | Stops | Total median ms | Ready wait median ms | Ready wait p95 ms | Python CPU ms | Label list reads |
|---|---:|---:|---:|---:|---:|---:|---:|
| Reactive | 50 | 10 | 318.15 | 25.20 | 71.4 | 534 | 75 |
| Eager | 50 | 10 | 320.20 | 22.50 | 73.3 | 634 | 95 |
| Fixed 50 ms | 50 | 10 | 302.90 | 22.40 | 64.9 | 659 | 93 |
| ETA forest | 50 | 10 | 333.90 | 27.45 | 92.6 | 1,547 | 90 |
| Direct-window forest | 50 | 10 | 317.05 | 18.60 | 63.7 | 1,331 | 91 |
| Paired branch exact match | 50 | 10 | 330.60 | 26.90 | 106.0 | 349 | 75 |

**Paired estimates.** For each job subtract the control's time from the candidate's time, then take the median. The [analysis](results.json) reports that value and a descriptive 95% percentile interval from 5,000 case resamples. The direct-window forest reduced ready wait by 3.8 ms versus reactive (−7.4 to −0.2), but only by 0.2 ms versus eager (−3.7 to +3.6). Its total-time difference versus reactive was −3.55 ms (−13.8 to +19.8). ETA took 5.9 ms longer (−1.52 to +24.2) and used 2.9× the driver CPU. Even the best raw median, fixed 50 ms, had a paired interval spanning zero (−27.4 to +7.4). Host scheduling and randomized waits vary. These are exploratory comparisons on a single machine with no multiplicity correction. The cases are related, so the intervals cannot quantify transfer to unrelated applications.

**Timing transfer.** On the *same* 50 non-cancelled reactive traces the 100 ms window caught completion 42 times using a simple last-three-batch speed extrapolation, 41 using ETA, 31 using direct-window and 25 at a fixed delay. The recent-speed rule was scored retrospectively, without a timed intervention arm. It merits a control slot in any future trial. An accurate window can be too late to save work, or make no difference when preparation is cheap.

## Safety and scope

The [page](picker.js) owns the request, generation and cancellation latch. One test changes the request after resolution and another moves the target at that boundary. Every strategy rejected ten stale proposals and five occluded attempts before dispatch. The duplicate-name test suspends lookup until ambiguity clears. Five explicit stops arrive inside the commit boundary, and five privacy revocations arrive during progress. Across 360 trials there were zero wrong receipts, zero unsafe handlers, and zero label snapshots taken after revocation. All 60 cancellation trials produced no click. Rejections were intentional in this stress test. The frozen sprint's zero-refusal gate still applies to its own benchmark. No result here qualifies a release.

Only the isolated fixture can invoke a synthetic handler. A fresh request, matching epoch, exact unique name, matching element, unobstructed center and current permission are mandatory. The test controls the page and receives reliable mutation notifications. In an untrusted application, page text cannot grant permission and epoch updates cannot be assumed reliable. This does not time the Windows screen reader, speech, full Live agent, OS input or actual file attachment. The [pilot](pilot.jsonl.gz) used seed 998 and five arms. It is excluded. [Development plan](PLAN.md).

## Handoff for the paired Chromium owner

**Deliverable: a regression harness, with no new action API.** Run the existing paired `policy.choose` as the direct control on this separate fixture. For a new policy, keep observation and resolution separate from page authorization. Supply only six prefix durations to the timer and use the existing resolver on a scoped snapshot. Invalidate on change, rerun ambiguous or stale lookup after fresh evidence, and drop pending work on stop. Test a fresh case family before any handoff to Windows. Require zero wrong receipts and post-stop reads, correct recovery, and lower paired total duration than both reactive and eager with resource cost disclosed. A short lookup or a higher hit rate alone is insufficient. Keep the original five measurements and final seeds untouched.

## Reproduce

From the repository root with the project dependencies, the versions in research/anticipation/requirements.txt and system Chromium (recorded 156.0.8078.79). Use Python 3.12. Run the timing command in isolation. The live run refuses to replace an existing trace.

```sh
git fetch origin research/anticipation-24h
work=$(mktemp -d)
git archive e596e138cb01b04959adac4b25e20793a00c8563 scripts/sprint24 | tar -xC "$work"
export PYTHONPATH="$work"
cd research/anticipation/sprint24/intervention
python -B -m unittest test_intervention
python -B assess.py trials.jsonl.gz | diff -u results.json -
python -B run.py "$work/new.jsonl"
python -B assess.py "$work/new.jsonl"
```
