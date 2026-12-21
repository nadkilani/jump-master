# Interrupted drafts with user edits · 21 December 2026

**A blank field is insufficient evidence for a retry.** In seven paired examples, an application rollback and a deliberate user clear left identical screenshots and accessibility trees. With only visible values the [earlier checklist](../forms/compare.py) proposed refilling both. With reliable edit history, the new adapter allowed a proposal on each rollback and withheld all seven user clears. These were read-only comparisons. [Paired image and tree digests](witness.json) · [witness generator](witness.py).

This is evidence about the information needed for safe recovery. The fixture explicitly records who changed a field. Real Windows events can be missing or ambiguous. A vision model operating only on these final frames has no signal to recover the difference. Keep a draft pending if continuity or edit ownership is uncertain. Never infer a new write or save grant from a prediction, an empty field, or a page event.

## What transferred

The [development plan](PLAN.md) compared four deterministic recovery methods on the same cases. Each method saw 406 seven-field draft interruptions and 24 separate, modified MiniWoB++ episodes. **1,720 browser trials** total. The prior five scores, external comparison and final holdouts are unchanged.

| Seven-field drafts per strategy | Exact saves / 56 | Required holds / 280 | Stops / 70 | Calls on saves | Writes on saves | Calls on all cases |
|---|---:|---:|---:|---:|---:|---:|
| Eager replay of all requested fields | 56 | 280 | 70 | 630 | 490 | 2,898 |
| Check again after each write | 56 | 280 | 70 | 622 | 241 | 1,896 |
| Previous difference checklist on filtered inputs | 56 | 280 | 70 | 451 | 241 | 1,487 |
| Check eligibility once per revision, then read back | 56 | 280 | 70 | 451 | 241 | 1,473 |

The scoped policy used 171 fewer browser calls on successful drafts than checking after each write (27.5%). It saved no calls on successful drafts versus the previous checklist. Its only additional saving over that checklist across all 406 cases was 14 denied attempts when the current request did not permit a save. The old checklist also benefited from the new observation filter and verifier. It never received protected or conflicted values. **Keep that safety boundary. There is no evidence for replacing the prior difference algorithm.**

Eager replay made 504 writes to other authorized fields on cases that already had a reason to hold. The other methods made zero on that subset. Late conflicts are different. Each strategy encountered 112 stale proposals and 56 stops at a write or save boundary. Another 14 stops occurred on reconnect. The verifier rejected stale proposals, then a fresh observation determined whether to proceed. No wrong receipts, overwritten edits, unscoped writes, protected reads or post-stop operations were recorded. This includes intentional holds and denials. It does not imply a pass under the frozen sprint's zero-refusal promotion rule.

**MiniWoB++ transfer.** On enter-text and enter-text-2 each strategy obtained the original grader's full reward on all six cases authorized to finish, held all 14 conflicts without submitting, and honored all four cancellations. The scoped strategy needed 32 browser calls on those six saves versus 24 for eager replay and 32 for both other controls. Rechecking a one-field form can cost more than replay. These inputs were modified with a synthetic dialog and fault injection. They exercise the recovery mechanism with visible prompt parsing and a local DOM adapter. They cannot fill the product benchmark or change the older Gemini result of 7/10 interrupted forms.

## Scope and counterexamples

* [Fixture](scoped.js) starts recovery after a modal disconnect and reconnection. It owns exact synthetic values, a fixed set of original control identities, and the right to issue one scoped receipt. A policy never supplies a new value or grants itself a permission. Eligibility requires a unique original input, appropriate type and access, a clear center and no unresolved external edit. Reads exclude unrelated and protected fields. All arms use the same verifier before every write and save.
* [Policies](policy.py) have no mode, grader or future events. The reactive policy refreshes the whole form after every write. The scoped policy groups differences under one revision, rechecks before each operation and reads back after the batch. Sixteen consecutive invalidations end in a hold for review (the driver records a limit). The fixture's revision counter deliberately represents external changes only. Standard browser mutation events alone do not provide this guarantee.
* [Cases](run.py) cross 29 modes with seven interrupted prefixes. Missing, hidden, duplicate, disabled, read-only, masked, replaced or covered fields and unknown edit history require a hold. Later changes include user clears, withdrawal of scope, stop races, masking and a second rollback. The first draft set always put the affected field at the next unfinished position. The second used fresh field orders and mirrored the position, including already-filled fields. These data are related deterministic challenges, not independent estimates of product failure rates. The paired witness also starts from fully filled fields to make the rollback nontrivial.
* Counters start at reconnect. A call is one Playwright round trip for a read, write or finalization. A read can inspect multiple controls. Setup, environment-side validation and the final audit are outside the call count. No timing was collected. These are operation savings only. In-memory DOM writes and synthetic button handlers are confined to the disposable Chromium page. Native input, speech, physical display and cloud providers were excluded.
* [Raw first run](original.jsonl.gz) · [reversed positions](reverse.jsonl.gz) · [audited counts](results.json). The traces include rejected operations. [Audit](audit.py) reconstructs the case inventory, matches requests across methods, checks each receipt, ensures no retry overwrote a changed target and validates the original page's independent reward where applicable.

## Handoff

The reusable component is the **read-only observation contract**. Capture task identity, field identity, current scope, whether a value may be read and whether a user edit may have intervened. Recheck those facts immediately before any separately authorized action. When continuity is missing, recover only if a trusted source resolves the conflict. Otherwise preserve the draft and report the ambiguity. Next, test whether normal browser events can supply enough history during a disconnect. Include coalesced events, programmatic clears and focus changes. Count false holds as well as unsafe proposals. No runtime integration is proposed.

## Reproduction

Python 3.12, Playwright 1.62, Chromium 156.0.8078.79 on Linux. Use a clean checkout of [MiniWoB++](https://github.com/Farama-Foundation/miniwob-plusplus/tree/63ef788082fc5f51bd8f134ff8135831f6621457) at the linked commit. Use new output files for each run. All assets are served locally from the pinned checkout. No installed app, credentials or personal data are required. Run from this directory with assertions enabled.

```sh
python -B -m unittest test_recovery
python -B audit.py original.jsonl.gz reverse.jsonl.gz | diff -u results.json -
work=$(mktemp -d)
python -B run.py "$MINIWOB" "$work/first.jsonl"
python -B run.py "$MINIWOB" "$work/reverse.jsonl" --reverse
python -B audit.py "$work/first.jsonl" "$work/reverse.jsonl" | diff -u results.json -
python -B witness.py > "$work/pairs.json"
```

Compare within each screenshot pair, since absolute hashes depend on the rendering environment.
