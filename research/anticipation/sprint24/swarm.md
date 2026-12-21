# When to split this sprint across agents

**Keep one decision owner. Parallelize independent experiments and challenges to the current leader.** Give each worker one hypothesis, a disjoint output path, an observation budget, a stopping condition and a failure case to return. The coordinator alone changes the journal, promotes candidates and publishes research.

## Why cap concurrency

I recomputed simple means from [Kim et al.'s source data](https://github.com/ybkim95/agent-scaling/blob/a7d389045256e5904a502b6660f9018a22309680/data/Source_Data_Fig1_Fig2.csv). Group the 260 rows by dataset and architecture, then average `performance` with equal weight per model. The same centralized architecture changes direction across tasks.

| Benchmark | Models | Single agent | Centralized team |
|---|---:|---:|---:|
| Finance Agent | 9 | 34.89% | 63.11% |
| PlanCraft | 9 | 56.78% | 28.17% |
| SWE-bench Verified | 8 | 48.75% | 47.50% |

These are descriptive averages across systems with different costs. They establish neither a best worker count nor a measured improvement for Jump Master. Treat the following division as a hypothesis.

## Next two-hour review

1. **Timing owner** runs the only CPU measurement stream. Test whether a proposed timing gain survives shrinking workloads, where trial03 lost 13 hits on replication. Other workers use saved traces. Pause competing compute for final timings.
2. **Browser owner** investigates the two MiniWoB++ timeouts on disposable layouts. Keep the timeout and actionability checks fixed. Report every seed, including misses. Leave the reserved UI implementation untouched.
3. **Independent reviewer** replays frozen outputs, checks feature availability and denominators, and tests cancellation between preparation and delivery. Return the smallest counterexample. Keep scoring and training separate.
4. **Coordinator** records completed artifacts, disagreements and safety failures. Reject a candidate on any failed stop or primary regression. Require independent replication before claiming a win. Retire duplicated work and serialize any shared-state dependency.

[MAST](https://github.com/multi-agent-systems-failure-taxonomy/MAST/tree/a70542e541b2104ef8fcd785778179e173fb8d70) provides annotated failure traces. Use a short local failure log covering unclear assignments, conflicting assumptions and missed verification. [MultiAgentBench](https://github.com/ulab-uiuc/MARBLE/tree/eae9f15e5b9f1e808f8ff61800b129d5538c1b47) records milestones, token usage and task outcomes separately. Count independently reproduced improvements and falsified hypotheses per review, plus wall time, rework and tokens where available. Treat agent count as a cost. To test parallelism itself, compare solo and coordinated runs on matched fresh development problems under equal time and compute budgets, swapping assignment across pairs. Keep all of this separate from the five model scores.
