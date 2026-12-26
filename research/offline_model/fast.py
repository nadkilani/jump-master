"""A shorter way to ask for a saved skill, for PCs without a graphics card.

What stays the same for an app (its skills and the names of its controls) is read once and kept. For a request the
model reads only the request, and answers in a few words: `1 | taxi | 43 | Reimbursable=off`. When a control of the
skill is gone, one question asks what it is called now, and code repairs the skill.

`python fast.py OUT_DIR` writes train.json and tests.json (requests on the 14 apps kept out of training).
"""

import collections
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "personal_model"), os.path.join(HERE, "..", "..", "src")]
import model as m  # noqa: E402
import skills as sk  # noqa: E402
import world as w  # noqa: E402

CALL = """Pick the saved skill that does what the user asks and fill its blanks with words from the request. Answer on one line: the skill's number, then its blanks in order, with | between them.
- Write each blank as short as it can be. What a skill always sets needs no mention.
- If the request asks for something different this time, add it at the end as control=value. A checkbox is on or off. Another button is press=its name.
- If no skill does what is asked, answer: none"""

REPAIR = """An app was updated and some controls have new names. For each missing control, write one line: the old name = the name on screen that does its job now. If nothing does, write none after the =."""


def fixed(skills: list[sk.Skill], app: str, controls: list[tuple[str, str]]) -> str:
    """The part that is the same for every request in this app."""
    out = [f"App: {app}"]
    for n, s in enumerate((s for s in skills if s.app == app), 1):
        blanks = [c for k, c, v in s.steps if k == "field" and "{}" in v]
        around = {c: v.replace("{}", "...") for _, c, v in s.steps}
        named = [c if around[c] == "..." else f'{c} "{around[c]}"' for c in blanks]
        always = [f"{c}={v or 'press'}" for _, c, v in s.steps if "{}" not in v]
        out.append(f"Skill {n}: {' | '.join(named)}. Always: {', '.join(always)}")
        out += [f'  "{request}" -> {" | ".join([str(n), *(args[b] for b in blanks)])}' for request, args in s.examples]
    kinds = {"field": "Fields", "combobox": "Menus", "checkbox": "Checkboxes", "button": "Buttons"}
    for role, title in kinds.items():
        names = sorted(n for r, n in controls if r == role)
        if names:
            out.append(f"{title}: {', '.join(names)}")
    return "\n".join(out)


def prompt(skills: list[sk.Skill], case: w.Case) -> list[dict]:
    """The controls are the ones the app had when the skills were learned."""
    a = w.APPS[case.app]
    known = [("field", n) for n in a["fields"]] + [("combobox", n) for n in a["menus"]]
    known += [("checkbox", n) for n in a["checks"]] + [("button", n) for n in a["buttons"]]
    return [
        {"role": "system", "content": CALL},
        {"role": "user", "content": f"{fixed(skills, case.app, known)}\n\nRequest: {case.request}"},
    ]


def shorten(skills: list[sk.Skill], app: str, call: str) -> str:
    """`skill 1 {"Paid to": "taxi", "Reimbursable": false}` -> `1 | taxi | Reimbursable=off`."""
    n, _, rest = call.removeprefix("skill ").partition(" ")
    args = json.loads(rest)
    s = [s for s in skills if s.app == app][int(n) - 1]
    blanks = [c for k, c, v in s.steps if k == "field" and "{}" in v]
    parts = [n]
    for b in blanks:
        parts.append(str(args.pop(b)))
    parts += [f"{k}={'off' if v is False else v}" for k, v in args.items()]
    return " | ".join(parts)


def lengthen(skills: list[sk.Skill], app: str, answer: str) -> str | None:
    """Back to the call that `skills.run_call` runs; None when it is not one."""
    parts = [p.strip() for p in answer.strip().split("\n")[0].split("|")]
    mine = [s for s in skills if s.app == app]
    if not parts[0].isdigit() or not 0 < int(parts[0]) <= len(mine):
        return None
    s = mine[int(parts[0]) - 1]
    blanks = [c for k, c, v in s.steps if k == "field" and "{}" in v]
    if len(parts) - 1 < len(blanks):
        return None
    args = dict(zip(blanks, parts[1:]))
    for p in parts[1 + len(blanks) :]:
        c, eq, v = p.partition("=")
        if not eq:
            return None
        args[c.strip()] = v.strip()
    return f"skill {parts[0]} {json.dumps(args)}"


def missing(skills: list[sk.Skill], case: w.Case, call: str) -> list[str]:
    """The controls this call needs that are not on screen."""
    s = [s for s in skills if s.app == case.app][int(call.split()[1]) - 1]
    args = json.loads(call.split(" ", 2)[2])
    press = args.pop("press", None)
    need = [press if k == "button" and press else c for k, c, _ in s.steps if str(args.get(c)) != "off"]
    need += [c for c in args if c not in need and str(args[c]) != "off"]
    here = {e["title"] for e in case.elements}
    return [c for c in need if c not in here]


def repair_prompt(gone: list[str], case: w.Case) -> list[dict]:
    here = [f"{e['role']} {e['title']}" for e in case.elements if e["role"] != "text"]
    ask = f"App: {case.app}\nOn screen now: {', '.join(here)}\nMissing: {', '.join(gone)}"
    return [{"role": "system", "content": REPAIR}, {"role": "user", "content": ask}]


def renames(answer: str) -> dict[str, str]:
    pairs = (x.split(" = ", 1) for x in answer.splitlines() if " = " in x)
    return {a.strip(): b.strip() for a, b in pairs if b.strip().casefold() != "none"}


def repaired(skills: list[sk.Skill], call: str, names: dict[str, str]) -> tuple[list[sk.Skill], str]:
    """The skills and the call with the new names."""
    new = [sk.Skill(s.app, s.examples, [(k, names.get(c, c), v) for k, c, v in s.steps]) for s in skills]
    head, args = call.rsplit(" {", 1)[0], json.loads("{" + call.split(" {", 1)[1])
    args = {names.get(k, k): (names.get(v, v) if k == "press" else v) for k, v in args.items()}
    return new, f"{head} {json.dumps(args)}"


def run(skills: list[sk.Skill], case: w.Case, answer: str, ask) -> tuple[str, str]:
    """Score one answer. `ask(messages)` is called once when a control is gone."""
    call = lengthen(skills, case.app, answer)
    if call is None:
        return "stopped", f"not a call: {answer[:120]}"
    gone = missing(skills, case, call)
    if gone:
        names = renames(ask(repair_prompt(gone, case)))
        here = {e["title"] for e in case.elements}
        if any(names.get(c) not in here for c in gone):
            return "stopped", f"no new name for {gone}: {names}"
        skills, call = repaired(skills, call, names)
    return m.score(case, call, skills)


def _cap(t: str) -> str:
    return t[0].upper() + t[1:]


class Maker:
    """Requests for one invented app, from apps.jsonl."""

    def __init__(self, spec: dict, rng: random.Random):
        self.s, self.rng, self.app = spec, rng, spec["app"]
        w.APPS[self.app] = {k: spec[k] for k in ("fields", "menus", "checks", "buttons")}
        w.RENAMED[self.app] = spec["renamed"]
        demos = []
        for f in spec["families"]:
            for i in range(rng.choice([3, 4, 4, 5])):
                slots = {k: rng.choice(v[0]) for k, v in f["slots"].items()}
                steps = [(k, c, v.format(**slots)) for k, c, v in f["steps"]]
                text = _cap(f["demo"][i % len(f["demo"])].format(**slots))
                demos.append(w.Case("d", "demo", f["when"], self.app, text, [], {}, steps))
        rng.shuffle(demos)
        self.skills = sk.learn(demos)

    def case(self, f: dict, group: str, words: list[str], odd: list) -> w.Case:
        rng = self.rng
        slots = {k: rng.choice(v[1]) for k, v in f["slots"].items()}
        text = _cap(rng.choice(words).format(**slots))
        steps = [(k, c, v.format(**slots)) for k, c, v in f["steps"]]
        usual = {("button" if k == "button" else c): (c if k == "button" else v) for k, c, v in steps}
        want = dict(usual)
        for extra, change in odd:
            if any(want.get(c) != usual.get(c) for c in change):
                continue
            text = text.rstrip() + extra
            for c, v in change.items():
                if v is None:
                    want.pop(c, None)
                else:
                    want[c] = v
        ren = self.s["renamed"] if group == "moved" else {}
        return w.Case("t", group, f["when"], self.app, text, w._controls(self.app, rng, ren), want, steps)

    def moved(self, c: w.Case) -> w.Case:
        """The same request, right on the changed screen."""
        ren = self.s["renamed"]
        want = {
            ("button" if k == "button" else ren.get(k, k)): (ren.get(v, v) if k == "button" else v)
            for k, v in c.want.items()
        }
        return w.Case(c.id, c.group, c.family, c.app, c.request, c.elements, want, c.steps)


def main(out: str) -> None:
    rng = random.Random(21)
    with open(os.path.join(HERE, "apps.jsonl"), encoding="utf-8") as f:
        specs = [json.loads(x) for x in f]
    specs = [s for s in specs if s["app"] not in w.APPS]
    random.Random(11).shuffle(specs)  # the split of make_examples.py: the last 14 apps are never trained on
    train, tests, bad = [], [], collections.Counter()
    for i, s in enumerate(specs):
        held = i >= len(specs) - 14
        a = Maker(s, rng)
        for f in s["families"]:
            plan = ["familiar", "exception"] * (4 if held else 6) + ["moved"] * (4 if held else 3)
            for group in plan:
                odds = f["odd"] + f["odd2"]
                odd = rng.sample(odds, rng.choice([1, 1, 1, 2])) if group == "exception" else []
                if group == "moved" and rng.random() < 0.3:
                    odd = rng.sample(odds, 1)
                c = a.case(f, group, f["test"] + ([] if held else f["demo"]), odd)
                try:
                    call = sk.call_for(a.skills, c)
                except ValueError:
                    bad["no skill"] += 1
                    continue
                short = shorten(a.skills, a.app, call)
                if group == "moved":
                    c = a.moved(c)
                gone = missing(a.skills, c, lengthen(a.skills, a.app, short) or call)
                fix = "\n".join(f"{g} = {s['renamed'].get(g, 'none')}" for g in gone)
                if run(a.skills, c, short, lambda _, fix=fix: fix)[0] != "right":
                    bad[group] += 1
                    continue
                kind = f"fast-{group}"
                if held:
                    tests.append({"kind": kind, "app": a.app, "case": c.__dict__, "prompt": prompt(a.skills, c)})
                    continue
                train.append({"kind": kind, "app": a.app, "prompt": prompt(a.skills, c), "answer": short})
                if gone:
                    train.append({"kind": "repair", "app": a.app, "prompt": repair_prompt(gone, c), "answer": fix})
        for text in [t for t, _ in s["plain"][:3]] + s["noise"][:2]:
            c = w.Case("n", "none", "", a.app, text, w._controls(a.app, rng, {}), {}, [])
            row = {"kind": "fast-none", "app": a.app, "prompt": prompt(a.skills, c)}
            if held:
                tests.append(row | {"case": c.__dict__})
            else:
                train.append(row | {"answer": "none"})
        if held:
            for t in tests:
                if t["app"] == a.app:
                    t["skills"] = [s.__dict__ for s in a.skills]
                    t["spec"], t["renamed"] = w.APPS[a.app], w.RENAMED[a.app]

    def key(x: dict) -> str:
        return re.sub(r"\W+", " ", x["prompt"][1]["content"].rsplit("Request: ", 1)[-1].casefold())

    asked, names = {key(x) for x in train}, {x["app"] for x in train}
    # An unseen test is a new app with a new name and a request that is not in training word for word.
    tests = [x for x in tests if x["app"] not in names and key(x) not in asked]
    ours = [c.request for g, n in (("familiar", 5), ("exception", 3), ("moved", 3)) for c in w.cases(g, n, 7)]
    if leaked := [t for t in ours if re.sub(r"\W+", " ", t.casefold()) in asked]:
        raise SystemExit(f"test requests in the training data: {leaked}")
    os.makedirs(out, exist_ok=True)
    for name, rows in (("train", train), ("tests", tests)):
        with open(os.path.join(out, name + ".json"), "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False)
    count = {n: dict(collections.Counter(x["kind"] for x in r)) for n, r in (("train", train), ("tests", tests))}
    print(count, "dropped", dict(bad))


if __name__ == "__main__":
    main(sys.argv[1])
