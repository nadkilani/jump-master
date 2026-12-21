"""One synthetic screen, one inference, twelve read-only queries. No OS or user data."""

import asyncio
import json
from types import SimpleNamespace
from playwright.sync_api import sync_playwright
from adapter import IconGrounder
from engine import LABELS, Scope
from render import blank
from scenes import install


async def demonstrate(jpeg):
    frame = SimpleNamespace(jpeg=jpeg)
    scope = Scope(request=1, generation=1, window="synthetic mail")
    agent = IconGrounder(lambda f: scope if f is frame else None)
    await agent.prepare(frame)
    points = {label: await agent.locate(label, frame) for label in LABELS}
    assert agent.specialist.calls == 1 and agent.specialist.hits == len(LABELS)
    agent.invalidate()
    print(json.dumps(points, indent=2))


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        page = blank(browser)
        install(page, "mail", 700)
        image = page.screenshot(type="jpeg", quality=90)
        browser.close()
    asyncio.run(demonstrate(image))
