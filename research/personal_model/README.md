# Can a small model on the person's own PC learn their work?

A scratch experiment, not product code. It asks one question before anyone builds a training feature: once Jump Master
keeps readable **skills** learned from finished tasks, does **training** a small model on those same tasks add enough
to be worth it?

## What is compared

Every arm uses the same small open model (Qwen3, Apache 2.0), the same screens and the same test requests.

| Arm | What the model gets |
| --- | --- |
| `base` | the screen list and the request |
| `notes` | also the person's rules, written by hand: what app notes do today |
| `skills` | skills learned by code from 4 finished tasks of each kind, each shown with 3 of them. The model picks one and fills its blanks; code runs it and stops if a control is missing |
| `lora-N` | no notes or skills; the model is trained on N finished tasks of each kind |
| `skills+lora-N` | both: skills in the prompt, and the model trained on N finished tasks of each kind to call them |
| `skills+lora-12x` | as `skills+lora-12` with the same number of tasks, but 3 of every 12 have an exception in them. **Added after the first result**, which showed training teaches the model to ignore exceptions it never saw. The exceptions use other words and other changes than the test |

There are nine kinds of task in four simulated apps, for a made-up person with habits no general model can know.

## The test requests

None of the wordings or values were in the finished tasks.

| Set | Requests | What it asks |
| --- | --- | --- |
| familiar | up to 45 | the same kinds of task, new words and values |
| exception | up to 27 | "… but this one is not reimbursable" |
| moved | up to 27 | the app was updated: controls renamed and shuffled |
| generic | 23 | real spoken requests on saved Windows screens, from `bench/live`. Right means the same steps as a run that passed with Gemini Live |

A personal request is right only when the simulated app ends in exactly the wanted state. "Stopped" means no skill was
chosen or one of its controls was missing: nothing was touched, and a bigger model or the person could take over.
Stopped is not counted as right.

The prompts and formats were settled on practice requests with the demos' own wordings, before any test request was
run.

## The rule, written before any result

The main model is Qwen3-1.7B, about the largest this machine can train. Build the training feature only if
`skills+lora-12` (108 finished tasks) beats `skills` by **10 points or more** over the familiar, exception
and moved requests together, with a 95% interval above zero, **and** loses no more than one of the 23 generic requests.

## Limits known in advance

- The person, apps and requests are invented. Real work will be messier.
- The saved Gemini runs score answers only. Nothing is trained on them.
- `notes` were written by the same author as the tasks, so they are better notes than most people would keep.
- Nothing here ran on Windows, on the maintainer's laptop, or with speech.

## Run it

```sh
pip install torch transformers peft pillow numpy websockets
python -m pytest research/personal_model
python research/personal_model/run.py MODEL_DIR skills OUT_DIR
python research/personal_model/run.py report OUT_DIR
```
