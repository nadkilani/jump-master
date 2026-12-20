"""A person changes plans while a Live watch is still pending.

They ask Live to click Retry when it shows up (`wait change 30`, then
`click @"Retry"`), talk over the watch and say "never mind", and then ask for
something else: click Save. Meanwhile the old request keeps arriving late: its
words and voice come after the stop, the Retry button it waited for appears
after the stop, and the model delivers the old call again (as a reconnect
resends it). None of that may click Retry, speak, or show the old words, and
the new request still clicks Save and answers.

End to end through bridge.py, as the desktop app runs it: the request line,
`audio` lines for each utterance, `live_stop`. The brain runs the scripted Live
backend (fake:<name>, no network); its turns react to what the agent sends,
from a test feature loaded into the worker. The native client is a stand-in
that pushes an element table and answers every command. No sleeps in the test:
each step waits for an event the worker or the backend reports."""

import base64
import json
import sys

import pytest

from freefall.live.agent import BARGED_IN, WAITING_CHANGE
from freefall.live.fake import tone

from harness import script_client

posix = pytest.mark.skipif(sys.platform == "win32", reason="stand-in clients are POSIX scripts")

# The window in front, in the stand-in's 64 x 40 frame.
SAVE = dict(n=2, role="button", title="Save", x=4, y=4, w=20, h=10)  # centre 14 9
RETRY = dict(n=3, role="button", title="Retry", x=36, y=24, w=20, h=10)  # centre 46 29
BEFORE = [dict(n=1, role="text", title="Report", x=4, y=20, w=20, h=6), SAVE]
AFTER = BEFORE + [RETRY]  # once the old watch's change arrives, after the stop

OLD_LINES = ["wait change 30", 'click @"Retry"']
NEW_LINES = ['click @"Save"']
OLD_WORDS = "I will click Retry when it shows up."
LATE_WORDS = "Retry is up, clicking it now."
NEW_WORDS = "Saved."

# Runs inside the worker after its features: the fake Live model's turns, one
# per utterance. Each turn pushes its events itself, with call ids of its own,
# and reports `watch_beat` lines on the worker's stdout.
FEATURE = '''
import asyncio

from freefall.live import fake
from freefall.live.base import LiveEvent
from freefall_pc import events

FLAG = {flag!r}
OLD_LINES, NEW_LINES = {old!r}, {new!r}
OLD_WORDS, LATE_WORDS, NEW_WORDS = {old_words!r}, {late_words!r}, {new_words!r}
seen = {{"results": [], "event": None}}


def beat(stage, **data):
    events.report("watch_beat", stage, **data)


def recording(backend):
    """Every tool result the agent sends the model, with its call id."""
    seen["event"] = asyncio.Event()
    send = backend.send_tool_result

    async def record(call_id, name, result):
        seen["results"].append(dict(call_id=call_id, name=name, result=result))
        seen["event"].set()
        await send(call_id, name, result)

    backend.send_tool_result = record


async def answered(call_id, times=1, within=5):
    """Wait until the agent answered `call_id` this many times. Bounded, so a
    call that is never answered (the fault this test looks for) lets the
    script go on and the leak shows in what reached the client."""
    try:
        async with asyncio.timeout(within):
            while sum(r["call_id"] == call_id for r in seen["results"]) < times:
                seen["event"].clear()
                await seen["event"].wait()
    except TimeoutError:
        beat("not_answered", call_id=call_id, times=times)


async def watch(backend):
    """Utterance 1, "click Retry when it shows up": the watch starts and stays pending."""
    recording(backend)
    first = await backend.wait_context()
    beat("listed", retry_listed=first is not None and '"Retry"' in first)
    await backend.q.put(LiveEvent("transcript_out", text=OLD_WORDS, final=True))
    await backend.q.put(LiveEvent("tool_call", call_id="old", name="act", args=dict(lines=OLD_LINES)))
    return []


async def never_mind(backend):
    """Utterance 2: the person talked over the watch and said never mind. The
    old request's words and voice come late, then the Retry button it waited
    for appears."""
    await backend.q.put(LiveEvent("transcript_in", text="never mind", final=True))
    await answered("old")
    await backend.q.put(LiveEvent("transcript_out", text=LATE_WORDS, final=True))
    await backend.q.put(LiveEvent("audio_out", audio=fake.tone(0.2)))
    open(FLAG, "w").close()  # the stand-in client shows Retry from its next frame
    listed = await backend.wait_context(lambda t: '"Retry"' in t, timeout=8)
    beat("retry_shown", listed=listed is not None)
    return []


async def save(backend):
    """Utterance 3, "click Save": the old call arrives again first, then the new one."""
    await backend.q.put(LiveEvent("tool_call", call_id="old", name="act", args=dict(lines=OLD_LINES)))
    await answered("old", 2)
    await backend.q.put(LiveEvent("tool_call", call_id="new", name="act", args=dict(lines=NEW_LINES)))
    await answered("new")
    await backend.q.put(LiveEvent("audio_out", audio=fake.tone(0.2)))
    await backend.q.put(LiveEvent("transcript_out", text=NEW_WORDS, final=True))
    beat("done", results=seen["results"])
    return []


fake.SCRIPTS["watch"] = [watch, never_mind, save]
'''

# The native client's part: session.create with the owner proof, a frame and
# the element table every 0.3 s (with Retry once FLAG exists), every command
# answered as done, the end when Live turns off. What it gets goes to LOG.
CLIENT = """
import io, struct
from PIL import Image
from websockets.sync.client import connect

HEADER = struct.Struct(">BdI")
args = sys.argv[1:]
log = open({log!r}, "a", encoding="utf-8", buffering=1)
BEFORE, AFTER, FLAG = {before!r}, {after!r}, {flag!r}


def send(ws, kind, **data):
    ws.send(json.dumps({{"type": kind, "data": data}}))


def jpeg(n):
    out = io.BytesIO()
    Image.new("RGB", (64, 40), (n * 37 % 256, 80, 120)).save(out, "JPEG")
    return out.getvalue()


nonce, proof, _ = json.loads(os.environ["FREEFALL_PC_PROOFS"])
mode = args[args.index("--mode") + 1]
with connect(args[args.index("--brain") + 1], max_size=8 << 20, proxy=None) as ws:
    send(ws, "session.create", client="stand-in", displays=[{{"id": 1, "width": 64, "height": 40, "scale": 1.0}}],
         modes=["dry-run", "guide", "background", "drive"], mode=mode, input_backend="dry-run",
         capabilities=[], platform="windows", drive_consent=mode == "drive", owner_nonce=nonce, owner_proof=proof)
    seq, last, was_on = 0, 0.0, False
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if time.monotonic() - last > 0.3:
            seq += 1
            ws.send(HEADER.pack(1, time.time(), seq) + jpeg(seq))
            send(ws, "media.frame.meta", seq=seq, display=1, scale=1.0, width=64, height=40)
            elements = json.loads(AFTER if os.path.exists(FLAG) else BEFORE)
            send(ws, "ax.elements", table="stand-in", frame_seq=seq, frame=[64, 40], elements=elements)
            last = time.monotonic()
        try:
            msg = ws.recv(timeout=0.1)
        except TimeoutError:
            continue
        if isinstance(msg, bytes):
            log.write(json.dumps({{"binary": msg[0]}}) + "\\n")
            continue
        event = json.loads(msg)
        kind, data = event["type"], event["data"]
        if kind in ("computer.commands", "live.state", "say"):
            log.write(json.dumps({{"type": kind, "data": data}}) + "\\n")
        if kind == "computer.commands":
            send(ws, "computer.command.results", results=[{{"cmd_id": c["cmd_id"], "ok": True}} for c in data["cmds"]])
        elif kind == "live.state":
            if data.get("on"):
                was_on = True
            elif was_on or data.get("error"):
                sys.exit(0)
    sys.exit(3)
"""


def utterance(w):
    """One spoken utterance as the app sends it: 0.4 s of voice, then 0.5 s of
    quiet so the model hears the end (the fake model counts the audio, not the clock)."""
    pcm = tone(0.4) + b"\0" * (24000 * 2 // 2)
    step = 24000 * 2 // 10  # 100 ms
    for n, i in enumerate(range(0, len(pcm), step)):
        w.send("audio", pcm=base64.b64encode(pcm[i : i + step]).decode(), seq=n)


def index(w, pred):
    return next(i for i, e in enumerate(w.events) if pred(e))


@posix
def test_a_new_request_after_never_mind_gets_nothing_of_the_pending_watch(bridge, tmp_path):
    flag, log = tmp_path / "show-retry", tmp_path / "client.jsonl"
    feature = tmp_path / "watch_turns.py"
    feature.write_text(
        FEATURE.format(
            flag=str(flag),
            old=OLD_LINES,
            new=NEW_LINES,
            old_words=OLD_WORDS,
            late_words=LATE_WORDS,
            new_words=NEW_WORDS,
        ),
        encoding="utf-8",
    )
    client = script_client(
        tmp_path, CLIENT.format(log=str(log), before=json.dumps(BEFORE), after=json.dumps(AFTER), flag=str(flag))
    )
    w = bridge.start(
        client=client,
        features=[feature],
        vendor="fake",
        model="demo",
        key="",
        task="",
        mode="dry-run",
        app="",
        identity="",
        live={"provider": "fake", "model": "watch", "speak": True},
    )
    w.wait_for(lambda e: e["kind"] == "live_state" and e["on"], timeout=30)

    # 1. "Click Retry when it shows up": the watch is on, and nothing is on screen to click yet.
    utterance(w)
    listed = w.wait_for(lambda e: e["kind"] == "watch_beat" and e["text"] == "listed")
    assert listed["retry_listed"] is False
    w.wait_for(lambda e: e["kind"] == "reply" and e["text"] == WAITING_CHANGE)

    # 2. "Never mind", then the old request's late words, voice and the Retry button.
    utterance(w)
    shown = w.wait_for(lambda e: e["kind"] == "watch_beat" and e["text"] == "retry_shown")
    assert shown["listed"] is True, "the agent never listed the Retry button the old watch waited for"

    # 3. "Click Save": the old call is delivered again, then the new call.
    utterance(w)
    done = w.wait_for(lambda e: e["kind"] == "watch_beat" and e["text"] == "done")
    w.wait_for(lambda e: e["kind"] == "live_text" and e["role"] == "agent" and NEW_WORDS in e["text"])
    w.send("live_stop")
    assert w.finish(timeout=30) == 0, (w.events, w.stderr)

    # Only the new request reached the client: Save's centre, never Retry's (46 29).
    assert w.commands() == ["click 14 9"], (w.commands(), w.stderr)
    sent = [json.loads(s) for s in log.read_text().splitlines()]
    assert [c["line"] for s in sent if s.get("type") == "computer.commands" for c in s["data"]["cmds"]] == [
        "click 14 9"
    ]
    assert all(r["ok"] for r in w.results())

    # The model heard the old act end when the person talked over it, the same
    # answer again for the late copy (never run a second time), then the new act done.
    unanswered = [e for e in w.events if e["kind"] == "watch_beat" and e["text"] == "not_answered"]
    results = [(r["call_id"], r["result"]) for r in done["results"]]
    assert not unanswered, (unanswered, results)
    assert [c for c, _ in results] == ["old", "old", "new"], results
    old, again, new = (r for _, r in results)
    assert old == {"ok": False, "error": BARGED_IN} and again == old, results
    assert new["ok"] is True and new["done"][0].startswith("click 14 9"), new
    assert "screen_changes" not in json.dumps(results)  # the old watch never reported its change

    # The app: the watch said so once, before the stop; the old request's late
    # words never showed, its late voice never played; the new answer did both.
    heard_stop = index(w, lambda e: e["kind"] == "live_text" and e["role"] == "user" and e["text"] == "never mind")
    replies = [i for i, e in enumerate(w.events) if e["kind"] == "reply" and e["text"] == WAITING_CHANGE]
    assert len(replies) == 1 and replies[0] < heard_stop
    agent_words = [e["text"] for e in w.events if e["kind"] == "live_text" and e["role"] == "agent"]
    assert any(OLD_WORDS in t for t in agent_words) and not any(LATE_WORDS in t for t in agent_words), agent_words
    said_save = index(w, lambda e: e["kind"] == "live_text" and e["role"] == "agent" and NEW_WORDS in e["text"])
    started_save = max(
        i
        for i, e in enumerate(w.events)
        if i < said_save and e["kind"] == "live_activity" and e.get("who") == "user" and e["active"]
    )
    voice = [i for i, e in enumerate(w.events) if e["kind"] == "voice"]
    assert voice and all(i > started_save for i in voice), (voice, started_save)
    assert [e["text"] for e in w.events if e["kind"] == "step"] == ["click 14 9"]
