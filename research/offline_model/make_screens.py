"""GLM-5.3-Flash invents ordinary Windows screens and requests, then answers each twice; equal answers are kept.

`python make_screens.py FROM UNTIL OUT.json` with FIREWORKS_API_KEY set. The ones used are in screens.jsonl.
"""

import json
import random
import re
import time
import urllib.request
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "personal_model"), os.path.join(HERE, "..", "..", "src")]
from concurrent.futures import ThreadPoolExecutor  # noqa: E402
import model as m  # noqa: E402

K = """web shop product page in a browser;email inbox;email being written;File Explorer documents folder;File Explorer downloads;Windows Settings bluetooth;Windows Settings display;Windows Settings sound;Notepad with menus;Word document;Excel workbook;PowerPoint;PDF reader;photo viewer;music player;video site;chat app;video call;code editor;terminal window;calendar month view;online bank home;airline booking form;hotel search;map site;news site with links;forum thread;job application form;login page;save dialog;print dialog;open file dialog;delete confirmation dialog;task manager;app store;game launcher;paint program;zip tool;installer wizard;printer queue;weather site;recipe site;ticket site;dashboard with tabs;wiki article;search results page;contact form;survey page;account settings page;calculator""".split(
    ";"
)


def call(msgs, temp, js=False, mt=5000):
    b = dict(
        model="accounts/fireworks/models/glm-5p3-flash",
        messages=msgs,
        max_tokens=mt,
        temperature=temp,
        reasoning_effort="low",
    )
    if js:
        b["response_format"] = {"type": "json_object"}
    for k in range(6):
        try:
            q = urllib.request.Request(
                "https://api.fireworks.ai/inference/v1/chat/completions",
                json.dumps(b).encode(),
                {
                    "Content-Type": "application/json",
                    "Authorization": "Bearer " + os.environ["FIREWORKS_API_KEY"],
                    "User-Agent": "python",
                },
            )
            j = json.load(urllib.request.urlopen(q, timeout=30))
            U[0] += j["usage"]["prompt_tokens"]
            U[1] += j["usage"]["completion_tokens"]
            return j["choices"][0]["message"]["content"].strip()
        except Exception as e:
            ERR[str(e)[:60]] = ERR.get(str(e)[:60], 0) + 1
            time.sleep(2 * 2**k * random.uniform(0.5, 1))
    return ""


U = [0, 0]
ERR = {}


def one(i):
    p = f"""Invent what a screen reader would list for this Windows 11 window: {K[i % len(K)]}. Reply with one JSON object: {{"items":[["button","Back"],["field","Search"],["link","..."]],"requests":["..."]}}
items: 18 to 45 entries [role, name] in screen order, roles from button, field, link, tab, menuitem, checkbox, combobox, listitem, text, document. Include the window's own Minimize, Maximize, Close, realistic names, a few similar names.
requests: 12 different things a person says aloud to their PC on this screen: click something by its name or by a loose description, tick a box, type given words in a field, fill two or three fields, use a keyboard shortcut action (copy, undo, select all, find, new tab, print), open another common app by name, open a file or folder in the list, correct themselves mid-sentence, repeat a click a number of times, and two sentences that are talk to someone else and not for the PC. Speak naturally. Variety seed {i}."""
    try:
        d = json.loads(call([{"role": "user", "content": p}], 0.9, True, 2600))
        it = [(r, str(n).replace('"', "'")) for r, n in d["items"]]
        assert len(it) > 9
    except Exception:
        return []
    scr = "[Screen list] What is on screen now:\n" + "\n".join(f'#{k + 1} {r} "{n}"' for k, (r, n) in enumerate(it))
    out = []
    Q = [str(q) for q in d["requests"][:12]]
    with ThreadPoolExecutor(4) as e2:
        AA = list(e2.map(lambda z: call(m.prompt(scr, z[0]), z[1], mt=400), [(q, t) for q in Q for t in (0, 0.7)]))
    for n_, q in enumerate(Q):
        ps = m.prompt(scr, q)
        a = AA[2 * n_ : 2 * n_ + 2]
        L = [x.strip() for x in a[0].splitlines() if x.strip()]
        ok = (
            a[0]
            and a[0] == a[1]
            and all(
                re.match(r'^(click #\d+|double #\d+|click @".+"|type ".*"|press [\w+]+|open ".+"|none)$', x) for x in L
            )
            and all(int(n) <= len(it) for n in re.findall(r"#(\d+)", a[0]))
        )
        if ok:
            out.append(dict(kind="general", app=f"g{i}", prompt=ps, answer="\n".join(L)))
    return out


if __name__ == "__main__":
    a, b = map(int, sys.argv[1:3])
    T = time.time()
    from concurrent.futures import as_completed

    R = []
    with ThreadPoolExecutor(12) as ex:
        for f in as_completed([ex.submit(one, i) for i in range(a, b)]):
            R += f.result()
            json.dump(R, open(sys.argv[3], "w"))
    print(len(R), "kept of", (b - a) * 12, f"${U[0] * 0.15e-6 + U[1] * 0.5e-6:.3f} {time.time() - T:.0f}s", ERR)
