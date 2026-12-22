"""What a typed task that failed tells the app: the reason, once, as its last
error. The app's heading, its result line and the companion all show the last
error (pc/App.cs, Add), so nothing may follow the reason."""
import sys

import pytest

from harness import script_client
from mock_model import MockModel
from test_decisions import fake_client

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="stand-in clients are POSIX scripts")

TASK = "Find where this document is saved"  # not one the app runs without a model
KEY = "AIzaSy" + "SENTINELab12cd34ef56gh78ij90kl12m"
FAILURES = {
    "bad key": (400, {"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}),
    "no such model": (404, {"error": {"code": 404, "message": "models/m is not found for API version v1beta", "status": "NOT_FOUND"}}),
    "busy": (503, {"error": {"code": 503, "message": "The model is overloaded. Please try again later.", "status": "UNAVAILABLE"}}),
}


def gemini(bridge, tmp_path, url, client=None):
    """A typed task with Google Gemini, whose address is the stand-in service's."""
    feature = tmp_path / "address.py"
    feature.write_text("from freefall_pc import hooks\n\n\n@hooks.on_config\ndef address(cfg, req):\n"
                       f"    cfg.base_urls['gemini'] = {url!r}\n")
    return bridge.start(client=client or fake_client(bridge, tmp_path), features=[feature], vendor="gemini", model="m",
                        key=KEY, task=TASK, mode="guide", whole=True)


@pytest.mark.parametrize("name", FAILURES)
def test_a_task_that_failed_ends_with_the_reason_and_not_with_task_stopped(bridge, tmp_path, name):
    with MockModel(plan=[], error=FAILURES[name]) as m:
        w = gemini(bridge, tmp_path, m.url)
        assert w.finish() == 1
        assert m.requests, w.events
    assert len(w.texts("error")) == 1 and "task stopped" not in w.texts("error"), w.events
    assert "stopped" not in w.kinds() and "done" not in w.kinds()
    assert w.ended()["outcome"] == "error"


def test_a_step_that_failed_on_the_way_does_not_cover_the_reason(bridge, tmp_path):
    # The client lists its steps when it ends, after the reason: its fake backends refuse none,
    # so this stand-in adds the line of a refused one.
    real = fake_client(bridge, tmp_path)
    client = script_client(tmp_path, "import subprocess\n"
                           f"done = subprocess.run([{str(real)!r}] + sys.argv[1:], stdin=subprocess.DEVNULL)\n"
                           "print('c_000000000001 ok=false stale_target')\nsys.exit(done.returncode)\n", "refused.py")
    with MockModel(plan=[], error=FAILURES["no such model"]) as m:
        w = gemini(bridge, tmp_path, m.url, client=client)
        assert w.finish() == 1
    assert len(w.texts("error")) == 1 and "ok=false" not in w.texts("error")[0], w.events


def test_a_task_the_person_stops_still_says_it_was_stopped(bridge, tmp_path):
    # A busy service is asked again after a pause: Stop comes while the task waits for it.
    with MockModel(plan=[], error=FAILURES["busy"]) as m:
        w = gemini(bridge, tmp_path, m.url)
        w.wait_kind("usage")
        w.send("stop")
        assert w.finish(timeout=10) == 0
    assert w.kinds()[-1] == "stopped" and w.texts("stopped") == ["Stopped."], w.events
    assert not w.texts("error") and w.ended()["outcome"] == "stopped"
