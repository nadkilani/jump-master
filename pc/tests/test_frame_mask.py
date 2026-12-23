"""Hidden apps and held frames (#17): the list reaches the client as flags,
an app on it is never the shared app, the client is bound to the approved
process by pid, and a held frame becomes one plain line for the UI.
pc/freefall_pc/features/frame_mask.py, pc/features/HiddenApps.cs."""
import json
import sys

import pytest

from harness import script_client

posix = pytest.mark.skipif(sys.platform == "win32", reason="stand-in clients are POSIX scripts")

HIDDEN = ["1password", "Bitwarden.exe", "authy desktop"]


def bound(app, **fields):
    req = dict(vendor="openai", model="gpt-4.1-mini", key="sk-test", task="Tidy this up", mode="guide",
               app=app, identity="4312-133700000000000000")
    req.update(fields)
    return req


def argv_client(tmp_path):
    seen = tmp_path / "argv.json"
    return script_client(tmp_path, f"json.dump(sys.argv[1:], open({str(seen)!r}, 'w'))\n"), seen


@posix
def test_the_client_is_bound_by_pid_and_told_the_hidden_apps(bridge, tmp_path):
    client, seen = argv_client(tmp_path)
    w = bridge.start(client=client, exclude_apps=HIDDEN, **bound("notepad"))
    assert w.finish() == 0, w.events
    argv = json.loads(seen.read_text())
    at = argv.index("--private")
    assert argv[at + 1] == "pid:4312", "the approved process, never the first window of that name"
    pairs = [argv[i + 1] for i, a in enumerate(argv) if a == "--exclude-app"]
    assert pairs == ["1password", "Bitwarden.exe", "authy desktop"]


@posix
def test_the_primary_screen_gets_the_hidden_apps_and_no_target(bridge, tmp_path):
    client, seen = argv_client(tmp_path)
    w = bridge.start(client=client, exclude_apps=["keepass"], **bound("", identity=""))
    assert w.finish() == 0, w.events
    argv = json.loads(seen.read_text())
    assert "--private" not in argv
    assert argv[argv.index("--exclude-app") + 1] == "keepass"


@posix
def test_no_list_adds_no_flags(bridge, tmp_path):
    client, seen = argv_client(tmp_path)
    w = bridge.start(client=client, **bound("notepad"))
    assert w.finish() == 0, w.events
    assert "--exclude-app" not in json.loads(seen.read_text())


@posix
def test_a_long_list_is_passed_whole(bridge, tmp_path):
    client, seen = argv_client(tmp_path)
    names = [f"app{i}" for i in range(120)]
    w = bridge.start(client=client, exclude_apps=names, **bound("notepad"))
    assert w.finish() == 0, w.events
    argv = json.loads(seen.read_text())
    assert [argv[i + 1] for i, a in enumerate(argv) if a == "--exclude-app"] == names


@posix
def test_the_websites_are_passed_with_the_apps_for_the_screen_and_for_one_app(bridge, tmp_path):
    client, seen = argv_client(tmp_path)
    for request in (bound("", identity=""), bound("msedge")):
        w = bridge.start(client=client, exclude_apps=["keepass"], exclude_sites=["bank.example", "bücher.example"], **request)
        assert w.finish() == 0, w.events
        argv = json.loads(seen.read_text())
        assert [argv[i + 1] for i, a in enumerate(argv) if a == "--exclude-site"] == ["bank.example", "bücher.example"]


@pytest.mark.parametrize("value", [
    "bank.example", [1], [""], ["bank"], ["Bank.example"], ["www.bank.example"], ["bank.example/login"],
    ["https://bank.example"], ["bank..example"], [".example"], ["bank.example."], ["-a.example"], ["a b.example"],
    ["a_b.example"], ["bank.example\n"], ["bank.example", "bank.example"], ["a" * 250 + ".com"],
])
def test_a_malformed_list_of_websites_is_refused(bridge, value):
    w = bridge.start(exclude_sites=value, **bound("notepad"))
    assert w.finish() == 1
    assert w.kinds() == ["error"], value


@pytest.mark.parametrize("app", ["KeePass", "keepass.exe", " KEEPASS "])
def test_a_hidden_app_is_never_the_shared_app(bridge, app):
    w = bridge.start(exclude_apps=["KeePass"], **bound(app))
    assert w.finish() == 1
    assert w.kinds() == ["error"]
    assert "never shares" in w.texts("error")[0]


@pytest.mark.parametrize("value", [
    "keepass",
    [1],
    ["keepass", "KeePass.exe"],
    ["C:\\Program Files\\KeePass.exe"],
    ["a:b"],
    [""],
    [" "],
    ["x" * 65],
    ["tab\there"],
])
def test_a_malformed_list_is_refused(bridge, value):
    w = bridge.start(exclude_apps=value, **bound("notepad"))
    assert w.finish() == 1
    assert w.kinds() == ["error"], value


def test_a_feature_cannot_add_other_client_flags():
    from freefall_pc import hooks
    old = hooks.use(hooks.Registry())
    try:
        hooks.client_options(lambda ctx: ["--mode", "drive"])
        with pytest.raises(ValueError):
            hooks.option_args(None)
        hooks.use(hooks.Registry())
        hooks.client_options(lambda ctx: ["--exclude-app"])
        with pytest.raises(ValueError):
            hooks.option_args(None)
        hooks.use(hooks.Registry())
        hooks.client_options(lambda ctx: ["--exclude-app", "a\0b"])
        with pytest.raises(ValueError):
            hooks.option_args(None)
        hooks.use(hooks.Registry())
        hooks.client_options(lambda ctx: ["--exclude-app", "keepass"])
        assert hooks.option_args(None) == ["--exclude-app", "keepass"]
    finally:
        hooks.use(old)


class Ctx:
    def __init__(self):
        self.state, self.emitted = {}, []

    def emit(self, kind, text="", **attrs):
        self.emitted.append((kind, text))


def state(**data):
    return {"type": "client.state", "data": data}


def test_a_held_frame_is_shown_once_and_cleared():
    from freefall_pc.features import frame_mask
    ctx = Ctx()
    assert frame_mask.held(ctx, state(display=1)) is None
    assert ctx.emitted == []
    reason = "frame held: a password field has no usable bounds"
    assert frame_mask.held(ctx, state(frames_held=reason, frames_held_since=3.0)) is None
    assert frame_mask.held(ctx, state(frames_held=reason, frames_held_since=3.0)) is None
    assert ctx.emitted == [("frames_held", "The screen is paused: a password field has no usable bounds.")]
    # A new reason replaces the line; frames flowing again clears it.
    frame_mask.held(ctx, state(frames_held="frame held: the shared app is split across displays 2 and 1; "
                                           "move it onto one display"))
    frame_mask.held(ctx, state())
    assert [k for k, _ in ctx.emitted] == ["frames_held"] * 3
    assert "split across displays" in ctx.emitted[1][1]
    assert ctx.emitted[2] == ("frames_held", "")
    # Messages pass to the brain unchanged.
    assert frame_mask.held(ctx, state(frames_held=" ")) is None
    assert len(ctx.emitted) == 3


def test_the_defaults_in_the_settings_are_valid_names():
    # The defaults HiddenApps.cs offers must pass the worker's own check.
    import re
    from pathlib import Path
    from freefall_pc.features import frame_mask
    source = (Path(__file__).resolve().parents[1] / "features" / "HiddenApps.cs").read_text(encoding="utf-8")
    block = re.search(r"HiddenDefaults=\{([^}]*)\}", source)[1]
    names = re.findall(r'"([^"]*)"', block)
    assert len(names) >= 8
    frame_mask.check_list(names, {})
