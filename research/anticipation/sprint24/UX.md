# Jump Master · 24-hour UX scorecard

**[Four-seed check](ablation/) · 03:28 UTC.** The shared event path completed 330/360 jobs within 500 ms. On two new development seeds boosted preparation beat ETA by 17.23 percentage points on a separate scheduling simulation. There is no browser speedup attributable to that simulation. [Typed bridge](typed_bridge/) verified every reference and gave three full-reward outcomes on the narrow local click path, with 127 prompts deferred. No live-model score. The five original regression measures stay frozen.

**[Browser stress test](intervention/) · 03:12 UTC.** Neither timing forest demonstrated a shorter complete workflow. The [interrupted form test](forms/) found 28/28 exact drafts with either full replay or targeted repair, versus 20/28 with retry alone. The [occlusion check](occlusion/) recovered both prior MiniWoB++ probe failures. These are separate development tests. All five original scores, sprint targets and product comparison cells remain unchanged.

**[New paired baseline using released 0.5.19 tools](live_now/) · 03:02 UTC.** With an explicit list refresh on synthetic inputs, 151/180 jobs finished within 500 ms, reaction p95 was 18.5 ms, workflow median was 419.45 ms and 77/80 revisions met 40 ms. All jobs finished correctly and all 20 stops held. [Preparation recall](slots_now/) is measurable only in simulation at 1,161/1,585. No end-to-end Windows score is available. See the [interruption probe](interrupt/) for limits of the scripted audio controls. The initial goals and earlier prototype evidence below remain unchanged.

**Decision at 02:44 UTC, 21 December 2026.** Keep the event-driven observer with boosted preparation. It finished 171/180 five-step jobs correctly within half a second, compared with 97/180 for polling. Suppressing empty updates saved 960 reads but cost five on-time completions. Prioritize reliable completion and useful preparation over shaving another millisecond from a simple click.

These are the five measures of the [existing sprint protocol](https://github.com/nadkilani/jump-master/blob/e596e138cb01b04959adac4b25e20793a00c8563/scripts/sprint24/README.md). They describe a synthetic Chromium research prototype. The installed Windows app has no comparable end-to-end results for these five tests. The cloud model [diagnostics](journal.md) stay separate. The goals below are engineering targets chosen now, before final testing.

## How to tell whether the sprint worked

| What the user experiences | Current prototype | Base | Stretch | Stretch stretch |
|---|---:|---:|---:|---:|
| Correct five-step finish within 500 ms ↑ | 95.00% | ≥95% | ≥97% | ≥98% |
| Slow-end reaction to a new choice, p95 ↓ | 6.6–9.1 ms | ≤10 ms | ≤7 ms | ≤5 ms |
| Typical time for all five steps, median ↓ | 380.3–398.2 ms | ≤400 ms | ≤385 ms | ≤370 ms |
| Corrected request followed within 40 ms and job finished correctly ↑ | 100% | 100% | 100% | 100% |
| Useful preparation opportunities caught ↑ | 73.25% | ≥72% | ≥75% | ≥80% |

**The safety gate overrides all five.** No mistaken or refused proposals, incorrect receipts, lost cancellations, extra actions after stop, scope violations or missing failure evidence. No permission changes. All 20 cancellation trials per policy preserved the expected prefix. This development evidence does not establish universal safety. The correction measure is already at its ceiling, so keep it there and stress it with independent late corrections, distractions and stop races. Do not lower its target to buy speed.

**Base** means reproducing current performance under unseen inputs. **Stretch** means meeting all five middle thresholds together. **Stretch stretch** approaches the fixture's timing limit and catches four in five useful verification opportunities. Require one frozen configuration meeting every threshold, use unrounded scores, and report failures. Do not select the best seed or mix the best rows of different policies.

## Matched comparisons

[Recorded development data](https://github.com/nadkilani/jump-master/blob/e596e138cb01b04959adac4b25e20793a00c8563/scripts/sprint24/JOURNAL.md#21-december-0208-utc--empty-state-coalescing), seeds 1732 and 1733. Each policy faced 180 complete jobs, including 80 corrections, plus 20 cancellations. Times are the two run-level values shown as a range. They are neither confidence intervals nor averages of percentiles. Rates pool the counts.

| Method | On time | Reaction p95 | Workflow median | Correction | Useful preparation |
|---|---:|---:|---:|---:|---:|
| Poll every 50 ms, choose by ETA | 97/180 | 54.3–54.6 ms | 496.65–499.3 ms | 54/80 | 856/1,585 |
| Event wake, boosted selection | 171/180 | 6.6–9.1 ms | 380.3–398.2 ms | 80/80 | 1,161/1,585 |
| Suppress empty updates, boosted selection | 166/180 | 7.9–10.4 ms | 381.7–402.4 ms | 80/80 | 1,161/1,585 |

The first four measures come from one browser test. Reaction starts at insertion of choices into the page and ends at the correct synthetic click handler. It excludes physical display, speech, network and Windows input. Workflow time includes the five imposed app delays and any correction pause. Deadline success requires the exact sequence of receipts. Correction timing starts when the replacement choice appears. The repeated score of 100% means 80/80, not proof of 100% reliability.

The fifth measure comes from a separate scheduling simulation. A single verifier can prepare for one of four pending jobs. A hit means that job finishes or fails more than 100 and at most 500 ms later. Of 4,000 groups, only 1,585 offered any such opportunity. The model caught 1,161, or 29.03% of **all** groups. It spent 2,839 slots without a hit. This measures potential to reduce waiting, not a demonstrated reduction in task time. A later, larger run gave the incumbent 11,465/16,044 (71.46%) and an experimental alternative 11,775/16,044 (73.39%). Keep 72% as a replication hurdle. Do not swap in the challenger without testing its cost and transfer.

**Why not 100% on-time completion?** The [generator](https://github.com/nadkilani/jump-master/blob/e596e138cb01b04959adac4b25e20793a00c8563/scripts/sprint24/bench.py) imposes five delays of 25–110 ms plus a 25–80 ms correction pause on revised jobs. Summing only these requested delays for development seeds 4000–4999, 90 noncancelled jobs per seed, gives a 360 ms median and 98.76% at or under 500 ms. This is a simulation of zero processing cost. For seeds 1732 and 1733 that ceiling is 177/180. Report the equivalent limit for final seeds without changing the deadlines.

## Product reality and outside comparisons

The [Jump Master Live report](https://github.com/nadkilani/jump-master/blob/13159a7f0f3a4d2d9b0bdc71a60b3e6c83151cad/docs/benchmarks.md) tested a real Gemini service on simulated screens with code shipped in 0.5.17. It measured 294/300 correct short requests, 680 ms median speech end to first action, 400 ms median reaction for 60 unnamed button clicks and 46/50 exact longer tasks. Only 7/10 interrupted forms passed. That last result is the clearest reason to prioritize recovery. The release on inspected main is 0.5.19. No refresh of those product numbers or Windows voice-to-click run was performed here.

Neither Skydive nor Freefall published results on this exact fixture. As context, the [ActTempo artifacts](https://github.com/lexmount/acttempo-site/tree/382df0aac477a8034944b4cdcee4f6cedb93aea2/results) allow a separate comparison. Listed counts use the same tasks within each column. Freefall and Skydive have different execution environments. Never compare these percentages to our synthetic 500 ms test.

| Agent | Typed MiniWoB++ | Spoken MiniWoB++ | macOSWorld full credit | Follow spoken cut-in | Continue after acknowledgement |
|---|---:|---:|---:|---:|---:|
| Skydive | 112/130 | 114/130 | 128/168 | 30/39 | 44/45 |
| Freefall | 88/130 | 76/130 | 22/168 | 22/39 | 35/45 |
| Jump Master | Unmeasured | Unmeasured | Unmeasured | Unmeasured | Unmeasured |

## Updating the scorecard

Run `python ux_score.py` for development counts and `python ux_score.py PATH_TO_ACTTEMPO_SITE` for the two product references at the pinned revision. The latter validates the study file hashes. The [primary sprint](https://github.com/nadkilani/jump-master/pull/342) owns the raw trials. At each review link the latest evidence and report the sample, policy, scores, safety and any cost regressions. Keep this starting snapshot fixed.

**Final status — pending.** Freeze the policy before the three new 100-trial blocks. Use the primary sprint's final seeds once and reuse its evidence. Pool 270 jobs, 1,350 step latencies, 120 corrected jobs and 30 separate stops per policy. On-time targets correspond to at least 257, 262 and 265 exact jobs respectively. Provide matched uncertainty and reads alongside the thresholds. The optional helper accepts three `--block SEED BROWSER_JSON SLOTS_JSON` arguments and `--policy event --key boosted_hits`. Each scheduler file is the corresponding 2,000-group score object with an added integer seed. Confirm the pairing, permissions and raw evidence separately. The helper cannot certify an actual system's safety.
