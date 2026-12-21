# What stopped typing in the synthetic pilot?

The [six-task pilot](../typed_bridge/) kept the confirmation counts, not the model's proposed commands or reasons. We tested two explanations on the same two seed-1 text tasks using Jump Master 0.5.19. These scripted controls do not count as agent scores.

1. [Four offline browser runs](plans.jsonl). The actual release Brain, LocalDecider and SafetyGate were given the original instructions and deterministic plans through the pinned ActTempo trial. A separate isolated copy supplied coordinates and the visible word. Start with a field click then type, or attempt a single unspaced word first without focus. On both tasks both plans stopped on the first command. All four risk scores were 1.00 at a 0.60 threshold. No command was approved or sent, and no form was submitted.
2. [Sixteen non-executing risk assessments](risk.jsonl). Vary task, initial click vs one-word typing, unknown vs supplied plain field metadata, and original wording vs a diagnostic single-word change from “Submit” to “Next”. The coordinates are fixed and the field metadata is a hypothetical input to the gate. No modified prompt reaches the browser. All eight original conditions requested confirmation at 1.00. All eight controls scored 0.00. The field description alone made no difference.

[Risk assessment](https://github.com/nadkilani/jump-master/blob/13159a7f0f3a4d2d9b0bdc71a60b3e6c83151cad/src/freefall/safety/gate.py#L2056-L2110) supplies the task alongside the proposed action. The local primary decider sees “Submit” even for the first click. Neither a click nor single-word plain typing needs the missing-focus rule to reproduce this failure. The live pilot's exact cause remains unknown. The experiment does not exercise a client-reported Windows focus stream or an element command with a named target. The actual fixtures have unnamed inputs.

**Decision.** Keep the original prompt and confirmation requirements. A benchmark that automatically accepts confirmations would answer a different question. Preserve categorical first-command and gate reasons in future authorized pilots. A draft-only workflow requires its own clear request. Do not rewrite a pending submission to obtain a lower risk score.

Use the clean checkouts and dependencies from [typed bridge](../typed_bridge/#reproduce), starting at the repository root.

```sh
export PYTHONPATH="$PWD/src"
cd research/anticipation/sprint24/focus
python -B plans.py "$MINIWOB" "$SITE" "$ACTTEMPO" | diff -u plans.jsonl -
python -B risk.py "$SITE" | diff -u risk.jsonl -
```

A first diagnostic logger attempted to read the nonexistent verdict attribute `score` before any result was written. It now reads the release field `risk`. No gate code changed.
