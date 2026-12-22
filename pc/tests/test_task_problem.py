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


def refused(code, status, message):
    return code, {"error": {"code": code, "message": message, "status": status}}


# What Google answers, and what the person reads: the setup check's words (setup_check.py).
FAILURES = {
    "bad key": refused(400, "INVALID_ARGUMENT", "API key not valid. Please pass a valid API key."),
    "no such model": refused(404, "NOT_FOUND", "models/m is not found for API version v1beta"),
    "used up": refused(429, "RESOURCE_EXHAUSTED", "You exceeded your current quota, please check your plan and billing "
                       "details. For more information on this error, head to: https://ai.google.dev/gemini-api/docs/rate-limits. "
                       "* Quota exceeded for metric: generate_content_free_tier_requests, limit: 20, model: m"),
    "busy": refused(503, "UNAVAILABLE", "The model is overloaded. Please try again later."),
}
SAYS = {
    "bad key": "Google Gemini refused the key. Paste the key again in Settings, then try again.",
    "no such model": "Google Gemini does not know this model name. Check the model name in Settings.",
    "used up": "Google Gemini is limiting this key or it has no credit left. Check your account, then try again.",
    "busy": "Google Gemini is too busy to answer right now. Wait a minute, then try again.",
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
    assert w.texts("error") == [SAYS[name]], w.events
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
    assert w.texts("error") == [SAYS["no such model"]], w.events


def test_a_task_the_person_stops_still_says_it_was_stopped(bridge, tmp_path):
    # A busy service is asked again after a pause: Stop comes while the task waits for it.
    with MockModel(plan=[], error=FAILURES["busy"]) as m:
        w = gemini(bridge, tmp_path, m.url)
        w.wait_kind("usage")
        w.send("stop")
        assert w.finish(timeout=10) == 0
    assert w.kinds()[-1] == "stopped" and w.texts("stopped") == ["Stopped."], w.events
    assert not w.texts("error") and w.ended()["outcome"] == "stopped"


def test_a_service_that_cannot_be_reached_is_said_plainly(bridge, tmp_path):
    with MockModel() as gone:
        pass  # closed: nothing listens at this address any more
    w = gemini(bridge, tmp_path, gone.url)
    assert w.finish() == 1
    assert w.texts("error") == [
        "Could not reach Google Gemini. Check that it is running or that this PC is online, then try again."], w.events


def test_an_unknown_error_that_echoes_the_key_never_shows_it(bridge, tmp_path):
    with MockModel(plan=[], error=refused(400, "ODD", f"Odd request {KEY[:14]} at https://api.example.com/v1?key={KEY}")) as m:
        w = gemini(bridge, tmp_path, m.url)
        assert w.finish() == 1
    assert w.texts("error") == ["Google Gemini could not answer (HTTP 400). Try again, or choose another model in Settings."]


OTHER = ". Try again, or choose another model in Settings."


@pytest.mark.parametrize("message, says", [
    # An unknown error keeps its first sentence, whole, without the server's name.
    ("Model call failed (gemini:m): HTTP 500 from g.example: Internal error encountered. (500)",
     "Google Gemini could not answer (HTTP 500: Internal error encountered)" + OTHER),
    ("Model call failed (ollama:qwen3:8b): HTTP 500 from localhost: model requires more system memory (8 GiB) than is available",
     "Ollama could not answer (HTTP 500: model requires more system memory than is available)" + OTHER),
    ("Model call failed (gemini:m): JSONDecodeError: the reply was not valid JSON (Expecting value: line 1 (char 0))",
     "Google Gemini could not answer (the reply was not valid JSON)" + OTHER),
    # The brain cuts its line at 300 characters: half a sentence is not shown.
    (("Model call failed (gemini:m): HTTP 400 from g.example: " + "Bad words and " * 40)[:300],
     "Google Gemini could not answer (HTTP 400)" + OTHER),
    ("Model call failed (the model)", "The model could not answer" + OTHER),
    # Codex says what to do itself.
    ("Model call failed (chatgpt:default): the Codex CLI is not signed in. Run `codex login` in Terminal.",
     "The Codex CLI is not signed in. Run `codex login` in Terminal."),
    # Not a model call: as it is.
    ("Stopped after 15 turns without finishing", "Stopped after 15 turns without finishing"),
])
def test_other_problems_keep_a_short_whole_reason(message, says):
    from freefall_pc.features.setup_check import task_problem

    assert task_problem(message, KEY) == says
