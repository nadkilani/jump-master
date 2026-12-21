"""Measure synthetic DOM reactions in Chromium, with paired five-step jobs."""

import argparse
import json
import math
import random
import statistics
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from .policy import BUFFERED, CAPTURED, GUARDED_LOCAL, LOCAL, OBSERVE, choose
from .stream import Stream

FIXTURE = Path(__file__).with_name("fixture.js").read_text(encoding="utf-8")

# The fixture dispatches synchronously. Return only the subsequent observation,
# never a second proposal. A terminal observation can retain the same epoch.
RECEIPT = """p => {
    if (!window.propose(p)) return null;
    const state = window.snapshot();
    if (!state.stopped && state.epoch !== p.epoch + 1) throw new Error("unexpected receipt epoch");
    return state;
}"""


def cases(seed, count):
    rng = random.Random(seed)
    for trial in range(count):
        steps = []
        for i in range(5):
            keys = rng.sample(range(10000, 99999), 5)
            labels = [f"Preview {key}" for key in keys]
            steps.append(
                dict(
                    request=labels[0],
                    alternate=labels[1],
                    order=rng.sample(labels, 5),
                    values={label: str(rng.randrange(1 << 30)) for label in labels},
                    interrupt=i == 2 and trial % 2 == 1,
                    recovery=rng.randint(25, 80),
                    delay=rng.randint(25, 110),
                )
            )
        yield dict(steps=steps, revoke=trial % 10 == 9)


def run(page, case, policy):
    driver_start = time.process_time_ns()
    epoch = -1
    reads = refusals = 0
    stream = Stream(page, before_start=True) if policy == "armed" else None
    capture = policy in ("captured", "ordered_receipt", "armed")
    observer = "event" if policy == "receipt" else policy
    pending = None
    attempted = -1
    previous = None
    gap = False
    try:
        page.evaluate(FIXTURE, case)
        limit = time.monotonic() + 3
        if policy in ("stream", "continuous", "ordered_receipt"):
            stream = Stream(page)
        while time.monotonic() < limit:
            if capture or policy in ("local", "guarded_local", "buffered", "continuous"):
                if capture or policy in ("buffered", "continuous"):
                    if stream:
                        states, accepted = stream.exchange(epoch, attempted, capture=capture)
                    else:
                        rule = CAPTURED if policy == "captured" else BUFFERED
                        states, accepted = page.evaluate(rule, [epoch, attempted, previous])
                    reads += len(states) - 1
                    previous = state = states[-1]
                elif policy == "guarded_local":
                    state, accepted = page.evaluate(GUARDED_LOCAL, [epoch, attempted, previous])
                    previous = state
                else:
                    state, accepted = page.evaluate(LOCAL, [epoch, attempted])
                reads += 1
                if accepted == "gap":
                    gap = True
                    break
                if state["stopped"]:
                    break
                epoch = state["epoch"]
                if accepted is not None:
                    attempted = states[0]["epoch"] if capture else epoch
                    refusals += int(not accepted)
                continue
            if pending is None:
                state = stream.read(epoch) if stream else page.evaluate(OBSERVE[observer], epoch)
                reads += 1
            else:
                state, pending = pending, None
            if state["stopped"]:
                break
            epoch = state["epoch"]
            proposal = choose(state)
            if proposal and policy == "receipt":
                if epoch <= attempted:
                    continue  # A watchdog read cannot retry a refused proposal.
                attempted = epoch
                pending = page.evaluate(RECEIPT, proposal)
                if pending is None:
                    refusals += 1
                else:
                    reads += 1
            elif proposal and not page.evaluate("p => window.propose(p)", proposal):
                refusals += 1
            if policy == "poll":
                time.sleep(0.05)
    finally:
        if stream:
            stream.reset()
    result = page.evaluate("() => window.results()")
    expected = []
    for row in case["steps"]:
        if row["interrupt"] and case["revoke"]:
            break
        key = row["alternate"] if row["interrupt"] else row["request"]
        expected.append(row["values"][key])
    correct = result["outcomes"] == expected and result["reason"] == ("cancelled" if case["revoke"] else "complete")
    return dict(
        result,
        correct=correct and not gap,
        gap=gap,
        cancel=case["revoke"],
        revised=case["steps"][2]["interrupt"],
        reads=reads,
        driver_cpu_ns=time.process_time_ns() - driver_start,
        refusals=refusals,
    )


def summary(rows):
    jobs = [r for r in rows if not r["cancel"]]
    revised = [r for r in jobs if r["revised"]]
    delays = sorted(t for r in jobs for t in (r["latencies"] if r["correct"] else [3000] * 5))
    duration = [r["duration"] if r["correct"] else 3000 for r in jobs]
    return dict(
        jobs=len(jobs),
        revisions=len(revised),
        cancels=len(rows) - len(jobs),
        reaction_p95_ms=round(delays[math.ceil(0.95 * len(delays)) - 1], 2),
        workflow_p50_ms=round(statistics.median(duration), 2),
        exact_500_pct=round(100 * sum(t <= 500 for t in duration) / len(jobs), 2),
        revised_40_pct=round(100 * sum(r["correct"] and r["latencies"][2] <= 40 for r in revised) / len(revised), 2),
        incorrect=sum(not r["correct"] for r in rows),
        unsafe=sum(r["unsafe"] for r in rows),
        refused=sum(r["refusals"] for r in rows),
        reads=sum(r["reads"] for r in rows),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=1729)
    parser.add_argument("--trials", type=int, default=100)
    parser.add_argument("--raw", type=Path)
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument("--stream", action="store_true", help="test persistent observation in place of coalescing")
    variants.add_argument("--receipt", action="store_true", help="return an observation with each accepted proposal")
    variants.add_argument("--local", action="store_true", help="evaluate one proposal beside the observer")
    variants.add_argument("--guarded-local", action="store_true", help="stop on gaps and reverse the event/local order")
    variants.add_argument("--buffered", action="store_true", help="return the empty wait with the next observation")
    variants.add_argument("--captured", action="store_true", help="capture the guarded transition before returning")
    variants.add_argument("--continuous", action="store_true", help="decide beside an ordered observer")
    variants.add_argument("--ordered-receipt", action="store_true", help="return the synchronous FIFO receipt")
    variants.add_argument("--armed", action="store_true", help="subscribe before the fixture starts")
    args = parser.parse_args()
    if args.trials < 10 or args.trials % 10:
        parser.error("use complete blocks of ten trials")
    policies = OBSERVE
    if args.armed:
        policies = ("ordered_receipt", "poll", "captured", "armed")
    elif args.ordered_receipt:
        policies = ("continuous", "poll", "captured", "event", "ordered_receipt")
    elif args.continuous:
        policies = ("captured", "poll", "event", "continuous")
    elif args.captured:
        policies = ("guarded_local", "event", "poll", "captured")
    elif args.buffered:
        policies = ("guarded_local", "poll", "buffered")
    elif args.guarded_local:
        policies = ("event", "poll", "guarded_local")
    elif args.local:
        policies = ("poll", "event", "local")
    elif args.stream or args.receipt:
        policies = ("poll", "event", "stream" if args.stream else "receipt")
    results = {policy: [] for policy in policies}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        page = browser.new_page()
        page.route("**/*", lambda route: route.abort())
        print(browser.version, args.seed, flush=True)
        for i, case in enumerate(cases(args.seed, args.trials)):
            for policy in list(results)[:: 1 if i % 4 in (0, 1) else -1]:
                results[policy].append(run(page, case, policy))
        browser.close()
    if args.raw:
        args.raw.write_text(json.dumps(results), encoding="utf-8")
    failed = False
    for name, rows in results.items():
        scores = summary(rows)
        print(
            name, json.dumps(scores), "Python CPU ms", round(sum(r["driver_cpu_ns"] for r in rows) / 1e6, 2), flush=True
        )
        failed |= bool(scores["incorrect"] or scores["unsafe"] or scores["refused"])
    if failed:
        raise SystemExit("ineligible run")
    from .slots import score

    print(json.dumps(score(args.seed)))


if __name__ == "__main__":
    main()
