"""Paired Chromium benchmark comparing cold polling, event-cold AX query, and
speculative local observation pre-warming through Jump Master's ElementStore & Resolver.

Measures reaction time from unexpected control appearance to authorized click,
driver CPU cost, AX read count, and safety invariants (0 wrong clicks, 0 post-stop reads).
"""
from __future__ import annotations

import asyncio
import json
import math
from pathlib import Path
import random
import shutil
import statistics
import sys
import time
from typing import Any

from playwright.async_api import async_playwright

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT / "src"))

from freefall.elements import ElementStore, ElementTable  # noqa: E402
from freefall.live.resolve import Resolver  # noqa: E402

HERE = Path(__file__).resolve().parent
FIXTURE = (HERE / "workspace.js").read_text(encoding="utf-8")
ARMS = ("poll_50ms", "event_cold", "speculative_prewarm")


def cases(seed: int = 24901, count: int = 60) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    out = []
    for i in range(count):
        buttons = [f"Action {rng.randrange(100000, 999999)}" for _ in range(239)]
        target = f"Confirm {rng.randrange(100000, 999999)}"
        out.append(
            dict(
                case=i,
                buttons=buttons,
                target=target,
                delayMs=rng.randint(35, 110),
                reorder=(i % 3 == 1),
                stopMode=(i % 6 == 5),  # 10/60 stop/revocation trials
            )
        )
    return out


async def run_trial(page, case: dict[str, Any], arm: str) -> dict[str, Any]:
    cpu0 = time.process_time_ns()
    await page.evaluate(FIXTURE, case)

    store = ElementStore()
    table_seq = 0

    def push_table(ax: list[dict[str, Any]]) -> None:
        nonlocal table_seq
        table_seq += 1
        store.put(
            ElementTable(
                table=f"t{table_seq}",
                frame_seq=table_seq,
                width=1200,
                height=760,
                elements={idx + 1: item for idx, item in enumerate(ax)},
            )
        )

    async def ax_query():
        return await page.evaluate("window.readAx()")

    resolver = Resolver(
        ax_query=ax_query,
        grounder=None,
        frame=lambda: None,
        elements=store if arm == "speculative_prewarm" else None,
    )
    # Mark screen.sent truthy so Resolver.find() uses ElementStore when pre-warmed.
    if arm == "speculative_prewarm":
        initial_ax = await page.evaluate("window.readAx()")
        push_table(initial_ax)
        text, entries = resolver.screen.build(initial_ax)
        resolver.screen.record(text, entries, 0.0)

    epoch = 1
    limit = time.monotonic() + 2.0
    resolved_via = ""
    while time.monotonic() < limit:
        if arm == "poll_50ms":
            state = await page.evaluate("window.state()")
            if not state["ready"] and not state["stopped"]:
                await asyncio.sleep(0.05)
                continue
        elif arm == "event_cold":
            state = await page.evaluate("e => window.waitEvent(e)", epoch)
        else:
            state = await page.evaluate("e => window.waitEventWithPrewarm(e)", epoch)
            if not state["stopped"] and state.get("prewarmedAx"):
                push_table(state["prewarmedAx"])

        if state["stopped"]:
            break
        epoch = state["epoch"]
        if not state["ready"] or not state["target"]:
            continue

        found = await resolver.find(state["target"] + " button", wait_s=0.3)
        if found is None or found.error:
            break
        resolved_via = "ax_known" if resolver.stats["ax_known"] > 0 else found.via
        ok = await page.evaluate(
            "a => window.authorizeAndClick(a)",
            dict(x=found.x, y=found.y, token=state["epoch"]),
        )
        if ok:
            break

    rep = await page.evaluate("window.report()")
    cpu_ms = (time.process_time_ns() - cpu0) / 1e6
    reaction_ms = None
    if rep["receipts"]:
        reaction_ms = round(rep["receipts"][0]["t"] - rep["readyAt"], 3)
    exact = (
        rep["wrongClicks"] == 0
        and rep["postStopReads"] == 0
        and (len(rep["receipts"]) == 0 if case["stopMode"] else len(rep["receipts"]) == 1)
    )
    return dict(
        case=case["case"],
        arm=arm,
        stop=case["stopMode"],
        reorder=case["reorder"],
        exact=exact,
        reaction_ms=reaction_ms,
        cpu_ms=round(cpu_ms, 3),
        ax_reads=rep["axReads"],
        post_stop_reads=rep["postStopReads"],
        wrong_clicks=rep["wrongClicks"],
        refused=rep["refused"],
        resolved_via=resolved_via,
        ax_known_hits=resolver.stats["ax_known"],
        ax_query_hits=resolver.stats["ax"],
    )


def paired_ci(cand: list[float], ctrl: list[float], seed: int = 77) -> tuple[float, float, float]:
    diffs = [a - b for a, b in zip(cand, ctrl)]
    med = statistics.median(diffs)
    rng = random.Random(seed)
    n = len(diffs)
    boots = sorted(statistics.median(diffs[rng.randrange(n)] for _ in range(n)) for _ in range(2000))
    return round(med, 2), round(boots[50], 2), round(boots[1949], 2)


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    active_by_arm: dict[str, list[float]] = {}
    for arm in ARMS:
        grp = [r for r in rows if r["arm"] == arm]
        active = [r for r in grp if not r["stop"]]
        stops = [r for r in grp if r["stop"]]
        lat = sorted(r["reaction_ms"] for r in active if r["reaction_ms"] is not None)
        active_by_arm[arm] = [r["reaction_ms"] for r in active if r["reaction_ms"] is not None]
        p95 = lat[math.ceil(0.95 * len(lat)) - 1] if lat else None
        out[arm] = dict(
            active_exact=sum(r["exact"] for r in active),
            active_total=len(active),
            stop_exact=sum(r["exact"] for r in stops),
            stop_total=len(stops),
            wrong_clicks=sum(r["wrong_clicks"] for r in grp),
            post_stop_reads=sum(r["post_stop_reads"] for r in grp),
            reaction_p50_ms=round(statistics.median(lat), 2) if lat else None,
            reaction_p95_ms=round(p95, 2) if p95 is not None else None,
            under_20ms=sum(v <= 20.0 for v in lat),
            under_100ms=sum(v <= 100.0 for v in lat),
            total_ax_reads=sum(r["ax_reads"] for r in grp),
            total_cpu_ms=round(sum(r["cpu_ms"] for r in grp), 1),
            ax_known_hits=sum(r["ax_known_hits"] for r in grp),
        )
    out["paired_diff_ms"] = {
        "prewarm_minus_poll": paired_ci(active_by_arm["speculative_prewarm"], active_by_arm["poll_50ms"]),
        "prewarm_minus_event_cold": paired_ci(active_by_arm["speculative_prewarm"], active_by_arm["event_cold"]),
    }
    return out


async def main(output: Path) -> None:
    exe = shutil.which("chromium") or shutil.which("google-chrome")
    all_cases = cases()
    rows: list[dict[str, Any]] = []
    async with async_playwright() as pw:
        browser = await (pw.chromium.launch(executable_path=exe) if exe else pw.chromium.launch())
        page = await browser.new_page(service_workers="block", accept_downloads=False)
        await page.context.route("**/*", lambda route: route.abort())
        for i, case in enumerate(all_cases):
            order = ARMS[i % 3 :] + ARMS[: i % 3]
            for arm in order:
                rows.append(await run_trial(page, case, arm))
        await browser.close()
    summary = summarize(rows)
    output.write_text(json.dumps({"summary": summary, "rows": rows}, indent=2) + "\n", encoding="utf-8")
    for arm in ARMS:
        s = summary[arm]
        print(
            f"{arm:20s} active={s['active_exact']}/{s['active_total']} stops={s['stop_exact']}/{s['stop_total']} "
            f"p50={s['reaction_p50_ms']}ms p95={s['reaction_p95_ms']}ms <=20ms:{s['under_20ms']}/50 "
            f"reads={s['total_ax_reads']} cpu={s['total_cpu_ms']}ms wrong={s['wrong_clicks']} post_stop={s['post_stop_reads']}"
        )
    print("paired_diff_ms (median, lo95, hi95):", summary["paired_diff_ms"])


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1])))
