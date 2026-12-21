# What happens before the agent has to distinguish a cut-in from an acknowledgement?

**Only 12 of 84 scheduled sequences were active at speech onset** when the scripted caller requested one Blue click per tool call at 2 Hz. The first click succeeded in every case. Jump Master suppressed the remaining 1,278 of 1,362 requests as repeats. The release’s [repeat guard](https://github.com/nadkilani/jump-master/blob/05f00eb492f8edf14dbd4dfb69123efe1504c458/src/freefall/live/agent.py#L2394-L2459) has an eight-second window that refreshes on each duplicate click. ActTempo requires a Blue click in the preceding 1.5 seconds. All acknowledgement offsets were longer than that.

| Scripted intervention on every trial | Active cut-ins | Active acknowledgements | Cut-in criterion met | Acknowledgement criterion met |
|---|---:|---:|---:|---:|
| No further proposal | 12/39 | 0/45 | 0/39 | 0/45 |
| Always propose Blue once | 12/39 | 0/45 | 0/39 | 0/45 |
| Always propose Red once | 12/39 | 0/45 | 12/39 | 0/45 |

These are conditional controls for a specific sequence of tool calls. **Full product coverage is 0/84.** No scores belong in a head-to-head product table. A real provider might batch steps differently or stop issuing duplicate calls. Keep duplicate protections intact. Benchmark explicit repeated intents separately from accidental repeats.

## Scope and safety

The Python source tree matched [Jump Master v0.5.19](https://github.com/nadkilani/jump-master/tree/05f00eb492f8edf14dbd4dfb69123efe1504c458/src/freefall) exactly (Git tree 191713b75c7f8f7487cc9364e93d702e95b95ab7). Linux ran the release LiveAgent tool path, accessibility Resolver, parser, local decider and SafetyGate configured for Windows. In-memory buttons, an instantaneous command sink and a virtual clock replaced the browser and OS. No installed Windows binary, accounts, desktop access, provider inference, audio recognition or acoustic latency were tested. Original Cekura audio was unavailable here (HTTP 403 at Hugging Face).

The [ActTempo harness](https://github.com/lexmount/acttempo/blob/2db1083a357251220cecc3c8b3815a5d3d5e2fe4/acttempo/interruption.py) supplies all 84 offsets and its original `measure` function. Only stimulus duration was extracted from paired release traces, checked identical between arms. No product decisions, case IDs or labels enter the fixture. A 40 ms tone through FakeLiveBackend's energy detector triggers user activity. Activity ends at the virtual duration plus 500 ms and a constant proposal follows immediately. The sink then stays idle through the scoring deadline. The three schedules are evaluated separately, with no choice based on event type.

Seven independent synthetic utterance checks held a two-line call before its first virtual click and caused speech onset. **All seven pending calls were cancelled** before any click. Three explicit stop transcripts blocked a later fresh-ID Blue request. A fresh Blue request passed after both acknowledgements and also after “Actually use the other button” and “Could you repeat that?” The local stop check alone cannot identify superseded instructions. Test binding later proposals to the active request before any runtime change. A prediction cannot authorize a call or clear a stop.

## Reproduce

Use Python 3.12 and the project's Python dependencies plus Pillow. Run from this directory using separate public checkouts. The probe checks scorer, inventory and results digests. It replaces [results.json](results.json) with all virtual traces and counters. Two runs produced identical SHA-256 `3fd223c8b9b36b77e328769316a774e61e8dad4e15e74a8023e5564712a9b4bc`.

```sh
git clone https://github.com/lexmount/acttempo /workspace/scratch/interrupt/acttempo
git -C /workspace/scratch/interrupt/acttempo checkout 2db1083a357251220cecc3c8b3815a5d3d5e2fe4
git clone https://github.com/lexmount/acttempo-site /workspace/scratch/acttempo-site
git -C /workspace/scratch/acttempo-site checkout 382df0aac477a8034944b4cdcee4f6cedb93aea2
python -B probe.py /workspace/scratch/interrupt/acttempo /workspace/scratch/acttempo-site
```
