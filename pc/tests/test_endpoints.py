"""#38: custom server addresses, keys bound to their address, and model lists."""
import json
import subprocess
import sys

import httpx
import pytest

from freefall import catalog as cat
from freefall_pc import hooks, request
from freefall_pc.features import endpoints
from harness import PC, script_client
from mock_model import MockModel
from test_decisions import fake_client

posix = pytest.mark.skipif(sys.platform == "win32", reason="script clients are POSIX")


def configure(**fields):
    req = dict(vendor="openai-compatible", model="m", key="", task="Find the file", context="", instructions="",
               desktop=True, mode="dry-run", app="", identity="", approved=True)
    req.update(fields)
    hooks.load_features()
    return request.configure(req)


# ------------------------------------------------------------------ policy
def test_a_custom_server_needs_its_address():
    with pytest.raises(ValueError, match="address"):
        configure()
    assert configure(base_url="https://gw.example.com/v1/").base_urls["openai-compatible"] == "https://gw.example.com/v1"


@pytest.mark.parametrize("url", ["http://gw.example.com/v1", "http://192.168.1.9:8000/v1", "ftp://x/v1",
                                 "https://user:pw@gw.example.com/v1", "https://gw.example.com/v1?key=sk-1",
                                 "https://gw.example.com/v1#k", "https://", "gw.example.com/v1", " ", "x" * 400])
def test_unsafe_addresses_are_refused(url):
    with pytest.raises(ValueError):
        configure(base_url=url)


def test_ollama_and_lm_studio_take_another_port_loopback_by_default():
    assert configure(vendor="ollama", base_url="http://127.0.0.1:11500/v1").base_urls["ollama"] == "http://127.0.0.1:11500/v1"
    assert configure(vendor="lmstudio", base_url="http://localhost:4321/v1").base_urls["lmstudio"].endswith(":4321/v1")
    assert configure(vendor="ollama").base_urls["ollama"] == "http://localhost:11434/v1"
    with pytest.raises(ValueError):
        configure(vendor="ollama", base_url="http://10.0.0.5:11434/v1")
    with pytest.raises(ValueError):
        configure(vendor="ollama", key="sk", base_url="https://gpu.example.com/v1")


def test_cloud_services_keep_their_own_host():
    with pytest.raises(ValueError):
        configure(vendor="openai", model="gpt-4.1-mini", key="sk", base_url="https://evil.example.com/v1")


def test_a_key_goes_only_to_the_address_it_was_saved_for():
    url = "https://gw.example.com/v1"
    assert configure(base_url=url, key="sk-1", key_for=url + "/")
    for key_for in (None, "", "https://other.example.com/v1", "https://gw.example.com/v2"):
        fields = dict(base_url=url, key="sk-1")
        if key_for is not None:
            fields["key_for"] = key_for
        with pytest.raises(ValueError, match="another address"):
            configure(**fields)
    assert configure(base_url=url, key="", key_for="https://old.example.com/v1")  # no key: nothing to send


def test_new_vendors_are_accepted_with_their_keys():
    assert configure(vendor="deepseek", model="deepseek-flash", key="sk").provider == "deepseek:deepseek-flash"
    assert configure(vendor="vercel", model="google/gemini-3.1-flash-lite", key="sk").provider.startswith("vercel:")
    with pytest.raises(ValueError, match="key"):
        configure(vendor="deepseek", model="deepseek-flash", key="")


# ------------------------------------------------------------- end to end
@posix
def test_the_key_reaches_only_the_custom_server(bridge, tmp_path):
    with MockModel(plan=['done "Found it"']) as m:
        w = bridge.start(client=fake_client(bridge, tmp_path), vendor="openai-compatible", model="m", key="sk-custom",
                         base_url=m.url, key_for=m.url, task="Find where this document is saved")
        assert w.finish() == 0, (w.events, w.stderr)
        assert m.requests
        assert all({k.lower(): v for k, v in r["headers"].items()}.get("authorization") == "Bearer sk-custom"
                   for r in m.requests)
        assert "OPENAI_COMPATIBLE_API_KEY" in w.ended()["env"]


@posix
def test_a_changed_address_does_not_reuse_the_old_key(bridge, tmp_path):
    with MockModel(plan=['done "Found it"']) as old, MockModel(plan=['done "Found it"']) as new:
        w = bridge.start(client=fake_client(bridge, tmp_path), vendor="openai-compatible", model="m", key="sk-old",
                         base_url=new.url, key_for=old.url, task="Find where this document is saved")
        assert w.finish() == 1
        assert any("another address" in t for t in w.texts("error"))
        assert not new.requests and not old.requests


@posix
def test_a_redirect_never_carries_the_key_to_another_host(bridge, tmp_path):
    with MockModel(plan=['done "Found it"']) as elsewhere:
        with MockModel(redirect=elsewhere.url + "/chat/completions") as m:
            w = bridge.start(client=fake_client(bridge, tmp_path), vendor="openai-compatible", model="m",
                             key="sk-custom", base_url=m.url, key_for=m.url, task="Find where this document is saved")
            w.finish()
            assert m.requests and not elsewhere.requests


@posix
def test_the_native_client_never_gets_the_custom_key(bridge, tmp_path):
    seen = tmp_path / "client.json"
    client = script_client(tmp_path, f"json.dump(dict(os.environ), open({str(seen)!r}, 'w'))\n")
    w = bridge.start(client=client, vendor="openai-compatible", model="m", key="sk-custom",
                     base_url="https://gw.example.com/v1", key_for="https://gw.example.com/v1")
    assert w.finish() == 0, w.events
    assert "sk-custom" not in seen.read_text()


# ------------------------------------------------------------- model lists
ROWS = {"data": [
    {"id": "vision/one", "name": "One", "architecture": {"input_modalities": ["text", "image"]},
     "supported_parameters": ["tools"], "context_length": 1000},
    {"id": "text/only", "name": "Text", "architecture": {"input_modalities": ["text"]}},
    {"id": "broken/row", "architecture": "image"},
]}


REAL_FETCH = cat.fetch


def install(monkeypatch, handler):
    seen = []
    real = REAL_FETCH

    def fetch(url, transport=None):
        def wrapped(request):
            seen.append(request)
            return handler(request)
        return real(url, httpx.MockTransport(wrapped))

    monkeypatch.setattr(cat, "fetch", fetch)
    return seen


def test_the_list_holds_models_that_take_images_with_no_key_sent(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-secret")
    seen = install(monkeypatch, lambda r: httpx.Response(200, json=ROWS))
    out = endpoints.catalog(["openrouter", str(tmp_path)])
    assert [m["id"] for m in out["models"]] == ["vision/one"]
    assert out["models"][0]["tested"] is False  # nobody has run a task with it
    assert out["saved_copy"] is False and out["fetched"]
    (req,) = seen
    assert req.url.host == "openrouter.ai" and req.method == "GET"
    assert not {"authorization", "cookie", "x-api-key"} & {k.lower() for k in req.headers}
    assert "sk-or-secret" not in str(req.headers) and not req.content


def test_offline_the_saved_list_is_shown_with_its_date(monkeypatch, tmp_path):
    install(monkeypatch, lambda r: httpx.Response(200, json=ROWS))
    first = endpoints.catalog(["openrouter", str(tmp_path)])

    def offline(request):
        raise httpx.ConnectError("offline")

    install(monkeypatch, offline)
    again = endpoints.catalog(["openrouter", str(tmp_path), "refresh"])
    assert again["saved_copy"] is True and again["fetched"] == first["fetched"]
    assert again["models"] == first["models"]


def test_an_empty_answer_keeps_the_saved_list(monkeypatch, tmp_path):
    install(monkeypatch, lambda r: httpx.Response(200, json=ROWS))
    endpoints.catalog(["openrouter", str(tmp_path)])
    install(monkeypatch, lambda r: httpx.Response(200, json={"data": []}))
    assert endpoints.catalog(["openrouter", str(tmp_path), "refresh"])["models"]


def test_a_list_never_comes_from_another_host_or_vendor(monkeypatch, tmp_path):
    install(monkeypatch, lambda r: httpx.Response(302, headers={"location": "https://evil.example.com/models"}))
    with pytest.raises(ValueError):
        endpoints.catalog(["openrouter", str(tmp_path)])
    for args in (["openai", str(tmp_path)], ["openai-compatible", str(tmp_path)], ["openrouter", "relative"],
                 ["openrouter", str(tmp_path), "now"], []):
        with pytest.raises(ValueError):
            endpoints.catalog(args)


def test_the_tested_mark_comes_only_from_the_tested_list():
    data = json.loads(cat.TESTED_FILE.read_text())
    assert all(v == [] for v in data["models"].values()), "a model is marked tested: add only after a real run"


def test_bridge_query_answers_one_json_line():
    out = subprocess.run([sys.executable, "-I", "-B", str(PC / "bridge.py"), "--query", "catalog", "openai", "/tmp"],
                         capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    assert out.returncode == 1
    answer = json.loads(out.stdout)
    assert answer["ok"] is False and "OpenRouter" in answer["error"]
    out = subprocess.run([sys.executable, "-I", "-B", str(PC / "bridge.py"), "--query", "nothing"],
                         capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    assert json.loads(out.stdout) == {"ok": False, "error": "Unknown question."}
