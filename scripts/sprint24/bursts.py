"""Coverage diagnostic for two UI transitions between Python observations.

Separate, inert page. No action or proposal function is present. Both
policies see identical visible updates. This is not a latency benchmark.
"""

from collections import Counter
import json

from playwright.sync_api import Error, sync_playwright

from .policy import OBSERVE
from .stream import Stream

_SETUP = """() => {
    document.body.replaceChildren("Waiting");
    let epoch = 1;
    window.snapshot = () => ({
        epoch, instruction: document.body.textContent, labels: [], stopped: false
    });
    window.show = text => { epoch++; document.body.replaceChildren(text); };
}"""

# Separate tasks allow the mutation callback to run between renders.
# A synchronous rewrite loses the first state even with a live observer.
_BURST = """async ([cue, recovery, separate]) => {
    show(cue);
    if (separate) await new Promise(resolve => setTimeout(resolve, 0));
    show(recovery);
}"""


def observe(page, policy: str, cue: str, recovery: str, separate: bool) -> str:
    page.evaluate(_SETUP)
    stream = Stream(page) if policy == "stream" else None

    def read(previous):
        return stream.read(previous) if stream else page.evaluate(OBSERVE["event"], previous)

    try:
        initial = read(-1)
        page.evaluate(_BURST, [cue, recovery, separate])
        try:
            first = read(initial["epoch"])
        except Error as exc:
            if stream and "missed generation" in str(exc):
                return "gap detected"
            raise
        if first["epoch"] != 2:
            if policy == "guarded":
                return "gap detected"
            return "lost"
        second = read(first["epoch"])
        if (first["instruction"], second["instruction"], second["epoch"]) != (cue, recovery, 3):
            return "lost"
        return "recovered both"
    finally:
        if stream:
            stream.reset()


def run():
    results = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        page = browser.new_page()
        page.route("**/*", lambda route: route.abort())
        for separate in (True, False):
            for policy in ("event", "guarded", "stream"):
                counts = Counter(
                    observe(page, policy, cue, recovery, separate)
                    for cue in ("Paused", "Export failed", "Session changed", "Permission required")
                    for recovery in ("Waiting", "Report ready", "Retrying")
                )
                results[f"{'separate' if separate else 'same'} task / {policy}"] = dict(counts)
        browser.close()
    return results


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
