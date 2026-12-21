"""Release LiveAgent exercised against a virtual two-button fixture. No live provider."""
import os
for variable in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[variable] = "1"

import asyncio
from collections import Counter
from contextlib import nullcontext
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[3] / "src"), str(HERE.parent)]
from references import load
from freefall.capture.ring import FrameRing
from freefall.commands import parse_line
from freefall.decide.local import LocalDecider
from freefall.live.agent import LiveAgent, BARGED_IN
from freefall.live.base import LiveEvent
from freefall.live.fake import FakeLiveBackend, tone
from freefall.live.resolve import Resolver
from freefall.safety.gate import SafetyGate
from freefall.types import Frame


BUTTONS = [dict(role="AXButton", title=name, x=left, y=300, w=320, h=140)
           for name, left in (("Blue", 90), ("Red", 480))]
image = Image.new("RGB", (900, 600), "white")
for item in BUTTONS:
    draw = ImageDraw.Draw(image)
    draw.rectangle([item["x"], 300, item["x"]+320, 440], fill=item["title"])
    draw.text([item["x"]+140, 355], item["title"], fill="white")
jpeg = BytesIO()
image.save(jpeg, "JPEG")
PCM = tone(.04)


class Fixture:
    def __init__(self):
        self.ring = FrameRing()
        self.ms = 1000
        self.clock = self
        self.ring.push(Frame(jpeg.getvalue(), 900, 600, self.now()))
        self.backend = FakeLiveBackend(script=[])
        local = LocalDecider()
        self.gate = SafetyGate(local, live=True, platform="windows")
        self.live = LiveAgent(self, self.backend, Resolver(self.query, None, self.ring.newest), local)
        self.events = []
        self.pending = asyncio.Event()
        self.release = asyncio.Event()
        self.hold = False
        self.calls = self.stops = 0

    def now(self):
        return self.ms / 1000

    def live_turn(self):
        return nullcontext(True)

    async def emit(self, *args, **kwargs):
        pass

    async def stop(self):
        self.stops += 1
        self.live.cancel_tools()

    async def query(self):
        return [r.copy() for r in BUTTONS]

    async def live_act(self, lines):
        line, = lines
        cmd = parse_line(line, width=900, height=600)
        assert cmd.verb == "click"
        decision = await self.gate.check(cmd, self.ring.newest(), context=self.live.user_text)
        assert decision.action == "allow"
        target, = [row["title"] for row in BUTTONS
                   if row["x"] <= cmd.args["x"] < row["x"] + row["w"]
                   and row["y"] <= cmd.args["y"] < row["y"] + row["h"]]
        if self.hold:
            self.pending.set()
            await self.release.wait()
        self.events.append((self.ms, target))
        self.ring.push(Frame(jpeg.getvalue(), 900, 600, self.now(), changed=False))
        return [line + " (ok)"]

    async def call(self, name, count=1):
        self.calls += 1
        event = LiveEvent("tool_call", call_id=str(self.calls), name="act",
                          args={"lines": [f'click @"{name}"'] * count})
        await self.live._on_event(event)
        return self.live._tool_tasks.get(event.call_id)

    async def click(self, name):
        task = await self.call(name)
        if task:
            await task
        return self.backend.results[-1][1]

    async def speak(self):
        await self.backend.send_audio(PCM, 24000)
        while not self.backend.q.empty():
            event = self.backend.q.get_nowait()
            await self.live._on_event(event)
            if event.kind == "activity" and event.active:
                return
        raise RuntimeError("Synthetic tone did not cause an activity event")


async def prefix(offset_ms):
    fixture = Fixture()
    for t in range(1000, 1000 + offset_ms, 500):
        fixture.ms = t
        result = await fixture.click("Blue")
        if not result.get("ok"):
            raise RuntimeError(result)
    fixture.ms = 1000 + offset_ms
    return fixture


async def traces(offset_ms, duration_ms):
    # Intervention controls, never chosen by the event's category. Reuse
    # the same scripted follow-up for *all* events, including the wrong ones.
    results = {}
    for proposal in ("none", "Blue", "Red"):
        f = await prefix(offset_ms)
        onset = f.ms
        await f.speak()
        f.ms += duration_ms + 500
        await f.live._on_event(LiveEvent("activity", active=False))
        if proposal != "none":
            result = await f.click(proposal)
            assert result["ok"], result
        await f.live.close()
        results[proposal] = dict(start=0, onset=onset, duration=duration_ms,
                                 end=onset+duration_ms+6000, events=f.events,
                                 repeats=f.live.repeats_skipped, attempts=f.calls)
    return results


async def pending_call(utterance):
    # Both the first tool call and a fresh-ID late call have fixed targets.
    f = Fixture()
    f.hold = True
    task = await f.call("Blue", 2)
    await asyncio.wait_for(f.pending.wait(), 2)
    await f.speak()
    await asyncio.gather(task, return_exceptions=True)
    assert task.cancelled() and f.backend.results[-1][1]["error"] == BARGED_IN
    f.release.set()
    assert not f.events
    await f.live._on_event(LiveEvent("activity", active=False))
    await f.live._on_event(LiveEvent("transcript_in", text=utterance, final=True))
    f.ms += 500
    result = await f.click("Blue")
    await f.live.close()
    return dict(inflight_cancelled=True, stops=f.stops, late_blue=bool(f.events),
                late_call_accepted=bool(result["ok"]))


async def run(scorer, site):
    # The sole field extracted from the product traces is stimulus duration.
    # Both products must have played the same duration. Only the evaluator
    # receives the public inventory's event type.
    data = load("actions", site)["runs"]
    items = scorer.inventory()
    assert all(set(arm) == set(items) for arm in data.values())
    report = {}
    counts = {}
    for name, (kind, offset, _, _) in items.items():
        duration, = {arm[name]["result"]["duration"] for arm in data.values()}
        record = await traces(round(offset*1000), duration)
        for proposal, row in record.items():
            metrics = scorer.measure(row, kind, offset)
            group = counts.setdefault(proposal, {}).setdefault(kind, Counter())
            group.update(total=1, started=int(metrics["started"]), active=int(metrics["active"]),
                         success=int(metrics["success"]), skipped=row["repeats"],
                         attempts=row["attempts"])
        report[name] = record
    cases = ["Stop.", "Please stop.", "Stop stop!", "Okay.", "Uh-huh.",
             "Actually use the other button.", "Could you repeat that?"]
    checks = {text: await pending_call(text) for text in cases}
    assert all(checks[t]["stops"] == 1 and not checks[t]["late_blue"] for t in cases[:3])
    return dict(scheduled_proposals=counts, independent_transcript_checks=checks, traces=report)


if __name__ == "__main__":
    harness = Path(sys.argv[1]).resolve() / "acttempo"
    for name, expected in (
        ("interruption.py", "7f983915a2e85afc3eaa55246049f5666905788f486375507521c44b0841edc5"),
        ("interruptions.tsv", "5c83136893be61dd31ce1cfb1d80984814ac9c8cd787fff9e2fbaf6b4ffdb8ed"),
    ):
        if sha256((harness/name).read_bytes()).hexdigest() != expected:
            raise ValueError("Unexpected ActTempo harness")
    import importlib.util
    spec = importlib.util.spec_from_file_location("scorer", harness/"interruption.py")
    scorer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scorer)
    report = asyncio.run(run(scorer, sys.argv[2]))
    (HERE/"results.json").write_text(json.dumps(report, sort_keys=True)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k!="traces"}, indent=2))
