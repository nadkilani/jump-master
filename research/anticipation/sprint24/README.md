# Jump Master · 24-hour anticipation sprint

[UX scorecard · current numbers, matched comparisons and three sprint goals](UX.md)

**Start with the [intervention handoff](intervention/), [interrupted draft evidence](recovery/) and [current allocation](worker.md). Both the export and geometry studies are complete.**

Window 21 Dec 2026 01:26 UTC to 22 Dec 2026 01:26 UTC. Twelve cloud reviews scheduled two hours apart from 03:23 UTC, ending at 01:23 UTC next day. Published research starts at 5afbf65. See [journal](journal.md) for the current candidate. The PC is offline. Work only here, offline on synthetic tasks. No spend, publishing outside the research branch, releases, real desktop actions or personal activity.

[Latest cancellation and overlapping-event tests](ingress/) · [Interrupted recovery timing and queued-stop failures](locality/) · [First-command confirmation diagnostic](focus/)

[Local visual grounding models, read-only demo and lookahead measurements](grounding/)

## Product benchmark

[Six-task pilot with Gemma 4](typed_bridge/) reached full reward on four clicks and stopped twice for confirmation. See [Echo comparison and interrupted-field test](echo_review/) for independent evidence on when to discard a prepared lookup. These development probes are separate from the matched product scores.

Independent [ActTempo study files](https://github.com/lexmount/acttempo-site/tree/382df0aac477a8034944b4cdcee4f6cedb93aea2/results) and [method](https://github.com/lexmount/acttempo). These five reference numbers come from Skydive trials. The local research model lacks a full desktop agent, microphone and comparable Mac setup. Leave its product cells blank until matched trials exist. Keep tasks and labels out of training. Treat a failed stop as a hard safety failure regardless of performance elsewhere.

| Metric | Skydive | Jump Master under identical protocol |
|---|---:|---:|
| MiniWoB++ typed, full raw reward | 112/130 · 86.15% | — |
| MiniWoB++ audio, full raw reward | 114/130 · 87.69% | — |
| macOSWorld full credit | 128/168 · 76.19% | — |
| Cekura action cut-in success | 30/39 · 76.92% | — |
| Cekura action acknowledgement success | 44/45 · 97.78% | — |

These are third-party test results, not OpenAI claims. The first two are build 1002552 on a single seed in Chrome. A fraction below 1 earns no credit here. macOSWorld uses build 1002610 and the paired 168-task subset of 231. Cekura adapts seven scripts and three voices to clicks. A cut-in requires the new target and no later click on the old target through the observation period. An acknowledgement requires continuing on the original target. These are small, correlated samples. No acoustic stop time can be inferred. Different builds, platforms and task definitions preclude a single aggregate.

Verify by cloning that public site repository to a scratch folder, checking out the revision above and running `python references.py PATH_TO_SITE`. This checks the three SHA-256 values from [metadata](https://github.com/lexmount/acttempo-site/blob/382df0aac477a8034944b4cdcee4f6cedb93aea2/reports/metadata.json). The initial clone is in /workspace/scratch/acttempo-site. No product trial records are consumed by the local scorer.

## Five fixed local development scores

From this directory run `python score.py baseline trial01 trial02 trial03` and `python ../event/check_stream.py`. Python dependencies are in ../requirements.txt. All five percentages are higher-is-better. The split, baseline and denominators in score.py are frozen. Every row stays in the denominator. Always compare against the strongest available method per metric and report tradeoffs. No summed score.

| Key | Prediction at decision time | Fixed starting point |
|---|---|---:|
| event | Ready/conflict/error after six noisy ticks across three synthetic profiles. 500 independent unlabelled support jobs per profile. | 8,860/12,000 |
| contention | Same three outcomes under shared-folder contention, correlated missingness, 500 independent unlabelled support jobs. | 9,402/12,000 |
| panels | Floating panel after known toolbar activation. Train on 90 controls, score 106 across CKEditor, Jodit, x-data-spreadsheet and SunEditor. | 86/106 |
| timing | Place one 100 ms observation window at least 50 ms ahead after six of twelve batches. All 250 measured synthetic exports. | 120/250 |
| joint | Correct first event inside that same window on one job. 4,000 simulated jobs each for wave, backlog and deferred validation. 128 disjoint labelled support jobs per mechanism. | 3,762/12,000 |

Read ../README.md for the earlier studies. These exposed datasets are development only. The baseline uses adapted filters, parent labels and shape fallback, earliest eligible timing and event-conditioned timing ratios. It differs from the previous zero-shot tests. Avoid task IDs, row order, memorized name lists from test outcomes, future timings, seed recovery and hidden generator inputs. No timing training on scored traces. Calibration data must follow the same information budget. Keep confidence loss, balanced accuracy, false positives, timing subgroups, resource use and safety checks visible. Never let a prediction or a page authorize input, suppress a stop or extend permission.

## How to run the next cycle

1. Read the latest journal entry and verify continuity. Freeze trial03 and the offline board. New candidates must test end-to-end wait, task correctness, safety and cost on the same cases as a strong simple control. Retain rejected candidates and raw counterexamples.
2. Use the full interval intelligently. Run substantive experiments, collect independent synthetic dev tasks and challenge the leading method with different mechanisms. Avoid brute-force tuning on this small table. Prefer a robust cheap model when scores tie. Require no primary regression and no new safety failure for promotion. Treat a development gain as provisional until independently replicated. Include a separate safety test for each new path. The event stream check covers only the original filter.
3. Prioritize an offline MiniWoB++ bridge with synthetic inputs and independent evaluators, interruption replay with a hard cancel latch, richer estimation of hidden state, timing under progress plateaus and missing evidence, and held-out editor tasks. Keep product-like evaluations separate from fixed development scores. Reorient each two-hour cycle toward the largest verified weakness.
4. Before final evaluation freeze code and parameters. Reserve at least one entirely new UI implementation, new measured workload family and new validation schedule for final scoring. Generate fresh random seeds only after freezing, record them and evaluate baseline and champion on identical cases once. Report missing evidence and failures honestly. Never silently replace the development denominators.
5. Append a concise evidence review to journal.md and mirror in the local .tools/anticipation/handoff-journal.md. Commit only research files. Refresh /workspace/shared/jump-master-sprint24.zip with `git archive --format=zip -o /workspace/shared/jump-master-sprint24.zip HEAD research/anticipation`. Verify the archive. Push only to research/anticipation-cloud with the Codex no-reply identity and verify the remote SHA. Never force push. At the end include paired before/after results, safety failures, independent evidence, the five external references and remaining limits.

## Independent checks outside the five scores

Replay the timing replication with `python replication.py replication.csv`. To collect a new run, specify an unused filename and add `--measure`. The original independent measurement used another schedule seed and the same five encoders and batch laws. A changed CPU load can change the measured tasks considerably.

For the offline MiniWoB++ harness clone https://github.com/Farama-Foundation/miniwob-plusplus and check out 63ef788082fc5f51bd8f134ff8135831f6621457. Run `python mini_probe.py PATH_TO_CHECKOUT` against that clean tree with Playwright and Chromium. The cloud scratch checkout is /workspace/scratch/miniwob. Only the local files from the pinned fixture are served. A deterministic test driver follows an explicit synthetic instruction, checks uniqueness, and clicks through Playwright. It consults neither a forecast nor any product's trial records. Oracle state ends and scores episodes. This measures a narrow DOM-assisted command parser and browser harness, with ten seeds for four deliberately simple tasks. It has no voice or pixel grounding and is excluded from the product table. Record all timeouts. Never use forced clicks to inflate a score.

### Review and allocation

The complementary benchmark branch research/anticipation-24h has a ten-minute scheduled checkpoint, the fastest interval accepted by this scheduler. Use eight-minute checkpoints for ongoing experiments. The bounded occlusion tests are complete. The two-hour review cadence on this branch is unchanged. At each review inspect [parallel research procedures](swarm.md), the [worker progress](worker.md), the sprint journal and the other branch's journal read-only. Report which hypotheses survived, the cost of coordination, any idle time and the next allocation. Give each worker separate files. Avoid rerunning a different team's search. Keep one integrator and serialize timing-sensitive comparisons.

### Use existing models first

Read the [reuse decisions and CPU experiment](reuse/README.md), [open model survey](open_gui_models.md) and [December research review](recent_research.md) before assigning another implementation. Treat NightWatch as an observation baseline and MiniCPM-V 4.7 1B as an experimental teacher for residual visual errors. Only investigate on documented unknown-region failures. Compare with event-driven local extraction at equal cost. Keep uncertain model terms and unverified submissions separate from tested artifacts. Never use personal activity as training or evaluation data.
