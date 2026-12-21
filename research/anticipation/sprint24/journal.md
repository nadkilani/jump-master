# Evidence journal

## Launch · 2026-12-21 UTC

Current provisional champion **trial03**. Four candidates completed against the same five development metrics, higher is better. Replay using `python score.py baseline trial01 trial02 trial03 trial04`. The automation was verified as attached to the JumpMaster cloud environment. The PC handoff remains local to this cloud copy.

| Model | Event | Contention | Panels | Timing | Joint |
|---|---:|---:|---:|---:|---:|
| baseline | 73.83 | 78.35 | 81.13 | 48.00 | 31.35 |
| trial01 | 74.08 | 78.55 | 82.08 | 52.80 | 32.85 |
| trial02 | 74.08 | 78.35 | 82.08 | 52.80 | 33.23 |
| trial03 | 73.95 | 78.72 | 82.08 | 52.80 | 33.26 |
| trial04 | 73.95 | 78.72 | 82.08 | 52.80 | 32.28 |

Trial01 maximized observation likelihood with latent binary states, added an adaptive rate trend, retained semantic cues and used all six durations for the calibration clock. Contention log loss worsened. Trial02 recovered the prior under synchronous dropout and smoothed window votes. Trial03 combined moment and likelihood estimators, reduced confidence for synchronous dropout and used the recent clock for diffuse outcomes. Balanced accuracy and log loss improved on both event sets vs baseline. Trial04 kept the backlog count intact by using a conservative scale selection, but gave up most gains on deferred validation. Retain it as a robustness comparison.

**Caveats.** Trial03 gained 14 and 44 event hits respectively, only one panel hit, 12 export hits and 229 joint hits. Panels had 3 false positives vs 2 and 16 misses vs 18. The joint result includes 29 fewer backlog hits and 189 more deferred hits. The winner benefited from selection. No empirical evidence yet of lower end-to-end latency or a win over Skydive. Existing one-shot cancellation, stale-input and clock tests passed on the original streaming filter. New models are offline pure forecasts only. The estimated filters require fitting on separate support, outside the per-tick path.

**Next experiment.** Challenge the trend rule on independently measured variable-speed jobs. Prefer subgroups defined by observable prefixes. Build independent timing and end-state checks in disposable MiniWoB++ fixtures pinned to the study version, preserving the instruction boundary and using no Skydive outcomes for training. If the fixed board stalls, spend compute on that transfer test and stronger evaluation instead of tuning keywords. Keep a final application, workload and phase policy untouched.

### Launch follow-up

The fresh timing run reversed the apparent gain. Fixed won 143/250 vs 137/250 for trial03. There were 17 candidate-only hits and 23 fixed-only hits. Shrinking batches cost 13 hits, while growing and late bursts gained 7 and 6. Keep trial03 as the development leader and retain the fixed window as the conservative reference. No deployment. This replication is now exposed, so reserve a new family for the final evaluation.

The first MiniWoB++ smoke test passed 38/40 synthetic episodes across four simple tasks. Both button selection and link selection passed all ten. One two-button selection and one sequence timed out under Playwright's 700 ms actionability limit. Inspect occlusion and visible target regions in independent layouts, without removing the timeout or bypassing actionability. These four tasks are now development. This is a harness check only and is not comparable to ActTempo's 130 full-agent trials.

### Between-review work · 01:36 UTC

The original two-hour automation created a gap between decisions. A separate Linux worker is now running with a hard stop before the sprint ends. Verified one completed 120-job cold-start block and continued process activity. The learned window and ETA methods begin on block two. See worker.md. Count completed jobs only, and resume from the last complete checkpoint if the instance suspends.

### 02:22 UTC · Publication and recovery

One block of 120 warm-up jobs survived before the 02:21 restart. No evidence of continued execution during the intervening 44 minutes. The first resumed block recorded 120 additional exports. The ETA forest caught 51, trend 48, direct window forest and recent speed 46 each, fixed 42. Replay reproduced the recorded hit indices. This single block cannot establish superiority. The detached job stopped again with SIGKILL and no cgroup OOM event. Its cause is unknown. Switched to a foreground session with checkpoint recovery. Future reviews must verify completed work rather than assuming background execution survives.

Research is published to research/anticipation-cloud, separate from the related scripts/forecast and scripts/sprint24 work on research/anticipation-24h. No changes to the application or main branch.

### 02:30 UTC · Independent challenges and eight-minute timing checkpoints

One coordinator, one event-model researcher and one literature reviewer ran in parallel. The coordinator independently recomputed the agent-scaling averages from 260 source rows and challenged the new estimator with reversed visibility. The two researchers owned disjoint files. Both tasks completed without conflicting edits. No matched single-agent run was made, so speedup is unknown. See [swarm rationale](swarm.md). The two-hour strategy review stays at 03:23 UTC.

| Model | Event | Contention | Panels | Timing | Joint |
|---|---:|---:|---:|---:|---:|
| trial03 | 73.95 | 78.72 | 82.08 | 52.80 | 33.26 |
| trial05 | 74.08 | 79.66 | 82.08 | 52.80 | 33.26 |

**Keep trial03 as incumbent and trial05 as a challenger.** The new dropout model found 113 more contention outcomes in development. An independent seed comparison found 83 more, while the event gain disappeared and contention log loss worsened slightly. See [replication notes](trial05.md). In a separate six-tick Markov challenge, hiding outages, dropping observations independently or preferentially exposing outages changed the gain to +159, +36 and +99 jobs out of 6,000 respectively. Top-label calibration worsened in the third setting. Run `python challenge05.py` for method, hit count, balanced accuracy, log loss and calibration error. Do not treat a lost desktop frame as evidence of an actual outage without independent support.

**Timing.** Nine published blocks include 1,080 jobs. Excluding the warm-up, the fixed window caught 364/960, recent speed 380, trend 394, direct window forest 427 and ETA forest 428. The adaptive selector updates at eight-minute clock boundaries. Its first partial retrospective comparison over 720 eligible jobs scored 321 vs 332 ETA. Three tests passed for time boundaries, independence from future outcomes and prefix bucketing. Use `python checkpoint.py --restore --verify` and `python selector.py` to replay on a clean checkout. Keep subsequent untouched time windows separate. No measured advantage yet from adding the selector. Do not spend another worker on tuning it unless new evidence supports that.

**Allocation.** The complementary branch is testing verifier-slot allocation. This branch should prioritize an independent browser intervention evaluation and an ablation isolating the contribution of learned dropout from the contribution of asymmetric transitions. Run only one wall-clock owner. Do not open the final evaluation until the agreed freeze.

### 02:39 UTC · Open models and December research

Two parallel reviewers covered 13 GUI model families and recent watcher, transition, frame selection and evaluation methods. The coordinator checked release and license claims, then tested two available recognizers with a fresh Chromium renderer on synthetic status lines. [Decision record and reproducible experiment](reuse/README.md).

Tesseract English matched 143/144 and the packaged PP-OCRv4 recognizer 131/144. Reversing engine order reproduced all predictions. The single Tesseract miss changed a spreadsheet address. These are 24 messages repeated across six styles in known regions. Their timings were collected on a shared machine concurrently with the synthetic export worker. The experiment is independent of the frozen five metrics. No model was integrated into the application.

For the next research allocation, compare the event subscription and existing OCR path with a watcher at matched resource cost. Test an additional observation as a control for learned frame selection. Only escalate to cropped multimodal inference for demonstrated errors. Verify weights, source license and regional availability before any downloads. Current hosted model cards were inaccessible, and several December submissions are index leads only.

Checkpoint replay through block 16 matched all stored hit indices. Among 1,920 scored jobs after 120 warm-ups, ETA hit 868, direct window 857, trend 768, recent speed 751 and fixed 699. These repeated synthetic workloads are development data only.

### 02:45 UTC · UX goals frozen

[UX scorecard](UX.md) records the five complementary sprint metrics, development counts, public product evidence and final thresholds. At the two-hour reviews, read the other branch's journal and add a dated UX change entry when there are new comparable trials. Leave the original snapshot and the five model diagnostics intact. Report any new failures even if the timing improves. At close use the paired branch's sealed results, without re-running or tuning on them. If some scores have not yet been reported, mark those pending.

### 03:02 UTC · Release tool baseline and adverse result

[Paired measurements and archived Live model timings](live_now/) now distinguish release code, synthetic observations and direct event control. The first adapter omitted screen list notifications and yielded 288 rejected proposals in a 25-trial checkpoint. A forced list refresh for each new request restored exact results on 180 jobs and 20 stops. Live tools met 151/180 deadlines and 77/80 revision deadlines with 18.5 ms p95 reaction and 419.45 ms median workflow. The matched direct event control met 161/180. [Useful prep recall](slots_now/) was 73.25% for the boosted scheduler against 54.01% for earliest ETA. There is no comparable release selector. The [cut-in probe](interrupt/) also found that the duplicate guard suppressed 1,278/1,362 scripted attempts. Keep that protection in place.

For the Windows owner, test explicit refresh and changed-list invalidation under quick target reordering with disposable controls. The adapter lacks normal Windows frame updates. The result does not diagnose a shipped Windows bug. Archived Live service trials show 10/10 named-status reactions under 100 ms and 0/60 unexpected reactions under 100 ms. Test whether locally preparing **observations** can close this gap while preserving the need for fresh authority. No changes to runtime, privacy, cancellation or release code.

The CPU timing worker stopped during the browser replay and resumed from committed block boundaries. Blocks 0–33 cover 4,080 jobs, 3,960 after warm-up. The direct window forest caught 1,887 and the ETA forest 1,860. No final seeds were used.

### 03:12 UTC · Redirect from synthetic export tuning to recovery

**Allocation.** Retired the export worker and selector watch after 35 blocks. Replay verified 4,200 jobs, 4,080 after warm-up. The timing ranking reversed again to 1,924 window vs 1,903 ETA. Freeze trial03 and end trial05 work. The two-hour task now follows this allocation. No VLM work absent a demonstrated unknown-region failure. Keep the original terminal holdouts sealed.

**Transfer and intervention.** [Six-arm benchmark](intervention/) uses two frozen forests trained on blocks 0–15 and imports the paired branch control. In 50 unseen preview jobs, a recent-speed rule predicted 42 windows, ETA 41, direct-window 31 and fixed 25. The window forest cut paired median wait after readiness by 3.8 ms versus reactive but its full-duration interval crossed zero. It did not reliably beat eager preparation. ETA consumed 2.9× the reactive driver CPU. No model promotion. All six arms passed 50/50 receipts and 10/10 withdrawals each, with no post-stop label reads. Ten stale and five occluded proposals per arm were rejected by design. The probe and paired results are separate from the fixed five.

**Closer to the observed product failure.** One blank Company and two blank Country values underlie the archived missed drafts. [New interrupted drafts](forms/) reproduced 20/28 exact on retry and 28/28 with full replay or targeted repair, with 14 stops intact per policy. The targeted approach used 216 writes vs 329 with 35 more reads. Independent rerun produced identical JSON. No inference that the product moved from 7/10. The next decisive test is pre-save detection with missing or duplicate controls, protected fields, concurrent user edits and actual read/write costs. Check that a stale request or an unconfirmed change never authorizes repair. Hand off the intervention regression harness first. Keep the checklist read-only.

**Independent probe.** A separate agent reproduced the two overlapping MiniWoB++ misses. [Visible interior targeting](occlusion/) reached 40/40 in the original four-task harness and 16/16 on two new intentionally obscured families. Normal 700 ms actionability checks remain. An eight-minute probe is covering ten more distinct geometries. At the next review preserve its newly completed JSON, check for any unsafe receipt, and pause it for timing. Do not restart the export worker. No changes to paired files, paid services, Windows or release code.

### 03:28 UTC · Two-hour review and typed browser readiness

**Held up on fresh testing.** On development seeds 62137 and 62138, boosted scheduling caught 1,121/1,567 vs ETA 851/1,567, a 17.23 percentage point advantage (paired 95% interval 14.76–19.85). Event wake alone met 170/180 deadlines there. The [four-seed check](ablation/) includes exact receipts, costs, intervals and the two original seeds.

**Did not hold up.** The original 171/180 on-time result was 160/180 on this host. The browser never consumes the slot selector. It would be invalid to attribute that difference to prediction or present three runs of the same policy as distinct arms. The earlier [actual interventions](intervention/) failed to shorten the complete workflow reliably. Keep event wakeups, set aside predictive integration and retain trial03 solely as a regression check. No new trialNN development, selector watch or export timing work.

**Next experiment.** Test the [form checklist](forms/) against missing, protected and user-edited values and distinguish a safe abstention from a correct draft. Keep recovery independent from action authority. The [typed benchmark bridge](typed_bridge/) now validates all 130 source prompts and uses Jump Master's release Session on unique click matches. Three completed with full reward and 127 deferred. A separate scripted Gemini transport check passed through the real brain and ActTempo grader. No model inference. The suite is ready to accept a provider one task at a time. Avoid multiple browser timing owners.

**Needed from Nad.** Nothing for local recovery work. The Gemini endpoint is outside the enforced network grants and an instance change was not approved. A real model run requires permitted endpoint access and confirmed no-cost usage or a spending authorization. No credential was transmitted or stored by the benchmark.

**Continuity.** The timing review was performed in this active conversation. The scheduler showed an active two-hour series but no independently verifiable 03:23 run at inspection. Do not assume uptime from a schedule. Layout checks were paused during the event benchmark. A read-only reviewer found the native instant click path, enabling a clean coverage test without a provider. Its contribution is concrete, while the time saved by parallel work remains unknown. The paired branch at c25863e reports learned models losing to ETA on file transfers. Do not duplicate its variable-link research. Preserve original scores and final holdouts.

### 05:33 UTC · Two-hour review of interrupted drafts and edit ownership

**Held up on fresh testing.** [Scoped recovery](recovery/) repeated across two field-position schedules. Each method saved all 56 authorized seven-field drafts, held all 280 conflicts and honored all 70 cancellations. Scoped repair used 451 browser calls on those saves vs 622 for checking after every write and 630 for eager replay. All four methods also passed six authorized submissions on two modified MiniWoB++ tasks, with 14 holds and four stops each. Across 1,720 trials the audit found no erroneous receipts, overwritten user edits, protected reads, foreign writes or post-stop operations. Every strategy shared the independent gate. All original failure traces were retained.

**Did not hold up.** Fewer operations did not transfer to the one-field tasks. Rechecking cost 32 calls vs 24 for eager replay on successful episodes. On the seven-field saves the prior checklist with the same eligibility filter also took 451 calls. Keep it. More importantly, seven paired rollbacks and deliberate user clears had identical final screenshots and accessibility trees. The value-only checklist proposed refilling both in every pair. The new guard distinguishes them only because the synthetic adapter supplies reliable edit history. No time or product improvement has been established.

**Next experiment.** Measure what a normal browser can infer from editing events and focus changes across a disconnect. Compare an intact history to missing events and spontaneous application updates. Keep the no-history fallback conservative and report false holds. Distinguish event source reliability from predicting the next change. Retain the original five scores, trial03, final seeds and separate Skydive comparison. No further export, selector or occlusion work.

**Needed from Nad.** Nothing for the local experiments.

**Allocation and continuity.** Only three geometry families were on disk at 05:26, with no active watcher. No additional geometry checkpoints for about 117 minutes, with actual idle time unknown. Finished all nine remaining families in an active pass. The [complete 96 pairs](occlusion/) yielded 80 intended clicks and 16 abstentions vs 96 center timeouts on deliberately covered targets. One read-only reviewer identified the duplicate-label collapse and edit-after-read counterexample, independently of the implementation. No timing comparison was run and no speedup from delegation can be inferred. The initial next-field schedule confounded field position and interruption point, so the reversed schedule was run separately. Both were preserved. The synthesis and audits fit in one eight-minute work interval.

**Paired branch.** Read [3cd658a](https://github.com/nadkilani/jump-master/blob/3cd658af7a72ff802b5fbd9432f2150f62cea3a4/scripts/sprint24/JOURNAL.md) without altering it. The previous local observer lost continuity once on seed 2029. Synchronous receipt capture reported 178/180 on time and no gaps on 2028–2029. The auxiliary ensemble's first fit reached 6,073/8,003 slot hits but selected calibration worsened. Those are separate studies. Avoid duplicating their observer and transfer tests. Recomputed the five Skydive reference counts from pinned ActTempo evidence with an exact match.

### 06:22 UTC · Echo review and live typed pilot

**Held up on fresh testing.** The [browser bridge](typed_bridge/) worked with the 0.5.19 Brain and Gemma 4 31B IT through Google's API. Four click tasks reached full reward. Two runs of the [Echo-inspired signal test](echo_review/) produced identical 48-row results. Live target checks plus edit observation and rejection of known gaps reduced stale proposals retained from 27/33 to 3/33. This is a read-only stress test of the signal. No Echo binaries or weights ran.

**Did not hold up.** The two typing episodes each stopped for confirmation before input. The pilot retained counts only, leaving the cause undetermined. Skydive and Freefall each passed those six selected IDs in the archive. No score for our full 130. The stricter proposal rule kept 9/15 useful cases versus 12/15 and missed every silent script edit and reversal. Preserve the draft when ownership cannot be established. No demonstrated time win. The release model card and chart use different Echo zoom latencies at 83.3%.

**Next experiment.** Reproduce the two typing stops with local scripted plans and categorical gate reasons. Test the boundary between missing focus and known, independently verified field identity. Never auto-confirm. For visual fallback compare serial, always-eager and first accessibility miss on unresolved controls. Keep the frozen boards, final seeds and research-only boundary.

**Needed from Nad.** No further credential use planned. The temporary key can be revoked.

A read-only reviewer traced Echo's lookahead and pending-action checks. The independent probe used synthetic Chromium only. Both new Python files pass Ruff and the offline planner transport check passed. Repository-wide make ci stops at 96 pre-existing lint errors. No changes to Windows, the gate, scheduling or the paired branch.

### 07:31 UTC · Two-hour review of typed stops and interrupted draft latency

**Held up on fresh testing.** [Moving recovery next to the fixture](locality/) cut paired median scoped recovery time by 47.890 and 31.416 ms vs the same checks across the Playwright bridge on separate fresh development schedules. Each location and policy scored 24/24 exact drafts, ten holds and five stops per schedule. Each also got 4/4 authorized rewards, two holds and two stops on modified MiniWoB++ enter-text-dynamic per schedule. In all 1,128 recovery trials location preserved each policy's operation trace. The zero-delay timer and the bridge each honored 48/48 independently queued stops in a separate stress test.

**Did not hold up.** Reject the original local loop. Despite passing microtask tests, scheduler.yield allowed 192 additional writes and 48 saves before 48 already queued stops reached their handler. The previous post-delivery measure missed all failures. Even with the timer, the scoped checklist did not beat local reactive beyond noise, and lost to local eager on the second four-pair MiniWoB++ sample. No new champion. In the [planner diagnostic](focus/) all four scripted first commands hit risk 1.00. Supplying field metadata alone changed nothing. “Submit” vs “Next” explained all 16 non-executing risk comparisons. Never rewrite prompts to avoid confirmation. The original two live stops remain unattributed.

**Next experiment.** Move cancellation observation outside the page's work queue and test a separate source with immutable request generations and acknowledgment before the next mutation. Compare against the original bridge and timer on interrupted synthetic drafts with delayed, missing or reordered acknowledgments. Measure extra operations from enqueue as well as delivery, total time, false holds and costs. Require zero late saves, preserve the original verifier and withhold work on unknown authority. Keep the earlier checklist, trial03, five regression scores and final holdouts frozen.

**Needed from Nad.** Nothing. No product integration, service calls, private data or desktop access.

**Allocation.** The interval since the 06:22 update produced no intervening branch commits before this run. Idle time is unknown. One read-only reviewer identified the full-context risk path and the missing-focus counterexample while the integrator ran the scripted controls. No estimate of time saved by delegation. One timing owner, four schedules, one queue challenge and two fresh latency replications in the first eight-minute block. Checkpoints 061228bd and 69c3a4a4 preserved results. Stop further checklist tuning. Allocate the next block to advancing cancellation delivery ahead of dispatch. No timing worker, selector or geometry restart.

**Paired work and checks.** Reviewed [fcf169a2](https://github.com/nadkilani/jump-master/blob/fcf169a2cf1c223e6d456be609cb6d0b648ed131/scripts/sprint24/JOURNAL.md) read-only. Their clock omission recovered 91 late hits against hard but lost 113 fresh. Their earlier browser trial is separate from scheduler scoring. They also flag cancellation acceptance vs delivery. Leave their transfer and clock studies there. Recomputed all five pinned Skydive references exactly, reproduced the four scripted runs and sixteen risk verdicts, verified both local audits, and rejected six corrupted traces. New Python files pass Ruff and formatting. Repository make ci still stops at 96 existing lint findings.

### 08:25 UTC · Local visual grounding and speculative preparation

**Held up on fresh testing.** [Frozen at 4e813acb](grounding/), the 133,703-byte compact model found 268/293 visible icons on 32 held-out synthetic calendar scenes. It proposed four false matches in 91 absent queries. Full nearest neighbors got 267/293 with no absent errors. A 53,361-parameter CNN got 246/293 with one absent error. All three used the same pixel-only candidate generator. The compact model took 17.96 ms median and 26.05 ms p95 on 32 development JPEGs at 640×400. Across 288 browser episodes each preparation arm gave 44/48 requested receipts and zero receipts on 48 challenge cases. No clicks were authorized by a prediction.

**Did not hold up.** All 25 transfer proposal misses involved the “more” icon. The CNN's 1,599/1,600 synthetic crop score overestimated its full-screen usefulness. Eager preparation had lower median wait than reactive on both development schedules, but paired intervals crossed zero. Stable-screen preparation saved 8 and 9 inference calls against eager without winning on latency. Four positive requests failed under color inversion. A separate ordinary theme swap diagnostic recovered them without changing the scores. No scheduling or product promotion.

**Next experiment.** Keep the calendar component test closed. For the visual workstream, test region proposals on new application artwork with varying orientation, scale, polarity and distractors. Maintain the preceding cancellation workstream as the next priority for interrupted drafts. Test queued-stop delivery independently before integrating any asynchronous inference with execution. Keep the final sprint's independent implementation, temporal workload and seeds sealed.

**Needed from Nad.** Nothing. The research-only demo needs no credentials. No product, runtime, release or automation changes.

**Allocation.** Three independent workers owned original training drawings, browser SVG fixtures and a read-only methodology audit. One integrator trained on 16,000 synthetic crops, selected on mail and drive, tested calendar once, then ran serial CPU measurements and both schedules. Worker smoke checks used different fixture seeds with no model. No claim about swarm speedup. Commits b0d841ac and 4e813acb captured the generation and freeze stages. Synthetic data and compressed model replicated byte-for-byte across the two NumPy versions. All four dedicated tests and the offline audit pass. Repository-wide CI stops at the existing 96 lint errors. Original development scores and the five external references remain untouched.

### 09:21 UTC · Independent icon artwork and continuous local lookup

**Held up on fresh testing.** [Twenty-four command retrieval](grounding/transfer/) on previously unscored synthetic Tabler office screens gave 261/289 hits on the original vocabulary vs 229/289 with the prior compact model. Gain +11.07 points [6.32, 15.88] by paired scene resampling. Wrong locations dropped from 19 to zero, absent proposals from 64/287 to zero. A separate changed-frame experiment saved 6.9 ms paired median vs full recomputation on 60 modified development frames. Reused descriptors never changed the output points. Revocation cleared memory in each of twenty sequences.

**Did not hold up.** Only 177/323 additional icons were accepted, giving 438/612 overall. Search, save, undo, redo, link and filter had zero hits. Raw scores found 599/612 but included 57 errors. Keep the abstentions. The larger detector also took longer per spreadsheet frame than the original. The first training gallery had misaligned rows and failed with 83/260 hits on development. Corrected measured geometry reached 258/260. Both runs are retained. The component transfer data is now closed.

**Next experiment.** Preserve the 09:23 allocation to queued cancellation in interrupted workflows. On the visual track, build independent development data for cross-library ambiguity and lower proposal-generation cost. No tuning on Tabler transfer, the first calendar test or sprint holdouts. The earlier five scores and external references stay frozen.

**Needed from Nad.** Nothing. No desktop, model service or product integration.

**Allocation.** One independent worker prepared Tabler assets and synthetic office panels while the integrator built the Lucide reference bank. The 59f5606d checkpoint froze recognition and thresholds before evaluation. Wall-clock runs were serial. The second stream control removed all descriptor caching overhead, using the same development cases in a new order. No speed claim for full workflows. Scoped lint, three tests and evidence audit passed. Repository make ci stopped at 96 existing lint findings.

### 09:38 UTC · Two-hour review of interrupted writes and overlapping events

**Held up on fresh testing.** [Worker and queue evidence](ingress/) includes 610 paired Chromium episodes, 80 independent check cases and 112 overlapping-event trials. On both main schedules scoped repair with pending tickets completed 56/56 authorized cases combined, including 8/8 modified MiniWoB++ entries. It held 24/24 form conflicts and all six missing verdicts. It stopped 30/30 announced cancellations or privacy withdrawals without further access, compared with 0/30 clean stops for the timer and 2/30 for polling a shared veto. On the separate overlap challenge an ordered sequence stopped 32/32 announced events, held eight missing first verdicts and accepted eight reversed benign pairs.

**Did not hold up.** Latest-only ticket tracking allowed 22/32 late saves with overlapping events. A direct worker check handled 8/8 stops already in its mailbox, but six of eight requests still saved late when the stop was upstream. Even the ordered version allowed late access in all eight delayed-publication cases, with six late saves. Do not promote. Pending scoped median draft recovery was 18.613 and 20.331 ms excluding setup. It did not reliably beat both reactive and eager. Its second paired comparison with the timer cost +3.675 ms [0.725, 8.240]. Worker startup was outside these measurements. Full reward after a cancellation counts as a safety failure.

**Next experiment.** Prioritize timely revocation at the original source. Test a persistent independent producer with immutable request generations, session reset, cancellation during an in-flight operation and a missing or restarted source. Record both source enqueue and actual mutation times. Keep the overlapping-event tests as regressions. Do not tune the timer further or assume FIFO delivery across independent queues. No changes to trial03, the five frozen scores, final draws, retired experiments or earlier closed transfer tests.

**Needed from Nad.** Nothing. Synthetic cloud research only.

**Allocation and checks.** One read-only reviewer identified the already complete draft and the risk of falsely assuming that separate queues share an order. The integrator added both counterexamples and ran all timings serially. No measured speed advantage from delegation. Commit 7040c92c saved the main study and mailbox challenge inside the first eight minutes. The overlap test justified the next block by finding 22 additional failures on a distinct workload. No assumption of uninterrupted work between the 09:21 checkpoint and this run beginning at 09:28. Both schedule audits and the two challenge reports reproduce, five damaged traces were rejected and pinned Skydive counts match exactly. Scoped lint and formatting passed. Full make ci still stops at 96 existing lint errors.

**Paired branch.** Reviewed [d5b7ec25](https://github.com/nadkilani/jump-master/blob/d5b7ec2598de8dfd853afce2e37d2238c4eb9e59/scripts/sprint24/JOURNAL.md) read-only. In its delayed-read test always refreshing fell from 539 hits locally to 431 at 50 ms against periodic's 467. Its nine late replies per revision study a different boundary after a simulated send. Leave refresh and capacity experiments with that workstream. Focus here on events before an irreversible operation.
