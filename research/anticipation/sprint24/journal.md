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
