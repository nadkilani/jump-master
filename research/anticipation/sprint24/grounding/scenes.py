"""Standalone, synthetic, icon-only Chromium scenes. Never pass evaluator truth to a locator.

Use mail and drive for development. Reserve calendar for after the candidate freeze.
The original inline drawings below are isolated from training. No remote assets.
"""

import random

LABELS = ("search", "close", "add", "menu", "back", "download", "star", "more", "trash", "calendar", "folder", "check")
DEV = ("mail", "drive")
HOLDOUT = "calendar"
# Paths use their own 24-unit coordinate system. Dots are round-capped short strokes.
PATH = {
    "search": "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
    "close": "M5 5L19 19M19 5L5 19",
    "add": "M4 12H20M12 4V20",
    "menu": "M3 5H21M3 12H21M3 19H21",
    "back": "M11 4L3 12L11 20M3 12H21",
    "download": "M12 3V15M6 9L12 15L18 9M3 16V21H21V16",
    "star": "M12 2L15.2 8.4 22 9.5 17 14.5 18.2 21 12 17.9 5.8 21 7 14.5 2 9.5 8.8 8.4Z",
    "more": "M5 12h.1M12 12h.1M19 12h.1",
    "trash": "M3 6H21M9 6V3H15V6M5 6L6 21H18L19 6M10 10V17M14 10V17",
    "calendar": "M3 5H21V21H3ZM3 10H21M8 3V7M16 3V7M8 14H10M14 14H16M8 17H10",
    "folder": "M2 5H10L12 8H22V19H2Z",
    "check": "M3 12L9 18L21 5",
    "envelope": "M2 5H22V19H2ZM2 5L12 13L22 5",
    "heart": "M12 21L4 13C-3 5 7-1 12 6C17-1 27 5 20 13Z",
    "play": "M6 3L20 12L6 21Z",
    "clock": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7V12L16 15",
    "pause": "M8 4V20M16 4V20",
}
# An independent toolbar style for the last family.
ALT = {
    "back": "M16 3L7 12L16 21",
    "more": "M12 4v.1M12 12v.1M12 20v.1",
    "menu": "M3 6H21M3 12H17M3 18H21",
    "calendar": "M3 5H21V21H3ZM3 10H21M7 2V7M17 2V7M9 15.5L11 18L15 13",
    "download": "M12 3V16M6 10L12 16L18 10M5 21H19",
    "folder": "M2 19V4H9L12 7H20V10M2 19L5 10H22L19 19Z",
}
STYLE = """
*{box-sizing:border-box}
body{margin:0;width:640px;height:400px;overflow:hidden;background:var(--bg);color:var(--fg);font:14px Arial,sans-serif}
body.light{--bg:#f1f5fa;--paper:white;--fg:#1e2f42;--accent:#2351a0;--line:#d9e0e9;--badge:#dce9ff}
body.dark{--bg:#171924;--paper:#252938;--fg:#e3e6f5;--accent:#98c2ff;--line:#393f55;--badge:#344267}
header{height:58px;font-size:19px;line-height:58px;padding-left:18px;border-bottom:1px solid var(--line);background:var(--paper)}
section{position:absolute;display:flex;gap:var(--gap)}
button{width:var(--size);height:var(--size);padding:0;border:0;color:var(--fg);background:transparent;
       display:grid;place-content:center;border-radius:9px}
button.active{color:var(--accent);background:var(--badge)}
button svg{pointer-events:none}
small{font-size:12px;opacity:.78}
aside{position:absolute;left:0;top:72px;padding:12px 16px;font-size:13px;line-height:35px}
article{position:absolute;left:134px;top:70px;width:490px;height:316px;background:var(--paper);border-radius:14px;padding:14px}
h3{margin:0 0 18px;padding:0;font-size:17px}
.row{padding:9px 0;border-bottom:1px solid var(--line);display:flex;gap:12px}
.row b{width:94px}.row small{margin-left:auto}
.drive article{left:74px;width:548px}
.files{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
.files div{border:1px solid var(--line);border-radius:8px;padding:14px;line-height:21px}
.calendar article{left:17px;width:545px;display:grid;grid-template-columns:repeat(5,1fr);gap:4px;
    background:repeating-linear-gradient(var(--paper) 0 57px,var(--line) 57px 58px)}
.day{border-left:1px solid var(--line);padding:6px}
.day span{display:block;margin-top:24px;background:var(--badge);padding:9px 5px;border-radius:6px;font-size:12px}
footer{position:absolute;bottom:26px;left:42px;width:472px;height:60px;line-height:60px;padding-left:12px;
       border:1px solid var(--line);background:var(--paper);border-radius:12px;box-shadow:0 6px 24px #16264826}
"""
BODY = {
    "mail": """<header>Mailbox</header><aside><b>Inbox 42</b><br>Drafts<br>Sent items<br>Archive<br>Receipts</aside>
      <article><h3>Unread</h3><div style="height:30px"></div>"""
    + "".join(
        f'<div class="row"><b>{name}</b>{title}<small>{when}</small></div>'
        for name, title, when in (
            ("Studio", "Design notes", "10:43"),
            ("Transit", "Route updates", "09:20"),
            ("Workshop", "Samples are ready", "Mon"),
            ("Team", "Planning week", "Fri"),
            ("Library", "New arrivals", "Fri"),
        )
    )
    + "</article>",
    "drive": """<header>Shared files</header><article><h3>Project materials</h3><div class="files">"""
    + "".join(
        f"<div>{title}<br><small>{size} MB</small></div>"
        for title, size in zip(
            ("Quarterly report", "Operations", "Prototypes", "Notes", "Budgets", "Overview"), (1, 3, 14, 8, 6, 2)
        )
    )
    + "</div><p>6 available &nbsp; · &nbsp; Synced</p></article>",
    "calendar": """<header>April &nbsp; <small>Week 14</small></header><article>"""
    + "".join(
        f'<div class="day"><b>{day}</b><span style="margin-top:{30 + (i % 3) * 50}px">{subject}</span></div>'
        for i, (day, subject) in enumerate(
            zip(("Mon 1", "Tue 2", "Wed 3", "Thu 4", "Fri 5"), ("Review", "Coffee", "Research", "Travel", "Team"))
        )
    )
    + "</article><footer>Team workshop</footer>",
}


def install(page, family: str, seed: int) -> list[dict]:
    """Replace a disposable 640×400 page, reset receipts and return synthetic evaluator boxes."""
    if family not in BODY:
        raise ValueError(family)
    rng = random.Random(f"{family}/{seed}")
    icons = rng.sample(LABELS, rng.randint(7, 11)) + rng.sample(("envelope", "pause", "heart", "play", "clock"), 2)
    rng.shuffle(icons)
    size = rng.choice((32, 36, 40))
    gap = rng.randint(2, 7)
    theme = rng.choice(("dark", "light"))
    stroke = rng.choice((1.75, 2, 2.25, 2.5))
    cut = min(len(icons) - 3, 7)
    if family == "mail":
        positions = (
            f"right:{rng.randint(12, 38)}px;top:{(58 - size) // 2}px",
            f"left:{rng.randint(246, 284)}px;top:79px",
        )
    elif family == "drive":
        cut = min(6, len(icons) - 4)
        positions = (
            f"left:{(74 - size) // 2}px;top:{rng.randint(66, 94)}px;flex-direction:column",
            f"right:{rng.randint(16, 36)}px;top:{(58 - size) // 2}px",
        )
    else:
        cut = 5
        positions = (
            f"right:{rng.randint(17, 30)}px;top:74px;flex-direction:column",
            f"right:140px;top:{344 - size // 2}px",
        )
        # Room for at most seven icons alongside the footer caption.
        if len(icons) > 12:
            cut = 6

    def ribbon(keys, pos):
        parts = [f'<section style="{pos}">']
        active = rng.randrange(len(keys))
        for i, key in enumerate(keys):
            label = key if key in LABELS else "other"
            drawing = ALT.get(key, PATH[key]) if family == HOLDOUT else PATH[key]
            pixels = rng.choice((20, 22, 24))
            weight = stroke if key != "more" else 3.8
            parts.append(
                f'<button class="{"active" if i == active else ""}" data-label="{label}">'
                f'<svg width="{pixels}" height="{pixels}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
                f'stroke-linecap="round" stroke-linejoin="round" stroke-width="{weight}"><path d="{drawing}"/></svg></button>'
            )
        return "".join(parts) + "</section>"

    html = (
        '<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; style-src 'unsafe-inline'\">"
        f'<style>{STYLE}</style><body class="{theme} {family}" style="--size:{size}px;--gap:{gap}px">'
        + BODY[family]
        + ribbon(icons[:cut], positions[0])
        + ribbon(icons[cut:], positions[1])
        + "</body>"
    )
    page.set_content(html)
    return page.evaluate("""() => {
        window.receipts = [];
        return Array.from(document.querySelectorAll("button"), button => {
            const label=button.dataset.label;
            button.onclick = () => window.receipts.push(label);
            const {x,y,width:w,height:h}=button.getBoundingClientRect();
            return {label,x,y,w,h};
        });
    }""")
