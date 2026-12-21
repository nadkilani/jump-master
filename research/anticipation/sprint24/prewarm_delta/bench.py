"""Paired Chromium benchmark: event_cold vs full_prewarm vs incremental delta_prewarm.

Evaluates both 240-button and 1,000-button workspaces (with reordering and
stop/revocation trials) through Jump Master's ElementStore and Resolver.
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
ARMS = ("event_cold", "full_prewarm", "delta_prewarm")


def apply_delta(store: ElementStore, delta: dict[str, Any], table_id: str, seq: int) -> ElementTable:
    """Merge an incremental AX delta into a fresh immutable ElementTable."""
    base = store.latest
    merged = dict(base.elements) if base is not None else {}
    for rid in delta.get("removed", ()):
        merged.pop(int(rid), None)
    for item in delta.get("upserts", ()):
        merged[int(item["id"])] = item
    table = ElementTable(
        table=table_id,
        frame_seq=seq,
        width=1240,
        height=700,
        elements=merged,
    )
    store.put(table)
    return table


def make_cases(n_buttons: int, seed: int, count: int = 48) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    out = []
    for i in range(count):
        buttons = [f"Action {rng.randrange(100000, 999999)}" for _ in range(n_buttons - 1)]
        target = f"Confirm {rng.randrange(100000, 999999)}"
        out.append(
            dict(
                case=i,
                n_buttons=n_buttons,
                buttons=buttons,
                target=target,
                delayMs=rng.randint(35, 95),
                reorder=(i % 4 == 1),  # 25% bulk reorder (triggers delta fallback)
                stopMode=(i % 6 == 5),  # 8/48 stop/revocation trials
            )
        )
    return out


async def run_trial(page, case: dict[str, Any], arm: str) -> dict[str, Any]:
    cpu0 = time.process_time_ns()
    await page.evaluate(FIXTURE, case)

    store = ElementStore()
    seq = 0

    def push_full(ax: list[dict[str, Any]]) -> None:
        nonlocal seq
        seq += 1
        store.put(
            ElementTable(
                table=f"t{seq}",
                frame_seq=seq,
                width=1240,
                height=700,
                elements={int(item["id"]): item for item in ax},
            )
        )

    async def ax_query():
        return await page.evaluate("window.readAx()")

    resolver = Resolver(
        ax_query=ax_query,
        grounder=None,
        frame=lambda: None,
        elements=store if arm != "event_cold" else None,
    )
    if arm != "event_cold":
        initial_ax = await page.evaluate("window.readAx()")
        push_full(initial_ax)
        text, entries = resolver.screen.build(initial_ax)
        resolver.screen.record(text, entries, 0.0)

    await page.evaluate("window.arm()")
    epoch = 1
    limit = time.monotonic() + 2.0
    delta_used = False
    while time.monotonic() < limit:
        if arm == "event_cold":
            state = await page.evaluate("e => window.waitEvent(e)", epoch)
        elif arm == "full_prewarm":
            state = await page.evaluate("e => window.waitEventFullPrewarm(e)", epoch)
            if not state["stopped"] and state.get("fullAx"):
                push_full(state["fullAx"])
        else:
            state = await page.evaluate("e => window.waitEventDeltaPrewarm(e)", epoch)
            if not state["stopped"]:
                if state.get("delta") is not None:
                    seq += 1
                    apply_delta(store, state["delta"], f"d{seq}", seq)
                    delta_used = True
                elif state.get("fullAx"):
                    push_full(state["fullAx"])

        if state["stopped"]:
            break
        epoch = state["epoch"]
        if not state["ready"] or not state["target"]:
            continue

        found = await resolver.find(state["target"] + " button", wait_s=0.3)
        if found is None or found.error:
            break
        ok = await page.evaluate(
            "a => window.authorizeAndClick(a)",
            dict(x=found.x, y=found.y, token=state["epoch"]),
        )
        if ok:
            break

    rep = await page.evaluate("window.report()")
    cpu_ms = (time.process_time_ns() - cpu0) / 1e6
    reaction_ms = round(rep["receipts"][0]["t"] - rep["readyAt"], 3) if rep["receipts"] else None
    exact = (
        rep["wrongClicks"] == 0
        and rep["postStopReads"] == 0
        and (len(rep["receipts"]) == 0 if case["stopMode"] else len(rep["receipts"]) == 1)
    )
    return dict(
        case=case["case"],
        n_buttons=case["n_buttons"],
        arm=arm,
        stop=case["stopMode"],
        reorder=case["reorder"],
        delta_used=delta_used,
        exact=exact,
        reaction_ms=reaction_ms,
        cpu_ms=round(cpu_ms, 3),
        full_walks=rep["fullWalks"],
        nodes_serialized=rep["nodesSerialized"],
        post_stop_reads=rep["postStopReads"],
        wrong_clicks=rep["wrongClicks"],
    )


def paired_ci(cand: list[float], ctrl: list[float], seed: int = 88) -> tuple[float, float, float]:
    diffs = [a - b for a, b in zip(cand, ctrl)]
    med = statistics.median(diffs)
    rng = random.Random(seed)
    n = len(diffs)
    boots = sorted(statistics.median(diffs[rng.randrange(n)] for _ in range(n)) for _ in range(2000))
    return round(med, 2), round(boots[50], 2), round(boots[1949], 2)


def summarize_size(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    lat_by_arm: dict[str, list[float]] = {}
    for arm in ARMS:
        grp = [r for r in rows if r["arm"] == arm]
        active = [r for r in grp if not r["stop"]]
        stops = [r for r in grp if r["stop"]]
        lats = sorted(r["reaction_ms"] for r in active if r["reaction_ms"] is not None)
        lat_by_arm[arm] = [r["reaction_ms"] for r in active if r["reaction_ms"] is not None]
        p95 = lats[math.ceil(0.95 * len(lats)) - 1] if lats else None
        out[arm] = dict(
            active_exact=sum(r["exact"] for r in active),
            active_total=len(active),
            stop_exact=sum(r["exact"] for r in stops),
            stop_total=len(stops),
            wrong_clicks=sum(r["wrong_clicks"] for r in grp),
            post_stop_reads=sum(r["post_stop_reads"] for r in grp),
            reaction_p50_ms=round(statistics.median(lats), 2) if lats else None,
            reaction_p95_ms=round(p95, 2) if p95 is not None else None,
            full_walks=sum(r["full_walks"] for r in grp),
            nodes_serialized=sum(r["nodes_serialized"] for r in grp),
            total_cpu_ms=round(sum(r["cpu_ms"] for r in grp), 1),
        )
    out["paired_diff_ms"] = {
        "delta_minus_event_cold": paired_ci(lat_by_arm["delta_prewarm"], lat_by_arm["event_cold"]),
        "delta_minus_full_prewarm": paired_ci(lat_by_arm["delta_prewarm"], lat_by_arm["full_prewarm"]),
    }
    return out


async def main(output: Path) -> None:
    exe = shutil.which("chromium") or shutil.which("google-chrome")
    all_rows: list[dict[str, Any]] = []
    summary: dict[str, Any] = {}
    async with async_playwright() as pw:
        browser = await (pw.chromium.launch(executable_path=exe) if exe else pw.chromium.launch())
        page = await browser.new_page(service_workers="block", accept_downloads=False)
        await page.context.route("**/*", lambda route: route.abort())
        for n_buttons, seed in ((240, 25001), (1000, 25002)):
            size_rows: list[dict[str, Any]] = []
            for i, case in enumerate(make_cases(n_buttons, seed, count=48)):
                order = ARMS[i % 3 :] + ARMS[: i % 3]
                for arm in order:
                    size_rows.append(await run_trial(page, case, arm))
            all_rows.extend(size_rows)
            summary[str(n_buttons)] = summarize_size(size_rows)
            print(f"=== N={n_buttons} buttons (48 cases x 3 arms) ===")
            for arm in ARMS:
                s = summary[str(n_buttons)][arm]
                print(
                    f"  {arm:14s} active={s['active_exact']}/{s['active_total']} stops={s['stop_exact']}/{s['stop_total']} "
                    f"p50={s['reaction_p50_ms']}ms p95={s['reaction_p95_ms']}ms "
                    f"walks={s['full_walks']} nodes={s['nodes_serialized']} cpu={s['total_cpu_ms']}ms "
                    f"wrong={s['wrong_clicks']} post_stop={s['post_stop_reads']}"
                )
            print("  paired_diff_ms:", summary[str(n_buttons)]["paired_diff_ms"])
        await browser.close()
    output.write_text(json.dumps({"summary": summary, "rows": all_rows}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1])))
