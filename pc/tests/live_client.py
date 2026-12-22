"""A stand-in for `freefall-windows --live` (POSIX tests only): speaks the
brain protocol the way the native client does in Live, so the worker's Live
path is tested before the Rust client has the flag.

It sends session.create with the owner proof, a frame every 0.3 s, answers
every command as done, and ends when the brain turns Live off (as `--live`
does). Everything it sees goes to the JSON lines file STANDIN_LOG.
STANDIN_ESC=1: press Esc twice after the first command.
STANDIN_FAIL=1: after the first command, print the exit lines of a failed
client (a failed command, a capture note) and exit 1 the way `--live` does
when the connection is lost.
STANDIN_ELEMENTS: a JSON list of elements (n, role, title, x, y, w, h in the
64 x 40 frame) pushed as an `ax.elements` table with every frame.
STANDIN_FRAME: the frame size those elements are in, like 1200x800.
STANDIN_TASK=1: an ordinary task instead of Live: ask for it, and end when it has.
STANDIN_FRONT: the program in front, in a `client.state` with every frame.
"""
import io
import json
import os
import struct
import sys
import time

from PIL import Image
from websockets.sync.client import connect

HEADER = struct.Struct(">BdI")
args = sys.argv[1:]
log = open(os.environ["STANDIN_LOG"], "a", encoding="utf-8", buffering=1)
elements = json.loads(os.environ.get("STANDIN_ELEMENTS") or "null")
size = [int(v) for v in os.environ.get("STANDIN_FRAME", "64x40").split("x")]


def note(**item):
    log.write(json.dumps(item) + "\n")


def flag(name):
    return args[args.index(name) + 1] if name in args else None


def jpeg(n):
    out = io.BytesIO()
    Image.new("RGB", tuple(size), (n * 37 % 256, 80, 120)).save(out, "JPEG")
    return out.getvalue()


def send(ws, kind, **data):
    ws.send(json.dumps({"type": kind, "data": data}))


note(argv=args)
nonce, proof, _ = json.loads(os.environ["FREEFALL_PC_PROOFS"])
with connect(flag("--brain"), max_size=8 << 20, proxy=None) as ws:
    send(ws, "session.create", client="stand-in", displays=[{"id": 1, "width": 64, "height": 40, "scale": 1.0}],
         modes=["dry-run", "guide", "background", "drive"], mode=flag("--mode"), input_backend="dry-run",
         capabilities=[], platform="windows", drive_consent=flag("--mode") == "drive",
         owner_nonce=nonce, owner_proof=proof)
    seq, last_frame, was_on, escaped = 0, 0.0, False, False
    deadline = time.monotonic() + 60
    if os.environ.get("STANDIN_TASK") == "1":
        send(ws, "input.text.append", text=os.environ["FREEFALL_PC_TASK"])
    while time.monotonic() < deadline:
        if time.monotonic() - last_frame > 0.3:
            seq += 1
            ws.send(HEADER.pack(1, time.time(), seq) + jpeg(seq))
            send(ws, "media.frame.meta", seq=seq, display=1, scale=1.0, width=size[0], height=size[1])
            if elements is not None:  # the window in front's elements, as --desktop pushes them
                send(ws, "ax.elements", table="stand-in", frame_seq=seq, frame=size, elements=elements)
            if os.environ.get("STANDIN_FRONT"):
                send(ws, "client.state", held=[], pointer=[1, 1], frontmost_bundle=os.environ["STANDIN_FRONT"])
            last_frame = time.monotonic()
        try:
            msg = ws.recv(timeout=0.1)
        except TimeoutError:
            continue
        if isinstance(msg, bytes):
            note(binary=msg[0], size=len(msg))
            continue
        event = json.loads(msg)
        kind, data = event["type"], event["data"]
        note(type=kind, data=data if kind in ("live.state", "computer.commands", "session.created") else None)
        if kind == "computer.commands":
            send(ws, "computer.command.results",
                 results=[{"cmd_id": c["cmd_id"], "ok": True} for c in data["cmds"]])
            if os.environ.get("STANDIN_FAIL") == "1":
                print("press enter ok=false element_not_found", flush=True)
                print("capture: the window in front is on display 2", flush=True)
                print("error: Live mode ended: connection closed (1006)", file=sys.stderr, flush=True)
                note(failed=True)
                sys.exit(1)
            if os.environ.get("STANDIN_ESC") == "1" and not escaped:
                escaped = True
                send(ws, "computer.input.nack", scope="escape", cmd_ids=[], released=[])
                print("stopped: Esc twice", flush=True)
        elif kind == "task.updated" and os.environ.get("STANDIN_TASK") == "1" and data.get("state") in ("done", "stopped"):
            if data["state"] == "done":
                sys.exit(0)
            sys.exit("error: task stopped")
        elif kind == "live.state":
            if data.get("on"):
                was_on = True
            elif was_on or data.get("error"):
                note(ended=True)
                sys.exit(0)
    note(timeout=True)
    sys.exit(3)
