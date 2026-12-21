"""20-task (400-episode) MiniWoB++ diagnostic benchmark for Jump Master's live Resolver.

Exercises src/freefall/live/resolve.py::match_ax over live DOM-extracted AX trees
with real coordinate mouse clicks across 20 diverse MiniWoB++ tasks (10 seeds each,
comparing geometric center vs hardened clear_point):
  - buttons, links, dialogs, overlap sequences
  - checkboxes (small & large), radio options, dropdown lists
  - tabs, multi-tab search, collapsibles
  - text entry, focus ordinals, login, dual password fields

Development diagnostic only (deterministic instruction parser + DOM AX extraction;
excluded from ActTempo/Skydive product tables). Runs offline against pinned MiniWoB++.
"""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT / "src"))

from freefall.live.resolve import INTERACTIVE, STATIC_TEXT, centre, element_name, match_ax, rect_of  # noqa: E402

REV = "63ef788082fc5f51bd8f134ff8135831f6621457"
TASKS = (
    "click-button",
    "click-link",
    "click-test",
    "click-test-2",
    "click-button-sequence",
    "click-dialog",
    "click-dialog-2",
    "click-checkboxes",
    "click-checkboxes-large",
    "click-option",
    "choose-list",
    "click-tab",
    "click-tab-2-easy",
    "click-collapsible",
    "click-collapsible-nodelay",
    "enter-text",
    "focus-text",
    "focus-text-2",
    "login-user",
    "enter-password",
)

EXTRACT_AX = """() => {
    const out = [];
    const area = document.querySelector('#area') || document.body;
    const isVisible = el => {
        const s = getComputedStyle(el);
        if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity) === 0) return false;
        const r = el.getBoundingClientRect();
        return r.width > 1 && r.height > 1;
    };
    const labelFor = el => {
        const aria = el.getAttribute('aria-label') || el.getAttribute('title') || '';
        if (aria.trim()) return aria.trim();
        if (el.id) {
            const lbl = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
            if (lbl && lbl.innerText.trim()) return lbl.innerText.trim();
        }
        const wrap = el.closest('label');
        if (wrap && wrap.innerText.trim()) return wrap.innerText.trim();
        const prev = el.previousElementSibling;
        if (prev && prev.tagName === 'LABEL' && prev.innerText.trim()) return prev.innerText.trim();
        const txt = (el.innerText || el.textContent || el.value || '').trim();
        return txt;
    };
    const selector = 'button, a, .alink, input, select, textarea, [role="button"], [role="tab"], h3.ui-accordion-header';
    const nodes = new Set([
        ...area.querySelectorAll(selector),
        ...document.querySelectorAll('.ui-dialog button, .ui-dialog a, .ui-dialog input'),
    ]);
    for (const el of nodes) {
        if (!isVisible(el)) continue;
        const r = el.getBoundingClientRect();
        const tag = el.tagName.toLowerCase();
        const type = (el.getAttribute('type') || '').toLowerCase();
        let role = 'AXButton';
        if (tag === 'a' || el.classList.contains('alink')) role = el.closest('[role="tab"], .ui-tabs-nav') ? 'AXTab' : 'AXLink';
        else if (tag === 'input' && type === 'checkbox') role = 'AXCheckBox';
        else if (tag === 'input' && type === 'radio') role = 'AXRadioButton';
        else if (tag === 'input' && (type === 'text' || type === 'password' || type === '')) role = 'AXTextField';
        else if (tag === 'textarea') role = 'AXTextField';
        else if (tag === 'select') role = 'AXPopUpButton';
        else if (el.getAttribute('role') === 'tab') role = 'AXTab';
        const title = labelFor(el);
        const layer = el.closest('.ui-dialog') ? 'dialog' : '';
        out.push({
            role,
            title,
            label: title,
            value: tag === 'input' && type !== 'password' ? (el.value || '') : '',
            x: Math.round(r.left),
            y: Math.round(r.top),
            w: Math.round(r.width),
            h: Math.round(r.height),
            layer,
            id: el.id || '',
        });
    }
    return out;
}"""


def clear_point(c: dict, elements: list[dict], *, min_side: int = 6) -> tuple[int, int] | None:
    """Hardened clear-interior-point helper (matching PR #351 with same-name wrapper guard)."""
    r = rect_of(c)
    if r is None:
        return centre(c)
    tx, ty, tw, th = r
    cx, cy = int(tx + tw / 2), int(ty + th / 2)
    c_layer = bool(c.get("layer"))
    c_name = " ".join(element_name(c).lower().split())
    occluders: list[tuple[int, int, int, int]] = []
    for o in elements:
        if o is c or not isinstance(o, dict):
            continue
        or_ = rect_of(o)
        if or_ is None or or_ == r:
            continue
        ox, oy, ow, oh = or_
        if ox + ow <= tx or ox >= tx + tw or oy + oh <= ty or oy >= ty + th:
            continue
        o_layer = bool(o.get("layer"))
        if o_layer and not c_layer:
            occluders.append(or_)
            continue
        if o_layer != c_layer:
            continue
        role = o.get("role")
        if role not in INTERACTIVE or role in STATIC_TEXT:
            continue
        if c_name and " ".join(element_name(o).lower().split()) == c_name:
            continue
        o_contains_c = ox <= tx and oy <= ty and ox + ow >= tx + tw and oy + oh >= ty + th
        c_contains_o = tx <= ox and ty <= oy and tx + tw >= ox + ow and ty + th >= oy + oh
        if not o_contains_c and not c_contains_o:
            occluders.append(or_)

    if not occluders or not any(ox <= cx < ox + ow and oy <= cy < oy + oh for ox, oy, ow, oh in occluders):
        return cx, cy
    if tw < min_side or th < min_side:
        return None
    step = 1 if tw * th <= 16384 else max(2, int(((tw * th) / 16384) ** 0.5) + 1)
    cols, rows = tw // step, th // step
    need = max(1, (min_side + step - 1) // step)
    if cols < need or rows < need:
        return None
    prev = [0] * cols
    best_side = best_r = best_c = 0
    half = step // 2
    for row in range(rows):
        py = ty + row * step + half
        cur = [0] * cols
        for col in range(cols):
            px = tx + col * step + half
            if any(ox <= px < ox + ow and oy <= py < oy + oh for ox, oy, ow, oh in occluders):
                continue
            val = 1 if row == 0 or col == 0 else 1 + min(prev[col], cur[col - 1], prev[col - 1])
            cur[col] = val
            if val > best_side:
                best_side, best_r, best_c = val, row, col
        prev = cur
    if best_side < need:
        return None
    sq_x = tx + (best_c - best_side + 1) * step
    sq_y = ty + (best_r - best_side + 1) * step
    sq_px = best_side * step
    return int(sq_x + sq_px // 2), int(sq_y + sq_px // 2)


def parse_instruction(task: str, text: str) -> list[tuple[str, str, str]]:
    q = " ".join(text.split())
    if task in ("click-button", "click-link", "click-test-2", "click-button-sequence", "click-test"):
        if re.fullmatch(r"Click the button\.?", q):
            return [("click", "button", "")]
        steps: list[tuple[str, str, str]] = []
        for cmd in re.split(r", then ", q.rstrip(".")):
            m = re.fullmatch(
                r'(?:[Cc]lick on the "([^"]+)" button|[Cc]lick on the link "([^"]+)"|[Cc]lick button ([A-Z]+))',
                cmd,
            )
            if not m:
                return []
            name = next(w for w in m.groups() if w)
            steps.append(("click", name, ""))
        return steps
    if task == "click-dialog":
        return [("click", "close button", "")]
    if task == "click-dialog-2":
        m = re.fullmatch(r'Click the button in the dialog box labeled "([^"]+)"\.?', q)
        if not m:
            return []
        lbl = m.group(1)
        return [("click", "close button" if lbl.lower() == "x" else f"{lbl} button", "")]
    if task in ("click-checkboxes", "click-checkboxes-large"):
        m = re.fullmatch(r"Select (.*?) and click Submit\.?", q)
        if not m:
            return []
        body = m.group(1).strip()
        if body.lower() == "nothing":
            return [("click", "Submit button", "")]
        items = [x.strip() for x in body.split(",") if x.strip()]
        return [("click", f"{item} checkbox", "") for item in items] + [("click", "Submit button", "")]
    if task == "click-option":
        m = re.fullmatch(r"Select (.+?) and click Submit\.?", q)
        return [("click", m.group(1).strip(), ""), ("click", "Submit button", "")] if m else []
    if task == "choose-list":
        m = re.fullmatch(r"Select (.+?) from the list and click Submit\.?", q)
        return [("select", "list", m.group(1).strip()), ("click", "Submit button", "")] if m else []
    if task == "click-tab":
        m = re.fullmatch(r"Click on (Tab #\d+)\.?", q)
        return [("click", m.group(1), "")] if m else []
    if task == "click-tab-2-easy":
        m = re.fullmatch(r'Switch between the tabs to find and click on the link "([^"]+)"\.?', q)
        return [("tab_search", m.group(1), "")] if m else []
    if task in ("click-collapsible", "click-collapsible-nodelay"):
        return [("click", "Section", ""), ("click", "Submit button", "")]
    if task == "enter-text":
        m = re.fullmatch(r'Enter "([^"]+)" into the text field and press Submit\.?', q)
        return [("type", "text field", m.group(1)), ("click", "Submit button", "")] if m else []
    if task == "focus-text":
        return [("click", "textbox", "")]
    if task == "focus-text-2":
        m = re.fullmatch(r"Focus into the (\w+) input textbox\.?", q)
        return [("click", f"{m.group(1)} textbox", "")] if m else []
    if task == "login-user":
        m = re.fullmatch(
            r'Enter the username "([^"]+)" and the password "([^"]+)" into the text fields and press login\.?',
            q,
        )
        if not m:
            return []
        return [
            ("type", "Username field", m.group(1)),
            ("type", "Password field", m.group(2)),
            ("click", "Login button", ""),
        ]
    if task == "enter-password":
        m = re.fullmatch(r'Enter the password "([^"]+)" into both text fields and press submit\.?', q)
        if not m:
            return []
        pw = m.group(1)
        return [
            ("type", "Password field", pw),
            ("type", "Verify password field", pw),
            ("click", "Submit button", ""),
        ]
    return []


def run_task(browser, root: Path, task: str, arm: str) -> list[dict[str, Any]]:
    page = browser.new_page(service_workers="block", accept_downloads=False)

    def route(r):
        uri = urlparse(r.request.url)
        path = (root / uri.path.lstrip("/")).resolve()
        if uri.netloc == "fixture.invalid" and path.is_relative_to(root) and path.is_file():
            r.fulfill(path=path)
        else:
            r.abort()

    page.context.route("**/*", route)
    url = f"https://fixture.invalid/miniwob/{task}.html"
    page.goto(url)
    results: list[dict[str, Any]] = []
    for seed in range(1, 11):
        page.evaluate("seed => { Math.seedrandom(String(seed)); core.startEpisodeReal(); }", seed)
        instruction = page.locator("#query").inner_text()
        steps = parse_instruction(task, instruction)
        reason = "unrecognized" if not steps else "miss"
        for action, target, arg in steps:
            if action == "tab_search":
                # Click through visible tabs until target link resolves via match_ax.
                ax = page.evaluate(EXTRACT_AX)
                tabs = [c for c in ax if c["role"] == "AXTab"]
                found_link = False
                for tab in [None, *tabs]:
                    if tab is not None:
                        tpt = clear_point(tab, ax) if arm == "clear_point" else centre(tab)
                        if tpt:
                            page.mouse.click(*tpt)
                        ax = page.evaluate(EXTRACT_AX)
                    hit = match_ax(f"{target} link", ax)
                    if hit is not None:
                        c, _ = hit
                        pt = clear_point(c, ax) if arm == "clear_point" else centre(c)
                        if pt:
                            page.mouse.click(*pt)
                            found_link = True
                        break
                if not found_link:
                    reason = f"match_ax_miss:{target}"
                break

            ax = page.evaluate(EXTRACT_AX)
            hit = match_ax(target, ax)
            if hit is None:
                reason = f"match_ax_miss:{target}"
                break
            c, _ = hit
            if action == "select":
                sel_id = c.get("id")
                if sel_id:
                    page.locator(f"#{sel_id}").select_option(label=arg)
                else:
                    reason = "select_no_id"
                    break
            else:
                pt = clear_point(c, ax) if arm == "clear_point" else centre(c)
                if pt is None:
                    reason = f"occluded_abstain:{target}"
                    break
                page.mouse.click(*pt)
                if action == "type":
                    page.keyboard.type(arg)
            if task == "click-collapsible" and target == "Section":
                time.sleep(0.25)
            if page.evaluate("WOB_DONE_GLOBAL"):
                break
        passed = bool(page.evaluate("WOB_DONE_GLOBAL && WOB_RAW_REWARD_GLOBAL === 1"))
        results.append(dict(seed=seed, passed=passed, outcome="pass" if passed else reason))
    page.context.close()
    return results


def main(repo_path: Path, out_path: Path) -> None:
    repo = repo_path.resolve()
    rev = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    if rev != REV:
        raise ValueError(f"Expected MiniWoB++ {REV}, got {rev}")
    changes = subprocess.check_output(
        ["git", "-C", str(repo), "status", "--porcelain", "--ignored", "--untracked-files=all", "--", "miniwob/html"]
    )
    if changes or not (repo / "miniwob/html").is_dir():
        raise ValueError("Expected a clean MiniWoB++ fixture directory at miniwob/html")
    exe = shutil.which("chromium") or shutil.which("google-chrome")
    all_results: dict[str, dict[str, list[dict[str, Any]]]] = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=exe) if exe else pw.chromium.launch()
        for task in TASKS:
            all_results[task] = {
                arm: run_task(browser, repo / "miniwob/html", task, arm)
                for arm in ("center", "clear_point")
            }
        browser.close()

    summary: dict[str, dict[str, Any]] = {}
    tot_c = tot_k = 0
    for task in TASKS:
        c_rows = all_results[task]["center"]
        k_rows = all_results[task]["clear_point"]
        c_pass = sum(r["passed"] for r in c_rows)
        k_pass = sum(r["passed"] for r in k_rows)
        tot_c += c_pass
        tot_k += k_pass
        k_fail = dict(Counter(r["outcome"] for r in k_rows if not r["passed"]))
        summary[task] = dict(center_pass=c_pass, clear_point_pass=k_pass, clear_point_failures=k_fail)
        print(f"{task:28s} center={c_pass:2d}/10  clear_point={k_pass:2d}/10  k_fail={k_fail}")
    print(f"TOTAL: center={tot_c}/{len(TASKS)*10}  clear_point={tot_k}/{len(TASKS)*10}")
    out_path.write_text(json.dumps({"rev": REV, "summary": summary, "results": all_results}, indent=2) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
