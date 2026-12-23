"""Live mode through the worker (features/live.py): the request, the client
flags, audio from the desktop app to the brain, the model's voice and words
back to the app, an action reaching the client, and every way Live ends.

End to end through bridge.py with the brain's scripted Live backend
(fake:<name>, no network) and a stand-in for `freefall-windows --live`
(live_client.py), because the Rust client gets `--live` in another branch.
The microphone is a recorded request (tests/fixtures/voice/en_open_type.wav,
16 kHz, resampled to 24 kHz) sent as `audio` lines, as the app sends it."""
import base64
import json
from pathlib import Path
import sys
import time
import wave

import pytest

from freefall.live.base import resample_pcm16
from freefall_pc import hooks, request

import live_desktop_test as ldt
from harness import script_client

posix = pytest.mark.skipif(sys.platform == "win32", reason="stand-in clients are POSIX scripts")
REPO = Path(__file__).resolve().parents[2]
STANDIN = Path(__file__).resolve().parent / "live_client.py"
SCRIPT = [[["audio_out", {"seconds": 0.3}], ["transcript_out", {"text": "Pressing Enter."}],
           ["act", {"lines": ["press enter"]}], ["interrupted", {}]]]


def live_request(**fields):
    req = dict(vendor="fake", model="demo", key="", task="", mode="dry-run", app="", identity="",
               live={"provider": "fake", "model": "worker", "speak": True})
    req.update(fields)
    return req


def standin(tmp_path):
    log = tmp_path / "client.jsonl"
    client = script_client(tmp_path, f"import runpy\nrunpy.run_path({str(STANDIN)!r}, run_name='__main__')\n")
    return client, log


def seen(log):
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def speech():
    """The recorded request as 24 kHz PCM16, then 0.8 s of quiet so the model hears the end."""
    with wave.open(str(REPO / "tests/fixtures/voice/en_open_type.wav")) as w:
        pcm = w.readframes(w.getnframes())
        rate = w.getframerate()
    return resample_pcm16(pcm, rate, 24000) + b"\0" * (24000 * 2 * 8 // 10)


def talk(w, pcm, chunk_ms=100):
    step = 24000 * 2 * chunk_ms // 1000
    for n, i in enumerate(range(0, len(pcm), step)):
        try:
            w.send("audio", pcm=base64.b64encode(pcm[i:i + step]).decode(), seq=n)
        except BrokenPipeError:
            return  # the session already ended (Esc twice while the person still talks)
        time.sleep(chunk_ms / 4000)  # faster than real time, still in order


def start(bridge, tmp_path, env=None, **fields):
    client, log = standin(tmp_path)
    w = bridge.start(client=client, live_scripts={"worker": SCRIPT},
                     env=dict(env or {}, STANDIN_LOG=str(log)), **live_request(**fields))
    return w, log


@posix
def test_a_spoken_request_acts_speaks_and_ends_on_live_stop(bridge, tmp_path):
    w, log = start(bridge, tmp_path)
    on = w.wait_for(lambda e: e["kind"] == "live_state" and e["on"], timeout=30)
    assert on["provider"] == "fake:worker" and on["error"] is None
    talk(w, speech())
    # The model's voice reaches the app as `voice` lines (24 kHz PCM16), its words as `live_text`.
    voice = w.wait_kind("voice", timeout=30)
    assert len(base64.b64decode(voice["pcm"])) == 2 * 7200
    w.wait_for(lambda e: e["kind"] == "live_text" and e["role"] == "agent" and "Pressing Enter." in e["text"])
    w.wait_for(lambda e: e["kind"] == "live_activity" and e["interrupted"] is True)
    w.wait_for(lambda e: e["kind"] == "live_activity" and e["who"] == "user" and e["active"] is True)
    # The scripted act reached the client side and was answered.
    w.wait_for(lambda e: e["kind"] == "step" and e["text"] == "press enter", timeout=30)
    w.send("live_stop")
    assert w.finish(timeout=30) == 0, (w.events, w.stderr)
    assert [e["on"] for e in w.events if e["kind"] == "live_state"] == [True, False]
    client = seen(log)
    argv = client[0]["argv"]
    assert "--live" in argv and "--seconds" not in argv and argv[argv.index("--ui-pid") + 1].isdigit()
    assert any(c.get("type") == "computer.commands" and c["data"]["cmds"][0]["line"] == "press enter" for c in client)
    # The voice never goes to the native client.
    assert all(c.get("binary") != 3 for c in client)
    assert any(c.get("ended") for c in client)
    # What the session used: audio heard, frames, a cost estimate.
    used = [e for e in w.events if e["kind"] == "usage" and e.get("phase") == "live"]
    assert used and used[-1]["audio_seconds"] > 1 and used[-1]["frames"] >= 1 and "cost_usd" in used[-1]
    # How long the request took, in plain words, in the usage line and in the
    # report the app offers to save (shown before `done`, verbs only).
    assert used[-1]["timing_lines"][0].startswith("Heard to press: ")
    assert used[-1]["timing"]["heard_to_decided"] is not None
    kinds = [e["kind"] for e in w.events]
    report = next(e for e in w.events if e["kind"] == "task_report")
    assert kinds.index("task_report") < kinds.index("done")
    assert "Live requests (1)\nHeard to press: " in report["report"]


@posix
def test_a_saved_routine_runs_on_the_whole_desktop_once_its_card_is_allowed(bridge, tmp_path):
    """The real worker: `live_routines` in, the tool offered, the card out, its answer in, clicks out."""
    # A backend by a name of its own, as in pc/live_desktop_test.py: the demo's may not act here.
    scripted = tmp_path / "scripted.py"
    scripted.write_text("import freefall.live\nfrom freefall.live.fake import FakeLiveBackend\n"
                        "def make(spec, config, silence_ms=300, **kw):\n"
                        "    b = FakeLiveBackend('x', script=[[('run_routine', {'name': 'Weekly report'})]], silence_ms=300)\n"
                        "    b.name = 'test-script:routine'\n"
                        "    return b\n"
                        "freefall.live.make_backend = make\n")
    elements = [dict(n=1, role="button", title="Export", x=10, y=2, w=20, h=8),
                dict(n=2, role="button", title="Next", x=10, y=22, w=30, h=8)]
    plan = dict(request="export the weekly report", target="notepad",
                steps=[dict(action="press", role="button", label=e["title"]) for e in elements])
    client, log = standin(tmp_path)
    req = ldt.request("drive")
    w = bridge.start(client=client, features=[scripted], **dict(req, live_routines=[dict(name="Weekly report", plan=plan)]),
                     env=dict(STANDIN_LOG=str(log), STANDIN_ELEMENTS=json.dumps(elements), STANDIN_FRONT="notepad"))
    w.wait_for(lambda e: e["kind"] == "live_state" and e["on"], timeout=30)
    talk(w, speech())
    card = w.wait_kind("review", timeout=30)
    assert card["text"] == ('Run the routine Weekly report\n\nIn notepad\n1. Press button "Export"\n2. Press button "Next"')
    time.sleep(0.5)

    def clicks():
        return [c["line"] for s in seen(log) if s.get("type") == "computer.commands" for c in s["data"]["cmds"]]

    assert clicks() == []
    w.send("review", id=card["id"], approve=True)
    w.wait_for(lambda e: len(clicks()) == 2 or e["kind"] == "declined", timeout=30)
    w.send("live_stop")
    assert w.finish(timeout=30) == 0, (w.events, w.stderr)
    assert clicks() == ["click 20 6", "click 25 26"], w.events


@posix
def test_stop_ends_live(bridge, tmp_path):
    w, log = start(bridge, tmp_path)
    w.wait_for(lambda e: e["kind"] == "live_state" and e["on"], timeout=30)
    w.send("stop")
    assert w.finish(timeout=30) == 0
    assert "stopped" in w.kinds()
    assert any(c.get("type") == "live.state" and c["data"]["on"] is False for c in seen(log))


@posix
def test_esc_twice_ends_live_and_the_worker_exits_normally(bridge, tmp_path):
    w, log = start(bridge, tmp_path, env={"STANDIN_ESC": "1"})
    w.wait_for(lambda e: e["kind"] == "live_state" and e["on"], timeout=30)
    talk(w, speech())
    assert w.finish(timeout=40) == 0, (w.events, w.stderr)
    assert [e["on"] for e in w.events if e["kind"] == "live_state"] == [True, False]
    assert w.kinds()[-1] == "stopped" and "Esc" in w.texts("stopped")[-1]


@posix
def test_audio_before_live_is_on_is_heard_and_bad_audio_goes_nowhere(bridge, tmp_path):
    client, log = standin(tmp_path)
    loud = base64.b64encode(b"\x10\x20" * 2400).decode()  # 100 ms
    early = [dict(op="audio", pcm=loud, seq=0)]  # read before the brain even started
    w = bridge.start(client=client, live_scripts={"worker": SCRIPT}, env=dict(STANDIN_LOG=str(log)),
                     control=early, **live_request())
    w.wait_for(lambda e: e["kind"] == "live_state" and e["on"], timeout=30)
    for bad in (dict(pcm="not base64!"), dict(pcm=base64.b64encode(b"\x01" * 3).decode()),
                dict(pcm=base64.b64encode(b"\0" * 20000).decode()), dict(pcm=loud, seq="1")):
        w.send("audio", **bad)
    time.sleep(0.5)
    w.send("live_stop")
    assert w.finish(timeout=30) == 0
    assert "voice" not in w.kinds()  # no quiet after it, so the model never answered
    assert "error" not in w.kinds()
    # The early 100 ms reached the model; none of the bad lines did.
    used = [e for e in w.events if e["kind"] == "usage" and e.get("phase") == "live"]
    assert used and abs(used[-1]["audio_seconds"] - 0.1) < 0.001, used


def lines(pcm, chunk_ms=40, seq=0):
    """`pcm` as the app's `audio` control lines (40 ms each, as the microphone gives them)."""
    step = 24000 * 2 * chunk_ms // 1000
    return [dict(op="audio", pcm=base64.b64encode(pcm[i:i + step]).decode(), seq=seq + n)
            for n, i in enumerate(range(0, len(pcm), step))]


def stages(w):
    return [e["stage"] for e in w.events if e["kind"] == "live_timing"]


@posix
def test_what_is_said_while_live_connects_reaches_the_model_in_order(bridge, tmp_path):
    """The whole request is spoken before the session is up (the lines come with
    the request, before the brain even started). The model hears all of it, in
    order, and acts: nothing more is sent after Live is on."""
    client, log = standin(tmp_path)
    w = bridge.start(client=client, live_scripts={"worker": SCRIPT}, env=dict(STANDIN_LOG=str(log)),
                     control=lines(speech()), **live_request())
    w.wait_for(lambda e: e["kind"] == "live_state" and e["on"], timeout=30)
    # Speech then quiet, in that order, is one utterance: the scripted reply follows.
    w.wait_for(lambda e: e["kind"] == "step" and e["text"] == "press enter", timeout=30)
    w.wait_kind("voice", timeout=30)
    w.send("live_stop")
    assert w.finish(timeout=30) == 0, (w.events, w.stderr)
    used = [e for e in w.events if e["kind"] == "usage" and e.get("phase") == "live"]
    assert abs(used[-1]["audio_seconds"] - len(speech()) / 48000) < 0.05, used
    # The start, step by step, in ms from the request.
    timing = {e["stage"]: e for e in w.events if e["kind"] == "live_timing"}
    assert stages(w)[:3] == ["worker_ready", "client_connected", "live_on"], stages(w)
    assert {"first_audio", "first_frame"} <= set(timing)
    assert timing["first_audio"]["early_ms"] > 0 and timing["worker_ready"]["warm"] is False
    assert timing["worker_ready"]["startup_ms"] > 0
    ms = [timing[k]["ms"] for k in ("worker_ready", "client_connected", "live_on", "first_audio")]
    assert ms == sorted(ms), ms
    assert "live start (ms from the request)" in w.stderr


def test_mute_drops_startup_audio_and_allows_only_fresh_audio_after_unmute():
    from types import SimpleNamespace
    from freefall_pc.features import live

    sent = []
    ctx = SimpleNamespace(request=live_request(), state={}, stopping=False,
                          emit=lambda *a, **kw: None,
                          send_media_to_brain=lambda kind, data, seq: sent.append(data))
    op = hooks.registry().ops
    state = live._state(ctx)

    def audio(value):
        op["audio"](ctx, {"pcm": base64.b64encode(value).decode()})

    audio(b"aa")
    assert state["early"].size == 2
    op["live_mute"](ctx, {"muted": True})
    audio(b"bb")
    op["live_text"](ctx, {"text": "test"})
    assert not state["early"].size and state["typed"] == ["test"]
    state["on"] = True
    live._replay(ctx)
    op["live_mute"](ctx, {"muted": "false"})
    audio(b"cc")
    assert sent == []
    op["live_mute"](ctx, {"muted": False})
    audio(b"dd")
    assert sent == [b"dd"]
    told = []
    state["agent"] = SimpleNamespace(mic_muted=lambda: told.append(1))   # what the brain still holds goes too
    op["live_mute"](ctx, {"muted": True})
    op["live_mute"](ctx, {"muted": False})
    assert told == [1]


def test_live_mute_and_end_discard_mic_frames_waiting_for_the_hub():
    import asyncio
    from freefall_pc.activity import Activity
    from freefall_pc.context import TaskContext
    from freefall_pc.features import live

    class Socket:
        request = close = None

        async def __aiter__(self):
            await asyncio.Event().wait()
            yield b""

    async def scenario():
        ctx = TaskContext(live_request(), None)
        activity = Activity(Socket(), ctx)
        messages = activity.__aiter__()
        activity.inject("ready")
        try:
            assert await anext(messages) == "ready"
            live._state(ctx)["on"] = True
            ctx.send_media_to_brain(2, b"before", 1)
            activity.inject("control")
            live.live_mute(ctx, {"muted": True})
            live.live_mute(ctx, {"muted": False})
            ctx.send_media_to_brain(2, b"fresh", 2)
            assert await anext(messages) == "control"
            assert (await anext(messages))[13:] == b"fresh"
            ctx.send_media_to_brain(2, b"pending", 3)
            live.live_stop(ctx, {})
            assert json.loads(await anext(messages))["type"] == "live.stop"
        finally:
            await messages.aclose()

    asyncio.run(asyncio.wait_for(scenario(), 3))


def test_end_prevents_late_audio_and_typed_requests_during_live_startup():
    import asyncio
    from types import SimpleNamespace
    from freefall_pc.features import live

    async def run(when):
        sent, commands = [], []

        async def receive(text):
            sent.append(text)

        session = SimpleNamespace(live=SimpleNamespace(request_text=receive))
        ctx = SimpleNamespace(request=live_request(), state={}, stopping=False,
                              emit=lambda *a, **kw: None, hub=SimpleNamespace(sessions=[session]),
                              send_media_to_brain=lambda *args: sent.append("audio"),
                              send_to_brain=lambda op, msg: commands.append(op))
        try:
            live.audio(ctx, {"pcm": "YWE="})
            live.typed(ctx, {"text": "typed"})
            if when == "connecting":
                live.live_stop(ctx, {})
            live.state(ctx, {"data": {"on": True}})
            live.first_frame(ctx, {})
            if when == "scheduled":
                live.live_stop(ctx, {})
            if when == "stopping":
                ctx.stopping = True
                live._turn_off(ctx)
            await asyncio.sleep(0)
            if when == "normal":
                assert sorted(sent) == ["audio", "typed"]
                return
            assert "live.stop" in commands and not sent
            assert not live._state(ctx)["typed"] and not live._state(ctx)["early"].size
            assert live.typed(ctx, {"text": "late"}) is None
            live.audio(ctx, {"pcm": "YWE="})
            assert not sent
        finally:
            live.end(ctx, None)

    for when in ("connecting", "scheduled", "stopping", "normal"):
        asyncio.run(run(when))


def test_early_audio_is_kept_in_order_and_bounded():
    from freefall_pc.features.live import EARLY_SECONDS, MAX_AUDIO_BYTES, EarlyAudio
    early = EarlyAudio()
    parts = [bytes([n % 251]) * (1920 if n % 3 else 960) for n in range(40)]
    for part in parts:
        early.add(part)
    out = early.drain()
    assert b"".join(out) == b"".join(parts)  # in order, nothing lost or added
    assert all(len(c) <= MAX_AUDIO_BYTES for c in out) and len(out) < len(parts)
    assert early.drain() == [] and early.size == 0
    # 20 s heard while connecting: the newest 15 s are kept, the oldest let go.
    second = 24000 * 2
    for n in range(500):
        early.add(bytes([n % 251]) * (second // 25))  # 40 ms each
    assert early.size == EARLY_SECONDS * second and early.dropped == 5 * second
    kept = b"".join(early.drain())
    assert kept[:1] == bytes([125 % 251]) and kept[-1:] == bytes([499 % 251])
    # A chunk longer than one line is split.
    early.add(b"\1\0" * MAX_AUDIO_BYTES)
    assert [len(c) for c in early.drain()] == [MAX_AUDIO_BYTES, MAX_AUDIO_BYTES]


@posix
def test_a_warm_worker_starts_live_and_one_never_used_exits_quietly(bridge, tmp_path):
    # Started ahead of the request, as the app does when a Live key is saved.
    client, log = standin(tmp_path)
    w = bridge.start(client=client, live_scripts={"worker": SCRIPT}, env=dict(STANDIN_LOG=str(log)),
                     args=["--warm"], send=False, **live_request())
    time.sleep(1.0)
    assert w.proc.poll() is None and not seen(log)  # waiting: no client, nothing connected
    from harness import request as base_request
    w.send_raw(json.dumps(base_request(**live_request())))
    ready = w.wait_for(lambda e: e["kind"] == "live_timing" and e["stage"] == "worker_ready", timeout=30)
    assert ready["warm"] is True
    w.wait_for(lambda e: e["kind"] == "live_state" and e["on"], timeout=30)
    w.send("live_stop")
    assert w.finish(timeout=30) == 0, (w.events, w.stderr)

    # One the app never used: it closes stdin (the app exits); the worker ends at
    # once, says nothing and started no client.
    (tmp_path / "unused").mkdir()
    client, log = standin(tmp_path / "unused")
    spare = bridge.start(client=client, env=dict(STANDIN_LOG=str(log)), args=["--warm"], send=False)
    time.sleep(1.0)
    started = time.monotonic()
    spare.close_stdin()
    assert spare.finish(timeout=10) == 0
    assert time.monotonic() - started < 5
    assert spare.events == [] and not seen(log)


@posix
def test_no_time_limit_ends_a_live_session(bridge, tmp_path):
    # The per-task limit (here 1 s) never applies to Live: the session runs until it is turned off.
    w, log = start(bridge, tmp_path, time_limit=1)
    w.wait_for(lambda e: e["kind"] == "live_state" and e["on"], timeout=30)
    time.sleep(3)
    assert w.proc.poll() is None and "time_left" not in w.kinds()
    w.send("live_stop")
    assert w.finish(timeout=30) == 0


@posix
def test_typed_text_goes_to_live_and_barge_ins_are_counted(bridge, tmp_path):
    client, log = standin(tmp_path)
    loud = base64.b64encode(b"\x10\x20" * 2400).decode()
    # Typed while Live connects: kept until the session is up.
    early = [dict(op="live_text", text="open the file menu")]
    # The scripted model answers "ok" and calls no tool: without the switch
    # each answer would draw the no-tool-call note and a third "ok".
    w = bridge.start(client=client, live_scripts={"worker": SCRIPT},
                     env=dict(STANDIN_LOG=str(log), FREEFALL_LIVE_NUDGE="0"),
                     control=early, **live_request())
    w.wait_for(lambda e: e["kind"] == "live_state" and e["on"], timeout=30)
    w.wait_for(lambda e: e["kind"] == "live_text" and e["role"] == "agent" and e["text"] == "ok", timeout=30)
    count = sum(1 for e in w.events if e["kind"] == "live_text" and e["text"] == "ok")
    w.send("live_text", text="and close it")
    w.wait_for(lambda e: sum(1 for x in w.events if x["kind"] == "live_text" and x["text"] == "ok") > count,
               timeout=30)
    for bad in ("", "  ", "x" * 2001, "a\0b", 5):
        w.send("live_text", text=bad)
    w.send("audio", pcm=loud, seq=0, barge=True)
    w.send("audio", pcm=loud, seq=1)
    time.sleep(0.5)
    w.send("live_stop")
    assert w.finish(timeout=30) == 0, (w.events, w.stderr)
    assert sum(1 for e in w.events if e["kind"] == "live_text" and e["text"] == "ok" and e["final"]) == 2
    assert "error" not in w.kinds()
    used = [e for e in w.events if e["kind"] == "usage" and e.get("phase") == "live"]
    assert used[-1]["barge_ins"] == 1
    assert len({e["call"] for e in used}) == 1  # one call id: the app keeps the newest totals


@posix
def test_live_that_ends_by_itself_is_one_plain_line(bridge, tmp_path):
    w, log = start(bridge, tmp_path, env={"STANDIN_FAIL": "1"})
    w.wait_for(lambda e: e["kind"] == "live_state" and e["on"], timeout=30)
    talk(w, speech())  # the first command, then the client fails
    w.finish(timeout=40)
    assert any(c.get("failed") for c in seen(log))
    errors = w.texts("error")
    assert errors == ["Live ended: the connection to the Live service was lost. Press Live to start again."], \
        (w.events, w.stderr)
    # The client's own lines (a failed command, the display note) go to the log only.
    assert "ok=false" in w.stderr and "window in front is on display 2" in w.stderr


class Stub:
    def __init__(self, live=True):
        self.request = {"live": {"provider": "gemini-live"}} if live else {}
        self.state, self.stopping, self.said = {}, False, []

    def emit(self, kind, text="", **attrs):
        self.said.append((kind, text))


def test_steps_not_done_during_live_are_shown_when_they_happen():
    from freefall_pc.features import live
    ctx = Stub()
    live.lines(ctx, {"data": {"cmds": [{"cmd_id": "c1", "line": "open https://example.org"},
                                       {"cmd_id": "c2", "line": "click Save"},
                                       {"cmd_id": "c3", "line": "click Help"}]}})
    live.refused(ctx, {"data": {"cmd_id": "c9", "outcome": "block", "reason": "delete every file"}})
    live.refused(ctx, {"data": {"cmd_id": "c8", "outcome": "block", "reason": "x", "withdrawn": True}})
    live.refused(ctx, {"data": {"cmd_id": "c7", "outcome": "allow"}})
    live.asked(ctx, {"data": {"confirm_id": "k1", "cmd_id": "c4", "summary": "press enter"}})
    live.asked(ctx, {"data": {"confirm_id": "k2", "cmd_id": "c5", "summary": "type the address"}})
    live.answered(ctx, {"data": {"confirm_id": "k1", "approved": False}})
    live.answered(ctx, {"data": {"confirm_id": "k2", "approved": True}})
    live.answered(ctx, {"data": {"confirm_id": "k1", "approved": False}})  # answered once only
    live.not_run(ctx, {"data": {"results": [
        {"cmd_id": "c1", "ok": False, "error": "open_refused: not allowed"},
        {"cmd_id": "c2", "ok": False, "error": "element_not_found"},  # a failure: the model's to handle
        {"cmd_id": "c3", "ok": True}]}})
    assert ctx.said == [("declined", "delete every file (the safety check refused it)"),
                        ("declined", "press enter (needs your approval)"),
                        ("declined", "open https://example.org (opening it was refused)")]
    # Not Live: nothing is said here (the task's own end reports it).
    other = Stub(live=False)
    live.refused(other, {"data": {"outcome": "block", "reason": "r"}})
    live.asked(other, {"data": {"confirm_id": "k", "summary": "s"}})
    live.answered(other, {"data": {"confirm_id": "k", "approved": False}})
    assert other.said == []


@pytest.mark.parametrize("error, started, words", [
    ("API key not valid. Please pass a valid API key.", True, "Google Gemini did not accept the key"),
    ("429 RESOURCE_EXHAUSTED", True, "reached its usage limit"),
    ("models/x is not found for API version", False, "Live could not start: Google Gemini does not offer"),
    ("received 1011 (internal error); then sent 1011; connection closed", True, "connection to Google Gemini was lost"),
    ("getaddrinfo failed", False, "could not reach Google Gemini"),
    ("something odd", True, "Live ended: Google Gemini reported a problem"),
])
def test_why_live_ended_is_said_plainly(error, started, words):
    from freefall_pc.features.live import plain_end
    line = plain_end("gemini-live", error, started=started)
    assert words in line and "\n" not in line and "!" not in line and "\u2014" not in line
    assert error not in line


def test_the_display_note_is_not_an_error():
    from freefall_pc.worker import not_a_problem
    assert not_a_problem("capture: the window in front is on display 2")
    assert not not_a_problem("capture: the screen could not be read")


# ------------------------------------------------------------------ policy
def configure(**fields):
    """The desktop request for Live on the whole desktop; a field set to None is left out."""
    req = dict(vendor="openai", model="gpt-4.1-mini", key="sk", task="", context="", instructions="",
               desktop=True, mode="background", app="", identity="", approved=True, whole=True,
               live={"provider": "gemini-live", "speak": True}, live_key="g-key")
    req.update(fields)
    hooks.load_features()
    return request.configure({k: v for k, v in req.items() if v is not None})


def test_live_needs_no_task_and_names_the_model():
    assert not configure().live_visual_changes
    assert configure(live={"provider": "gemini-live", "visual_changes": True}).live_visual_changes
    assert configure().live_provider == "gemini-live:gemini-live-1"
    assert configure(live={"provider": "gemini-duplex"}).live_provider == "gemini-duplex:gemini-live-duplex-1"
    cfg = configure(live={"provider": "openai-realtime", "model": "gpt-realtime-2.1-mini"}, live_key="o")
    assert cfg.live_provider == "openai-realtime:gpt-realtime-2.1-mini"
    with pytest.raises(ValueError, match="Enter a task"):
        configure(live=None, live_key=None)


@pytest.mark.parametrize("mode", ["dry-run", "guide", "background", "drive"])
@pytest.mark.parametrize("scope", [dict(), dict(whole=None, display={"number": 2, "bounds": [0, 0, 10, 10]}),
                                   dict(whole=None, app="notepad", identity="12-34")])
def test_live_in_every_mode_and_scope(mode, scope):
    cfg = configure(mode=mode, **scope)
    assert cfg.dry_run is (mode in ("dry-run", "guide"))


def test_drive_needs_no_scope_and_background_needs_one():
    assert configure(mode="drive", whole=None).dry_run is False  # the primary display
    with pytest.raises(ValueError, match="Background"):
        configure(mode="background", whole=None)


@pytest.mark.parametrize("fields, words", [
    (dict(live={"provider": "qwen"}), "Live model"),
    (dict(live={"provider": "fake"}), "Live model"),  # only the offline demo uses the scripted backend
    (dict(live={"provider": "gemini-live", "model": "bad model"}), "model name"),
    (dict(live={"provider": "gemini-live", "speak": "yes"}), "speaks"),
    (dict(live={"provider": "gemini-live", "visual_changes": 1}), "visual changes"),
    (dict(live={"provider": "openai-realtime", "visual_changes": True}), "visual changes"),
    (dict(live={"provider": "gemini-duplex", "visual_changes": True}), "visual changes"),
    (dict(live={"provider": "gemini-live", "extra": 1}), "Live model"),
    (dict(live="gemini-live"), "Live model"),
    (dict(live_key=None), "key for Live"),
    (dict(live=None, task="t"), "Live key was sent"),
    (dict(desktop=False), "Jump Master app"),
])
def test_a_live_request_that_cannot_run_is_refused(fields, words):
    with pytest.raises(ValueError, match=words):
        configure(**fields)


def test_the_tasks_own_key_serves_live_on_the_same_service():
    cfg = configure(vendor="gemini", model="gemini-3.1-flash-lite", key="g-task", live_key=None)
    assert cfg.live_provider.startswith("gemini-live:")


def test_live_rules_program_runs():
    """The app's Live, Drive and Whole desktop rules (pc/check/live, built for .NET 8
    like pc/check/voice in test_hands_free), with a recorded request as the microphone."""
    import os
    import subprocess

    from test_hands_free import dotnet

    project = REPO / "pc" / "check" / "live" / "live.csproj"
    exe = dotnet()
    if not exe or not project.exists():
        pytest.skip("no dotnet or no pc/check/live")
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    out = REPO / ".tools" / "live"
    build = subprocess.run([exe, "build", str(project), "-v", "q", "--artifacts-path", str(out)],
                           capture_output=True, text=True, env=env, timeout=300)
    assert build.returncode == 0, build.stdout + build.stderr
    wav = REPO / "tests" / "fixtures" / "voice" / "en_open_type.wav"
    run = subprocess.run([exe, str(out / "bin" / "live" / "debug" / "LiveRules.dll"), str(wav)],
                         capture_output=True, text=True, env=env, timeout=60)
    assert run.returncode == 0 and "checks passed" in run.stdout, run.stdout + run.stderr
