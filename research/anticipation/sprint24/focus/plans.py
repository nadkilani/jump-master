"""Diagnostic scripted controls through the pinned grader. No model or approval."""

import asyncio
import json
from pathlib import Path
import sys

from freefall.providers.fake import FakeProvider

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "typed_bridge"))
from provider_check import LocalBrowser, Suite, async_playwright


async def controls(browser, suite, task):
    page = await LocalBrowser(browser, suite.root).new_page(
        viewport=dict(width=900, height=600), service_workers="block"
    )
    await page.context.route_web_socket("**/*", lambda ws: ws.close())
    await page.goto(suite.assets[task].as_uri())
    await page.wait_for_function("window.WOB_TASK_READY && window.core && core.cover_div")
    await page.evaluate(
        "Math.seedrandom(1);core.EPISODE_MAX_TIME=65000;core.startEpisodeReal();document.body.style.zoom='2'"
    )
    query = await page.locator("#query").inner_text()
    assert query == suite.refs[task]
    text = query.split('"')[1]
    if "lower case" in query:
        text = text.lower()
    lines = []
    for selector in ("#tt", "#subbtn"):
        box = await page.locator(selector).bounding_box()
        x = round((box["x"] + box["width"] / 2) * 1000 / 900)
        y = round((box["y"] + box["height"] / 2) * 1000 / 600)
        lines.append(f"click {x} {y}")
    await page.context.close()
    return lines[0], f'type "{text}"', lines[1]


async def run(roots):
    suite = Suite(*roots)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(executable_path="/usr/bin/chromium")
        for task in ("enter-text", "enter-text-2"):
            click, typing, submit = await controls(browser, suite, task)
            for plan, steps in (("click_first", [click, typing, submit]), ("type_first", [typing, submit])):
                stream = FakeProvider(script=["\n".join(steps) + '\ndone "end"\n'], chunk=4096)
                row = await suite.evaluate(browser, task, stream)
                assert not any(a["accepted"] for a in row["approvals"])
                print(
                    json.dumps(
                        dict(
                            task=task,
                            plan=plan,
                            events=len(row["actions"]),
                            **{k: row[k] for k in ("status", "done", "raw", "commands", "approvals")},
                        )
                    ),
                    flush=True,
                )
        await browser.close()


if __name__ == "__main__":
    asyncio.run(run(list(map(Path, sys.argv[1:]))))
