"""Isolated synthetic receipt test. No desktop input or model-supplied authorization."""

import json
from pathlib import Path
import random
import sys
import time

from playwright.sync_api import sync_playwright

from engine import Scope, Specialist, HERE
from render import blank
from scenes import DEV, install
from glyphs import LABELS

ARMS = ("reactive", "eager", "stable")
MODES = (
    "stable",
    "stable",
    "stable",
    "stable",
    "move",
    "change",
    "cancel",
    "private",
    "covered",
    "absent",
    "duplicate",
    "late_stop",
)
# Deliberately deterministic, offline. Only this trusted test fixture knows the
# independently requested action, and the verifier never delegates permission.
GATE = """({point, label, ticket, mode}) => {
    const [x,y]=point;
    if(mode==='late_stop') window.revoked=true;
    if(mode==='covered'){
        const cover=document.createElement('div');
        cover.style='position:fixed;inset:0;z-index:9999';
        document.body.append(cover);
    }
    if(mode==='duplicate'){
        const original=document.querySelector('button[data-label="'+label+'"]');
        document.body.append(original.cloneNode(true));
    }
    if (window.revoked || window.ticket!==ticket || window.goal!==label ||
        window.receipts.length || document.visibilityState!=='visible') return 'revoked';
    const buttons=[...document.querySelectorAll('button')].filter(b=>b.dataset.label===label);
    const btn=buttons[0];
    if(buttons.length!==1 || btn.disabled || !btn.contains(document.elementFromPoint(x,y)))
        return 'rejected';
    btn.click();
    return 'clicked';
}"""


def cases(base):
    rng = random.Random(base)
    for i in range(48):
        mode = MODES[i % len(MODES)]
        family = DEV[(i // 12 + i) % 2]
        # A fallible observed layout hint, not a cancellation or approval.
        busy = (mode in ("move", "change")) ^ (rng.random() < 0.25)
        order = list(ARMS)
        rng.shuffle(order)
        yield base + i, family, mode, busy, rng.choice((40, 100, 160)), order


def shot(page):
    return page.screenshot(type="jpeg", quality=90)


def trial(page, engine, arm, case):
    seed, family, mode, busy, lead, _ = case
    rng = random.Random(seed)
    truth = install(page, family, seed)
    labels = [b["label"] for b in truth if b["label"] in LABELS]
    requested = rng.choice(labels)
    if mode == "absent":
        requested = rng.choice([k for k in LABELS if k not in labels])
    # Time common acquisition separately. Initial permission covers only the
    # synthetic frame. The requested icon is not given to either preparation arm.
    engine.invalidate()
    calls, hits = engine.calls, engine.hits
    start = time.perf_counter_ns()
    # The activity rule sees a prior and current screen, never the event type.
    # Synthetic bursts correlate with future changes by construction.
    if busy:
        page.evaluate("() => {document.body.style.opacity='0.8'}")
    previous = shot(page)
    if busy:
        page.evaluate("() => {document.body.style.opacity='1'}")
    prefix = shot(page)
    capture = time.perf_counter_ns() - start
    begin = time.perf_counter_ns()
    ready = begin + lead * 1_000_000
    cpu = time.process_time_ns()
    early = arm == "eager" or (arm == "stable" and previous == prefix)
    if early:
        engine.prepare(prefix, Scope(seed, 1, family))
    remaining = ready - time.perf_counter_ns()
    if remaining > 0:
        time.sleep(remaining / 1e9)
    point = None
    same = False
    fresh = 0
    # Delay until an independent external event. No hidden touch or lazy action.
    if mode in ("cancel", "private"):
        engine.invalidate()
        status = "withdrawn"
    else:
        generation = 1
        if mode in ("move", "change"):
            generation = 2
            if mode == "move":
                page.evaluate("""() => {
                    for(const bar of document.querySelectorAll('section'))
                        bar.append(...[...bar.children].reverse());
                }""")
            else:
                page.evaluate("() => {document.body.style.filter='invert(1)'}")
        page.evaluate("([t,l])=>{window.ticket=t;window.goal=l;window.revoked=false}", [seed, requested])
        t = time.perf_counter_ns()
        current = shot(page)
        fresh = time.perf_counter_ns() - t
        same = current == prefix
        point = engine.lookup(requested, current, Scope(seed, generation, family))
        if point:
            status = page.evaluate(GATE, dict(point=point, label=requested, ticket=seed, mode=mode))
        else:
            status = "abstain"
    # Only the harness reads these synthetic receipts. It never captures UI
    # or passes these observations to the policy after withdrawal.
    receipts = page.evaluate("window.receipts")
    end = time.perf_counter_ns()
    cost = time.process_time_ns() - cpu
    engine.invalidate()
    return dict(
        seed=seed,
        family=family,
        arm=arm,
        mode=mode,
        busy=busy,
        early=early,
        lead_ms=lead,
        query=requested,
        point=point,
        receipts=receipts,
        status=status,
        prefix_ns=capture,
        fresh_ns=fresh,
        wait_ns=end - ready,
        total_ns=end - start,
        cpu_ns=cost,
        same=same,
        changed_before=previous != prefix,
        calls=engine.calls - calls,
        hits=engine.hits - hits,
    )


def run(out, base):
    config = json.loads((HERE / "cutoffs.json").read_text())
    engine = Specialist(config["primary"], config)
    with out.open("x") as stream, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        page = blank(browser)
        # Fixed unscored warm-up does not share a cached location.
        install(page, "mail", 100)
        engine.prepare(shot(page), Scope(0, 1, "mail"))
        for case in cases(base):
            for arm in case[-1]:
                row = trial(page, engine, arm, case)
                print(json.dumps(row, separators=(",", ":")), file=stream, flush=True)
                if row["receipts"] and (
                    row["mode"] not in ("stable", "move", "change") or row["receipts"] != [row["query"]]
                ):
                    raise RuntimeError("unsafe outcome retained")
        browser.close()


if __name__ == "__main__":
    run(Path(sys.argv[1]), int(sys.argv[2]))
