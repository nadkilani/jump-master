"""GLM-5.3-Flash (MIT licence) invents small apps and a person's habits in them; code checks every one.

`python make_apps.py UNTIL OUT.json [FROM]` with FIREWORKS_API_KEY set. The 207 apps used are in apps.jsonl.
"""

import json
import os
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

DOM = """pet clinic intake;recipe box;gym class booking;library loans;plant care log;car service history;invoice maker;support ticket desk;rental property manager;music lesson planner;warehouse stock count;hotel front desk;bug tracker;print shop orders;school attendance;medication reminder;wine cellar;photo tagging tool;podcast episode planner;charity donations;volunteer roster;delivery dispatch;classroom gradebook;restaurant reservations;bakery orders;garden center stock;film festival entries;real estate listings;job applicant tracker;IT asset register;visitor sign-in;timesheet;parking permits;lab sample log;event ticketing;newsletter composer;email composer;chat status settings;display settings;printer dialog;backup tool;password-free wifi setup;video export dialog;music player playlist editor;file rename tool;spreadsheet chart dialog;slide layout dialog;map route planner;weather alert setup;alarm clock;fitness diary;sleep diary;water intake log;language flashcards;book reading log;genealogy records;coin collection;sewing pattern library;fishing log;bird sightings;running races;bike repair shop;boat rental;ski lesson booking;daycare check-in;dentist recall list;optician orders;pharmacy refills;insurance claims;legal matter intake;translation jobs;freelance proposals;ad campaign setup;survey builder;product review queue;returns desk;gift registry;wedding guest list;moving checklist;home inventory;chore chart;allowance tracker;carpool planner;sports team lineup;referee reports;chess club ladder;theatre props;costume rental;museum loans;art commissions;tattoo studio bookings;hair salon;massage clinic;cleaning service jobs;pool maintenance;solar install jobs;farm harvest log;beekeeping log;dog walking rounds;kennel bookings;aquarium log""".split(
    ";"
)
SHAPE = """{"app":"Car Wash Desk","fields":["Plate","Customer","Phone","Remark"],"menus":{"Package":["Basic","Shine","Full"],"Bay":["1","2","3"]},"checks":["Loyalty points","Interior"],"buttons":["Queue car","Charge now","Clear"],
"renamed":{"Queue car":"Add to queue","Plate":"License plate"},
"families":[{"when":"a regular comes in","note":"Regulars: Package is Shine, Remark is \\"regular\\" and the first name, tick Loyalty points, then Queue car.",
"slots":{"name":{"a":["Rosa","Ben Ode","Mick","Tara","Lou"],"b":["Ivo","Pam Reed","Sasha","Neil"]},"plate":{"a":["KLM 204","7TRX91","BD51 SMR","PLX-88"],"b":["ZET 310","4HGA22","WX70 LKA"]}},
"demo":["{name} is here again, plate {plate}.","Regular wash for {name}, {plate}.","Queue {name} with {plate}.","{plate} just pulled in, it's {name}."],
"test":["Put {name} in line, the car is {plate}.","{name} came back with {plate}.","Usual for {name}, plate {plate}."],
"steps":[["field","Plate","{plate}"],["field","Customer","{name}"],["menu","Package","Shine"],["field","Remark","regular {name}"],["check","Loyalty points","on"],["button","Queue car",""]],
"odd":[{"say":"Give them the Full package today.","change":{"Package":"Full"}},{"say":"No loyalty points this time.","change":{"Loyalty points":null}},{"say":"Charge it now.","change":{"button":"Charge now"}},{"say":"The phone is 555 0148.","change":{"Phone":"555 0148"}},{"say":"Do the interior too.","change":{"Interior":"on"}}],
"odd2":[{"say":"Send it to bay 2.","change":{"Bay":"2"}},{"say":"Skip the points.","change":{"Loyalty points":null}},{"say":"Write scratched door as the remark.","change":{"Remark":"scratched door"}}]}],
"plain":[{"say":"Choose the Basic package.","steps":[["menu","Package","Basic"]]},{"say":"Put Dee Hall as the customer and tick interior.","steps":[["field","Customer","Dee Hall"],["check","Interior","on"]]},{"say":"Clear this.","steps":[["button","Clear",""]]}],
"noise":["Hang on, I'm on the phone.","Did you eat already?","That was a long day."]}"""


def ask(i):
    d = DOM[i % len(DOM)]
    p = f"""Do not reuse the car wash example. Invent a realistic small desktop app window for: {d}. Then invent one person's habits in it. Reply with ONE JSON object only, in this shape:
{SHAPE}
Rules: 3 families, each with 3 to 6 steps, ending in exactly one button step. Every family sets at least two things the request does NOT mention (that is the habit). Steps use only controls that exist; menu values must be one of its choices; checkbox value is "on". Slots: 1 to 3 per family, each with "a" (5 values) and "b" (4 other values). EVERY slot must be used in a step AND in every one of the demo and test sentences. "note" is the person's own short rule in one line; it must name every fixed value, every ticked checkbox and the final button exactly. 5 odd and 4 odd2 for each family: natural, varied, some change a menu, some a field, some untick a checkbox the habit ticks (value null), some press another button (key "button", value the button name). An odd sentence states the new value in the exact words of the value. 8 plain requests: some a single click, some tick one box, some fill several fields, some choose in a menu; never use a value not said. renamed: 2 or 3 controls. No expense, calendar, contacts or to-do apps. Use varied people, places and number formats. Variety seed {i}."""
    body = dict(
        model="accounts/fireworks/models/glm-5p3-flash",
        messages=[{"role": "user", "content": p}],
        max_tokens=9000,
        temperature=0.9,
        reasoning_effort="low",
        response_format={"type": "json_object"},
    )
    for k in range(3):
        try:
            q = urllib.request.Request(
                "https://api.fireworks.ai/inference/v1/chat/completions",
                json.dumps(body).encode(),
                {
                    "Content-Type": "application/json",
                    "Authorization": "Bearer " + os.environ["FIREWORKS_API_KEY"],
                    "User-Agent": "python",
                },
            )
            j = json.load(urllib.request.urlopen(q, timeout=120))
            return i, json.loads(j["choices"][0]["message"]["content"]), j["usage"]
        except Exception as e:
            err = str(e)[:150]
            time.sleep(2 + 3 * k)
    return i, None, err


def whole(sentences, slots):
    """The sentences that name every slot."""
    return [t for t in sentences if set(re.findall(r"\{(\w+)\}", t)) == slots]


def differs(odd, base, btn):
    """An exception must change something the habit does; unticking must undo one of its ticks."""
    return all(
        (c == "button" and v != btn)
        or (v is None and c in base)
        or (c != "button" and v is not None and base.get(c) != v)
        for c, v in odd[1].items()
    )


def clean(s):
    """Keep the parts of an invented app that the simulator can run; raise when too little is left."""
    F, M, C, B = set(s["fields"]), s["menus"], set(s["checks"]), set(s["buttons"])
    allc = F | set(M) | C | B
    assert len(allc) == len(F) + len(M) + len(C) + len(B)

    def okstep(k, c, v):
        return (
            (k == "field" and c in F and v)
            or (k == "menu" and c in M and v in M[c])
            or (k == "check" and c in C)
            or (k == "button" and c in B)
        )

    def okodd(o):
        for c, v in o[1].items():
            if c == "button":
                if v not in B:
                    return False
            elif v is None:
                if c not in C:
                    return False
            elif c in M:
                if v not in M[c]:
                    return False
            elif c in C:
                if v != "on":
                    return False
            elif c in F:
                if str(v).lower() not in o[0].lower():
                    return False
            else:
                return False
        return bool(o[1])

    fam = []
    for f in s["families"]:
        try:
            f["slots"] = {
                k: ([v["a"], v["b"]] if isinstance(v, dict) else v if isinstance(v[0], list) else [v[::2], v[1::2]])
                for k, v in f["slots"].items()
            }
            f["odd"] = [(o["say"], o["change"]) for o in f["odd"]]
            f["odd2"] = [(o["say"], o["change"]) for o in f["odd2"]]
            sl0 = set(f["slots"])
            f["demo"], f["test"] = whole(f["demo"], sl0), whole(f["test"], sl0)
            st = [tuple(map(str, x)) for x in f["steps"]]
            assert (
                all(okstep(*x) for x in st)
                and [x[0] for x in st].count("button") == 1
                and st[-1][0] == "button"
                and len({x[1] for x in st}) == len(st)
            )
            sl = set(f["slots"])
            used = set(re.findall(r"\{(\w+)\}", " ".join(x[2] for x in st)))
            assert (
                sl == used
                and sl
                and all(set(re.findall(r"\{(\w+)\}", t)) == sl for t in f["demo"] + f["test"])
                and len(f["demo"]) >= 3
                and len(f["test"]) >= 2
            )
            assert all(len(v) == 2 and len(v[0]) >= 3 and len(v[1]) >= 3 for v in f["slots"].values())
            f["steps"] = st
            f["odd"] = [(" " + o[0].strip(), o[1]) for o in f["odd"] if okodd(o)]
            f["odd2"] = [(" " + o[0].strip(), o[1]) for o in f["odd2"] if okodd(o)]
            # an exception must change something; unticking must undo a tick of the habit
            base = {c: v for k, c, v in st if k != "button"}
            btn = st[-1][1]
            f["odd"] = [o for o in f["odd"] if differs(o, base, btn)]
            f["odd2"] = [o for o in f["odd2"] if differs(o, base, btn)]
            assert len(f["odd"]) >= 2 and len(f["odd2"]) >= 1
            low = f["note"].lower()
            f["note_ok"] = all(
                c.lower() in low and v.lower() in low.replace("tick", "on") for k, c, v in st if "{" not in v
            )
            fam.append(f)
        except Exception:
            pass
    s["families"] = fam
    assert fam
    pl = []
    for p in s.get("plain", []):
        try:
            t, st = p["say"], p["steps"]
            st = [tuple(map(lambda x: "" if x is None else str(x), x)) for x in st]
            if all(okstep(*x) for x in st) and all(k != "field" or v.lower() in t.lower() for k, c, v in st):
                pl.append((t, st))
        except Exception:
            pass
    s["plain"] = pl
    s["renamed"] = {a: b for a, b in s["renamed"].items() if a in allc and b not in allc}
    return s


if __name__ == "__main__":
    n = int(sys.argv[1])
    T = time.time()
    good = []
    bad = 0
    u = [0, 0]
    with ThreadPoolExecutor(30) as ex:
        for i, s, x in ex.map(ask, range(int(sys.argv[3]) if len(sys.argv) > 3 else 0, n)):
            if s is None:
                bad += 1
                print("fail", i, x) if bad < 4 else None
                continue
            u[0] += x["prompt_tokens"]
            u[1] += x["completion_tokens"]
            try:
                s = clean(s)
                s["id"] = i
                good.append(s)
            except Exception:
                bad += 1
    json.dump(good, open(sys.argv[2], "w"))
    print(
        len(good),
        "apps",
        sum(len(s["families"]) for s in good),
        "habits",
        sum(len(s["plain"]) for s in good),
        "plain; bad",
        bad,
        "tokens",
        u,
        f"${u[0] * 0.15e-6 + u[1] * 0.5e-6:.3f}",
        f"{time.time() - T:.0f}s",
    )
