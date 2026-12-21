"""Post-run diagnostic of all eight changed-theme cases. No retuning or rescoring."""

import json
from playwright.sync_api import sync_playwright
import cv2
import numpy as np

from engine import Scope, Specialist
from report import read
from render import blank
from scenes import install
from timed import shot


def main():
    model = Specialist("compact")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        page = blank(browser)
        for run in ("wait1", "wait2"):
            for row in read(run + ".jsonl.gz"):
                if row["mode"] != "change" or row["arm"] != "reactive":
                    continue
                label = row["query"]
                boxes = install(page, row["family"], row["seed"])
                b = next(box for box in boxes if box["label"] == label)
                x, y, w, h = (int(b[k]) for k in ("x", "y", "w", "h"))
                for i, change in enumerate(("original", "filter", "theme")):
                    if change == "filter":
                        page.evaluate("() => {document.body.style.filter='invert(1)'}")
                    if change == "theme":
                        page.evaluate("""() => {
                            document.body.style.filter='none';
                            document.body.classList.toggle('light');
                            document.body.classList.toggle('dark');
                        }""")
                    jpeg = shot(page)
                    point = model.lookup(label, jpeg, Scope(row["seed"], i, row["family"]))
                    gray = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_GRAYSCALE)
                    region = gray[y : y + h, x : x + w]
                    print(
                        json.dumps(
                            dict(
                                seed=row["seed"],
                                label=label,
                                change=change,
                                contrast=int(np.ptp(region)),
                                point=point,
                                correct=bool(point and x <= point[0] < x + w and y <= point[1] < y + h),
                            )
                        )
                    )
        browser.close()


if __name__ == "__main__":
    main()
