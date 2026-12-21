# What to recover after an interrupted form

The [archived Live trials](https://github.com/nadkilani/jump-master/blob/4dca7df40bc95acd8d237815e9009f5b18838481/benchmarks/live-gemini/round20/runs/final-405-20286.jsonl) had three failed saves among ten attempts. In the final snapshots one Company and two Country values were blank. This motivates checking which fields survived an interruption. That archive was inspected for diagnosis only. No archived values, outcomes or task trajectories enter the generator.

**New synthetic development result.** Chromium ran 42 scenarios per strategy. Each encountered a connection dialog on one of seven fields. The environment reordered the controls. It could also clear earlier values, revise a request, or cancel. Changes at the attempted save test whether earlier validation is allowed to outlive the request. The scorer checks exact final receipts against independent generated expectations.

| Recovery | Exact final drafts | Correct stops | Writes on 28 jobs | Snapshot reads on 28 jobs |
|---|---:|---:|---:|---:|
| Retry the failed field and continue | 20/28 | 14/14 | 245 | 63 |
| Replay every field | 28/28 | 14/14 | 329 | 63 |
| Read back and repair differences | 28/28 | 14/14 | 216 | 98 |

Retry lost six jobs to cleared fields and two to revised earlier values. Targeted repair matched full replay while avoiding 113 writes (34.35%) and spending 35 extra snapshot reads. The simple operation-count break-even is a read costing about 3.23 writes. No latency gain has been demonstrated. Controls are idempotent, have unique fixed labels and expose values. The seven-field fixture has generated text, a checkbox and a selector. It does not represent all nine operations or the speech model in the archived Live test. The original product result remains **7/10**.

**Proposed integration boundary.** The research artifact is `repair(state)` in [compare.py](compare.py), a read-only difference list for an explicitly authorized schema. Missing fields or stopped or blocked states yield no checklist. A caller must first confirm unique field identity, current authority and readable values. Never infer approval to retry writes, save, overwrite intervening user edits or clear cancellation. Test partial visibility, duplicate labels, user edits and masked values before considering any integration. The mock driver has separate explicit authorization for generated actions and uses a generation check at finalization. The page only records in-memory receipts. A failed baseline can record an incomplete draft, with no real save or external contact.

Run `python -B compare.py /tmp/new-drafts.json` from this directory with the sprint environment and compare against [trials.json](trials.json). The experiment uses local Chromium and blocked network routes.
