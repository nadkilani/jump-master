"""Train an add-on for a small Qwen3.5 on a free graphics card (made for a 16 GB T4, which has no bfloat16).

`python gpu_train.py Qwen/Qwen3.5-2B TRAIN.json OUT_DIR [EXAMPLES]`. Writes a PEFT add-on, and loss.json.
Same recipe as train.py: rank 32, one pass, 32 examples a step, 2e-4 falling to 1e-5.
"""

import json
import os
import random
import sys
import time

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer

MIX = {"fast-familiar": 1700, "fast-exception": 2300, "fast-moved": 350, "repair": 900, "fast-none": 750}
STEP, PART, LR = 32, 8, 2e-4


def main() -> None:
    name, data, out = sys.argv[1:4]
    most = int(sys.argv[4]) if len(sys.argv) > 4 else 10**9
    gpu = torch.cuda.is_available()
    dev = "cuda" if gpu else "cpu"
    torch.manual_seed(1)
    rng = random.Random(3)
    with open(data, encoding="utf-8") as f:
        rows = json.load(f)
    rng.shuffle(rows)
    rows = [x for kind, n in MIX.items() for x in [r for r in rows if r["kind"] == kind][:n]]
    rng.shuffle(rows)
    rows = rows[:most]
    tok = AutoTokenizer.from_pretrained(name)

    def ids(x):
        t = tok.apply_chat_template(x["prompt"], tokenize=False, add_generation_prompt=True, enable_thinking=False)
        a = tok(t, add_special_tokens=False).input_ids
        return a, tok(x["answer"] + "<|im_end|>", add_special_tokens=False).input_ids

    todo = [ids(x) for x in rows]
    net = AutoModelForCausalLM.from_pretrained(name, dtype=torch.float16 if gpu else torch.float32).to(dev)
    layers = ["q_proj", "k_proj", "v_proj", "o_proj", "in_proj_qkv", "out_proj", "gate_proj", "up_proj", "down_proj"]
    net = get_peft_model(net, LoraConfig(r=32, lora_alpha=32, target_modules=layers, task_type="CAUSAL_LM"))
    train = [p for p in net.parameters() if p.requires_grad]
    for p in train:
        p.data = p.data.float()
    net.enable_input_require_grads()
    net.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    net.config.use_cache = False
    net.train()
    inner = net.get_base_model()
    opt = torch.optim.AdamW(train, lr=LR, weight_decay=0.0)
    scale = torch.amp.GradScaler(dev, enabled=gpu)
    steps, start, losses = len(todo) // STEP, time.time(), []
    print(len(rows), "examples", steps, "steps", sum(p.numel() for p in train) // 10**6, "M trained", flush=True)
    for i in range(steps):
        for g in opt.param_groups:
            g["lr"] = LR * min(1, (i + 1) / 8) * (0.05 + 0.95 * (1 - i / steps))
        batch = sorted(todo[i * STEP : (i + 1) * STEP], key=lambda x: len(x[0]) + len(x[1]))
        count, total = sum(len(b) for _, b in batch), 0.0
        for j in range(0, STEP, PART):
            part = batch[j : j + PART]
            wide = max(len(a) + len(b) for a, b in part)
            x = torch.full((len(part), wide), tok.pad_token_id)
            y = torch.full((len(part), wide), -100)
            seen = torch.zeros((len(part), wide), dtype=torch.long)
            for n, (a, b) in enumerate(part):
                x[n, : len(a) + len(b)] = torch.tensor(a + b)
                y[n, len(a) - 1 : len(a) + len(b) - 1] = torch.tensor(b)
                seen[n, : len(a) + len(b)] = 1
            with torch.autocast(dev, dtype=torch.float16, enabled=gpu):
                h = inner.model(input_ids=x.to(dev), attention_mask=seen.to(dev)).last_hidden_state
            at = (y != -100).to(dev)
            # Only the answer's positions go through the large output layer.
            loss = torch.nn.functional.cross_entropy(
                inner.lm_head(h[at].to(inner.lm_head.weight.dtype)).float(), y.to(dev)[at], reduction="sum"
            )
            scale.scale(loss / count).backward()
            total += loss.item() / count
        scale.unscale_(opt)
        torch.nn.utils.clip_grad_norm_(train, 1.0)
        scale.step(opt)
        scale.update()
        opt.zero_grad(set_to_none=True)
        losses.append(total)
        if i < 3 or (i + 1) % 10 == 0:
            now = sum(losses[-10:]) / len(losses[-10:])
            print(f"{i + 1} / {steps} loss {now:.3f} {time.time() - start:.0f}s", flush=True)
    net.save_pretrained(out)
    with open(os.path.join(out, "loss.json"), "w") as f:
        json.dump(losses, f)
    print("saved", out, f"{time.time() - start:.0f}s", flush=True)


if __name__ == "__main__":
    main()
