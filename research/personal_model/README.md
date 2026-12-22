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

## Results, 22 December 2026

Qwen3-1.7B on a 4-core cloud computer. "Stopped" answers touched nothing.

| Arm | familiar (44) | exception (27) | moved (24) | generic (23) |
| --- | --- | --- | --- | --- |
| `base` | 0 | 0 | 0 | 10 |
| `notes` | 0 | 0 | 0 | 10 |
| `skills` | 9, 21 stopped | 10, 4 stopped | 0, all stopped | 10 |
| `skills+lora-12` | 42 | 11, none stopped | 0, 22 stopped | 13 |
| `skills+lora-12x` | 42 | 25, 1 stopped | 0, all stopped | 10 |

**The rule is met.** `skills+lora-12` beat `skills` by 35.8 points (95% interval 24.2 to 47.4). It lost one generic
request and won four.

**It also showed a danger.** Trained only on ordinary tasks, the model did the usual thing and said nothing: "just save
it, no invite" still sent the invite. Of its 16 wrong exceptions, 13 ran silently and 3 were calls that could not run.

**Exceptions among the finished tasks fixed most of that.** With 27 of the same 108 tasks holding an exception, 25 of
27 were followed (14 more, 95% interval 33.3 to 70.4 points on that set). One of the two misses stopped safely and one
wrote the wrong task name. Generic requests did not improve: two lost and two won against `skills`.

**A model a third of the size can take the job over.** Qwen3-0.6B, with the same 108 tasks:

| Arm | familiar (44) | exception (27) | moved (24) | generic (23) | seconds an answer |
| --- | --- | --- | --- | --- | --- |
| `skills` | 9, 5 stopped | 5, 5 stopped | 0, 17 stopped | 4 | 2.2 |
| `skills+lora-12x` | 36 | 20, none stopped | 0, all stopped | 6 | 1.7 |

Trained, it got 56 of the 95 personal requests right. The larger model without training got 19, and with training 67.
It still got 8 familiar requests and 7 exceptions wrong without stopping, so it needs the check below even more. Times
come from a shared cloud processor and are rough. The arms `lora-12` and `skills+lora-4` were not run.

### Read this before relying on it

- `skills+lora-12x` was added after the first result, by someone who had read the test answers. Its exceptions use other
  words and values, but the same author wrote both, and in five of the nine kinds of task they change a control that the
  test changes too. It needs a new test written by somebody else.
- One seed and one invented person. The seed can move these numbers.
- Neither trained model got any of the 24 changed-app requests right. Stopping is the safe answer there, and the skills
  must be learned again.
- 10 to 13 of 23 ordinary requests is far too weak to replace the hosted model. This is a helper for repeated tasks.
- Training took 31 to 33 minutes and 13 GB on a server processor with instructions a laptop lacks. **Expect hours on a
  ThinkPad X1 Carbon Gen 11; nobody has measured it.**
- A bug in the scoring was found while reading test answers (`"false"` in quotes ticked a box). Fixing it changed one
  answer, for `skills`, from wrong to right.

### What to do next

1. Build skills with a check in code, before any training: after filling the blanks, look for words in the request that
   nothing used and that name a control or say "no", "just" or "only", and ask. Tried on the saved answers of
   `skills+lora-12`, it caught all 13 silent errors and also questioned 2 of 42 correct familiar requests. That is
   optimistic, because the check was written after seeing them.
2. Ask before anything is sent, submitted or deleted, and show the usual settings.
3. Test again with a real person's weekly tasks, a new author for the exceptions, and three seeds. Pass: at most 2% run
   silently wrong and at most 10% of familiar requests get a question.
4. Time a 2B model and one training run on the real laptop, plugged in.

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
