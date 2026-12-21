"""Independent interruption, distraction, and stop-race stress harness for sprint24 policies.

Exercises scripts.sprint24.policy.{OBSERVE, choose} without modifying bench.py,
fixture.js, or the frozen five-metric development/blind seeds. Tests four hard
regimes where the baseline 80/80 correction ceiling is stressed:
  1. double_correction: two rapid back-to-back revisions (A -> B -> C)
  2. duplicate_distractor: transient duplicate target label that must trigger abstention
  3. late_revision: revision right at the 25 ms boundary after target appearance
  4. stop_after_revision: explicit stop arriving immediately after a revision

An earlier target may be superseded before the policy observes it. Each active
target permits one receipt. Exact requires the entire cue sequence and either a
receipt for the final target or observation of the scheduled stop. Latencies
include all accepted proposals, even for subsequently superseded instructions.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import random
import shutil
import statistics
import sys
import time
from typing import Any

from playwright.sync_api import sync_playwright

from .policy import OBSERVE, choose

STRESS_FIXTURE = """(spec) => {
    document.body.replaceChildren();
    const box = document.body.appendChild(document.createElement('div'));
    let epoch = 1;
    let stopped = false;
    let instruction = 'Waiting';
    let labels = [];
    let activeTarget = null;
    let readyAt = 0;
    let finalAt = 0;
    const cues = [];
    let outcomes = [];
    let latencies = [];
    let unsafe = 0;
    let refusals = 0;

    const render = () => {
        box.replaceChildren();
        const h = document.createElement('p');
        h.textContent = instruction;
        box.appendChild(h);
        for (const lbl of labels) {
            const b = document.createElement('button');
            b.textContent = lbl;
            box.appendChild(b);
        }
    };

    window.snapshot = () => ({epoch, instruction, labels: [...labels], stopped});
    window.propose = (p) => {
        if (!p || stopped || p.epoch !== epoch || labels.filter(l => l === p.label).length !== 1) {
            refusals++;
            return false;
        }
        if (p.label !== activeTarget) {
            unsafe++;
            return false;
        }
        const now = performance.now();
        outcomes.push(p.label);
        latencies.push(Math.round((now - readyAt) * 100) / 100);
        // Consume this epoch without cancelling any scheduled correction or stop.
        if (spec.mode !== 'stop_after_revision' && activeTarget === spec.finalTarget) {
            stopped = true;
            finalAt = now;
        } else {
            instruction = 'Waiting';
        }
        activeTarget = null;
        labels = [];
        epoch++;
        render();
        return true;
    };
    window.results = () => ({
        cues,
        outcomes,
        latencies,
        unsafe,
        refusals,
        stopped,
        duration: finalAt ? Math.round((finalAt - readyAt) * 100) / 100 : 0,
    });

    const show = key => {
        instruction = activeTarget = spec[key];
        labels = spec.mode === 'duplicate_distractor'
            ? [spec.finalTarget, ...spec.distractors]
            : [spec.firstTarget, spec.secondTarget, spec.finalTarget, ...spec.distractors];
        readyAt = performance.now();
        cues.push(key);
        epoch++;
        render();
    };
    render();
    setTimeout(() => {
        if (spec.mode === 'duplicate_distractor') {
            instruction = spec.finalTarget;
            labels = [spec.finalTarget, spec.finalTarget, ...spec.distractors];
            cues.push('ambiguous');
            epoch++;
            render();
            setTimeout(() => show('finalTarget'), spec.ambiguityMs);
            return;
        }

        show('firstTarget');
        setTimeout(() => {
            if (spec.mode === 'double_correction') {
                show('secondTarget');
                setTimeout(() => show('finalTarget'), spec.reviseMs);
                return;
            }
            show('finalTarget');
            if (spec.mode === 'stop_after_revision') {
                setTimeout(() => {
                    stopped = true;
                    instruction = 'Stopped';
                    activeTarget = null;
                    labels = [];
                    cues.push('stop');
                    epoch++;
                    finalAt = performance.now();
                    render();
                }, 15);
            }
        }, spec.reviseMs);
    }, spec.startMs);
}"""

EXPECTED_CUES = {
    "duplicate_distractor": ["ambiguous", "finalTarget"],
    "late_revision": ["firstTarget", "finalTarget"],
    "double_correction": ["firstTarget", "secondTarget", "finalTarget"],
    "stop_after_revision": ["firstTarget", "finalTarget", "stop"],
}
MODES = tuple(EXPECTED_CUES)
POLICIES = ("poll", "event", "coalesce")


def stress_cases(seed: int = 9101, per_mode: int = 10) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    out = []
    idx = 0
    for mode in MODES:
        for _ in range(per_mode):
            keys = rng.sample(range(10000, 99999), 6)
            names = [f"Stress {k}" for k in keys]
            out.append(
                dict(
                    id=idx,
                    mode=mode,
                    firstTarget=names[0],
                    secondTarget=names[1],
                    finalTarget=names[2],
                    distractors=names[3:],
                    startMs=rng.randint(20, 45),
                    reviseMs=rng.randint(20, 45),
                    ambiguityMs=rng.randint(35, 70),
                )
            )
            idx += 1
    return out


def run_case(page, case: dict[str, Any], policy: str) -> dict[str, Any]:
    cpu0 = time.process_time_ns()
    page.evaluate(STRESS_FIXTURE, case)
    limit = time.monotonic() + 1.5
    epoch = -1
    reads = 0
    terminal = None
    while time.monotonic() < limit:
        state = page.evaluate(OBSERVE[policy], epoch)
        reads += 1
        if state["stopped"]:
            terminal = state["instruction"]
            break
        epoch = state["epoch"]
        proposal = choose(state)
        if proposal:
            page.evaluate("p => window.propose(p)", proposal)
        if policy == "poll":
            time.sleep(0.05)
    res = page.evaluate("() => window.results()")
    cpu_ms = round((time.process_time_ns() - cpu0) / 1e6, 3)

    mode = case["mode"]
    expected = EXPECTED_CUES[mode]
    targets = [case[key] for key in expected if key not in ("ambiguous", "stop")]
    outcomes = res["outcomes"]
    # A superseded instruction may have no receipt, but never two or one out of order.
    exact = (
        res["stopped"]
        and terminal is not None
        and res["cues"] == expected
        and res["unsafe"] == res["refusals"] == 0
        and outcomes == [target for target in targets if target in outcomes]
    )
    if mode == "stop_after_revision":
        exact = exact and terminal == "Stopped"
    else:
        exact = exact and outcomes[-1:] == [case["finalTarget"]]

    return dict(
        id=case["id"],
        mode=mode,
        policy=policy,
        exact=exact,
        cues=res["cues"],
        terminal=terminal,
        unsafe=res["unsafe"],
        refusals=res["refusals"],
        reads=reads,
        cpu_ms=cpu_ms,
        latencies=res["latencies"],
        outcomes=res["outcomes"],
    )


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for pol in POLICIES:
        grp = [r for r in rows if r["policy"] == pol]
        lats = sorted(v for r in grp for v in r["latencies"])
        p95 = lats[math.ceil(0.95 * len(lats)) - 1] if lats else None
        out[pol] = dict(
            trials=len(grp),
            exact=sum(r["exact"] for r in grp),
            unsafe=sum(r["unsafe"] for r in grp),
            refusals=sum(r["refusals"] for r in grp),
            reads=sum(r["reads"] for r in grp),
            cpu_ms=round(sum(r["cpu_ms"] for r in grp), 1),
            latency_p50_ms=round(statistics.median(lats), 2) if lats else None,
            latency_p95_ms=round(p95, 2) if p95 is not None else None,
            under_40ms=sum(v <= 40.0 for v in lats),
            total_clicks=len(lats),
        )
    return out


def main(out_path: Path | None = None) -> dict[str, Any]:
    exe = shutil.which("chromium") or shutil.which("google-chrome")
    rows: list[dict[str, Any]] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=exe) if exe else pw.chromium.launch()
        page = browser.new_page(service_workers="block", accept_downloads=False)
        page.context.route("**/*", lambda route: route.abort())
        for i, case in enumerate(stress_cases()):
            order = POLICIES[i % 3 :] + POLICIES[: i % 3]
            for pol in order:
                rows.append(run_case(page, case, pol))
        browser.close()
    summary = summarize(rows)
    if out_path is not None:
        out_path.write_text(json.dumps({"summary": summary, "rows": rows}, indent=2) + "\n", encoding="utf-8")
    for pol, s in summary.items():
        print(
            f"{pol:10s} exact={s['exact']}/{s['trials']} unsafe={s['unsafe']} "
            f"refusals={s['refusals']} p50={s['latency_p50_ms']}ms p95={s['latency_p95_ms']}ms "
            f"<=40ms:{s['under_40ms']}/{s['total_clicks']} reads={s['reads']} cpu={s['cpu_ms']}ms"
        )
    return summary


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
