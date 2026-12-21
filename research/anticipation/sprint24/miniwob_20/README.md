# 20-task (400-episode) MiniWoB++ Resolver diagnostic benchmark

Expands [the original harness](https://github.com/nadkilani/jump-master/pull/352) from 12 to **20 diverse MiniWoB++ tasks** (200 episodes per arm, 400 total) exercising Jump Master's `src/freefall/live/resolve.py::match_ax` over live DOM-extracted AX trees with real coordinate clicks (`center` vs. hardened `clear_point`).

## Results on unmodified `resolve.py` (with hardened `clear_point`)

| Task | `center` | `clear_point` | Failure mode |
|---|---:|---:|---|
| `click-button` | 10/10 | 10/10 | — |
| `click-link` | 10/10 | 10/10 | — |
| `click-test` | 10/10 | 10/10 | — |
| `click-test-2` | 0/10 | 0/10 | `match_ax_miss:ONE` (proposed fix in PR #356) |
| `click-button-sequence` | 0/10 | 0/10 | `match_ax_miss:ONE` (proposed fix in PR #356) |
| `click-dialog` | 10/10 | 10/10 | — |
| `click-dialog-2` | 10/10 | 10/10 | — |
| `click-checkboxes` | 10/10 | 10/10 | — |
| `click-checkboxes-large` | 10/10 | 10/10 | — |
| `click-option` | 10/10 | 10/10 | — |
| `choose-list` | 0/10 | 0/10 | **`match_ax_miss:list` (new defect: `list`/`dropdown` missing from `ROLE_WORDS`)** |
| `click-tab` | 10/10 | 10/10 | — |
| `click-tab-2-easy` | 10/10 | 10/10 | — |
| `click-collapsible` | 10/10 | 10/10 | Fixed by same-name wrapper guard in PR #351 |
| `click-collapsible-nodelay` | 10/10 | 10/10 | — |
| `enter-text` | 0/10 | 0/10 | `match_ax_miss:text field` (proposed fix in PR #356) |
| `focus-text` | 10/10 | 10/10 | — |
| `focus-text-2` | 10/10 | 10/10 | — |
| `login-user` | 10/10 | 10/10 | — |
| `enter-password` | 10/10 | 10/10 | — |
| **Total** | **160/200** | **160/200** | **40 `match_ax` misses across 4 tasks; 0 `clear_point` regressions** |

## New defect exposed

- **`choose-list` (`0/10`):** `"list"` is in `STOP` and neither `"list"`, `"dropdown"`, nor `"combobox"` is mapped in `ROLE_WORDS` to `AXPopUpButton` / `AXComboBox` / `combobox` / `listbox`, so unlabeled `<select>` elements return `None` in `match_ax()`.

## Scope and reproduce

Development diagnostic only (deterministic parser + DOM AX extraction; excluded from ActTempo/Skydive product tables).

Use a checkout at `63ef788082fc5f51bd8f134ff8135831f6621457`.
The harness rejects local changes under `miniwob/html`, including
untracked and ignored files. Keep outputs outside that directory.
Run the provenance test from the repository root.

```sh
python -m unittest research.anticipation.sprint24.miniwob_20.test_fixture
python -B research/anticipation/sprint24/miniwob_20/bench.py /tmp/miniwob-eval /tmp/miniwob_20.json
```
