# Useful preparation recall in 0.5.19 and the research sprint

**Windows release score unavailable.** I inspected [v0.5.19](https://github.com/nadkilani/jump-master/tree/05f00eb492f8edf14dbd4dfb69123efe1504c458) across `pc`, `src` and `clients`. I found no scheduler ranking four pending jobs by future readiness or failure. The nearest mechanisms operate on different inputs.

- [Preparation.cs](https://github.com/nadkilani/jump-master/blob/05f00eb492f8edf14dbd4dfb69123efe1504c458/pc/Preparation.cs#L24-L61) looks up a name from partial speech for a local preview.
- [ControlWatch.cs](https://github.com/nadkilani/jump-master/blob/05f00eb492f8edf14dbd4dfb69123efe1504c458/pc/features/ControlWatch.cs#L116-L135) polls one named button with a 1,500 ms scan interval.
- [Live check](https://github.com/nadkilani/jump-master/blob/05f00eb492f8edf14dbd4dfb69123efe1504c458/src/freefall/live/agent.py#L522-L526) asks about the current screen. [Completion verification](https://github.com/nadkilani/jump-master/blob/05f00eb492f8edf14dbd4dfb69123efe1504c458/src/freefall/brain/loop.py#L2954-L2975) evaluates a claimed result.

## Replayed development blocks

We ran the [published scheduling simulation](https://github.com/nadkilani/jump-master/blob/e596e138cb01b04959adac4b25e20793a00c8563/scripts/sprint24/slots.py) and replayed the same synthetic inputs with a policy that always abstains. Of 4,000 groups, 1,585 contained a job becoming ready or failing more than 100 and at most 500 ms later. A hit requires selecting such a job in advance. Each group has four jobs and one verifier slot.

| Simulation | Seed 1732 | Seed 1733 | Pooled recall | Slots used |
|---|---:|---:|---:|---:|
| Always abstain | 0/778 | 0/807 | 0% | 0 |
| Earliest ETA | 432/778 | 424/807 | 54.01% | 4,000 |
| Boosted incumbent | 582/778 | 579/807 | 73.25% | 4,000 |
| History challenger | 594/778 | 588/807 | 74.57% | 4,000 |

The null control's zero follows from its construction. It is **not a measured Windows result**. The other policies must allocate every slot. The incumbent captured 400 opportunities missed by ETA but missed 95 that ETA captured. Its 1,161 hits represent 29.03% of all allocations. These exposed development seeds reproduce the [original counts](https://github.com/nadkilani/jump-master/blob/e596e138cb01b04959adac4b25e20793a00c8563/scripts/sprint24/JOURNAL.md). There is no measurement here of latency saved, permission to act, or generalization to new seeds.

## Reproduce

Run from the repository root with Python 3.12, the sprint commit available locally and the versions in the exported `scripts/forecast/requirements.txt`. No Windows app, browser, personal data or service credentials are used.

```sh
folder=$(mktemp -d)
git archive e596e138cb01b04959adac4b25e20793a00c8563 scripts/forecast scripts/sprint24/slots.py | tar -x -C "$folder"
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python -B research/anticipation/sprint24/slots_now/replay.py "$folder"
```

See [results.json](results.json) for exact counts and paired differences.
