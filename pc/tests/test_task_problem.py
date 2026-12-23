"""What a typed task that failed tells the app: the reason, once, as its last
error. The app's heading, its result line and the companion all show the last
error (pc/App.cs, Add), so nothing may follow the reason."""
import json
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
    "used up for today": (429, {"error": {"code": 429, "message": "You exceeded your current quota.", "status": "RESOURCE_EXHAUSTED",
                                          "details": [{"violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}}),
    "busy": refused(503, "UNAVAILABLE", "The model is overloaded. Please try again later."),
}
SAYS = {
    "bad key": "Google Gemini refused the key. Paste the key again in Settings, then try again.",
    "no such model": "Google Gemini does not know this model name. Check the model name in Settings.",
    "used up": "Google Gemini is limiting this key or it has no credit left. "
               "Wait a minute, then try again. If it happens again, check the account's limit or credit.",
    "used up for today": "This key has used up what Google Gemini allows it for today. Try again tomorrow, "
                         "or choose another model or key in Settings.",
    "busy": "Google Gemini is too busy to answer right now. Wait a minute, then try again.",
}


def gemini(bridge, tmp_path, url, client=None):
    """A typed task with Google Gemini, whose address is the stand-in service's."""
    feature = tmp_path / "address.py"
    feature.write_text("from freefall_pc import hooks\n\n\ndef address(cfg, req):\n"
                       f"    cfg.base_urls['gemini'] = {url!r}\n\n\nhooks.on_config(address)\n")
    return bridge.start(client=client or fake_client(bridge, tmp_path), features=[feature], vendor="gemini", model="m",
                        key=KEY, task=TASK, mode="guide", whole=True)


def with_lines(bridge, tmp_path, *lines):
    """The real client, which lists what went wrong on the way as it ends, after the brain's
    reason. Its fake backends refuse nothing, so this stand-in adds the lines."""
    real = fake_client(bridge, tmp_path)
    return script_client(tmp_path, "import subprocess\n"
                         f"done = subprocess.run([{str(real)!r}] + sys.argv[1:], stdin=subprocess.DEVNULL)\n"
                         f"print({chr(10).join(lines)!r})\nsys.exit(done.returncode)\n", "refused.py")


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
    # Every line is still reported: for a task that ran out of turns it says what went wrong.
    client = with_lines(bridge, tmp_path, "c_000000000001 ok=false secure_field", "log: confirm false: click OK",
                        "log: error x")
    with MockModel(plan=[], error=FAILURES["no such model"]) as m:
        w = gemini(bridge, tmp_path, m.url, client=client)
        assert w.finish() == 1
    assert w.texts("error") == ["c_000000000001 ok=false secure_field",
                                "A step was declined because it needs a separate approval.", "log: error x",
                                SAYS["no such model"]], w.events


def test_an_error_the_task_got_past_is_still_reported(capsys):
    from freefall_pc.activity import Activity, say_problem

    class Ctx:
        def __init__(self, **request):
            self.state, self.request, self.stopping, self.session = {}, request, False, None

    class Socket:
        request = close = None

    def errors(ctx, *events):
        activity = Activity(Socket(), ctx)
        for kind, data in events:
            activity.project({"type": kind, "data": data})
        return [json.loads(line)["kind"] for line in capsys.readouterr().out.splitlines()]

    problem, reply = ("error", {"message": "One"}), ("say", {"text": "Going on"})
    typed = Ctx()
    assert errors(typed, problem) == []  # it waits for the client's lines
    assert errors(typed, reply) == ["error", "reply"]
    say_problem(typed)
    assert capsys.readouterr().out == ""  # once
    assert errors(Ctx(), problem, problem) == ["error"]  # the first; the second waits
    assert errors(Ctx(live={"provider": "x"}), problem) == ["error"]  # Live says it at once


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
PROXY = ("The network's proxy did not let the request through. Use another network or ask whoever runs this one, "
         "then try again.")
LIMITED = ("{} is limiting this key or it has no credit left. Wait a minute, then try again. "
           "If it happens again, check the account's limit or credit.")
NO_CREDIT = "This key has no credit with {} for this model. Add credit or set up billing there, then try again."


@pytest.mark.parametrize("message, says", [
    # An unknown error keeps its first sentence, whole, without the server's name.
    ("Model call failed (gemini:m): HTTP 500 from g.example: Internal error encountered. (500)",
     "Google Gemini could not answer (HTTP 500: Internal error encountered)" + OTHER),
    ("Model call failed (ollama:qwen3:8b): HTTP 500 from localhost: model requires more system memory (8 GiB) than is available",
     "Ollama could not answer (HTTP 500: model requires more system memory than is available)" + OTHER),
    ("Model call failed (gemini:m): JSONDecodeError: the reply was not valid JSON (Expecting value: line 1 (char 0))",
     "Google Gemini could not answer (the reply was not valid JSON)" + OTHER),
    # As many whole sentences as fit: the second is the one that says why, or what to do.
    ('Model call failed (lmstudio:q): HTTP 400 from localhost: Failed to load model "q". Error: Model loading was stopped '
     "due to insufficient system resources.",
     'LM Studio could not answer (HTTP 400: Failed to load model "q". Error: Model loading was stopped due to '
     "insufficient system resources)" + OTHER),
    ("Model call failed (openrouter:m): HTTP 404 from openrouter.ai: No endpoints found that support image input",
     "OpenRouter could not answer (HTTP 404: No endpoints found that support image input)" + OTHER),
    ("Model call failed (openrouter:m): HTTP 404 from openrouter.ai: No endpoints found matching your data policy. "
     "Configure it in privacy settings.",
     "OpenRouter could not answer (HTTP 404: No endpoints found matching your data policy. Configure it in privacy "
     "settings)" + OTHER),
    ("Model call failed (ollama:m): the model server could not read the model's reply twice in a row, so the task "
     "stopped (HTTP 500 from localhost: XML syntax error). Try again, or pick another model.",
     "Ollama could not answer (the model server could not read the model's reply twice in a row, so the task "
     "stopped)" + OTHER),
    # The network's proxy and a certificate are not the key and not the internet connection.
    ("Model call failed (openai:m): ProxyError: 407 Proxy Authentication Required (api.openai.com)", PROXY),
    ("Model call failed (openai:m): ProxyError: 403 Forbidden (api.openai.com)", PROXY),
    ("Model call failed (openai:m): ConnectError: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to "
     "get local issuer certificate (_ssl.c:1000) (api.openai.com)",
     "The secure connection to OpenAI failed, which a company network or a wrong clock on this PC can cause. "
     "Check the PC's date and time or use another network, then try again."),
    # Every service by the name the app uses.
    ("Model call failed (openrouter:m): HTTP 402 from openrouter.ai: Insufficient credits", NO_CREDIT.format("OpenRouter")),
    ("Model call failed (openai:m): HTTP 429 from api.openai.com: larger than the key allows: Request too large for gpt-4o on "
     "tokens per min (TPM): Limit 30000, Requested 45000. (rate_limit_exceeded)",
     "The request is larger than OpenAI allows this key. Choose another model in Settings or raise the key's limit with "
     "the service, then try again."),
    ("Model call failed (deepseek:m): HTTP 402 from api.deepseek.com: Insufficient Balance", NO_CREDIT.format("DeepSeek")),
    ("Model call failed (openai:m): HTTP 429 from api.openai.com: no credit: You exceeded your current quota, please check your "
     "plan and billing details. (insufficient_quota)", NO_CREDIT.format("OpenAI")),
    ("Model call failed (vercel:m): HTTP 429 from ai-gateway.vercel.sh: slow down", LIMITED.format("Vercel AI Gateway")),
    ("Model call failed (openai-compatible:m): HTTP 401 from h: no", "The server you set refused the key. Paste the key "
     "again in Settings, then try again."),
    ("Model call failed (openai-compatible:m): ConnectError: All connection attempts failed (h)",
     "Could not reach the server you set. Check that it is running or that this PC is online, then try again."),
    ("Model call failed (other:m): ConnectError: All connection attempts failed (h)",
     "Could not reach the model service. Check that it is running or that this PC is online, then try again."),
    # The brain cuts its line at 300 characters: half a sentence is not shown.
    (("Model call failed (gemini:m): HTTP 400 from g.example: " + "Bad words and " * 40)[:300],
     "Google Gemini could not answer (HTTP 400)" + OTHER),
    ("Model call failed (the model)", "The model service could not answer" + OTHER),
    # Codex says what to do itself.
    ("Model call failed (chatgpt:default): the Codex CLI is not signed in. Run `codex login` in Terminal.",
     "The Codex CLI is not signed in. Run `codex login` in Terminal."),
    # Not a model call: as it is.
    ("Stopped after 15 turns without finishing", "Stopped after 15 turns without finishing"),
])
def test_other_problems_keep_a_short_whole_reason(message, says):
    from freefall_pc.features.setup_check import task_problem

    assert task_problem(message, KEY) == says
