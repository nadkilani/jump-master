"""The worker's exit status is what the desktop app reads to tell a finished
task from one that ended early (pc/App.cs). On Windows the worker holds a
kill-on-close job: letting Python's shutdown release that handle ended the
process with status 0 after a failed or declined task (issue 51; seen with
pc/review_test.py and the bundled runtime). Every holder detaches the handle,
so Windows closes it only after the process exited with its own status. The
real job is exercised on Windows by test_policy.JobExit (also run by
verify.ps1 with the packaged runtime)."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

from harness import script_client

PC = Path(__file__).resolve().parents[1]

PROGRAM = """
import atexit, sys
sys.path.insert(0, {pc!r})
from freefall_pc import worker
atexit.register(lambda: print("handler ran"))
sys.stdout.write("not yet flushed")
import os
r, w = os.pipe()  # the request line is not JSON: the task fails before it starts
os.write(w, b"not json\\n")
os.close(w)
os.dup2(r, 0)
worker.main()
"""


def test_main_exits_with_status_1_after_handlers_and_a_flush():
    done = subprocess.run([sys.executable, "-c", PROGRAM.format(pc=str(PC))],
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 1, done.stderr
    assert done.stdout.startswith("not yet flushed") and done.stdout.endswith("handler ran\n")
    assert '"kind": "error"' in done.stdout


def test_spare_scrubs_environment_before_preload_and_exits_on_eof():
    program = """
import os, sys
sys.path.insert(0, {pc!r})
from freefall_pc import worker
os.environ["GEMINI_API_KEY"] = "synthetic"
os.environ["FREEFALL_PROVIDER"] = "synthetic"
load = worker.hooks.load_features
def check():
    assert "GEMINI_API_KEY" not in os.environ
    assert "FREEFALL_PROVIDER" not in os.environ
    load()
worker.hooks.load_features = check
worker.main(warm=True)
"""
    proc = subprocess.run([sys.executable, "-c", program.format(pc=str(PC))],
                          input="", capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == ""


def test_main_detaches_the_job_and_exits_with_the_task_status():
    source = (PC / "freefall_pc" / "worker.py").read_text(encoding="utf-8")
    main = source[source.index("def main("):]
    assert "job_guard().Detach()" in main
    assert main.rstrip().endswith("sys.exit(code)") and main.count("sys.exit(") == 1


def test_every_script_that_takes_the_job_detaches_it():
    # The fixture, review, scope and planner scripts run in the job too: one
    # that kept the handle would pass whatever its assertions said.
    callers = 0
    for path in sorted(PC.glob("*.py")) + sorted((PC / "freefall_pc").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for call in re.finditer(r"job_guard\(\)(\.Detach\(\))?", text):
            if text[:call.start()].rstrip().endswith("def"):
                continue
            callers += 1
            assert call.group(1), f"{path.name} keeps the job handle"
    assert callers >= 5


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in client is a script")
@pytest.mark.parametrize("said, end", [("log: confirm false", "done"), ("stopped: Esc twice", "stopped")])
def test_a_kept_worker_says_that_it_is_ready_and_waits(bridge, tmp_path, said, end):
    """Also after a stop or a failed step: the app must not wait for its end (App.cs SettleWorker)."""
    w = bridge.start(client=script_client(tmp_path, f"print({said!r}, flush=True)"), vendor="openai-compatible", model="m", key="",
                     base_url="http://127.0.0.1:9/v1", mode="drive", keep_alive=True)
    assert w.wait_for(lambda e: e["kind"] == "worker_ready", timeout=30)["code"] == 0
    assert w.kinds()[-2:] == [end, "worker_ready"] and w.proc.poll() is None
