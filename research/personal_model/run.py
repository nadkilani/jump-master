"""Run one arm: `python run.py MODEL_DIR ARM OUT_DIR`. Arms: base, notes, skills, lora-N, skills+lora-N (N demos a kind),
skills+lora-Nx (a quarter of the N have an exception in them).

Writes OUT_DIR/<model>-<arm>.jsonl, one line a request, and prints the totals. `python run.py report OUT_DIR` compares.
"""

from __future__ import annotations

import json
import os
import random
import re
import resource
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "src")]

import model as m  # noqa: E402
import skills as sk  # noqa: E402
import world as w  # noqa: E402

TESTS = {"familiar": 5, "exception": 3, "moved": 3}  # requests for each of the nine kinds
SEED = 7


def step(line: str, names: dict[str, str]) -> tuple[str, str] | None:
    """A line as (verb, what it names), so `click #5`, `click @"File"` and the saved `click menuitem "File"` compare."""
    line = line.strip()
    if g := re.match(r"(click|double) #(\d+)$", line):
        line = f"{g[1]} {names.get(g[2], '')}"
    if g := re.match(r'(click|double) (?:@|\w+ )"(.*?)"', line):
        return g[1], g[2].casefold()
    if g := re.match(r'(type|open) "(.*)"$', line):
        return g[1], g[2].casefold()
    if g := re.match(r"press (.+)$", line):
        return "press", g[1].casefold()
    return None


def score_generic(item: dict, answer: str) -> tuple[str, str]:
    lines = [x for x in answer.splitlines() if x.strip() and x.strip() != "none"]
    got = [step(x, item["names"]) for x in lines]
    accept = [[step(x, item["names"]) for x in a] for a in item["accept"]]
    ok = got in [a for a in accept if None not in a]
    return ("right" if ok else "wrong"), "" if ok else answer[:200]


def taught(arm: str) -> tuple[list[w.Case], list[sk.Skill] | None]:
    """An arm's finished tasks, and the skills learned from the ones without an exception."""
    each = int(arm.rpartition("-")[2].rstrip("x")) if "lora" in arm else 4
    odd = each // 4 if arm.endswith("x") else 0
    plain = w.cases("demo", each - odd, SEED)
    return plain + w.cases("demo-odd", odd, SEED), sk.learn(plain) if arm.startswith("skills") else None


def run(path: str, arm: str, out: str) -> None:
    with open(os.path.join(HERE, "generic.json"), encoding="utf-8") as f:
        generic = json.load(f)
    name = os.path.basename(path.rstrip("/"))
    demos, learned = taught(arm)
    show = {"notes": arm == "notes", "skills": learned}
    net = m.Model(path)
    trained = {}
    if "lora" in arm:
        pairs = []
        for d in demos:
            answer = sk.call_for(learned, d) if learned else "\n".join(w.lines_for(d))
            pairs.append((m.prompt(d.screen()[0], d.request, d.app, **show), answer))
        trained = net.train(pairs, epochs=5 if len(demos) <= 4 * len(w.FAMILIES) else 3)
        print(arm, trained, flush=True)
    tests = [c for g, n in TESTS.items() for c in w.cases(g, n, SEED)]
    seen: set[str] = set()
    tests = [c for c in tests if c.request not in seen and not seen.add(c.request)]
    prompts = [m.prompt(c.screen()[0], c.request, c.app, **show) for c in tests]
    prompts += [m.prompt(g["screen"], g["request"], **show) for g in generic]
    start = time.time()
    answers = net.answer(prompts)
    took = time.time() - start
    rows = []
    for c, a in zip(tests, answers):
        result, why = m.score(c, a, learned)
        rows.append({"id": c.id, "group": c.group, "result": result, "why": why, "request": c.request, "answer": a})
    for g, a in zip(generic, answers[len(tests) :]):
        result, why = score_generic(g, a)
        rows.append(
            {
                "id": f"generic-{g['id']}",
                "group": "generic",
                "result": result,
                "why": why,
                "request": g["request"],
                "answer": a,
            }
        )
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, f"{name}-{arm}.jsonl"), "w", encoding="utf-8") as f:
        info = {
            "model": name,
            "arm": arm,
            "s_per_answer": round(took / len(prompts), 2),
            "peak_gb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6, 1),
        }
        f.write(json.dumps(info | trained) + "\n")
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    print(arm, table(rows), info, flush=True)


def rescore(out: str) -> None:
    """Judge the saved answers again, after a fix to the judge or the skill runner."""
    tests = {c.id: c for g, n in TESTS.items() for c in w.cases(g, n, SEED)}
    for f in sorted(os.listdir(out)):
        with open(os.path.join(out, f), encoding="utf-8") as fh:
            info, *rows = map(json.loads, fh)
        learned = taught(info["arm"])[1]
        for r in rows:
            if r["id"] in tests:
                result, r["why"] = m.score(tests[r["id"]], r["answer"], learned)
                if result != r["result"]:
                    print(f, r["id"], r["result"], "->", result)
                    r["result"] = result
        with open(os.path.join(out, f), "w", encoding="utf-8") as fh:
            fh.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in [info, *rows])


def table(rows: list[dict]) -> str:
    out = []
    for g in (*TESTS, "generic"):
        mine = [r["result"] for r in rows if r["group"] == g]
        out.append(f"{g} {mine.count('right')}/{len(mine)} (stopped {mine.count('stopped')})")
    return ", ".join(out)


def gain(a: list[dict], b: list[dict], groups: tuple[str, ...]) -> tuple[float, float, float]:
    """b minus a in points over the same requests, with a 95% interval from resampling the requests."""
    right = {r["id"]: r["result"] == "right" for r in a}
    d = [(r["result"] == "right") - right[r["id"]] for r in b if r["group"] in groups]
    rng = random.Random(0)
    means = sorted(sum(rng.choices(d, k=len(d))) / len(d) for _ in range(5000))
    return tuple(round(100 * x, 1) for x in (sum(d) / len(d), means[125], means[4874]))


def report(out: str) -> None:
    arms = {}
    for f in sorted(os.listdir(out)):
        with open(os.path.join(out, f), encoding="utf-8") as fh:
            info, *rows = map(json.loads, fh)
        arms[(info["model"], info["arm"])] = rows
        print(f"{info['model']} {info['arm']}: {table(rows)}; {info['s_per_answer']} s an answer")
    for name, arm in arms:
        if "lora" in arm:
            base = "skills" if arm.startswith("skills") else "notes"
            if (name, base) in arms:
                a, b = arms[(name, base)], arms[(name, arm)]
                print(f"{name} {arm} - {base}: personal {gain(a, b, tuple(TESTS))}, generic {gain(a, b, ('generic',))}")


if __name__ == "__main__":
    if sys.argv[1] in ("report", "rescore"):
        {"report": report, "rescore": rescore}[sys.argv[1]](sys.argv[2])
    else:
        run(*sys.argv[1:4])
