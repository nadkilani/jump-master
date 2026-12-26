"""Training pairs from the made-up apps, in the repo's own prompt formats, with answers made by the repo's own code."""

import collections
import json
import random
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "personal_model"), os.path.join(HERE, "..", "..", "src")]
import world as w  # noqa: E402
import skills as sk  # noqa: E402
import model as m  # noqa: E402

rng = random.Random(11)
specs = [json.loads(x) for x in open(os.path.join(HERE, "apps.jsonl"), encoding="utf-8")]
BAD = set(w.APPS)
specs = [s for s in specs if s["app"] not in BAD]


def fmt(t, s):
    x = t.format(**s)
    return x[0].upper() + x[1:]


def note(f):
    if f["note_ok"] and rng.random() < 0.7:
        return f["note"]
    p = []
    for k, c, v in f["steps"]:
        v = v.replace("{", "the ").replace("}", "")
        if k == "field":
            p.append(f"{c} is {v}" if v.startswith("the ") and " " not in v[4:] else f'{c} is "{v}"')
        elif k == "menu":
            p.append(rng.choice([f"{c} is {v}", f"set {c} to {v}"]))
        elif k == "check":
            p.append(rng.choice([f"tick {c}", f"{c} is on"]))
        else:
            end = c
    return f"When {f['when'].removeprefix('when ').rstrip('.')}: {', '.join(p)}{rng.choice([', then ' + end + '.', '. Finish with ' + end + '.'])}"


def build(s, out):
    app = s["app"]
    w.APPS[app] = {k: s[k] for k in ("fields", "menus", "checks", "buttons")}
    w.RENAMED[app] = s["renamed"]
    fams = s["families"]
    w.NOTES[app] = [note(f) for f in fams]
    demos = []
    for f in fams:
        for i in range(rng.choice([3, 4, 4, 5])):
            sl = {k: rng.choice(v[0]) for k, v in f["slots"].items()}
            st = [(k, c, v.format(**sl)) for k, c, v in f["steps"]]
            demos.append(
                w.Case(
                    "d",
                    "demo",
                    f["when"],
                    app,
                    fmt(f["demo"][i % len(f["demo"])], sl),
                    w._controls(app, rng, {}),
                    {},
                    st,
                )
            )
    rng.shuffle(demos)
    learned = sk.learn(demos)

    def case(f, moved, odd):
        sl = {k: rng.choice(v[1]) for k, v in f["slots"].items()}
        t = fmt(rng.choice(f["test"] + f["demo"]), sl)
        st = [(k, c, v.format(**sl)) for k, c, v in f["steps"]]
        want = {("button" if k == "button" else c): (c if k == "button" else v) for k, c, v in st}
        if odd:
            for x, ch in rng.sample(f["odd"] + f["odd2"], rng.choice([1, 1, 1, 2])):
                if any(
                    want.get(c)
                    != dict((("button" if k == "button" else c0), (c0 if k == "button" else v)) for k, c0, v in st).get(
                        c
                    )
                    for c in ch
                ):
                    continue
                t = t.rstrip() + x
                for c, v in ch.items():
                    if v is None:
                        want.pop(c, None)
                    else:
                        want[c] = v
        ren = s["renamed"] if moved else {}
        return w.Case(
            "t", "moved" if moved else "familiar", f["when"], app, t, w._controls(app, rng, ren), want, st
        ), ren

    def direct(c, ren):
        order = [x for x in c.steps if x[0] != "button"]
        kinds = {
            **{x: "field" for x in s["fields"]},
            **{x: "menu" for x in s["menus"]},
            **{x: "check" for x in s["checks"]},
        }
        names = [x[1] for x in order] + [x for x in c.want if x != "button" and x not in [y[1] for y in order]]
        st = [(kinds[n], ren.get(n, n), c.want[n]) for n in names if n in c.want] + [
            ("button", ren.get(c.want["button"], c.want["button"]), "")
        ]
        want = {
            ("button" if k == "button" else ren.get(k, k)): (ren.get(v, v) if k == "button" else v)
            for k, v in c.want.items()
        }
        c = w.Case(c.id, c.group, c.family, app, c.request, c.elements, want, c.steps)
        ans = "\n".join(w.lines_for(c, st))
        return c, ans

    def add(kind, p, a):
        out.append(dict(kind=kind, app=app, prompt=p, answer=a))

    for f in fams:
        for j in range(4):  # skills
            c, _ = case(f, False, j % 2 == 1 or rng.random() < 0.3)
            try:
                a = sk.call_for(learned, c)
            except ValueError:
                continue
            if m.score(c, a, learned)[0] != "right":
                bad["skill"] += 1
                continue
            add("skill-odd" if j % 2 else "skill", m.prompt(c.screen()[0], c.request, app, skills=learned), a)
        for j in range(4):  # notes, half on a changed screen
            c, ren = case(f, j % 2 == 1, j >= 2)
            c, a = direct(c, ren)
            if m.score(c, a, None)[0] != "right":
                bad["note"] += 1
                continue
            add("note-moved" if j % 2 else "note", m.prompt(c.screen()[0], c.request, app, notes=True), a)
    for t, st in s["plain"]:  # no habit needed
        el = w._controls(app, rng, {})
        c = w.Case("p", "plain", "", app, t, el, {}, st)
        add("plain", m.prompt(c.screen()[0], t, app, notes=rng.random() < 0.4), "\n".join(w.lines_for(c, st)))
        if rng.random() < 0.25:
            add("skill-none", m.prompt(c.screen()[0], t, app, skills=learned), "none")
    for t in s["noise"][:3]:
        c = w.Case("n", "n", "", app, t, w._controls(app, rng, {}), {}, [])
        add("none", m.prompt(c.screen()[0], t, app, notes=rng.random() < 0.5), "none")


bad = collections.Counter()
train, dev, general = [], [], []
rng.shuffle(specs)
cut = len(specs) - 14
for i, s in enumerate(specs):
    try:
        build(s, train if i < cut else dev)
    except Exception as e:
        bad[type(e).__name__ + str(e)[:50]] += 1
for x in open(os.path.join(HERE, "screens.jsonl"), encoding="utf-8"):
    x = json.loads(x)
    if int(x["id"][1:]) % 12:
        general += [
            dict(
                kind="general",
                app=x["id"],
                prompt=[
                    {"role": "system", "content": m.SYSTEM},
                    {"role": "user", "content": x["screen"] + "\n\nRequest: " + q},
                ],
                answer=a,
            )
            for q, a in x["requests"]
        ]
# No request of ../personal_model's tests may be in here: the first training run had one, "open Calculator".
norm = {x["prompt"][1]["content"].rsplit("Request: ", 1)[1].lower().strip(" .") for x in train + general}
with open(os.path.join(HERE, "..", "personal_model", "generic.json"), encoding="utf-8") as f:
    tests = [g["request"] for g in json.load(f)]
tests += [c.request for g, n in (("familiar", 5), ("exception", 3), ("moved", 3)) for c in w.cases(g, n, 7)]
leaked = [t for t in tests if t.lower().strip(" .") in norm]
if leaked:
    raise SystemExit(f"test requests in the training data: {leaked}")
json.dump(train, open("train.json", "w"))
json.dump(dev, open("dev.json", "w"))
json.dump(general, open("general.json", "w"))
print(
    len(specs),
    "apps ->",
    len(train),
    "train",
    len(dev),
    "dev",
    dict(collections.Counter(x["kind"] for x in train)),
    "dropped",
    dict(bad),
)
