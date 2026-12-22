"""#19: a ChatGPT plan through the user's own Codex CLI, end to end through
bridge.py with the scripted Codex stand-in (tests/codex_stub.py)."""
import json
import os
import subprocess
import sys

import pytest

from freefall_pc import hooks, request
from harness import PC
from test_decisions import APP, fake_client

STUB = PC.parent / "tests" / "codex_stub.py"
posix = pytest.mark.skipif(sys.platform == "win32", reason="the stand-in Codex runs by shebang")


def codex_home(tmp_path, mode="lines", lines=None):
    """A home folder with the stand-in Codex where a real install would be."""
    home = tmp_path / "home"
    exe = home / ".local" / "bin" / "codex"
    exe.parent.mkdir(parents=True)
    settings = tmp_path / "stub.json"
    log = tmp_path / "codex.jsonl"
    env = {"CODEX_STUB_LOG": str(log), "CODEX_STUB_MODE": mode}
    if lines is not None:
        env["CODEX_STUB_LINES"] = json.dumps(lines)
    settings.write_text(json.dumps(env), encoding="utf-8")
    exe.write_text(
        f"#!{sys.executable}\nimport json, os, runpy\n"
        f"os.environ.update(json.load(open({str(settings)!r}, encoding='utf-8')))\n"
        f"runpy.run_path({str(STUB)!r}, run_name='__main__')\n",
        encoding="utf-8",
    )
    exe.chmod(0o755)
    return home, log


def entries(log):
    return [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def start(bridge, tmp_path, home, **fields):
    req = dict(vendor="chatgpt", model="default", key="", task="Find where this document is saved")
    req.update(fields)
    return bridge.start(client=fake_client(bridge, tmp_path), env={"HOME": str(home)}, **req)


# ------------------------------------------------------------------ policy
def configure(**fields):
    req = dict(vendor="chatgpt", model="default", key="", task="Find the file", context="", instructions="",
               desktop=True, mode="dry-run", app="", identity="", approved=True)
    req.update(fields)
    hooks.load_features()
    return request.configure(req)


def test_a_plan_task_runs_the_chatgpt_provider_with_the_offline_check():
    cfg = configure()
    assert cfg.provider == "chatgpt:default" and cfg.decider == "local"


def test_a_plan_task_takes_no_key_or_address():
    with pytest.raises(ValueError, match="no key"):
        configure(key="sk-something")
    with pytest.raises(ValueError):
        configure(base_url="https://example.com/v1")


def test_a_plan_task_still_needs_the_users_approval():
    with pytest.raises(ValueError, match="Confirm"):
        configure(approved=False)


# ------------------------------------------------------------------ end to end
@posix
@pytest.mark.parametrize("mode", ["dry-run", "background"])
def test_codex_lines_go_through_the_normal_gate_and_mode(bridge, tmp_path, mode):
    home, log = codex_home(tmp_path, lines=[['done "It is saved in Documents"']])
    fields = dict(APP, mode=mode) if mode == "background" else {}
    w = start(bridge, tmp_path, home, **fields)
    assert w.finish() == 0, (w.events, w.stderr)
    assert "done" in w.kinds(), w.events
    log_entries = entries(log)
    serve = [e for e in log_entries if "argv" in e and "app-server" in e["argv"]]
    assert serve, "Codex app-server never started"
    assert "shell_tool" in serve[0]["argv"]
    # Locked down: no API key and no Freefall setting in Codex's environment.
    for e in log_entries:
        if "env" in e:
            assert not [k for k in e["env"] if k.endswith("_API_KEY") or k.startswith("FREEFALL_")], e["env"]


@posix
@pytest.mark.parametrize("mode", ["dry-run", "background"])
def test_an_unexpected_tool_item_stops_the_turn_with_no_desktop_action(bridge, tmp_path, mode):
    home, log = codex_home(tmp_path, mode="shell")
    fields = dict(APP, mode=mode) if mode == "background" else {}
    w = start(bridge, tmp_path, home, **fields)
    w.finish()
    assert w.commands() == [], w.commands()
    assert w.results() == []
    assert "done" not in w.kinds()
    assert any("commandExecution step, which Jump Master does not allow" in t for t in w.texts("error")), w.events
    # Codex's approval request was refused, never granted.
    replies = [e for e in entries(log) if isinstance(e.get("msg"), dict) and "result" in e["msg"]]
    assert all((e["msg"].get("result") or {}).get("decision") in (None, "cancel", "abort") for e in replies)


@posix
def test_no_trusted_codex_fails_closed(bridge, tmp_path):
    home, _ = codex_home(tmp_path)
    (home / ".local" / "bin" / "codex").chmod(0o757)  # anyone may replace it
    w = start(bridge, tmp_path, home)
    w.finish()
    assert w.commands() == []
    assert "done" not in w.kinds()
    assert any("could not find a trusted Codex" in t for t in w.texts("error")), w.events


@posix
def test_a_codex_that_cannot_turn_off_its_shell_is_refused(bridge, tmp_path):
    home, log = codex_home(tmp_path, mode="no-shell-feature")
    w = start(bridge, tmp_path, home)
    w.finish()
    assert w.commands() == []
    assert any("cannot turn off shell_tool" in t for t in w.texts("error")), w.events
    assert not [e for e in entries(log) if "argv" in e and "app-server" in e["argv"]]


# ------------------------------------------------------------------ sign-in status
def ask(home, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("FREEFALL_")}
    env["HOME"] = str(home)
    out = subprocess.run([sys.executable, "-I", "-B", str(PC / "bridge.py"), "--query", "codex-status", *args],
                         capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL, env=env)
    return json.loads(out.stdout)


@posix
@pytest.mark.parametrize("mode,status", [("lines", "chatgpt"), ("signed-out", "signed-out"), ("api-key", "api-key")])
def test_sign_in_status_is_one_word(tmp_path, mode, status):
    home, _ = codex_home(tmp_path, mode=mode)
    answer = ask(home)
    assert answer == {"ok": True, "found": True, "status": status}
    assert "sk-stub" not in json.dumps(answer)


@posix
def test_sign_in_status_without_codex(tmp_path):
    (tmp_path / "empty").mkdir()
    answer = ask(tmp_path / "empty")
    assert answer["ok"] is True and answer["found"] is False and answer["status"] in ("not-found",)


def test_sign_in_status_takes_no_details(tmp_path):
    assert ask(tmp_path, "/some/path")["ok"] is False
