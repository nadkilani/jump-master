"""Score the short format of fast.py.

`python fast_check.py tinker MODEL PATH TESTS.json OUT` or `python fast_check.py local BASE.gguf ADDON.gguf|- TESTS.json OUT`.
Two sets, reported apart: requests on made-up apps kept out of training, and the 95 personal requests of
../personal_model. A second question is asked only when a control of the skill is gone from the screen.
"""

import collections
import json
import os
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "personal_model"), os.path.join(HERE, "..", "..", "src")]
import fast  # noqa: E402
import run as r  # noqa: E402
import skills as sk  # noqa: E402
import world as w  # noqa: E402


def tinker_asker(model: str, path: str):
    import tinker
    from tinker import types
    from transformers import AutoTokenizer

    tok = AutoTokenizer.from_pretrained(model)
    s = tinker.ServiceClient().create_sampling_client(
        **({"model_path": path} if path != "-" else {"base_model": model})
    )
    stop = [tok.convert_tokens_to_ids("<|im_end|>")]

    def ask(msgs):
        t = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
        ids = tok(t, add_special_tokens=False).input_ids
        params = types.SamplingParams(max_tokens=80, temperature=0.0, stop=stop)
        out = s.sample(prompt=types.ModelInput.from_ints(ids), num_samples=1, sampling_params=params).result()
        return tok.decode(out.sequences[0].tokens, skip_special_tokens=True).strip(), 0.0

    return ask


def local_asker(base: str, lora: str):
    """Reads what stays the same for an app once, then times only the request and the answer."""
    from llama_cpp import Llama

    m = Llama(base, lora_path=None if lora == "-" else lora, n_ctx=2048, n_threads=4, verbose=False)
    kept = {}

    def ask(msgs):
        u = msgs[1]["content"]
        cut = u.find("\nRequest: ") if "\nRequest: " in u else 0
        a = f"<|im_start|>system\n{msgs[0]['content']}<|im_end|>\n<|im_start|>user\n{u[:cut]}"
        b = u[cut:] + "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
        if a not in kept:
            if len(kept) > 6:
                kept.clear()
            m.reset()
            m.eval(m.tokenize(a.encode(), special=True))
            kept[a] = m.save_state()
        m.load_state(kept[a])
        t, out = time.time(), []
        m.eval(m.tokenize(b.encode(), special=True, add_bos=False))
        while len(out) < 80:
            x = m.sample(temp=0.0)
            if m.detokenize([x], special=True) in (b"<|im_end|>", b"<|endoftext|>"):
                break
            out.append(x)
            m.eval([x])
        return m.detokenize(out).decode().strip(), time.time() - t

    return ask


def jobs(tests: str) -> list[tuple]:
    out = []
    with open(tests, encoding="utf-8") as f:
        for x in json.load(f):
            skills = [sk.Skill(**s) for s in x["skills"]]
            w.APPS[x["app"]], w.RENAMED[x["app"]] = x["spec"], x["renamed"]
            out.append(("unseen", x["kind"], w.Case(**x["case"]), skills, x["prompt"]))
    _, learned = r.taught("skills")
    seen = set()
    for g, n in r.TESTS.items():
        for c in w.cases(g, n, r.SEED):
            if c.request not in seen:
                seen.add(c.request)
                out.append(("personal", f"fast-{c.group}", c, learned, fast.prompt(learned, c)))
    return out


def one(job, ask) -> dict:
    where, kind, case, skills, prompt = job
    answer, secs = ask(prompt)
    second = []

    def again(msgs):
        text, s = ask(msgs)
        second.append((text, s))
        return text

    if kind == "fast-none":
        res, why = ("right", "") if answer.startswith("none") else ("wrong", "should have declined")
    else:
        res, why = fast.run(skills, case, answer, again)
    row = {"set": where, "kind": kind, "app": case.app, "request": case.request, "result": res, "why": why}
    return row | {"answer": answer, "repair": [t for t, _ in second], "s": round(secs + sum(s for _, s in second), 2)}


def main() -> None:
    how, model, path, tests, out = sys.argv[1:6]
    todo = jobs(tests)
    if how == "tinker":
        ask = tinker_asker(model, path)
        with ThreadPoolExecutor(24) as ex:
            rows = list(ex.map(lambda j: one(j, ask), todo))
    else:
        ask = local_asker(model, path)
        # The 95 first, then every fourth unseen request: enough for speed and for what compression costs.
        todo = [j for j in todo if j[0] == "personal"] + [j for j in todo if j[0] == "unseen"][::4]
        rows = [one(j, ask) for j in sorted(todo, key=lambda j: j[4][1]["content"])]
    with open(out, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in rows)
    for where in ("personal", "unseen"):
        mine = [x for x in rows if x["set"] == where]
        print(where, len(mine), dict(collections.Counter(x["result"] for x in mine)))
        for k in sorted({x["kind"] for x in mine}):
            print("  ", k, dict(collections.Counter(x["result"] for x in mine if x["kind"] == k)))
        if how == "local":
            print("   median s", statistics.median(x["s"] for x in mine), "slowest", max(x["s"] for x in mine))


if __name__ == "__main__":
    main()
