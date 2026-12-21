# 12-task MiniWoB++ diagnostic benchmark for Jump Master's `Resolver.match_ax`

Exercises Jump Master's actual accessibility matcher (`src/freefall/live/resolve.py::match_ax`) over a live DOM-to-AX extractor with real coordinate mouse clicks (`page.mouse.click`) across 12 MiniWoB++ tasks × 10 seeds (120 episodes per arm, 240 episodes total), comparing geometric center targeting (`center`) against clear-interior-point targeting (`clear_point`).

## Scope and limits

- **Development diagnostic only** — excluded from the ActTempo / Skydive product table. Uses a deterministic English instruction parser and live DOM AX extraction (no voice, pixel grounding, Live provider, or ActTempo trial records).
- Runs completely offline against the pinned MiniWoB++ checkout (`63ef788082fc5f51bd8f134ff8135831f6621457`).

## Results on unmodified `resolve.py`

| Task | `center` | `clear_point` | Primary failure mode |
|---|---:|---:|---|
| `click-button` | 10/10 | 10/10 | — |
| `click-link` | 10/10 | 10/10 | — |
| `click-test-2` | 0/10 | 0/10 | `match_ax_miss:ONE` (10/10) |
| `click-button-sequence` | 0/10 | 0/10 | `match_ax_miss:ONE` (10/10) |
| `click-dialog` | 10/10 | 10/10 | — |
| `click-checkboxes` | 10/10 | 10/10 | — |
| `click-option` | 10/10 | 10/10 | — |
| `click-tab` | 10/10 | 10/10 | — |
| `click-collapsible` | 10/10 | 7/10 | Same-name wrapper/button overlap shifted click into empty margin (3/10) |
| `enter-text` | 0/10 | 0/10 | `match_ax_miss:text field` (10/10) |
| `login-user` | 10/10 | 10/10 | — |
| `click-test` | 10/10 | 10/10 | — |
| **Total** | **90/120** | **87/120** | **30 `match_ax` misses + 3 `clear_point` wrapper shifts** |

## Three concrete runtime defects exposed

1. **Stopword stripping kills exact control names (`click-test-2`, `click-button-sequence`: 0/20).**
   `STOP` in `src/freefall/live/resolve.py` contains `"one"` (along with `"open"`, `"list"`, `"page"`, `"item"`, `"window"`, `"click"`). `_target_words("ONE")` strips `"one"`, leaving `content = []`, so `match_ax("ONE", ...)` returns `None` even when a button's exact title is `"ONE"`.
2. **`"text field"` leaves `"text"` as an unmatched name word (`enter-text`: 0/10).**
   `"field"` is in `ROLE_WORDS` (`TEXT_ROLES`), but `"text"` is not. For an unlabeled `<input type="text">`, `match_ax("text field", ...)` requires `"text"` in the field's visible name and scores 0.3 < 0.5, missing the only text field on the page.
3. **Same-name wrapper/inner-control overlap misclassified as occlusion (`click-collapsible`: 7/10 vs 10/10).**
   In jQuery UI accordions, a same-name wrapper (`AXTab 'Submit'`, 84×42) and its inner button (`AXButton 'Submit'`, 95×31) partially overlap without strict containment. Treating a same-layer, same-name control as an occluder shifted the click off the button into an 11 px margin. Fix: on the same layer, ignore elements sharing the target's normalized name as occluders.

## Reproduce

```sh
git clone https://github.com/Farama-Foundation/miniwob-plusplus /tmp/miniwob-eval
git -C /tmp/miniwob-eval checkout 63ef788082fc5f51bd8f134ff8135831f6621457
python -B research/anticipation/sprint24/miniwob_resolver/bench.py /tmp/miniwob-eval /tmp/miniwob_resolver.json
```
