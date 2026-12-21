# Between reviews

A single-process CPU experiment started during the launch review. Keep the two-hour cadence for research decisions. Check for a live timing_worker.py and recent output before doing anything else. Use the shell commands below in this directory on the same Linux cloud computer.

```sh
pgrep -af '^python -u timing_worker.py'
tail /workspace/scratch/jump-timing.log
python timing_progress.py
```

Detached jobs have been killed between checkpoints. Prefer running `python -u timing_worker.py` in an active command session alongside other work, and verify new checkpoints during the review. If the process stopped before 2026-12-22 01:20 UTC and more measurements are useful, resume with

```sh
nohup python -u timing_worker.py >>/workspace/scratch/jump-timing.log 2>&1 </dev/null &
```

The lock prevents duplicates. The cloud machine can suspend or recycle independently of this task. Never infer uptime from the schedule. Report completed blocks. Each block commits atomically to runs/continuous. If progress stops unexpectedly inspect logs, diagnose and resume. If additional data no longer changes the decision, retire the experiment and redirect available capacity. Keep the existing review and end times. Avoid competing CPU-heavy runs during any final device latency measurements.

Each block collects 120 timed real CPU jobs on generated content in random order. Five encoders, eight workload patterns, three speed targets. The first block is cold start. All subsequent blocks train using up to 24 **previous** blocks. No scored task's outcome is available during fitting. Models predict one 100 ms window using six prefix durations. Compare a forest trained on hits directly against log ETA regression, immediate eligible window, recent speed and the prior trend. Labels and task IDs never enter the features. The saved hit indices enable paired analysis by subgroup. Results are new development evidence. Never combine them with the fixed five scores or the final held-out tasks. These are repeated workload laws and the resulting scores share training history. Do not treat jobs as independent app replications. At each review preserve a small aggregate snapshot and journal the strongest counterexample. The bounded worker stops starting jobs at 01:20 UTC or 1,600 blocks, whichever comes first.

### Keeping results on GitHub

Use `python checkpoint.py --save` before committing each review. This adds only completed blocks in a new compressed batch under measurements. Commit the batches with the research and push to research/anticipation-cloud. A fresh checkout can run `python checkpoint.py --restore` **before** restarting a stopped worker to restore completed blocks without replacing existing data. Run `python checkpoint.py --verify` for a full deterministic replay of the recorded hit indices. Plain `python checkpoint.py` summarizes published blocks, excluding the first 120 warm-up jobs from model comparisons.
