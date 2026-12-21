# Jump Master Live tool benchmark · 21 December 2026

**151 of 180 jobs met the 500 ms deadline with the released Live tools and an explicit list refresh.** Both arms completed all 180 jobs correctly and preserved the expected two-action prefix in each of 20 cancellations. No rejected proposals or unsafe clicks occurred in the refreshed replay. These are component timings on synthetic data. They do not time a person speaking to the Windows application.

| Measure | Live tools with refresh | Paired event control | Base target |
|---|---:|---:|---:|
| Exact job within 500 ms | 151/180 (83.89%) | 161/180 (89.44%) | ≥95% |
| Reaction p95 | 18.5 ms | 11.6 ms | ≤10 ms |
| Five-step median | 419.45 ms | 396.45 ms | ≤400 ms |
| Revision within 40 ms and exact finish | 77/80 (96.25%) | 79/80 (98.75%) | 100% |
| Useful preparation recall | No corresponding release capability found | Separate boosted simulation 1,161/1,585 (73.25%) | ≥72% |

Both beat the deadline on 147 jobs. Only the event control did so on 14 and only Live on four. Both missed on 15. Each read the page 2,199 times. Python driver CPU time was 9.94 s for Live and 3.07 s for the event control, excluding Chromium. Live deadline success varied from 71/90 to 80/90 across blocks. Keep the [earlier sprint scores](../UX.md) as a separate snapshot. The event control itself finished 10 fewer jobs on time here than in that run, so attributing the whole difference to Live would overstate the cost.

**Next test.** Compare an incremental list refresh against full refresh on identical changes with deliberately reordered controls. Require a fresh, unique match and revalidate the live request before any use. Measure CPU cost, stale proposals, revoked requests and timeouts alongside timing.

## What was measured

[Raw trials](trials.json.gz) and [scores](results.json) cover two exposed development seeds, 1732 and 1733. Each has 90 five-step jobs including 40 revisions, plus ten separate stops. Both arms see the same generated jobs in alternating order on the same Linux cloud machine. Both use the [original event observer, fixture and scorer](https://github.com/nadkilani/jump-master/tree/e596e138cb01b04959adac4b25e20793a00c8563/scripts/sprint24). A background CPU timing study was paused for the browser evaluation. This is a shared host. Compare against the simultaneous control, since absolute latency changes with scheduling.

* The event control proposes a unique exact visible match directly.
* The Live arm uses the unmodified [v0.5.19 Python tree](https://github.com/nadkilani/jump-master/tree/05f00eb492f8edf14dbd4dfb69123efe1504c458/src/freefall) (Git tree 191713b75c7f8f7487cc9364e93d702e95b95ab7). A local Session uses the repository's fake provider. The adapter translates each explicit visible request to a new user turn, supplies synthetic accessibility button rectangles, refreshes the list on demand and calls LiveAgent.tool_find and tool_act. Coordinates from the result determine the proposed button. Only the disposable page can accept it, after an independent check of state, epoch, label and uniqueness.
* Time starts when choices enter the DOM and ends at the page's click handler. Workflow time includes imposed waiting. Correction time starts when the replacement appears. These numbers include Playwright and, on the Live side, a thread transition and the list refresh. They exclude setup, real perception, speech, policy inference, network, Windows input and display. The adapter supplies the requested name and rejects holds or ambiguous names. The browser handles cancellations. The revision score tests a new explicit instruction after a pause, so it cannot measure speech understanding or the app's end-to-end ability to stop.
* Each job is scored by its exact ordered receipts and terminal state. Timeout penalty is 3 seconds. Nearest-rank p95 pools 900 step observations per arm. Medians use all 180 jobs. The separate [fifth measure](../slots_now/) uses the same two seed numbers in an independent scheduling simulation. Release 0.5.19 has no matching four-job selector. No combined product grade is warranted.

### Adverse result retained

The [first 25-trial checkpoint](stale.log.txt) omitted list refresh before the tool request. The Live arm had 14 incorrect trials and 288 rejected proposals including retries. Zero wrong clicks reached the page. The run was discontinued after that checkpoint. Only its aggregate was retained. With `--stale`, the AX query can see new controls while [Resolver.find](https://github.com/nadkilani/jump-master/blob/05f00eb492f8edf14dbd4dfb69123efe1504c458/src/freefall/live/resolve.py#L1193-L1219) can still match a previous list. A common word such as “Preview” can suffice for a partial match. The adapter lacked normal frame updates. This is evidence for testing stale observations, insufficient to infer a Windows defect rate. The main run starts over from the first case with `refresh_list(force=True)`. No runtime code or safeguards changed. Never rely on a prediction as permission.

### What real model calls cost

[Archived Gemini Live trials](https://github.com/nadkilani/jump-master/tree/4dca7df40bc95acd8d237815e9009f5b18838481/benchmarks/live-gemini/round20) used code shipped in 0.5.17 on simulated screens. We [recomputed these statistics](archive.json) from the final JSONL files without making any new service requests.

| Task | Sample | Median | p95 | Within 100 ms |
|---|---:|---:|---:|---:|
| Wait for a named status, click a known control | 10 clicks | 21 ms | 23 ms | 10/10 |
| React to an unexpected button, including sequences | 60 clicks | 403 ms | 1,497 ms | 0/60 |
| Five successive unknown buttons, sum of reaction times | 10 jobs | 2,323.5 ms | 4,596 ms | 0/10 |

All ten sequences finished correctly. None fit 500 ms, even with the programmed waiting removed. These scenarios have different requests and screens. The difference motivates testing precomputation, without establishing a causal speedup. Short tasks passed 294/300, longer ones 46/50 and interrupted forms 7/10. The median first action at or after the final speech end was 690 ms for 279 trials. We excluded 21 without a subsequent action and ignored negative timestamps from earlier turns. This definition differs from the published 680 ms.

### External coverage

The [independent product comparison](../UX.md#product-reality-and-outside-comparisons) still has zero matching Jump Master runs. We checked the HTML hashes for all 130 MiniWoB++ fixtures and the identical 168 macOSWorld IDs in both published arms. A comparable trial needs a full agent making new decisions, the audio stimuli for spoken tests and a resettable macOS guest for desktop tasks. [Interruption diagnostics](../interrupt/) exercise the release repeat and cancellation guards under scripted calls. They cannot grade spoken cut-ins or acknowledgements.

## Reproduce

From the repository root, use the project Python dependencies, Playwright 1.62.0 and Chromium at /usr/bin/chromium. The recording used Python 3.12.14 and Chromium 156.0.8078.79. The original research and model logs live on separate branches. Verify the commits before running their code.

```sh
git fetch origin research/anticipation-24h bench/live
test "$(git rev-parse HEAD:src/freefall)" = 191713b75c7f8f7487cc9364e93d702e95b95ab7 || exit 1
work=$(mktemp -d)
git archive e596e138cb01b04959adac4b25e20793a00c8563 scripts/sprint24 | tar -xC "$work"
export PYTHONPATH="$PWD/src:$work"
cd research/anticipation/sprint24/live_now
python -B -m unittest test_replay
python -B score.py trials.json.gz | diff -u results.json -
python -B archive.py | diff -u archive.json -
python -B replay.py "$work/new.json.gz"
python -B score.py "$work/new.json.gz"
```

For the optional task inventory check, run `python -B fixtures.py PATH_TO_ACTTEMPO_SITE PATH_TO_MINIWOB` with [ActTempo](https://github.com/lexmount/acttempo-site/tree/382df0aac477a8034944b4cdcee4f6cedb93aea2) and [MiniWoB++](https://github.com/Farama-Foundation/miniwob-plusplus/tree/63ef788082fc5f51bd8f134ff8135831f6621457). The SHA-256 digest of the sorted desktop IDs joined by line feeds is `560d16a75260244d2280308bb09f0e75db82b5db409f730d00efc5a5b1bf2906`.
