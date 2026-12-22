"""Run the real-PC scorecard on this Windows PC.

Each run opens a real app (Notepad, File Explorer or Microsoft Edge) on fresh test
content, starts the packaged Jump Master worker with Live bound to that app, speaks the
task's request, and watches the PC until the task's check passes or time runs out. The
request is spoken by Windows' own speech synthesizer (System.Speech), sent at real-time
pace as the app sends a microphone; where no voice is installed it is typed instead, and
the results say which.

    python -I -B benchmarks/realpc/run.py --stage dist/JumpMaster --runs 3 --out scorecard-out

It needs a Gemini key in REALPC_GEMINI_KEY (or GEMINI_API_KEY). Each run is a short paid
Live session. It only touches what it creates: a folder under the temp directory, the
Notepad, Explorer and Edge windows it opens (on a throwaway Edge profile), and a web
server on 127.0.0.1. Close other Notepad and Explorer windows on a personal PC first.

Writes results.jsonl (one line per run) and SCORECARD.md (see score.py) to --out.
Exits 1 only when no run could be measured at all, so a slow or wrong Live never fails CI.
"""

from __future__ import annotations

import argparse
import base64
import ctypes
import datetime
import hashlib
import http.server
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
from ctypes import wintypes
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # -I leaves the script's folder off the path
import score  # noqa: E402
import tasks  # noqa: E402

RATE = 24000
CHUNK = RATE * 2 * 40 // 1000  # 40 ms of PCM16 mono, as the app sends
QUIET = b"\0" * CHUNK
SETTLE_S = 2.5  # after a check passes, wait this long and judge again: a later wrong act still counts
NO_WINDOW = 0x08000000
APP_NAMES = {"notepad": "notepad", "explorer": "explorer", "edge": "msedge"}

SPEAK_PS = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(24000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$s.SetOutputToWaveFile($env:REALPC_WAV, $f)
$s.Speak($env:REALPC_SAY)
$s.Dispose()
"""


# ---------------------------------------------------------------- speech


def synthesize(text, folder):
    """PCM16 mono 24 kHz for `text`, trimmed of silence at both ends, or None when
    Windows has no voice to speak it. Cached by text."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (hashlib.sha1(text.encode()).hexdigest()[:12] + ".wav")
    if not path.exists():
        env = dict(os.environ, REALPC_WAV=str(path), REALPC_SAY=text)
        done = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SPEAK_PS],
            env=env,
            capture_output=True,
            timeout=60,
            creationflags=NO_WINDOW,
        )
        if done.returncode or not path.exists():
            return None
    with wave.open(str(path)) as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
            return None
        pcm = w.readframes(w.getnframes())
    return trim(pcm)


def trim(pcm, floor=300, keep_ms=60):
    """Cut quiet from both ends so the clock starts when the words end."""
    import array

    a = array.array("h", pcm)
    loud = [i for i in range(0, len(a), 120) if max(abs(v) for v in a[i : i + 120]) > floor]
    if not loud:
        return pcm
    pad = RATE * keep_ms // 1000
    start, end = max(0, loud[0] - pad), min(len(a), loud[-1] + 120 + pad)
    return a[start:end].tobytes()


# ---------------------------------------------------------------- windows

u32 = ctypes.windll.user32 if sys.platform == "win32" else None
k32 = ctypes.windll.kernel32 if sys.platform == "win32" else None
ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM) if u32 else None
if u32:
    u32.EnumWindows.argtypes = [ENUM, wintypes.LPARAM]
    u32.EnumChildWindows.argtypes = [wintypes.HWND, ENUM, wintypes.LPARAM]
    u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u32.SendMessageTimeoutW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    k32.OpenProcess.restype = wintypes.HANDLE


def title(hwnd):
    buf = ctypes.create_unicode_buffer(512)
    u32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def cls(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    u32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def pid_of(hwnd):
    pid = wintypes.DWORD(0)
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def windows():
    """(hwnd, class, title, pid) of every visible top-level window."""
    found = []

    def each(hwnd, _):
        if u32.IsWindowVisible(hwnd):
            found.append((hwnd, cls(hwnd), title(hwnd), pid_of(hwnd)))
        return True

    u32.EnumWindows(ENUM(each), 0)
    return found


def wait_window(test, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        hits = [w for w in windows() if test(w)]
        if hits:
            return hits[0]
        time.sleep(0.2)
    return None


def identity(pid):
    """`pid-creation time`, as the app's own app list names a running app."""
    handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        raise OSError(f"cannot open process {pid}")
    times = (ctypes.c_uint64 * 4)()
    try:
        if not k32.GetProcessTimes(handle, *[ctypes.byref(times, i * 8) for i in range(4)]):
            raise OSError(f"no times for process {pid}")
    finally:
        k32.CloseHandle(handle)
    return f"{pid}-{times[0]}"


def control_text(hwnd):
    """The text of a window's first edit control (Notepad's page), or None."""
    edits = []

    def each(child, _):
        if cls(child) in ("Edit", "RichEditD2DPT", "RICHEDIT50W"):
            edits.append(child)
        return True

    u32.EnumChildWindows(hwnd, ENUM(each), 0)
    if not edits:
        return None
    n = ctypes.c_size_t(0)
    if not u32.SendMessageTimeoutW(edits[0], 0x000E, 0, 0, 2, 1000, ctypes.byref(n)):  # WM_GETTEXTLENGTH
        return None
    buf = ctypes.create_unicode_buffer(n.value + 1)
    got = ctypes.c_size_t(0)
    if not u32.SendMessageTimeoutW(
        edits[0], 0x000D, n.value + 1, ctypes.cast(buf, ctypes.c_void_p).value, 2, 1000, ctypes.byref(got)
    ):  # WM_GETTEXT
        return None
    return buf.value


def kill(pid):
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)


# ---------------------------------------------------------------- the local web pages


class Pages:
    """Serves tasks.PAGES on 127.0.0.1 and keeps what each page posts to /event."""

    def __init__(self):
        self.events, self.lock = [], threading.Lock()
        pages = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                key = self.path.split("?")[0].removeprefix("/p/")
                body = tasks.PAGES.get(key)
                self.send_response(200 if body else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write((body or "not found").encode())

            def do_POST(self):
                n = min(int(self.headers.get("Content-Length") or 0), 65536)
                try:
                    event = json.loads(self.rfile.read(n))
                except ValueError:
                    event = None
                if isinstance(event, dict):
                    with pages.lock:
                        pages.events.append(dict(event, at=time.monotonic()))
                self.send_response(204)
                self.end_headers()

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]

    def clear(self):
        with self.lock:
            self.events.clear()

    def snapshot(self):
        with self.lock:
            return list(self.events)


# ---------------------------------------------------------------- one app, opened fresh


class Opened:
    """The app a run binds: its pid, identity, a way to read its state, and cleanup."""

    def __init__(self, task, folder, pages):
        self.task, self.folder, self.pages = task, folder, pages
        self.before = {w[0] for w in windows()}
        self.pid = self.hwnd = self.proc = self.identity = None

    def open(self):
        getattr(self, "_open_" + self.task.app)()
        self.identity = identity(self.pid)

    def _open_notepad(self):
        path = self.folder / "notes.txt"
        path.write_text(self.task.seed.get("text", ""), encoding="utf-8")
        self.proc = subprocess.Popen(["notepad.exe", str(path)])
        hit = wait_window(
            lambda w: w[1] == "Notepad" and w[2].lower().startswith("notes") and w[0] not in self.before, 15
        )
        if not hit:
            raise RuntimeError("Notepad did not show notes.txt")
        self.hwnd, self.pid = hit[0], hit[3]

    def _open_explorer(self):
        for name, text in self.task.seed.items():
            target = self.folder / name
            if name.endswith("/"):
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
        subprocess.Popen(["explorer.exe", str(self.folder)])
        name = self.folder.name.lower()
        hit = wait_window(
            lambda w: (
                w[1] == "CabinetWClass"
                and w[0] not in self.before
                and (w[2].lower() == name or w[2].lower().startswith(name + " -"))
            ),
            15,
        )
        if not hit:
            raise RuntimeError("File Explorer did not show the folder")
        self.hwnd, self.pid = hit[0], hit[3]

    def _open_edge(self):
        exe = next(
            (
                p
                for p in (
                    Path(os.environ.get(v, "")) / "Microsoft/Edge/Application/msedge.exe"
                    for v in ("ProgramFiles(x86)", "ProgramFiles")
                )
                if p.is_file()
            ),
            None,
        )
        if exe is None:
            raise RuntimeError("Microsoft Edge is not installed")
        self.pages.clear()
        url = f"http://127.0.0.1:{self.pages.port}/p/{self.task.page}"
        self.proc = subprocess.Popen(
            [
                str(exe),
                "--new-window",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-sync",
                "--disable-background-networking",
                "--user-data-dir=" + str(self.folder / "edge-profile"),
                "--disable-features=msImplicitSignin,msEdgeWelcomePage,EdgeCollections,msUndersideButton",
                url,
            ]
        )
        page_title = tasks.PAGES[self.task.page].split("<title>")[1].split("</title>")[0].lower()
        hit = wait_window(
            lambda w: w[1] == "Chrome_WidgetWin_1" and w[0] not in self.before and w[2].lower().startswith(page_title),
            30,
        )
        if not hit:
            raise RuntimeError("Edge did not show the page")
        self.hwnd, self.pid = hit[0], hit[3]

    def state(self):
        names = lambda: sorted(  # noqa: E731
            p.name + ("/" if p.is_dir() else "") for p in self.folder.iterdir() if p.name != "edge-profile"
        )

        def read(name):
            try:
                return (self.folder / name).read_text(encoding="utf-8-sig")
            except (OSError, UnicodeDecodeError):
                return None

        return {
            "text": control_text(self.hwnd) if self.task.app == "notepad" else None,
            "read": read,
            "names": names,
            "titles": [w[2] for w in windows() if w[3] == self.pid and w[1] in ("CabinetWClass", "Notepad")],
            "events": self.pages.snapshot() if self.task.app == "edge" else [],
        }

    def close(self):
        if self.task.app == "explorer":  # the shell's own process: close the windows, never the process
            for w in windows():
                if w[1] == "CabinetWClass" and w[0] not in self.before:
                    u32.PostMessageW(w[0], 0x0010, 0, 0)
        else:  # the app's process, and the one this run started if no window was found
            for pid in {self.pid, self.proc.pid if self.proc else None} - {None}:
                kill(pid)
        time.sleep(0.5)


# ---------------------------------------------------------------- the worker and Live


class Worker:
    """The packaged worker (bridge.py in the stage's runtime), its stdout as timed events."""

    def __init__(self, stage, req, key):
        runtime = stage / "runtime"
        self.key = key
        self.proc = subprocess.Popen(
            [str(runtime / "python.exe"), "-I", "-B", "bridge.py"],
            cwd=str(runtime),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
        )
        self.items, self.cond, self.lock, self.seq = [], threading.Condition(), threading.Lock(), 0
        threading.Thread(target=self._read, daemon=True).start()
        self._write(json.dumps(req))

    def _read(self):
        for raw in iter(self.proc.stdout.readline, b""):
            try:
                event = json.loads(raw)
            except ValueError:
                continue
            if isinstance(event, dict):
                with self.cond:
                    self.items.append((time.monotonic(), event))
                    self.cond.notify_all()

    def _write(self, line):
        with self.lock:
            self.proc.stdin.write((line + "\n").encode())
            self.proc.stdin.flush()

    def send(self, op, **fields):
        try:
            self._write(json.dumps(dict(op=op, **fields)))
        except OSError:
            pass

    def audio(self, pcm):
        self.seq += 1
        self.send("audio", pcm=base64.b64encode(pcm).decode(), seq=self.seq)

    def wait(self, test, after=0, timeout=30.0):
        end = time.monotonic() + timeout
        with self.cond:
            while True:
                for t, e in self.items[after:]:
                    if test(e):
                        return t, e
                left = end - time.monotonic()
                if left <= 0:
                    return None
                self.cond.wait(left)

    def count(self):
        with self.cond:
            return len(self.items)

    def of(self, kind):
        with self.cond:
            return [e for _, e in self.items if e.get("kind") == kind]

    def stop(self):
        self.send("live_stop")
        try:
            self.proc.wait(15)
        except subprocess.TimeoutExpired:
            self.proc.kill()

    def clean(self, text):
        return str(text).replace(self.key, "<key>") if self.key else str(text)


def one_run(task, run, args, pages, key, clips):
    rec = dict(
        task=task.id,
        app=task.app,
        run=run,
        mode=task.mode,
        right=False,
        seconds=None,
        usd=None,
        note="",
        input="typed" if args.typed else "speech",
    )
    folder = Path(tempfile.mkdtemp(prefix=f"realpc-{task.id}-{run}-"))
    opened = worker = None
    try:
        pcms = [None if args.typed else synthesize(s, clips) for s in task.say]
        if any(p is None for p in pcms):
            pcms, rec["input"] = [None] * len(task.say), "typed"
        opened = Opened(task, folder, pages)
        opened.open()
        req = dict(
            desktop=True,
            approved=True,
            vendor="controls",
            model="controls",
            key="",
            task="",
            context="",
            instructions="",
            mode=task.mode,
            app=APP_NAMES[task.app],
            identity=opened.identity,
            live={"provider": "gemini-live", "speak": True},
            live_key=key,
        )
        worker = Worker(args.stage, req, key)
        if worker.wait(lambda e: e.get("kind") == "live_state" and e.get("on") is True, timeout=60) is None:
            errors = [worker.clean(e)[:200] for e in worker.of("error")[-2:]]
            raise RuntimeError("Live did not turn on in 60 s " + " ".join(errors))
        speaking, stop = threading.Event(), threading.Event()

        def room():  # the microphone never stops: quiet between requests, at real-time pace
            while not stop.is_set():
                if not speaking.is_set():
                    worker.audio(QUIET)
                time.sleep(0.04)

        threading.Thread(target=room, daemon=True).start()
        time.sleep(1.5)
        try:
            mark = 0
            for i, (sentence, pcm) in enumerate(zip(task.say, pcms)):
                if i:  # a person waits for the first request to land before correcting it
                    worker.wait(lambda e: e.get("kind") in ("step", "voice", "completed"), after=mark, timeout=8)
                    time.sleep(1.0)
                mark = worker.count()
                if pcm is None:
                    worker.send("live_text", text=sentence)
                else:
                    speaking.set()
                    t0 = time.monotonic()
                    for n, j in enumerate(range(0, len(pcm), CHUNK)):
                        worker.audio(pcm[j : j + CHUNK].ljust(CHUNK, b"\0"))
                        pause = t0 + (n + 1) * 0.04 - time.monotonic()
                        if pause > 0:
                            time.sleep(pause)
                    speaking.clear()
            ended = time.monotonic()
            passed = None
            while time.monotonic() - ended < task.timeout:
                ok, note = tasks.judge(task, opened.state())
                if ok:
                    passed = time.monotonic()
                    break
                time.sleep(0.1)
            time.sleep(SETTLE_S)
            ok, note = tasks.judge(task, opened.state())
            rec["right"] = bool(ok and passed)
            rec["seconds"] = round(passed - ended, 2) if rec["right"] else None
            rec["note"] = note if not rec["right"] else ""
            if not passed:
                rec["note"] = f"no pass in {task.timeout:.0f} s: " + note
        finally:
            stop.set()
        heard = [e.get("text", "") for e in worker.of("live_text") if e.get("role") == "user" and e.get("final")]
        rec["heard"] = worker.clean(" / ".join(heard))[:200]
        if worker.of("review"):
            rec["note"] += " (asked for a review; nobody answers in the scorecard)"
        worker.stop()
        costs = [e.get("cost_usd") for e in worker.of("usage") if isinstance(e.get("cost_usd"), (int, float))]
        rec["usd"] = round(max(costs), 5) if costs else None
        rec["provider"] = next((e.get("provider") for e in worker.of("usage") if e.get("provider")), "gemini-live")
    except Exception as exc:  # noqa: BLE001 - a broken run is a result, not a crash
        rec["error"] = (worker.clean(exc) if worker else str(exc).replace(key, "<key>"))[:300]
        rec["note"] = "the run could not be measured"
        rec["unmeasured"] = True
    finally:
        if worker and worker.proc.poll() is None:
            worker.proc.kill()
        if opened:
            opened.close()
        shutil.rmtree(folder, ignore_errors=True)
    return rec


def self_check(task, pages, clips):
    """Everything but Live, for a PC or runner without a key: the voice, the app's window and
    identity, and reading its state back. Returns a record with ok True when all of it works."""
    rec = dict(task=task.id, app=task.app, ok=False)
    folder = Path(tempfile.mkdtemp(prefix=f"realpc-check-{task.id}-"))
    opened = None
    try:
        pcm = synthesize(task.say[0], clips)
        rec["voice_s"] = round(len(pcm) / 2 / RATE, 2) if pcm else None
        t0 = time.monotonic()
        opened = Opened(task, folder, pages)
        opened.open()
        rec["open_s"] = round(time.monotonic() - t0, 2)
        time.sleep(1.5)
        state = opened.state()
        if task.app == "notepad":
            rec["read"] = (
                state["text"] is not None
                and tasks.judge(
                    tasks.Task("x", "notepad", ("x",), ("text", {"is": task.seed.get("text", "")}), "x"), state
                )[0]
            )
        elif task.app == "explorer":
            rec["read"] = bool(state["names"]()) and any(
                t.lower().startswith(folder.name.lower()) for t in state["titles"]
            )
        else:
            rec["read"] = any(e.get("kind") == "load" and e.get("page") == task.page for e in state["events"])
        rec["ok"] = bool(rec["voice_s"] and opened.identity and rec["read"])
    except Exception as exc:  # noqa: BLE001 - reported per task
        rec["error"] = str(exc)[:200]
    finally:
        if opened:
            opened.close()
        shutil.rmtree(folder, ignore_errors=True)
    return rec


def main(argv=None):
    ap = argparse.ArgumentParser(description="Run the real-PC scorecard on this Windows PC.")
    ap.add_argument("--stage", type=Path, default=Path("dist/JumpMaster"), help="the unpacked app (has runtime/)")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--tasks", default="", help="comma-separated ids; default all")
    ap.add_argument("--out", type=Path, default=Path("scorecard-out"))
    ap.add_argument("--compare", type=Path, help="a baseline results.jsonl")
    ap.add_argument("--typed", action="store_true", help="type the requests instead of speaking them")
    ap.add_argument("--minutes", type=float, default=45.0, help="start no new run after this long")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--self-check", action="store_true", help="check everything but Live; needs no key")
    args = ap.parse_args(argv)
    problems = tasks.validate()
    if problems:
        sys.exit("task table: " + "; ".join(problems))
    wanted = {i.strip() for i in args.tasks.split(",")} - {""}
    unknown = sorted(wanted - {t.id for t in tasks.TASKS})
    if unknown:
        sys.exit("No such task: " + ", ".join(unknown) + ". --list prints them.")
    chosen = [t for t in tasks.TASKS if not wanted or t.id in wanted]
    if args.list:
        for t in chosen:
            print(f"{t.id:4} {t.app:9} {' / '.join(t.say)}  ->  {t.right}")
        return
    if args.self_check:
        args.out.mkdir(parents=True, exist_ok=True)
        pages, checks = Pages(), []
        for task in chosen:
            rec = self_check(task, pages, args.out / "clips")
            checks.append(rec)
            print(json.dumps(rec), flush=True)
        bad = [r["task"] for r in checks if not r["ok"]]
        lines = [
            "## Real-PC scorecard: self-check (no Live)",
            "",
            f"{len(checks) - len(bad)} of {len(checks)} tasks open, bind and read back. Not working: "
            + (", ".join(bad) or "none")
            + ".",
            "",
        ]
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        print("\n".join(lines))
        sys.exit(1 if bad else 0)
    key = (os.environ.get("REALPC_GEMINI_KEY") or os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        sys.exit("Set REALPC_GEMINI_KEY (or GEMINI_API_KEY) to a Gemini key.")
    args.stage = args.stage.resolve()
    if not (args.stage / "runtime" / "bridge.py").is_file():
        sys.exit(f"No packaged worker at {args.stage / 'runtime'}")
    args.out.mkdir(parents=True, exist_ok=True)
    pages = Pages()
    meta = dict(
        commit=os.environ.get("REALPC_COMMIT", "?")[:12],
        when=datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%d %H:%M UTC"),
        machine=os.environ.get("REALPC_MACHINE") or platform.platform(),
    )
    results = args.out / "results.jsonl"
    # Read the baseline first: it may be the very file this run is about to replace.
    baseline = score.load(args.compare) if args.compare and args.compare.is_file() else None
    results.write_text("", encoding="utf-8")
    started, records = time.monotonic(), []
    for run in range(1, args.runs + 1):  # round by round, so a time limit leaves every task with runs
        for task in chosen:
            if time.monotonic() - started > args.minutes * 60:
                break
            rec = dict(meta, **one_run(task, run, args, pages, key, args.out / "clips"))
            records.append(rec)
            with results.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec) + "\n")
            print(
                f"{task.id} run {run}: {'RIGHT' if rec['right'] else 'wrong'} {rec.get('seconds')} s "
                f"${rec.get('usd')} {rec.get('note') or ''} {rec.get('error') or ''}"[:300],
                flush=True,
            )
    measured = [r for r in records if not r.get("unmeasured")]
    page = score.render(records, baseline)
    (args.out / "SCORECARD.md").write_text(page, encoding="utf-8")
    print(page)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(page + "\n")
    if not measured:
        sys.exit("No run could be measured: see the errors above.")


if __name__ == "__main__":
    main()
