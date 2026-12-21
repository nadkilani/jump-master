# Does prediction help the five-step event benchmark?

**Design check.** The [paired benchmark](https://github.com/nadkilani/jump-master/tree/c25863ef902b3e6d28d8084faca1ef2f916b0180/scripts/sprint24) has two separate experiments. Its browser loop calls `choose(snapshot)` after a MutationObserver wakes. The only fields are instruction, labels, epoch and stopped. It does not call the scheduler or use any of its outputs. The four-job slot experiment has progress observations, a 100–500 ms eligibility interval and no browser. Its results are calculated after the browser closes. Matching the numeric seeds does not align those unrelated tasks.

So there is one browser arm to run. Replicating it three times and attributing CPU and machine noise to distinct predictors would be misleading. We measured the common event path on 1732, 1733 and new development seeds 62137 and 62138. The disabled scheduler takes zero slots. Both the ETA and boosted choices run on exactly the same task prefixes in the separate experiment. The published sprint's final holdout seeds remain unopened.

## Evidence

The [shared event trace](event.jsonl.gz) has 360/360 correct completions, 330 within 500 ms (91.67%), 158/160 on-time corrections and 40/40 correct cancellations. No refusals or wrong clicks. Reaction p95 was 14.9 ms. All 400 trials cost 4,397 browser reads and 6,225.24 ms Python CPU (15.56 ms/trial). This excludes Chromium and the separate scheduler simulation.

| Development seed | On time | Workflow median | Reads | Python CPU | Opportunities | Off | ETA | Boosted |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1732 | 79/90 | 409.7 ms | 1,098 | 1,599.74 ms | 778 | 0 | 432 | 582 |
| 1733 | 81/90 | 400.6 ms | 1,099 | 1,552.81 ms | 807 | 0 | 424 | 579 |
| 62137 | 85/90 | 398.8 ms | 1,100 | 1,539.74 ms | 796 | 0 | 444 | 574 |
| 62138 | 85/90 | 418.6 ms | 1,100 | 1,532.94 ms | 771 | 0 | 407 | 547 |
| Pooled | 330/360 | 409.2 ms | 4,397 | 6,225.24 ms | 3,152 | 0 | 1,707 | 2,282 |

[Recomputed scores](results.json). The browser 95% bootstrap intervals are 88.89–94.44% on time and 399.65–418.60 ms median. We resampled 4,000 times by job within each seed and correction stratum. The original two seeds scored 160/180 here versus 171/180 in the first paired report. Treat absolute times as host-dependent. There is no identifiable **between-scheduler** browser effect in this design. A confidence interval for one would be fictitious.

The last four columns count independent simulated groups. The disabled control has zero hits by construction and does no work. Boosted caught 72.40% of opportunities vs ETA 54.16% across all four seeds. It spent 5,718 of 8,000 slots without a hit. On just the fresh seeds it caught 1,121/1,567 (71.54%) vs 851/1,567 (54.31%). The gain was 17.23 percentage points with a paired 95% interval of 14.76–19.85, resampling neighboring group pairs within each seed 2,000 times. Fresh seeds change the sample, while the simulator assumptions remain fixed.

**Decision.** Keep event wakeups and withhold the scheduler from product integration. The [separate intervention](../intervention/) actually enabled and disabled early resolution in Chromium. Neither of its timing forests showed a reliable total-time gain. Those estimate when to prepare, a different decision from the boosted scheduler's choice of which job to prepare. There is no evidence yet that the latter saves time. The [form study](../forms/) recovered interrupted forms at lower write count than full replay and should be tested against concurrent user edits before any application work.

## Reproduction

Use Python 3.12, system Chromium and the requirements from the two research directories. From the repo root run

```sh
git fetch origin research/anticipation-24h
temp=$(mktemp -d)
git archive c25863ef902b3e6d28d8084faca1ef2f916b0180 scripts/forecast scripts/sprint24 | tar -xC "$temp"
export PYTHONPATH="$temp"
cd research/anticipation/sprint24/ablation
python -B grade.py event.jsonl.gz | diff -u results.json -
python -B observe.py "$temp/event.jsonl"
gzip -n "$temp/event.jsonl"
python -B grade.py "$temp/event.jsonl.gz"
```
