"""Independent synthetic Chromium artwork transfer test at 900×580 CSS pixels.

See TABLER.md for provenance and the offline archive location. Never expose DOM
data, seed or family to a locator. The returned rectangles are for scoring only.
"""

from functools import lru_cache
import hashlib
import io
from pathlib import Path
import random
import tarfile

FAMILIES = ("sheet", "editor")
FILES = {
    "search": "search",
    "close": "x",
    "add": "plus",
    "menu": "menu-2",
    "back": "arrow-left",
    "download": "download",
    "star": "star",
    "more": "dots",
    "trash": "trash",
    "calendar": "calendar",
    "folder": "folder",
    "check": "check",
    "copy": "copy",
    "cut": "scissors",
    "paste": "clipboard",
    "save": "device-floppy",
    "print": "printer",
    "undo": "arrow-back-up",
    "redo": "arrow-forward-up",
    "bold": "bold",
    "italic": "italic",
    "underline": "underline",
    "link": "link",
    "filter": "filter",
}
LABELS = tuple(FILES)
NOISE = ("file", "eye", "bell", "heart", "lock", "share", "paperclip", "settings")
ARCHIVE = "icons-3.34.1.tgz"
DIGEST = "8a240158e3270b4eccbe6ce5c50c01f1d2aade54f67deea86b49362802c6c022"


@lru_cache(maxsize=1)
def _vectors(root: Path):
    data = (root / ARCHIVE).read_bytes()
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("Unexpected Tabler release")
    names = set(FILES.values()) | set(NOISE) | {"dots-vertical"}
    selected = {f"package/icons/outline/{name}.svg": name for name in names}
    icons = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r|gz") as archive:
        for item in archive:
            if item.name in selected and item.isfile():
                icons[selected[item.name]] = archive.extractfile(item).read().decode("utf-8")
    if icons.keys() != names:
        raise ValueError("Incomplete Tabler archive")
    return icons


STYLE = """
*{box-sizing:border-box}
body{margin:0;font:14px Arial,sans-serif;background:var(--bg);color:var(--fg)}
.light{--bg:#ecf0f6;--fg:#192335;--paper:#fff;--line:#d9dee5;--ink:#374151;--tint:#d5e7fe;--accent:#164984}
.dark{--bg:#171b22;--fg:#f1f5f9;--paper:#292e39;--line:#404550;--ink:#e2e8f0;--tint:#284873;--accent:#b6d5fd}
header{height:54px;background:var(--paper);font-size:17px;padding:15px 22px}
header span{float:right;font:13px Arial;opacity:.78}
nav{background:var(--paper);padding:4px 22px 10px;border-bottom:1px solid var(--line);word-spacing:17px}
section{display:flex;position:absolute;align-items:center;gap:var(--gap);padding:7px;
        border-radius:9px;background:var(--paper);border:1px solid var(--line)}
button{border:0;display:grid;place-items:center;padding:0;background:transparent;color:var(--ink);
       width:38px;height:38px;border-radius:7px;flex-shrink:0}
button.active{color:var(--accent);background:var(--tint)}
button svg{pointer-events:none;width:var(--size);height:var(--size);opacity:var(--strength)}
main{position:absolute;top:165px;background:var(--paper);height:395px;overflow:hidden}
.sheet main{width:866px;left:17px;border:1px solid var(--line)}
table{border-collapse:collapse;text-align:left;width:100%;font-size:13px}
th,td{border:1px solid var(--line);padding:8px 11px}
th{background:var(--tint)}
.sheet p{margin:0;padding:9px 15px;font-family:monospace}
.editor main{left:204px;width:572px;padding:20px 40px;line-height:1.55}
.editor p{margin:10px 0;font-size:15px}
aside{position:absolute;top:172px;left:20px;line-height:2.5;font-size:13px}
h2{margin:4px 0 18px}
blockquote{border-left:3px solid var(--accent);padding:14px;background:var(--tint);margin:22px 0}
"""
EDITOR = """
<aside>DOCUMENT OUTLINE<br>Overview<br>Quarterly summary<br>Next milestones<br>References</aside>
<main><h2>Quarterly planning notes</h2>
<p>Our studio teams are testing two new ways of planning a weekly exhibit.
Both schedules leave the main gallery available on Friday.</p>
<blockquote>Allow two additional days for loading equipment and checking labels.</blockquote>
<p>Confirm the dimensions of the new frames before placing the order.
Review the print samples in the afternoon and record any changes here.</p>
<h3>Next milestones</h3><p>Monday &nbsp; Review first layout</p></main>
"""


def _sheet(rng):
    rows = ["<tr><th>Item</th><th>Category</th><th>Region</th><th>Plan</th><th>Actual</th><th>Notes</th></tr>"]
    for i in range(10):
        kind = rng.choice(("Paper", "Glass", "Paint", "Frames", "Cloth"))
        region = rng.choice(("East", "South", "North", "West"))
        rows.append(
            f"<tr><td>R-{101 + i}</td><td>{kind}</td><td>{region}</td>"
            f"<td>{rng.randrange(50, 200)}</td><td>{rng.randrange(50, 200)}</td><td>In review</td></tr>"
        )
    return "<main><p>F7 &nbsp; &nbsp; fx &nbsp; = SUM(C7:E7)</p><table>" + "".join(rows) + "</table></main>"


def install(page, root: Path, family: str, seed: int) -> list[dict]:
    if family not in FAMILIES:
        raise ValueError("Unknown layout")
    if page.viewport_size != {"width": 900, "height": 580} or page.evaluate("window.devicePixelRatio") != 1:
        raise ValueError("Use a 900 by 580 page with DPR 1")
    icons = _vectors(Path(root))
    rng = random.Random(f"tabler/{family}/{seed}")
    buttons = rng.sample(LABELS, rng.randint(10, 16)) + rng.sample(NOISE, 3)
    rng.shuffle(buttons)
    theme = rng.choice(("light", "dark"))
    gap = rng.randint(3, 7)

    def ribbon(keys, pos):
        result = [f'<section style="{pos}">']
        active = rng.randrange(len(keys))
        for i, key in enumerate(keys):
            art = FILES.get(key, key)
            if key == "more" and rng.getrandbits(1):
                art = "dots-vertical"
            label = key if key in FILES else "other"
            size = rng.choice((16, 20, 24, 28, 32))
            strength = rng.choice((0.55, 0.75, 1.0, 1.0))
            result.append(
                f'<button data-label="{label}" class="{"active" if i == active else ""}" '
                f'style="--size:{size}px;--strength:{strength}">{icons[art]}</button>'
            )
        return "".join(result) + "</section>"

    if family == "sheet":
        title = "Resource forecast"
        body = _sheet(rng)
        controls = ribbon(buttons, f"top:96px;left:{rng.randint(10, 16)}px")
    else:
        title = "Exhibit proposal"
        body = EDITOR
        split = rng.randint(4, 8)
        controls = ribbon(buttons[:split], f"flex-direction:column;top:168px;right:{rng.randint(12, 34)}px")
        controls += ribbon(buttons[split:], f"top:96px;left:{rng.randint(32, 145)}px")
    page.set_content(
        '<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; style-src 'unsafe-inline'\">"
        f'<style>{STYLE}</style><body class="{family} {theme}" style="--gap:{gap}px">'
        f"<header>{title}<span>Last edited today &nbsp; &nbsp; Workspace</span></header>"
        "<nav>File Edit View Insert Format Tools Help</nav>" + body + controls + "</body>"
    )
    return page.evaluate("""() => {
        window.receipts=[];
        return [...document.querySelectorAll('button')].map(b=>{
            const label=b.dataset.label;
            b.onclick=()=>window.receipts.push(label);
            const {x,y,width:w,height:h}=b.getBoundingClientRect();
            return {label,x,y,w,h};
        });
    }""")
