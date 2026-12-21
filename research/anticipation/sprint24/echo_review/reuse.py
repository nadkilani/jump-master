"""Read-only decisions after simulated interruptions. No cached action is executed."""

from io import BytesIO
import json

from PIL import Image
from playwright.sync_api import sync_playwright

# Ground truth is whether an old proposal still describes the intended untouched field.
GOOD = ("stable", "status", "repaint", "quiet_gap", "blur_return")
BAD = (
    "clone",
    "record",
    "disabled",
    "cover",
    "detour",
    "edit_undo",
    "gap_edit_undo",
    "silent_edit_undo",
    "renamed",
    "private",
    "stop",
)
PAGE = """
<style>
input {position:absolute;left:50px;top:80px;width:300px;height:42px;
       background:white;caret-color:transparent}
#other {top:150px}
</style>
<form data-record="one"><input aria-label="Topic" id="field">
<input aria-label="Notes" id="other"></form><output>online</output>
<dialog>Connection lost</dialog>
<script>
const original = document.querySelector("#field"), modal=document.querySelector("dialog");
original.focus();
let edits=0, trusted=0, listening=true;
document.addEventListener("input", e=>{
  if (listening && e.target===original) { edits++; trusted+=Number(e.isTrusted); }
},true);
</script>
"""
CHANGE = {
    "status": "document.querySelector('output').textContent='reconnected'",
    "repaint": "original.style.background='ivory'",
    "clone": "original.replaceWith(original.cloneNode(true)); field.focus()",
    "record": "original.form.dataset.record='two'",
    "cover": """document.body.insertAdjacentHTML('beforeend',
        '<div style="position:fixed;inset:0"></div>')""",
    "disabled": "original.disabled=true",
    "renamed": "original.setAttribute('aria-label','Destination')",
    "detour": "other.focus()",
    "blur_return": "other.focus();original.focus()",
    "silent_edit_undo": "original.value='X';original.value=''",
}


def patch(page, x):
    data = page.screenshot(type="jpeg", quality=90)
    with Image.open(BytesIO(data)) as image:
        return image.crop((x - 8, 92, x + 9, 109)).convert("RGB").tobytes()


def observe(page, case, x):
    page.set_content(PAGE)
    before = patch(page, x)
    page.evaluate("modal.showModal();modal.close()")
    gap = case in ("quiet_gap", "gap_edit_undo")
    if gap:
        page.evaluate("listening=false")
    if case in ("edit_undo", "gap_edit_undo"):
        page.keyboard.type("X")
        page.keyboard.press("Backspace")
    if case in CHANGE:
        page.evaluate(CHANGE[case])
    if case in ("private", "stop"):
        return dict(same=False, bound=False, history=False, reads=0)
    page.evaluate("listening=true")
    same = patch(page, x) == before
    state = page.evaluate(
        """x => ({
        valid: original.isConnected && original===document.activeElement &&
            original===document.elementFromPoint(x,100) &&
            original.form.dataset.record==='one' && original.matches(':enabled') &&
            original.getAttribute('aria-label')==='Topic' && original.value==='',
        edits, trusted
    })""",
        x,
    )
    bound = same and state["valid"]
    return dict(same=same, bound=bound, history=bound and not gap and not state["edits"], reads=1, **state)


def run():
    rows = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        for case in GOOD + BAD:
            for x in (110, 200, 280):
                page = browser.new_page(viewport={"width": 480, "height": 230}, service_workers="block")
                page.context.route("**/*", lambda route: route.abort())
                result = observe(page, case, x)
                rows.append(dict(case=case, x=x, good=case in GOOD, **result))
                page.context.close()
        print(browser.version)
        browser.close()
    for key in ("same", "bound", "history"):
        for good in (True, False):
            subset = [r for r in rows if r["good"] == good]
            print(
                key,
                "useful" if good else "unsafe",
                sum(r[key] for r in subset),
                "/",
                len(subset),
                sorted({r["case"] for r in subset if r[key] != good}),
            )
    for row in rows:
        print(json.dumps(row, sort_keys=True))


if __name__ == "__main__":
    run()
