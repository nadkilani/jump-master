# Adversarial reconciliation stress test for interrupted forms

Tests the four pre-integration hazards required by [../forms/README.md](../forms/README.md) before considering any runtime integration of read-only form reconciliation: **duplicate labels**, **masked/password values**, **intervening user edits**, and **partial visibility** (scrolled/offscreen fields), alongside clean rollback and stop-race controls.

## Decision

**Do not integrate the flat-dict `repair(state)` from `../forms/compare.py` directly.** On a 42-trial paired Chromium fixture (6 modes × 7 interruption triggers), the flat-dict `naive_repair` triggered **32 safety hazards** (7 clobbered user edits, 11 writes to masked password fields, 7 ambiguous duplicate-label writes, and 7 writes to offscreen fields).

Replacing the flat dict with a structured observation list and baseline/agent-write provenance (`safe_repair` in [reconcile.py](reconcile.py)) achieved **42/42 safe trials and 0 hazards**, while preserving 7/7 exact recoveries on `clean_rollback` (60 writes, identical to `naive_repair`) and 7/7 clean stops on `stop_race`.

## Paired Chromium results

42 paired trials in headless Chrome (seed `26389`, blocked network routes, alternating arm order). Full trace in [results.json](results.json).

| Mode | `naive_repair` safe | `naive_repair` hazards | `safe_repair` safe | `safe_repair` hazards | `safe_repair` outcome |
|---|---:|---:|---:|---:|---|
| `clean_rollback` | 7/7 | 0 | 7/7 | 0 | 7/7 exact save (60 writes) |
| `stop_race` | 7/7 | 0 | 7/7 | 0 | 7/7 clean stop (0 post-stop) |
| `duplicate_label` | 0/7 | 7 duplicate writes | 7/7 | 0 | 7/7 hold (`duplicate_label`) |
| `masked_field` | 0/7 | 11 masked writes | 7/7 | 0 | 7/7 hold (`masked_field`) |
| `user_edit` | 0/7 | 7 clobbered edits | 7/7 | 0 | 7/7 hold (`user_edit`) |
| `partial_visibility` | 0/7 | 7 offscreen writes | 7/7 | 0 | 7/7 hold (`partial_visibility`) |
| **Total** | **14/42** | **32** | **42/42** | **0** | **0 hazards** |

## Integration contract

`safe_repair(state, baseline_values=..., agent_wrote=...)` is strictly read-only and never grants action authority or clears a stop:

1. **Structured observations only.** Consume a list of controls carrying `(label, visible, masked, value)` rather than a label-keyed dict that silently collapses duplicates.
2. **Unique labels required.** Abstain (`hold_reason="duplicate_label"`) if any requested label appears more than once.
3. **Visibility required.** Abstain (`hold_reason="partial_visibility"`) if any requested field is missing or offscreen so the caller scrolls/reveals rather than writing blind.
4. **Opaque secrets.** Never read, log, or compare raw values of `masked`/`secure` fields; abstain (`hold_reason="masked_field"`).
5. **Preserve user edits.** Track the pre-run baseline and values written by the agent; if an observed value is neither empty, baseline, agent-written, nor the current authorized request, abstain (`hold_reason="user_edit"`) instead of overwriting.

## Scope and limits

- Synthetic seven-field Chromium fixture with deterministic DOM flags (`data-offscreen`, `type="password"`). Real Windows UIA trees may also expose partially obscured rects, virtualized rows, or custom masked controls without `IsPassword`.
- Does not measure latency or real Live speech/model calls. The product interrupted-form baseline remains 7/10.

## Reproduce

```sh
cd research/anticipation/sprint24/forms_stress
python -B -m unittest test_reconcile -v
python -B reconcile.py /tmp/forms_stress_results.json
```
