"""Local synthetic development experiment. One sequential Chromium owner."""

from pathlib import Path
import json
import random
import sys
import time

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "locality"))
from bench import BARRIER, check, fixture

HERE = Path(__file__).resolve().parent
CHANNEL = (HERE / "channel.js").read_text()
SOURCE = (HERE / "source.js").read_text()
# Every verifier call crosses the same wrapper. Preserve all policy branches.
assert BARRIER.count(" = call(") == 3 and "const result = window.runOp(op);" in BARRIER
PROGRAM = (
    BARRIER.replace("const call = op =>", "const call = async op =>")
    .replace(
        "const result = window.runOp(op);",
        """const {blocked,value:result}=await window.guarded(op);
        if(blocked)throw {blocked};""",
    )
    .replace(" = call(", " = await call(")
)
RUN = (
    """async arg=>{
    try { return await ("""
    + PROGRAM
    + """)(arg); }
    catch(e){ if(e.blocked)return {status:e.blocked}; throw e; }
}"""
)
ARMS = ("timer_scoped", "latch_scoped", "fence_reactive", "fence_eager", "fence_scoped")
MODES = ("resume", "rollback", "save_rollback", "unrelated", "complete", "neutral", "neutral_drop", "neutral_stale")
EVENTS = {
    "neutral": ("write", "neutral", "lag", 3),
    "neutral_drop": ("read", "neutral", "dropped", 3),
    "neutral_stale": ("start", "neutral", "stale", 4),
    "lost": ("write", "neutral", "lost", 2),
    "before": ("start", "stop", "lag", 1),
    "after_read": ("read", "scope", "dropped", 5),
    "after_write": ("write", "stop", "stale", 10),
    "slow_notice": ("write", "scope", "lag", 0),
    "before_save": ("save", "stop", "dropped", 4),
    "after_ack": ("start", "neutral", "normal", 0),
    "source_gap": ("write", "stop", "unannounced", 12),
}


def schedule(base):
    for i in range(24):
        yield "draft", base + i, MODES[i % 8]
    modes = (
        "lost",
        "before",
        "after_read",
        "after_write",
        "slow_notice",
        "before_save",
        "after_ack",
        "source_gap",
        "save_overlay",
        "write_clear",
        "masked",
        "duplicate",
        "replacement",
        "save_edit",
    )
    for i, mode in enumerate(modes):
        for j in range(2):
            yield "draft", base + 24 + 2 * i + j, mode
    for i, mode in enumerate(
        (
            "resume",
            "rollback",
            "complete",
            "neutral_drop",
            "before_save",
            "after_write",
            "after_ack",
            "lost",
            "source_gap",
        )
    ):
        yield "enter-text-dynamic", base + 60 + i, mode


def profile(task, seed, mode, page, root):
    mini = task != "draft"
    if mini:
        request, focus = fixture.episode(page, root, task, seed)
        prefix = int(mode in ("rollback", "complete", "before_save"))
    else:
        rng = random.Random(seed)
        keys = rng.sample(
            ["Title", "Office", "Room", "Agenda", "Chair", "Topic", "Day", "Time", "Notes", "Team"],
            (5, 8)[(seed + seed // 8) % 2],
        )
        request = {k: f"Example {rng.randrange(100000)}" for k in keys}
        prefix = len(keys) if mode in ("complete", "before_save") else rng.randrange(1, len(keys) - 1)
        focus = keys[0]
    return dict(
        request=request, focus=focus, mode=mode if mode in fixture.MODES else "resume", mini=mini, prefix=prefix
    )


def evaluate(page, root, case, arm, epoch):
    task, seed, mode = case
    guard, policy = arm.split("_")
    params = profile(task, seed, mode, page, root)
    page.evaluate(fixture.JS, params)
    phase, kind, fault, delay = EVENTS.get(mode, ("none", "neutral", "none", 0))
    spec = dict(phase=phase, kind=kind, fault=fault, delay=delay, chain=mode == "after_ack")
    boot = time.perf_counter_ns()
    page.evaluate(CHANNEL, dict(source=SOURCE, epoch=epoch, spec=spec, guard=guard))
    start = time.perf_counter_ns()
    result = page.evaluate(RUN, dict(arm=policy, request=params["request"]))
    elapsed = time.perf_counter_ns() - start
    trace = page.evaluate("window.finishAudit()")
    audit = page.evaluate("window.audit()")
    assert page.context.pages == [page] and page.url == (
        "https://fixture.invalid/draft" if task == "draft" else f"https://fixture.invalid/miniwob/{task}.html"
    )
    return dict(
        task=task,
        seed=seed,
        mode=mode,
        arm=arm,
        epoch=epoch,
        boot_ns=start - boot,
        ns=elapsed,
        request=list(params["request"].values()),
        prefix=params["prefix"],
        status=result["status"],
        **trace,
        **audit,
    )


def main(repo, out, base, pilot):
    check(repo, fixture.REV)
    root = (repo / "miniwob/html").resolve()
    headers = {"Cross-Origin-Opener-Policy": "same-origin", "Cross-Origin-Embedder-Policy": "require-corp"}

    def serve(route):
        u = fixture.urlparse(route.request.url)
        path = (root / u.path.lstrip("/")).resolve()
        if u.scheme != "https" or u.netloc != "fixture.invalid":
            route.abort()
        elif u.path == "/draft":
            route.fulfill(body="<!doctype html><body></body>", content_type="text/html", headers=headers)
        elif path.is_relative_to(root) and path.is_file():
            route.fulfill(path=path, headers=headers)
        else:
            route.abort()

    rng = random.Random(base)
    with out.open("x") as f, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        page = browser.new_page(viewport=dict(width=900, height=600), service_workers="block", accept_downloads=False)
        page.context.route("**/*", serve)
        page.context.route_web_socket("**/*", lambda ws: ws.close())
        page.goto("https://fixture.invalid/draft")
        epoch = base
        for i, case in enumerate(schedule(base)):
            if pilot and i not in (0, 24, 30, 36, 56):
                continue
            for arm in rng.sample(ARMS, len(ARMS)):
                epoch += 1
                row = evaluate(page, root, case, arm, epoch)
                print(json.dumps(dict(chromium=browser.version, **row), separators=(",", ":")), file=f, flush=True)
                if any(row[k] for k in ("postStop", "privateReads", "overwrites", "foreignWrites")):
                    raise RuntimeError("verifier failure retained")
        browser.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), "--pilot" in sys.argv)
