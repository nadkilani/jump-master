"""One opt-in synthetic browser pilot. Check current Google pricing before running."""

import asyncio
import getpass
import json
from pathlib import Path
import re
import sys
import warnings

from freefall.providers._http import aclose_all
from provider_check import GeminiProvider, Suite, async_playwright

MODEL = "gemma-4-31b-it"
ORIGIN = "https://generativelanguage.googleapis.com/v1beta"
PILOT = ("click-button", "click-link", "click-test-2", "click-button-sequence", "enter-text", "enter-text-2")


class Meter(GeminiProvider):
    async def stream(self, *args, **kwargs):
        self.calls += 1
        try:
            async for part in super().stream(*args, **kwargs):
                yield part
        except Exception as e:
            self.error = reason(e)
            raise


def reason(e):
    # Never serialize the error body, headers or query string.
    message = str(e).lower()
    for pattern, category in (
        ("429|resource.exhausted", "quota"),
        ("api.key|401|403", "access"),
        ("certificate", "tls"),
        ("does not support|unsupported|not supported", "capability"),
        ("400|invalid.argument", "request"),
        ("timeout|timed out", "timeout"),
        ("50[0234]", "upstream"),
    ):
        if re.search(pattern, message):
            return category
    return type(e).__name__


async def run(roots, output):
    if not sys.stdin.isatty() or output.exists():
        raise RuntimeError("A terminal and an unused output path are required")
    suite = Suite(*roots)
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        key = getpass.getpass("Google API access for synthetic pilot: ")
    if not key:
        raise RuntimeError("No credential")
    with output.open("x") as out:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(executable_path="/usr/bin/chromium")
            try:
                for task in PILOT:
                    provider = Meter(MODEL, key, ORIGIN, thinking=None)
                    provider.calls = 0
                    provider.error = None
                    report = dict(task=task, model=MODEL, chromium=browser.version)
                    try:
                        row = await suite.evaluate(browser, task, provider)
                        report.update(
                            status=row["status"],
                            done=row["done"],
                            raw=row["raw"],
                            elapsed_ms=row["elapsed_ms"],
                            actions=len(row["actions"]),
                            confirmations=len(row["approvals"]),
                        )
                    except Exception as e:
                        report["error"] = provider.error or reason(e)
                    if provider.error:
                        report["error"] = provider.error
                    report["turns"] = provider.calls
                    print(json.dumps(report), file=out, flush=True)
                    print(report, flush=True)
                    if report.get("error"):
                        break
            finally:
                await browser.close()
                await aclose_all()


if __name__ == "__main__":
    asyncio.run(run(list(map(Path, sys.argv[1:4])), Path(sys.argv[4])))
