"""Train on Tinker: `python train.py Qwen/Qwen3.5-4B TAG 6000 2e-4`, after make_examples.py, with TINKER_API_KEY set.

One pass, rank 32, 158 steps of 32. It took 11 minutes, and about $2.50 at list prices.
"""

import json
import random
import sys
import time
import tinker
from tinker import types
from transformers import AutoTokenizer

B, tag, n, lr = sys.argv[1], sys.argv[2], int(sys.argv[3]), float(sys.argv[4])
BS = 32
tok = AutoTokenizer.from_pretrained(B)
rng = random.Random(3)


def ids(x):
    t = tok.apply_chat_template(x["prompt"], tokenize=False, add_generation_prompt=True, enable_thinking=False)
    return tok(t, add_special_tokens=False).input_ids, tok(
        x["answer"] + "<|im_end|>", add_special_tokens=False
    ).input_ids


D = json.load(open("train.json"))
G = json.load(open("general.json"))
want = {"skill": 900, "skill-odd": 920, "note": 850, "note-moved": 850, "plain": 650, "skill-none": 120, "none": 230}
rng.shuffle(D)
P = []
for k, c in want.items():
    P += [x for x in D if x["kind"] == k][:c]
P += G
rng.shuffle(P)
P = P[:n]
rows = [ids(x) for x in P]
tot = sum(len(a) + len(b) for a, b in rows)
print(len(P), "examples", len(G), "general", tot, "tokens", flush=True)
svc = tinker.ServiceClient()
tc = svc.create_lora_training_client(base_model=B, rank=32, seed=1, train_unembed=False)
steps = len(rows) // BS
T = time.time()
futs = []
L = []


def dat(part):
    N = sum(len(b) for _, b in part)
    o = []
    for a, b in part:
        s = a + b
        o.append(
            types.Datum(
                model_input=types.ModelInput.from_ints(s[:-1]),
                loss_fn_inputs=dict(target_tokens=s[1:], weights=[0.0] * (len(a) - 1) + [1.0 / N] * len(b)),
            )
        )
    return o


def drain(f):
    o = f[0].result()
    f[1].result()
    L.append(o.metrics.get("loss:sum", float("nan")))
    if len(L) % 15 == 0 or len(L) < 4:
        print(len(L), "/", steps, f"loss {sum(L[-15:]) / len(L[-15:]):.3f} {time.time() - T:.0f}s", flush=True)


for i in range(steps):
    r = lr * min(1, (i + 1) / 8) * (0.05 + 0.95 * (1 - i / steps))
    futs.append(
        (
            tc.forward_backward(dat(rows[i * BS : i * BS + BS]), "cross_entropy"),
            tc.optim_step(types.AdamParams(learning_rate=r)),
        )
    )
    if len(futs) > 7:
        drain(futs.pop(0))
for f in futs:
    drain(f)
p = tc.save_weights_for_sampler(name="final").result().path
print("PATH", p, f"{time.time() - T:.0f}s", flush=True)
open(f"tk-{tag}.path", "w").write(p)
