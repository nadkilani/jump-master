"""Score a model on Tinker with the tests of ../personal_model: `python tinker_check.py MODEL TAG [tinker://PATH]`."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "personal_model"), os.path.join(HERE, "..", "..", "src")]
import run as r  # noqa: E402
import model as m  # noqa: E402
import world as w  # noqa: E402
import tinker  # noqa: E402
from tinker import types  # noqa: E402
from transformers import AutoTokenizer  # noqa: E402

name, tag = sys.argv[1], sys.argv[2]
path = sys.argv[3] if len(sys.argv) > 3 else None
tok = AutoTokenizer.from_pretrained(name.split(":")[0])


def text(msgs):
    t = tok.apply_chat_template(
        msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False, reasoning_effort="none"
    )
    return t + ("<|message_model|><|content_text|>" if "Inkling" in name else "")


if __name__ == "__main__":
    print(repr(text([{"role": "system", "content": "S"}, {"role": "user", "content": "U"}])))
    svc = tinker.ServiceClient()
    s = svc.create_sampling_client(model_path=path) if path else svc.create_sampling_client(base_model=name)
    end = "<|end_message|>" if "Inkling" in name else "<|im_end|>"
    stop = [tok.convert_tokens_to_ids(end)]
    _, learned = r.taught("skills")
    G = json.load(open(os.path.join(HERE, "..", "personal_model", "generic.json"), encoding="utf-8"))
    tests, seen = [], set()
    for g, n in r.TESTS.items():
        for c in w.cases(g, n, r.SEED):
            if c.request not in seen:
                seen.add(c.request)
                tests.append(c)
    T0 = time.time()
    toks = [0, 0]

    def ev(arm):
        show = {"notes": {"notes": True}, "skills": {"skills": learned}}[arm]
        P = [m.prompt(c.screen()[0], c.request, c.app, **show) for c in tests] + (
            [m.prompt(g["screen"], g["request"]) for g in G] if arm == "notes" else []
        )

        def one(p):
            ids = tok(text(p), add_special_tokens=False).input_ids
            o = (
                s.sample(
                    prompt=types.ModelInput.from_ints(ids),
                    num_samples=1,
                    sampling_params=types.SamplingParams(max_tokens=300, temperature=0.0, stop=stop),
                )
                .result()
                .sequences[0]
                .tokens
            )
            toks[0] += len(ids)
            toks[1] += len(o)
            return tok.decode(o, skip_special_tokens=True).strip()

        with ThreadPoolExecutor(24) as ex:
            A = list(ex.map(one, P))
        rows = []
        for c, a in zip(tests, A):
            res, why = m.score(c, a, learned if arm == "skills" else None)
            rows.append(dict(id=c.id, group=c.group, result=res, why=why, request=c.request, answer=a))
        for g, a in zip(G, A[len(tests) :]):
            res, why = r.score_generic(g, a)
            rows.append(
                dict(id=f"generic-{g['id']}", group="generic", result=res, why=why, request=g["request"], answer=a)
            )
        open(f"{tag}-{arm}.jsonl", "w").write(
            json.dumps(dict(model=name, arm=arm)) + "\n" + "".join(json.dumps(x) + "\n" for x in rows)
        )
        return rows

    with ThreadPoolExecutor(2) as ex:
        n, k = ex.map(ev, ("notes", "skills"))
    print(tag, "notes", r.table(n))
    print(tag, "skills", r.table(k))
    nd = {x["id"]: x for x in n}
    c = [(nd[x["id"]] if x["result"] == "stopped" else x)["result"] for x in k if x["group"] != "generic"]
    print(
        tag,
        "skills>notes",
        c.count("right"),
        "/",
        len(c),
        "wrong",
        c.count("wrong"),
        "| tokens",
        toks,
        f"{time.time() - T0:.0f}s",
    )
