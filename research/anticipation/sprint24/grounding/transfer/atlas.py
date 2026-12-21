"""Training/development only. No access to the transfer renderer or its measurements."""

from hashlib import sha256
import json
from pathlib import Path
import random
import sys
import tarfile

import cv2
import numpy as np
from playwright.sync_api import sync_playwright

from specialist import LABELS, encode

SOURCE = "d87c47325f0b2ac3ad2d6f056889da32b8f1216eafe4ed6534bc02786effe8cc"
GLYPHS = (
    "search",
    "x",
    "plus",
    "menu",
    "arrow-left",
    "download",
    "star",
    "ellipsis ellipsis-vertical",
    "trash trash-2",
    "calendar calendar-days",
    "folder folder-closed",
    "check",
    "copy",
    "scissors",
    "clipboard clipboard-paste",
    "save",
    "printer",
    "undo undo-2",
    "redo redo-2",
    "bold",
    "italic",
    "underline",
    "link link-2",
    "filter",
    "mail heart pause play settings user house zoom-in bell circle arrow-right arrow-down arrow-up square file minus grid-2x2 cloud upload lock eye image share camera refresh-cw",
)


def icons(path):
    if sha256(path.read_bytes()).hexdigest() != SOURCE:
        raise ValueError("Expected lucide-static 0.468.0")
    with tarfile.open(path, "r:gz") as tg:
        return [
            [tg.extractfile(f"package/icons/{name}.svg").read().decode() for name in group.split()] for group in GLYPHS
        ]


def svg(g, size, weight):
    return (
        g.replace('width="24"', f'width="{size}"', 1)
        .replace('height="24"', f'height="{size}"', 1)
        .replace('stroke-width="2"', f'stroke-width="{weight}"', 1)
    )


def gallery(page, glyphs, out):
    cells = [
        (i, svg(g, size, weight))
        for i, group in enumerate(glyphs)
        for g in group
        for size in (16, 20, 24, 28, 32)
        for weight in (1.5, 2.25)
    ]
    masks = []
    for start in range(0, len(cells), 160):
        page.set_content(
            "<!doctype html><style>body{margin:0;width:800px;display:grid;grid-auto-rows:50px;grid-template-columns:repeat(16,50px)}div{height:50px;display:grid;place-items:center}</style>"
            + "".join(f"<div>{icon}</div>" for _, icon in cells[start : start + 160])
        )
        boxes = page.evaluate("""()=>[...document.querySelectorAll('div')].map(cell=>{
          const {x,y,width:w,height:h}=cell.getBoundingClientRect();
          return [x,y,w,h,cell.querySelector('svg').getAttribute("class")];
        })""")
        assert len(boxes) == len(cells[start : start + 160])
        image = 255 - cv2.imdecode(np.frombuffer(page.screenshot(), np.uint8), 0)
        for k, _ in enumerate(cells[start : start + 160]):
            x, y, w, h, icon = boxes[k]
            assert w == h == 50 and 0 <= x <= 850 and 0 <= y <= 530 and icon in cells[start + k][1]
            patch = image[y : y + 50, x : x + 50]
            assert patch.sum() > 1000 and not patch[[0, -1], :].any() and not patch[:, [0, -1]].any(), (
                k,
                icon,
                patch.max(),
                patch.sum(),
            )
            masks.append(patch)
    desc = encode(masks)
    with out.open("xb") as f:
        np.savez_compressed(
            f,
            templates=np.rint(desc * 255).clip(0, 255).astype("uint8"),
            classes=np.array([i for i, _ in cells], dtype="uint8"),
        )
    print("templates", len(cells), flush=True)


def development(page, glyphs, path):
    path.mkdir()
    with (path / "truth.jsonl").open("x") as out:
        for seed in range(20):
            rng = random.Random(seed + 47318)
            dark = seed % 2
            bg, fg = ("#252936", "#d0d9ef") if dark else ("#f5f7fd", "#232735")
            labels = rng.sample(range(len(LABELS)), 13) + [len(LABELS)] * 4
            rng.shuffle(labels)
            items = "".join(
                "<button>"
                + svg(rng.choice(glyphs[i]), rng.choice((16, 18, 22, 26, 30, 32)), rng.choice((1.7, 2, 2.4)))
                + "</button>"
                for i in labels
            )
            page.set_content(
                f"<style>body{{background:{bg};color:{fg};font:15px Arial;margin:16px}}button{{display:inline-grid;place-items:center;color:inherit;border:none;width:49px;height:50px;background:none;vertical-align:top}}div{{padding:11px;border-bottom:1px solid #8298ae}}</style><b>Drafts</b><p>Office &nbsp;   Edit &nbsp;   View &nbsp;   Help</p>"
                + items
                + "".join(
                    f"<div>Item {i} &nbsp; Example file &nbsp; 12:30 &nbsp;  A &nbsp; Q &nbsp; + &nbsp; Review</div>"
                    for i in range(8)
                )
            )
            boxes = page.evaluate("""()=>[...document.querySelectorAll('button')].map(el=>{
               const {x,y,width:w,height:h}=el.getBoundingClientRect();return {x,y,w,h}})""")
            name = f"dev{seed}.jpg"
            page.screenshot(path=path / name, type="jpeg", quality=90)
            print(
                json.dumps(
                    dict(frame=name, boxes=[dict(label=(LABELS + ("other",))[i], **b) for i, b in zip(labels, boxes)])
                ),
                file=out,
            )


if __name__ == "__main__":
    glyphs = icons(Path(sys.argv[1]))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        page = browser.new_page(viewport=dict(width=900, height=580), service_workers="block")
        page.context.route("**/*", lambda route: route.abort())
        gallery(page, glyphs, Path(sys.argv[2]))
        development(page, glyphs, Path(sys.argv[3]))
        browser.close()
