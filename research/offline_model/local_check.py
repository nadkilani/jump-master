"""The compressed model plus the trained add-on on this PC's CPU, through llama-cpp-python.

`python local_check.py BASE.gguf ADDON.gguf|- TAG`. Skills for all 95 personal requests, notes for the ones where the
skill stopped, and the 23 general ones. The fixed part of the prompt is read once and restored for each request.
"""

import json
import time
from collections import Counter
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "personal_model"), os.path.join(HERE, "..", "..", "src")]
import run as r  # noqa: E402
import model as m  # noqa: E402
import world as w  # noqa: E402
from llama_cpp import Llama  # noqa: E402

base, lora, tag = sys.argv[1:4]
lim = int(sys.argv[4]) if len(sys.argv) > 4 else 999
L = Llama(base, lora_path=None if lora == "-" else lora, n_ctx=2048, n_threads=4, verbose=False)
_, lr = r.taught("skills")
G = json.load(open(os.path.join(HERE, "..", "personal_model", "generic.json"), encoding="utf-8"))
tests, seen = [], set()
for g, n in r.TESTS.items():
    for c in w.cases(g, n, r.SEED):
        if c.request not in seen:
            seen.add(c.request)
            tests.append(c)
jobs = (
    [("skills", c, m.prompt(c.screen()[0], c.request, c.app, skills=lr)) for c in tests]
    + [("generic", g, m.prompt(g["screen"], g["request"])) for g in G]
    + [("notes", c, m.prompt(c.screen()[0], c.request, c.app, notes=True)) for c in tests if c.group == "moved"]
)
if lim < 999:
    jobs = jobs[:: len(jobs) // lim]
jobs.sort(key=lambda j: j[2][1]["content"].split("[Screen list]")[0] + j[0])
S = {}
rows = []
T = []
for kind, c, p in jobs:
    u = p[1]["content"]
    k = max(0, u.find("[Screen list]"))
    a = "<|im_start|>system\n" + p[0]["content"] + "<|im_end|>\n<|im_start|>user\n" + u[:k]
    b = u[k:] + "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
    if S.get("a") != a:
        L.reset()
        L.eval(L.tokenize(a.encode(), special=True))
        S = {"a": a, "s": L.save_state()}
    else:
        L.load_state(S["s"])
    t = time.time()
    L.eval(L.tokenize(b.encode(), special=True, add_bos=False))
    out = []
    while len(out) < 220:
        x = L.sample(temp=0.0)
        if L.detokenize([x], special=True) in (b"<|im_end|>", b"<|endoftext|>"):
            break
        out.append(x)
        L.eval([x])
    ans = L.detokenize(out).decode().strip()
    T.append(time.time() - t)
    res, why = r.score_generic(c, ans) if kind == "generic" else m.score(c, ans, lr if kind == "skills" else None)
    rows.append(
        dict(
            kind=kind,
            id=c["id"] if kind == "generic" else c.id,
            group="generic" if kind == "generic" else c.group,
            result=res,
            why=why,
            answer=ans,
            s=round(T[-1], 1),
        )
    )
    open(f"local-{tag}.jsonl", "w").write("".join(json.dumps(x) + "\n" for x in rows))
nd = {x["id"]: x for x in rows if x["kind"] == "notes"}
P = [(nd.get(x["id"], x) if x["result"] == "stopped" else x) for x in rows if x["kind"] == "skills"]
print(
    tag,
    "personal",
    Counter(x["result"] for x in P),
    Counter((x["group"], x["result"]) for x in P),
    "generic",
    Counter(x["result"] for x in rows if x["kind"] == "generic"),
    "median s",
    sorted(T)[len(T) // 2],
    "p90",
    round(sorted(T)[int(len(T) * 0.9)], 1),
)
