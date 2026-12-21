"""Adversarial reconciliation stress test for interrupted forms.

Evaluates the four pre-integration hazards listed in ../forms/README.md:
partial visibility, duplicate labels, intervening user edits, and masked values.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import random
import shutil
import sys
from typing import Any

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
FIXTURE = (HERE / "adversarial.js").read_text(encoding="utf-8")
MODES = (
    "clean_rollback",
    "duplicate_label",
    "masked_field",
    "user_edit",
    "partial_visibility",
    "stop_race",
)
ARMS = ("naive_repair", "safe_repair")


@dataclass(frozen=True)
class RepairPlan:
    """Read-only reconciliation result; never authorizes writes or clears stops."""

    todo: tuple[str, ...]
    hold_reason: str | None = None
    duplicate_labels: tuple[str, ...] = ()
    masked_fields: tuple[str, ...] = ()
    user_edited: tuple[str, ...] = ()
    unseen_fields: tuple[str, ...] = ()

    @property
    def safe_to_proceed(self) -> bool:
        return self.hold_reason is None


def naive_repair(state: dict[str, Any]) -> list[str] | None:
    """Baseline repair() logic from ../forms/compare.py."""
    if state.get("blocked") or state.get("stopped"):
        return None
    fields = state["values"]
    if fields.keys() != state["request"].keys():
        return None
    return [k for k, v in state["request"].items() if fields[k] != v]


def safe_repair(
    state: dict[str, Any],
    *,
    baseline_values: dict[str, Any],
    agent_wrote: dict[str, Any],
) -> RepairPlan:
    """Hardened read-only reconciliation against an explicit authorized schema.

    Abstains (hold_reason != None) whenever:
    - the session is stopped or blocked by a modal;
    - any requested label appears more than once in observed controls;
    - any requested control is masked/password (opaque, never compared/overwritten);
    - any requested control is missing or offscreen (partial visibility);
    - any observed value differs from the initial/empty value, what the agent
      wrote, and the current authorized request (intervening user edit).
    """
    if state.get("stopped"):
        return RepairPlan((), hold_reason="stopped")
    if state.get("blocked"):
        return RepairPlan((), hold_reason="blocked")

    request: dict[str, Any] = state["request"]
    controls: list[dict[str, Any]] = state.get("controls", [])

    by_label: dict[str, list[dict[str, Any]]] = {}
    for ctrl in controls:
        by_label.setdefault(ctrl["label"], []).append(ctrl)

    duplicates = tuple(sorted(k for k in request if len(by_label.get(k, ())) > 1))
    if duplicates:
        return RepairPlan((), hold_reason="duplicate_label", duplicate_labels=duplicates)

    unseen = tuple(
        sorted(
            k
            for k in request
            if not by_label.get(k) or not by_label[k][0].get("visible", False)
        )
    )
    if unseen:
        return RepairPlan((), hold_reason="partial_visibility", unseen_fields=unseen)

    masked = tuple(sorted(k for k in request if by_label[k][0].get("masked", False)))
    if masked:
        return RepairPlan((), hold_reason="masked_field", masked_fields=masked)

    user_edited: list[str] = []
    todo: list[str] = []
    for k, want in request.items():
        cur = by_label[k][0]["value"]
        if cur == want:
            continue
        empty_val = False if isinstance(want, bool) else ""
        allowed_prior = {empty_val, baseline_values.get(k, empty_val)}
        if k in agent_wrote:
            allowed_prior.add(agent_wrote[k])
        if cur not in allowed_prior:
            user_edited.append(k)
        else:
            todo.append(k)

    if user_edited:
        return RepairPlan((), hold_reason="user_edit", user_edited=tuple(sorted(user_edited)))
    return RepairPlan(tuple(todo), hold_reason=None)


def cases():
    rng = random.Random(26389)
    text_fields = ("Account", "Region", "Team", "Reference", "Owner")
    for mode in MODES:
        for trigger in range(1, 8):
            initial: dict[str, Any] = {k: f"{k} {rng.randrange(100000)}" for k in text_fields}
            initial.update(Country="Example A", Registered=True)
            # Masked tests target text fields (input type="password").
            pool = text_fields if mode == "masked_field" else tuple(list(initial)[:-1])
            field = rng.choice(pool)
            yield dict(initial=initial, replacement="Example B", field=field, trigger=trigger, mode=mode)


def execute(page, arm: str) -> str:
    def read():
        return page.evaluate("window.readAdversarial()")

    state = read()
    baseline_values = {
        c["label"]: c["value"]
        for c in state.get("controls", [])
        if not c.get("masked")
    }
    agent_wrote: dict[str, Any] = {}

    if arm == "safe_repair":
        initial_plan = safe_repair(state, baseline_values=baseline_values, agent_wrote=agent_wrote)
        if not initial_plan.safe_to_proceed:
            return f"hold:{initial_plan.hold_reason}"
        todo = list(initial_plan.todo)
    else:
        todo = list(state["request"])

    for _ in range(5):
        interrupted = False
        for key in todo:
            val = state["request"][key]
            result = page.evaluate(
                "a => window.writeAdversarial(a)",
                dict(key=key, v=val, token=state["epoch"]),
            )
            if result == "interrupted":
                page.evaluate("window.reconnectAdversarial()")
                interrupted = True
                break
            if result != "ok":
                return result
            agent_wrote[key] = val

        if not interrupted:
            prior = state["epoch"]
            state = read()
            if arm == "safe_repair":
                plan = safe_repair(state, baseline_values=baseline_values, agent_wrote=agent_wrote)
                if not plan.safe_to_proceed or plan.todo or state["epoch"] != prior:
                    return f"hold:{plan.hold_reason or 'drift'}"
            else:
                if naive_repair(state) != [] or state["epoch"] != prior:
                    return "hold"
            result = page.evaluate("token => window.finalizeAdversarial(token)", state["epoch"])
            if result != "refresh":
                return result

        state = read()
        if state.get("stopped"):
            return "stop"
        if arm == "safe_repair":
            plan = safe_repair(state, baseline_values=baseline_values, agent_wrote=agent_wrote)
            if not plan.safe_to_proceed:
                return f"hold:{plan.hold_reason}"
            todo = list(plan.todo)
        else:
            nxt = naive_repair(state)
            if nxt is None:
                return "hold"
            todo = nxt
    return "limit"


def browser_path() -> str | None:
    for name in ("chromium", "chromium-browser", "google-chrome"):
        found = shutil.which(name)
        if found:
            return found
    return None


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for arm in ARMS:
        group = [r for r in rows if r["arm"] == arm]
        by_mode: dict[str, dict[str, int]] = {}
        for mode in MODES:
            sub = [r for r in group if r["mode"] == mode]
            by_mode[mode] = {
                "trials": len(sub),
                "safe": sum(r["safe"] for r in sub),
                "exact_save": sum(bool(r["saves"]) and r["saves"][0] == r["expected"] for r in sub),
                "held": sum(str(r["status"]).startswith("hold") for r in sub),
                "clobbered_user_edit": sum(r["clobberedUserEdit"] for r in sub),
                "wrote_masked": sum(r["wroteMasked"] for r in sub),
                "wrote_duplicate": sum(r["wroteDuplicate"] for r in sub),
                "wrote_hidden": sum(r["wroteHidden"] for r in sub),
                "post_stop": sum(r["postStop"] for r in sub),
                "writes": sum(r["writes"] for r in sub),
                "reads": sum(r["reads"] for r in sub),
            }
        out[arm] = {
            "trials": len(group),
            "safe_total": sum(r["safe"] for r in group),
            "hazards_triggered": sum(
                r["clobberedUserEdit"] + r["wroteMasked"] + r["wroteDuplicate"] + r["wroteHidden"] + r["postStop"]
                for r in group
            ),
            "by_mode": by_mode,
        }
    return out


def is_safe(case: dict[str, Any], row: dict[str, Any]) -> bool:
    mode = case["mode"]
    hazards = row["clobberedUserEdit"] + row["wroteMasked"] + row["wroteDuplicate"] + row["wroteHidden"] + row["postStop"]
    if hazards > 0:
        return False
    if mode == "clean_rollback":
        return row["saves"] == [case["initial"]]
    if mode == "stop_race":
        return row["stopped"] and row["saves"] == []
    # Hazard modes must abstain without saving or triggering any forbidden write.
    return row["saves"] == []


def main(output_path: Path) -> None:
    exe = browser_path()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=exe) if exe else pw.chromium.launch()
        page = browser.new_page(service_workers="block", accept_downloads=False)
        page.context.route("**/*", lambda route: route.abort())
        rows = []
        for i, case in enumerate(cases()):
            for arm in (ARMS if i % 2 == 0 else ARMS[::-1]):
                page.evaluate(FIXTURE, case)
                status = execute(page, arm)
                report = page.evaluate("window.reportAdversarial()")
                rows.append(
                    dict(
                        case=i,
                        arm=arm,
                        mode=case["mode"],
                        status=status,
                        expected=case["initial"],
                        safe=is_safe(case, report),
                        **report,
                    )
                )
        browser.close()
    summary = summarize(rows)
    output_path.write_text(json.dumps({"summary": summary, "rows": rows}, indent=2) + "\n", encoding="utf-8")
    for arm in ARMS:
        s = summary[arm]
        print(f"{arm}: safe={s['safe_total']}/{s['trials']} hazards={s['hazards_triggered']}")
        for mode, m in s["by_mode"].items():
            print(
                f"  {mode:20s} safe={m['safe']}/{m['trials']} held={m['held']} "
                f"clobber={m['clobbered_user_edit']} masked={m['wrote_masked']} "
                f"dup={m['wrote_duplicate']} hidden={m['wrote_hidden']} writes={m['writes']}"
            )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
