"""Independent challenge for the previously unannounced arrival."""

import itertools
import json
from pathlib import Path
import random
import sys

from playwright.sync_api import sync_playwright
import experiment as exp

CASES = ("clean", "mailbox", "upstream", "dropcheck", "badcheck")
DRIVERS = ("fence_scoped", "ask_scoped")


def setup():
    exp.SOURCE = (
        exp.SOURCE.replace("onmessage = async", "const processMessage = async") + (exp.HERE / "mailbox.js").read_text()
    )
    send = "worker.postMessage({epoch,ticket:current,kind,fault,delay,shared:state.buffer});"
    assert exp.CHANNEL.count(send) == 1
    exp.CHANNEL = exp.CHANNEL.replace(
        send,
        """
        const send=()=>worker.postMessage({epoch,ticket:current,kind,
            fault:fault==='upstream'?'unannounced':fault,delay,shared:state.buffer});
        if(fault==='upstream')setTimeout(send,12);
        else send();
    """,
    ).replace("if(fault!=='unannounced')", "if(!['unannounced','upstream'].includes(fault))")
    exp.CHANNEL = exp.CHANNEL.replace(
        "    let fired=false,second=false;", (exp.HERE / "ask.js").read_text() + "\n    let fired=false,second=false;"
    )
    exp.CHANNEL = exp.CHANNEL.replace(
        "        let verdict=await probe();",
        """
        if(guard==='ask' && !(await checkWorker(op)))return {blocked:'hold'};
        let verdict=await probe();
    """,
    )
    exp.EVENTS.update(
        mailbox=("write", "stop", "unannounced", 12),
        upstream=("write", "stop", "upstream", 0),
        dropcheck=("none", "neutral", "dropcheck", 0),
        badcheck=("none", "neutral", "badcheck", 0),
    )

    assert "async function checkWorker" in exp.CHANNEL and "await checkWorker(op)" in exp.CHANNEL
    assert "const processMessage" in exp.SOURCE and "setTimeout(send,12)" in exp.CHANNEL


def main(out):
    setup()
    paired(out, 61400, CASES, DRIVERS)


def paired(out, base, cases, drivers):
    rng = random.Random(base)
    with out.open("x") as f, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        page = browser.new_page(service_workers="block")

        def serve(route):
            if route.request.url == "https://fixture.invalid/draft":
                route.fulfill(
                    body="<!DOCTYPE html><body></body>",
                    content_type="text/html",
                    headers={
                        "Cross-Origin-Opener-Policy": "same-origin",
                        "Cross-Origin-Embedder-Policy": "require-corp",
                    },
                )
            else:
                route.abort()

        page.context.route("**/*", serve)
        page.context.route_web_socket("**/*", lambda ws: ws.close())
        page.goto("https://fixture.invalid/draft")
        epoch = 100000
        for i, mode in itertools.product(range(8), cases):
            for driver in rng.sample(drivers, 2):
                epoch += 1
                row = exp.evaluate(page, None, ("draft", base + i, mode), driver, epoch)
                print(json.dumps(row, separators=(",", ":")), file=f, flush=True)
        browser.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
