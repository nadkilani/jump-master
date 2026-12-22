"""Opt-in native test. Capture and act only in our disposable Win32 fixture."""

import asyncio
import ctypes
import json
import os
from pathlib import Path
import re
import sys
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from unittest.mock import patch

sys.path.insert(
    0, str((root := Path(__file__).resolve().parents[1]) / "dist" / os.getenv("PC_STAGE", "JumpMaster") / "runtime")
)
import bridge
from freefall_pc import events, hooks

seen = []
mode = "guide"
class FakeEndpoint(BaseHTTPRequestHandler):
    def do_POST(self):
        packet = self.rfile.read(int(self.headers["Content-Length"]))
        assert b"fixture-secret-7f3a" not in packet
        assert b"image_url" in packet
        assert b"prefer brief answers" in packet and b"previous fixture task" in packet
        text = "\n".join(item.get("text","") for item in json.loads(packet)["messages"][-1]["content"])
        # Element lines only (`#1 field "Name" @259,34`): the task line also starts with a number sign and its id.
        targets = [line for line in text.splitlines() if re.match(r'#\d+ \w+ "', line.strip())]
        print("Target controls", [x[:120] for x in targets][:10])
        seen.append(True)
        field = next((re.search(r"#\d+", x)[0] for x in targets if "field" in x.lower() and "password" not in x.lower()),None)
        button = next((re.search(r"#\d+", x)[0] for x in targets if "Press me" in x),None)
        script = 'say "Fixture visible"\ndone "Checked"\n'
        if mode == "guide" and button:
            script = f'point {button}\nsay "Fixture visible"\ndone "Guided"\n'
        elif field and button:
            script = f'type {field} "freefall test"\npress {button}\ndone "Button pressed"\n'
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(b"data: " + json.dumps({"choices":[{"delta":{"content":script}}]}).encode()+b"\n\ndata: [DONE]\n\n")


def main():
    global mode
    bridge.job_guard().Detach()
    with ThreadingHTTPServer(("127.0.0.1",0), FakeEndpoint) as mock:
        Thread(target=mock.serve_forever,daemon=True).start()
        def local_endpoint(cfg, req):
            cfg.base_urls["lmstudio"] = "http://127.0.0.1:%d/v1" % mock.server_port
        hooks.on_config(local_endpoint)
        with subprocess.Popen([root / "clients/target/debug/freefall-fixture.exe"], stdout=subprocess.PIPE,
                              creationflags=subprocess.CREATE_NO_WINDOW) as fixture:
            try:
                assert fixture.stdout.readline().startswith(b"ready pid=")
                times = (ctypes.c_uint64*4)()
                assert ctypes.windll.kernel32.GetProcessTimes(ctypes.c_void_p(fixture._handle), *[ctypes.byref(times, i*8) for i in range(4)])
                req = dict(task="Fill the Name field and press the button", approved=True, vendor="lmstudio",
                    model="test", instructions="prefer brief answers", context="previous fixture task", mode="background", app="freefall-fixture",identity=f"{fixture.pid}-{times[0]}")
                for mode in ("guide", "dry-run", "background"):
                    req["mode"] = mode
                    print("Testing", mode, flush=True)
                    seen.clear()
                    result = asyncio.run(asyncio.wait_for(bridge.run(req), 30))
                    assert result == 0 and seen
                    if mode != "background":
                        hwnd = ctypes.windll.user32.FindWindowW(None, "Freefall Fixture")
                        assert hwnd and ctypes.windll.user32.GetDlgItemTextW(hwnd,1,ctypes.create_unicode_buffer(80),80)==0
                seen.clear()
                req.update(vendor="controls",model="controls",mode="guide",task="Show me Name")
                assert asyncio.run(asyncio.wait_for(bridge.run(req),15))==0
                req.update(task="Find controls press")
                with patch.object(events, "report", wraps=events.report) as report:
                    assert asyncio.run(asyncio.wait_for(bridge.run(req),15))==0
                lists = [call.kwargs["items"] for call in report.call_args_list if call.args[0]=="control_list"]
                assert lists == [[{"name":"Press me", "role":"button"}]], lists
                assert any(call.args[:2]==("point", "1") for call in report.call_args_list)
                req.update(task="List controls")
                with patch.object(events, "report", wraps=events.report) as report:
                    assert asyncio.run(asyncio.wait_for(bridge.run(req),15))==0
                items = next(c.kwargs["items"] for c in report.call_args_list if c.args[0]=="control_list")
                assert {"name":"Name","role":"field"} in items and "freefall test" not in str(items), items
                assert [c.args[1] for c in report.call_args_list if c.args[0]=="point"] == [
                    str(i+1) for i in range(len(items))]
                req.update(mode="background",task="Click Press me")
                assert asyncio.run(asyncio.wait_for(bridge.run(req),15))==0
                assert not seen
            finally:
                fixture.terminate()
                mock.shutdown()
            output=fixture.stdout.read()
            print(output)
            assert output.splitlines() == [b"pressed name=freefall test"]*2


if __name__ == "__main__":
    main()
