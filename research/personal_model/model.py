"""Prompts, answers and training for a small text model on the CPU (transformers and peft)."""

from __future__ import annotations

import random
import re
import time

import skills as sk
import world as w

SYSTEM = """You do what the user asks in the Windows app on screen. You get a numbered list of what is on screen and one request. Answer with command lines only, one per line, nothing else:
click #12            press a button, tick or untick a checkbox, open a menu, or put the cursor in a field
click @"France"      pick a choice by its name after its menu was clicked
double #12           open a file or folder
type "text"          type into the field clicked just before
press ctrl+s         press keys
open "Notepad"       open an app
none                 the request needs no step

Example. Screen: #1 field "Name", #2 combobox "Country" = "Choose", #3 checkbox "Newsletter" = "unchecked", #4 button "OK"
Request: Sign up Ana from Spain for the newsletter.
click #1
type "Ana"
click #2
click @"Spain"
click #3
click #4"""

SKILLS = """You match a request to one of the user's saved skills. Answer with one line: the skill's number and its blanks filled with words from the request. Write each blank as short as it can be.
- What a skill already sets needs no mention.
- If the request asks for something different, add it inside the braces: a field or menu by its name, a checkbox by its name with true or false, or "press" with another button's name.
- If no skill does what is asked, answer: none

Example. Skills:
skill 1 {"Name": "...", "City": "..."}
  "Sign up Ana from Madrid." -> skill 1 {"Name": "Ana", "City": "Madrid"}
  already set: Country = Spain, Newsletter = on, OK = press
Request: Please sign up Luis, he lives in Seville. No newsletter for him.
skill 1 {"Name": "Luis", "City": "Seville", "Newsletter": false}"""


def prompt(
    screen: str, request: str, app: str = "", notes: bool = False, skills: list[sk.Skill] | None = None
) -> list[dict]:
    listed = sk.show(skills, app) if skills else ""
    if listed:  # An app with skills: pick one. Any other app: the ordinary prompt.
        ask = f"Skills for this app:\n{listed}\n\n{screen}\n\nRequest: {request}"
        return [{"role": "system", "content": SKILLS}, {"role": "user", "content": ask}]
    extra = ""
    if notes and app in w.NOTES:
        extra = "The user's notes for this app:\n" + "\n".join("- " + x for x in w.NOTES[app]) + "\n\n"
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"{extra}{screen}\n\nRequest: {request}"},
    ]


def score(case: w.Case, answer: str, skills: list[sk.Skill] | None) -> tuple[str, str]:
    """("right" | "wrong" | "stopped", why). Stopped: no skill was chosen, or a control of the skill is not on
    screen. Nothing was touched, and a bigger model or the person can take over."""
    app = w.App(case)
    if skills is None:
        app.run([x for x in answer.splitlines() if x.strip()])
    else:
        call = re.search(r"skill \d+ *\{.*?\}", answer)
        ran = sk.run_call(skills, call[0], app) if call else "stopped"
        if ran != "ran":
            return ("stopped" if ran == "stopped" else "wrong"), f"{ran}: {answer[:200]}"
    ok, why = app.judge()
    return ("right" if ok else "wrong"), why


class Model:
    def __init__(self, path: str, threads: int = 4):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        torch.set_num_threads(threads)
        torch.manual_seed(0)
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(path, padding_side="left")
        self.net = AutoModelForCausalLM.from_pretrained(path, dtype=torch.bfloat16).eval()
        self.tok.pad_token = self.tok.pad_token or self.tok.eos_token

    def text(self, messages: list[dict]) -> str:
        return self.tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True, enable_thinking=False)

    def answer(self, prompts: list[list[dict]], batch: int = 12, most: int = 130) -> list[str]:
        texts = [self.text(p) for p in prompts]
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        out = [""] * len(texts)
        for at in range(0, len(order), batch):
            ids = order[at : at + batch]
            enc = self.tok([texts[i] for i in ids], return_tensors="pt", padding=True, add_special_tokens=False)
            with self.torch.inference_mode():
                got = self.net.generate(
                    **enc,
                    max_new_tokens=most,
                    do_sample=False,
                    temperature=None,
                    top_p=None,
                    top_k=None,
                    pad_token_id=self.tok.pad_token_id,
                )
            for i, row in zip(ids, got[:, enc.input_ids.shape[1] :]):
                out[i] = self.tok.decode(row, skip_special_tokens=True).strip()
        return out

    def train(self, pairs: list[tuple[list[dict], str]], epochs: int, rate: float = 2e-4, batch: int = 4) -> dict:
        """Fit a LoRA adapter to (prompt, answer) pairs, then fold it into the weights."""
        from peft import LoraConfig, get_peft_model

        torch, start = self.torch, time.time()
        names = [f"{x}_proj" for x in ("q", "k", "v", "o", "up", "down", "gate")]
        # The language model's own layers only: a model with eyes keeps its vision part as it is.
        target = r"^(?!.*visual).*\.(" + "|".join(names) + ")$"
        net = get_peft_model(self.net, LoraConfig(r=16, lora_alpha=32, target_modules=target, task_type="CAUSAL_LM"))
        params = [p for p in net.parameters() if p.requires_grad]
        for p in params:
            p.data = p.data.float()
        opt = torch.optim.AdamW(params, lr=rate, weight_decay=0.0)
        rows = []
        for messages, answer in pairs:
            head = self.tok(self.text(messages), add_special_tokens=False).input_ids
            tail = self.tok(answer + self.tok.eos_token, add_special_tokens=False).input_ids
            rows.append((head + tail, [-100] * len(head) + tail))
        rng, total, step, losses = random.Random(0), epochs * -(-len(rows) // batch), 0, []
        net.train()
        for _ in range(epochs):
            rng.shuffle(rows)
            for at in range(0, len(rows), batch):
                part = rows[at : at + batch]
                n = max(len(r[0]) for r in part)
                ids = torch.tensor([[self.tok.pad_token_id] * (n - len(a)) + a for a, _ in part])
                labels = torch.tensor([[-100] * (n - len(b)) + b for _, b in part])
                mask = torch.tensor([[0] * (n - len(a)) + [1] * len(a) for a, _ in part])
                for g in opt.param_groups:
                    g["lr"] = rate * min(1.0, (step + 1) / 5) * (1 - step / total)
                # The answers sit at the right edge, so only their positions need the (large) output layer.
                keep = max(len(b) - b.count(-100) for _, b in part) + 1
                logits = net(input_ids=ids, attention_mask=mask, logits_to_keep=keep, use_cache=False).logits.float()
                loss = torch.nn.functional.cross_entropy(
                    logits[:, :-1].flatten(0, 1), labels[:, -keep:][:, 1:].flatten()
                )
                loss.backward()
                torch.nn.utils.clip_grad_norm_(params, 1.0)
                opt.step()
                opt.zero_grad()
                losses.append(loss.item())
                step += 1
        size = sum(p.numel() for p in params)
        self.net = net.merge_and_unload().eval()
        return {
            "train_s": round(time.time() - start),
            "steps": step,
            "loss": [round(x, 3) for x in losses[:: max(1, total // 8)]],
            "adapter_params": size,
        }
