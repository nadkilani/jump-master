"""bridge.py end to end, run as the desktop app runs it (harness.py)."""
import json
import re
import sys
import time

import pytest

from harness import alive, script_client

posix = pytest.mark.skipif(sys.platform == "win32", reason="stand-in clients are POSIX scripts")
SLOW = 'say "working"\nwait 3000\n'  # never done: the task runs until stopped or out of turns


def test_the_demo_dry_run_end_to_end(bridge):
    w = bridge.start()
    assert w.finish() == 0
    assert w.kinds()[-1] == "done"
    assert w.texts("reply") == ["This is a demo. I show my steps, but click and type nothing."]
    assert w.texts("step") == ["move 640 360", "click 640 360", 'type "hello from Jump Master"']
    assert w.texts("summary") == ["the demo is over, nothing was clicked or typed"]
    assert "error" not in w.kinds()
    # The fake client planned every command and ran none.
    assert all(r["ok"] for r in w.results())
    assert {r["observed"]["via"] for r in w.results()} <= {"dry-run", "noop"}
    assert w.ended()["outcome"] == "done"


def test_scripted_replies(bridge):
    w = bridge.start(scripts={"demo": 'say "Hello"\nscroll 10 10 0 3\ndone "Scrolled"\n'})
    assert w.finish() == 0
    assert w.texts("reply") == ["Hello"]
    assert w.commands()[:2] == ['say "Hello"', "scroll 10 10 0 3"]
    assert w.texts("summary") == ["Scrolled"]


def test_stop_through_the_control_channel(bridge):
    w = bridge.start(scripts={"demo": SLOW})
    w.wait_kind("reply")
    started = time.monotonic()
    w.send("stop")
    assert w.finish(timeout=10) == 0
    assert time.monotonic() - started < 1.5  # before the UI's kill fallback
    assert w.kinds()[-1] == "stopped"
    assert "error" not in w.kinds() and "done" not in w.kinds()
    # Graceful: the brain stopped the task and told the client.
    assert any(m["data"].get("state") == "stopped" for m in w.trace("to_client", "task.updated"))
    assert w.ended()["outcome"] == "stopped"


def test_stop_before_the_client_starts(bridge, tmp_path):
    marker = tmp_path / "started"
    client = script_client(tmp_path, f"open({str(marker)!r}, 'w').close()\n")
    w = bridge.start(client=client, control=[{"op": "stop"}])
    assert w.finish(timeout=10) == 0
    assert w.kinds() == ["stopped"]
    assert not marker.exists()


@posix
def test_stop_kills_a_client_that_does_not_end(bridge, tmp_path):
    client = script_client(tmp_path, "print('session s with b', flush=True)\ntime.sleep(60)\n")
    w = bridge.start(client=client)
    time.sleep(0.5)
    w.send("stop")
    assert w.finish(timeout=10) == 0
    assert w.kinds() == ["stopped"]


def test_unknown_ops_are_ignored(bridge):
    w = bridge.start(control=[{"op": "no-such-op", "value": 1}, {"op": 7}])
    assert w.finish() == 0
    assert w.kinds()[-1] == "done"
    assert "unknown control op ignored: no-such-op" in w.stderr


@posix
@pytest.mark.parametrize("when", ["startup", "running"])
def test_end_of_input_ends_the_worker_and_its_client(bridge, tmp_path, when):
    pid_file = tmp_path / "pid"
    client = script_client(tmp_path, f"open({str(pid_file)!r}, 'w').write(str(os.getpid()))\ntime.sleep(60)\n")
    w = bridge.start(client=client)
    if when == "running":
        deadline = time.monotonic() + 20
        while not (pid_file.exists() and pid_file.read_text()) and time.monotonic() < deadline:
            time.sleep(0.05)
        pid = int(pid_file.read_text())
        assert alive(pid)
    w.close_stdin()
    assert w.finish(timeout=10) == 1
    if when == "running":
        deadline = time.monotonic() + 5
        while alive(pid) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not alive(pid)


@posix
def test_environment_and_key_isolation(bridge, tmp_path):
    seen = tmp_path / "client.json"
    client = script_client(tmp_path, f"json.dump(dict(os.environ), open({str(seen)!r}, 'w'))\n")
    leaks = {"OPENAI_API_KEY": "user-openai", "ANTHROPIC_API_KEY": "user-anthropic", "GEMINI_API_KEY": "g",
             "FREEFALL_FAKE_SCRIPT_FILE": "/etc/hosts", "FREEFALL_PC_TASK": "injected", "FREEFALL_PROVIDER": "x"}
    w = bridge.start(client=client, env=leaks, vendor="openai", model="gpt-4.1-mini", key=" sk-selected ",
                     task="Open the menu")
    assert w.finish() == 0, w.events
    env = json.loads(seen.read_text())
    # The client gets no key and no FREEFALL_* setting but its task and one-time proofs.
    assert not any(k.endswith("_API_KEY") for k in env), sorted(env)
    assert sorted(k for k in env if k.startswith("FREEFALL_")) == ["FREEFALL_PC_PROOFS", "FREEFALL_PC_TASK"]
    assert env["FREEFALL_PC_TASK"] == "Open the menu"
    nonce, app, brain = json.loads(env["FREEFALL_PC_PROOFS"])
    assert re.fullmatch(r"[0-9a-f]{64}", nonce) and app != brain
    assert "sk-selected" not in json.dumps(env)
    # The worker keeps only the selected provider's key.
    names = w.ended()["env"]
    assert "OPENAI_API_KEY" in names
    assert not {"ANTHROPIC_API_KEY", "GEMINI_API_KEY"} & set(names)
    assert not [n for n in names if n.startswith("FREEFALL_")]
    # A second task gets new proofs.
    w2 = bridge.start(client=client, vendor="openai", model="gpt-4.1-mini", key="k", task="Again")
    assert w2.finish() == 0
    assert json.loads(json.loads(seen.read_text())["FREEFALL_PC_PROOFS"])[0] != nonce


def test_policy_errors_reach_the_ui(bridge):
    for fields in (dict(vendor="openai", model="m", approved=False), dict(mode="background"),
                   dict(vendor="fake", mode="guide"), dict(surprise=True)):
        w = bridge.start(**fields)
        assert w.finish() == 1
        assert w.kinds() == ["error"], (fields, w.events)


def test_a_test_feature_sees_both_directions(bridge, tmp_path):
    feature = tmp_path / "echo_feature.py"
    feature.write_text(
        "from freefall_pc import hooks\n"
        "hooks.request_field('label', validate=lambda v, r: None)\n"
        "@hooks.on_op('ping')\n"
        "def ping(ctx, msg):\n"
        "    ctx.emit('pong', msg.get('text', ''))\n"
        "@hooks.on_brain_message('say')\n"
        "def shout(ctx, event):\n"
        "    return dict(event, data=dict(event['data'], text=event['data']['text'].upper()))\n"
        "@hooks.on_client_message('input.text.append')\n"
        "def seen(ctx, event):\n"
        "    ctx.emit('typed', event['data']['text'] + ' ' + ctx.request['label'])\n"
        "@hooks.on_end\n"
        "def end(ctx, outcome):\n"
        "    ctx.emit('feature-end', outcome)\n")
    w = bridge.start(features=[feature], label="L", scripts={"demo": SLOW})
    assert w.wait_kind("reply")["text"] == "WORKING"
    w.send("ping", text="hello")
    assert w.wait_kind("pong")["text"] == "hello"
    w.send("stop")
    assert w.finish() == 0
    assert w.texts("typed") == ["Show a simulated example L"]
    assert w.texts("feature-end") == ["stopped"]


