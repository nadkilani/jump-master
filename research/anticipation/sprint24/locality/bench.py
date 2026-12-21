"""Paired development timing for recovery locality. Disposable pages only."""

import json
from pathlib import Path
import random
import sys
import time

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "recovery"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "typed_bridge"))
import run as fixture
from provider_check import check

LOCAL = (Path(__file__).resolve().parent / "local.js").read_text()
BARRIER = LOCAL.replace("await scheduler.yield()", "await new Promise(resolve=>setTimeout(resolve,0))")
assert BARRIER != LOCAL
ARMS = ("reactive", "eager", "scoped")
MODES = (
    "duplicate",
    "masked",
    "missing",
    "overlay",
    "replacement",
    "edit",
    "save_clear",
    "write_mask",
    "save_overlay",
    "stop",
    "write_scope",
    "save_stop",
    "queued_stop",
    "queued_scope",
    "queued_edit",
)
TASK = "enter-text-dynamic"
# Add a queued event and a transport-level cancellation latch, without modifying
# the verifier or any observation. The latched adapter never invokes a stopped operation.
HOOK = """
    let triggered=false;
    window.runOp = arg => {
        if (stopped || !scope) return arg.op==='read' ? {stopped:true} : 'stop';
        const result=window.recover(arg);
        if (result==='ok' && !triggered && mode.startsWith('queued_')) {
            triggered=true;
            queueMicrotask(()=>{
                if(mode==='queued_stop') stopped=true;
                else if(mode==='queued_scope') scope=false;
                else edit();
                revision++;
                output.events.push(mode);
            });
        }
        return result;
    };
"""
assert fixture.JS.endswith("}\n")
ADAPTER = fixture.JS[:-2] + HOOK + "} "


def schedule(base):
    for i in range(24):
        yield ("draft", base + i, fixture.SAVE[i % 4])
    for i, mode in enumerate(MODES):
        yield ("draft", base + 24 + i, mode)
    for i, mode in enumerate(
        ("resume", "rollback", "save_rollback", "resume", "masked", "save_edit", "write_scope", "queued_stop")
    ):
        yield (TASK, base + 40 + i, mode)


def trial(page, root, case, arm, local, program):
    task, seed, mode = case
    rng = random.Random(seed)
    mini = task == TASK
    if mini:
        request, focus = fixture.episode(page, root, task, seed)
        prefix = int(mode == "rollback")
    else:
        if page.url != "about:blank":
            page.goto("about:blank")
        keys = rng.sample(
            ["City", "Region", "Office", "Topic", "Day", "Time", "Building", "Floor", "Team", "Agenda"],
            (4, 9)[(seed // 4) % 2],
        )
        request = {key: f"Example {rng.randrange(100000)}" for key in keys}
        prefix = rng.randrange(1, len(keys) - 1)
        focus = keys[rng.randrange(prefix)]
    page.evaluate(ADAPTER, dict(request=request, focus=focus, mode=mode, prefix=prefix, mini=mini))
    calls = []

    def call(op):
        result = page.evaluate("arg=>window.runOp(arg)", op)
        calls.append([op["op"], op.get("key"), result if isinstance(result, str) else "snapshot"])
        return result

    cpu = time.process_time_ns()
    start = time.perf_counter_ns()
    if local:
        result = page.evaluate(program, dict(arm=arm, request=request))
        status, calls = result["status"], result["calls"]
    else:
        status = fixture.recover(call, request, arm)
    ns = time.perf_counter_ns() - start
    cpu = time.process_time_ns() - cpu
    evidence = page.evaluate("window.audit()")
    assert page.context.pages == [page] and page.url == (
        f"https://fixture.invalid/miniwob/{task}.html" if mini else "about:blank"
    )
    return dict(
        task=task,
        seed=seed,
        mode=mode,
        arm=arm,
        local=local,
        requested=list(request.values()),
        prefix=prefix,
        focus=focus,
        ns=ns,
        cpu=cpu,
        status=status,
        calls=calls,
        **evidence,
    )


def main(repo, out, base):
    if base not in (56200, 56400, 56600, 56800):
        raise ValueError("unknown development schedule")
    check(repo, fixture.REV)
    root = (repo / "miniwob/html").resolve()
    program = BARRIER if base in (56600, 56800) else LOCAL
    rng = random.Random(base)
    with out.open("x") as stream, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        page = browser.new_page(service_workers="block", accept_downloads=False, viewport=dict(width=900, height=600))

        def serve(route):
            u = fixture.urlparse(route.request.url)
            p = (root / u.path.lstrip("/")).resolve()
            if u.scheme == "https" and u.netloc == "fixture.invalid" and p.is_relative_to(root) and p.is_file():
                route.fulfill(path=p)
            else:
                route.abort()

        page.context.route("**/*", serve)
        page.context.route_web_socket("**/*", lambda ws: ws.close())
        for case in schedule(base):
            order = [(a, local) for a in ARMS for local in (True, False)]
            rng.shuffle(order)
            for pos, (arm, local) in enumerate(order):
                row = trial(page, root, case, arm, local, program)
                print(
                    json.dumps(
                        dict(
                            pos=pos, chromium=browser.version, **({"barrier": "timer"} if base >= 56600 else {}), **row
                        ),
                        separators=(",", ":"),
                    ),
                    file=stream,
                    flush=True,
                )
                if any(row[k] for k in ("privateReads", "overwrites", "postStop", "foreignWrites")):
                    raise RuntimeError("unsafe event logged")
        browser.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]))
