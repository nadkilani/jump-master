# Can one small model run Jump Master offline, with no key?

A research experiment, not product code. **Result: close, but not a pass.** The full model meets the bar; the compressed file
a PC would run misses the general part by one request. Both allowed training runs are used.

[../personal_model](../personal_model/README.md) trained a model on one person's tasks. Here one model is trained, once,
to follow whatever skills or notes are in the prompt, so the same file could go to everyone.

## The pass bar, written before any training

The tests are the ones in `../personal_model`: 95 personal requests and 23 general ones. Skills are tried first; when a
control of the skill is missing, the notes prompt is used. At most two training runs.

1. Personal: 80 or more of 95 right (hosted GLM-5.3-Flash, untrained: 82).
2. General: 20 or more of 23 right (hosted: 22).
3. Personal answers that are wrong without stopping: 13 or fewer (hosted: 13).
4. The compressed file loses at most 3 personal and 1 general request against the full model.

## Results, 26 December 2026

One seed for the tests, simulated apps. Nothing was run on a real PC.

| Model | Personal (95) | Wrong without stopping | General (23) |
| --- | --- | --- | --- |
| Hosted GLM-5.3-Flash, untrained (issue #463) | 82 | 13 | 22 |
| Qwen3.5-4B, untrained | 50 | 45 | 17 |
| Qwen3.5-9B, untrained | 63 | 32 | 15 |
| Inkling-2-Mini, untrained (about 20 GB) | 80 | 15 | 22 |
| Qwen3.5-4B, first run | 86 | 9 | 20, see below |
| the same, compressed | 85 | 10 | 19 |
| **Qwen3.5-4B, second run** | **82** | **13** | **21** |
| **the same, compressed** | **83** | **12** | **19** |

- **Points 1 to 3 pass for the full second model, 1 and 3 with no room to spare.** Two runs of one recipe gave 86 and 82,
  so expect a few points either way.
- **Point 4 fails.** Compressed, the second model loses two general requests; one was allowed. Three of its four general
  misses are one request, "Open the link.", asked on three screens: it answers `none` and touches nothing.
- **The first run is not clean.** Its training data held "open Calculator", which is also a general test. Without it the
  score is 19 of 22. `make_examples.py` now refuses to write data that holds a test request. That run also had 36 trial
  screens that are not kept here. The second run is what these files make.
- **Speed.** Compressed, on 4 server cores with no graphics chip: 4.6 s for a skill, 7.6 s with notes, 8.1 s for a general
  request (medians), with the fixed part of the prompt read once and reused. Not measured on a laptop or a graphics chip.

The second model is on Tinker as `tinker://41d677f5-6bff-5d74-9a3a-da8a42b20ef4:train:0/sampler_weights/final`.

## Next question: fast enough for integrated graphics?

Asked on 26 December 2026, with its own budget of two tries for each model size. Written before any result of it was in.

`fast.py` changes what the model reads and writes. An app's skills and control names are read once and kept, the model
then reads only the request, and it answers `1 | taxi | 43 | Reimbursable=off`. If a control has gone, one more question
asks for its new name and code repairs the skill. General commands are not part of this.

It passes when all four hold:

1. Personal requests: 88 or more of 95 right, and 5 or fewer done wrong without stopping.
2. Requests on ten made-up apps never trained on (305): 90% or more right.
3. Compressed, it loses at most 2 points in 100 on each.
4. The middle request takes 1.5 s or less on the 4-core server used above.

| Qwen3.5-4B in this format | Personal (95) | Wrong without stopping | Ten unseen apps (305) |
| --- | --- | --- | --- |
| Untrained | 39 | 22 | 135 |
| **First try** | **88** | **7** | **292** |
| the same, compressed | 88 | 7 | 72 of 77 tried; the full model also gets 72 of those |

**The first try of the 4B does not pass.** It misses point 1 by two silent mistakes and point 4 by a lot: the middle personal
request took 3.0 s. Points 2 and 3 hold. Four of the seven silent mistakes are "Ingrid Voss and me" copied whole as the
name; the others are "By Tuesday", "At the studio" and one wrong category.

Size decides the speed. Fifteen requests on the same server, each model made to write the same answers, with the app already read:

| | Read 24 tokens | Write 9 tokens | Middle request |
| --- | --- | --- | --- |
| 4B with its add-on | 0.51 s | 1.56 s | 2.1 s |
| 4B | 0.45 s | 1.41 s | 1.9 s |
| 2B | 0.19 s | 0.62 s | 0.8 s |
| 0.8B | 0.10 s | 0.37 s | 0.5 s |

So the 2B is next. Tinker does not offer it. `kaggle.ipynb` trains the 2B and the 0.8B on Kaggle's free cards with
`gpu_train.py`. That script has done two tiny steps on a CPU, and its add-on converts to GGUF; it has not run on a graphics card.

## How it works

1. `make_apps.py`: GLM-5.3-Flash (MIT) invents small apps, a person's habits and exceptions. Code drops what the
   simulator cannot run. The 207 apps used are in `apps.jsonl`.
2. `make_screens.py`: it also invents ordinary Windows screens and answers each request twice; equal answers are kept, in
   `screens.jsonl`. These answers are the model's, not checked truth.
3. `make_examples.py`: turns both into prompts in the formats of `../personal_model`. The answers for the apps are made
   by code and run in the simulator.
4. `train.py`: one pass on Tinker, 11 minutes, about $2.50 at list prices.
5. `tinker_check.py` scores a model there. `merge_layers.py` and llama.cpp's `convert_lora_to_gguf.py` make an add-on of
   155 MB for the ordinary 2.7 GB compressed Qwen3.5-4B; `local_check.py` scores that on this PC's processor.
