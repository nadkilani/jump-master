"""Can an already queued stop lose to the next operation? Offline development only."""

import json
from pathlib import Path
import random
import sys
import time
from playwright.sync_api import sync_playwright

from bench import ADAPTER, BARRIER, LOCAL, fixture

SOURCES = {
    "timer": "cb => setTimeout(cb,0)",
    "message": """cb => {
        const channel=new MessageChannel();
        channel.port1.onmessage=()=>{ channel.port1.close(); channel.port2.close(); cb(); };
        channel.port2.postMessage(1);
    }""",
}
assert ADAPTER.count("queueMicrotask(") == 1


def run(page, source, driver, n):
    adapter = ADAPTER.replace("queueMicrotask(", f"({SOURCES[source]})(")
    request = {f"Topic{i}": f"Draft{i}" for i in range(n)}
    page.evaluate(adapter, dict(request=request, mode="queued_stop", prefix=1, focus="Topic0", mini=False))
    start = time.perf_counter_ns()
    if driver == "bridge":
        status = fixture.recover(lambda arg: page.evaluate("arg=>window.runOp(arg)", arg), request, "scoped")
    else:
        result = page.evaluate(LOCAL if driver == "yield" else BARRIER, dict(arm="scoped", request=request))
        status = result["status"]
    ns = time.perf_counter_ns() - start
    # Observe delivery even if the driver already returned a synthetic receipt.
    page.wait_for_function("window.audit().stopped", timeout=2000)
    audit = page.evaluate("window.audit()")
    return dict(driver=driver, source=source, n=n, status=status, ns=ns, **audit)


def main(out):
    rng = random.Random(57102)
    with out.open("x") as f, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        page = browser.new_page(service_workers="block")
        page.context.route("**/*", lambda route: route.abort())
        for i in range(12):
            jobs = [
                (source, driver, n) for source in SOURCES for n in (3, 9) for driver in ("bridge", "yield", "timer")
            ]
            rng.shuffle(jobs)
            for job in jobs:
                row = run(page, *job)
                print(json.dumps(dict(rep=i, **row), separators=(",", ":")), file=f, flush=True)
                assert row["events"] == ["queued_stop"]
                assert not any(row[k] for k in ("privateReads", "overwrites", "postStop", "foreignWrites"))
        browser.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
