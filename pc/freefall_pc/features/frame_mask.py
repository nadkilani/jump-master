"""Hidden apps and held frames (issue 17).

The native client blacks out password fields in every frame before it is
encoded, where the app exposes them through UI Automation. It cannot
recognise a secret in an app that does not, so the person can also list apps
Jump Master never shares (pc/features/HiddenApps.cs). The UI sends that list in
the request field `exclude_apps`:

    ["1password", "bitwarden", "keepass"]

This feature
- refuses the task when the bound app is on the list (the client refuses it
  too, by the image of the bound process);
- passes each name to the client as `--exclude-app NAME`, so full-screen
  frames black out every window of those apps (never the taskbar or desktop);
- tells the UI when the client holds frames: `client.state` carries
  `frames_held` (a short reason) about 2 s after a hold starts, and drops it
  once frames flow again. The UI gets the kind `frames_held` with a plain
  sentence, then `frames_held` with no text when it clears.

Names are executable names without the folder (`KeePass` or `KeePass.exe`),
compared without case. They are never sent to the brain or the model.
"""
import re

from freefall_pc import hooks

NAME = re.compile(r'[^\\/:*?"<>|\x00-\x1f]{1,64}')


def app_key(name):
    """How the client compares names: no folder, no .exe, any case."""
    key = name.strip().lower()
    return key[:-4].strip() if key.endswith(".exe") else key


def check_list(value, req):
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        raise ValueError("Your list of hidden apps could not be read. Open Settings and save it again.")
    seen = set()
    for name in value:
        if not NAME.fullmatch(name.strip()) or not app_key(name):
            raise ValueError("Write each hidden app as its program name, without slashes or colons.")
        if app_key(name) in seen:
            raise ValueError("Each hidden app can be listed once.")
        seen.add(app_key(name))
    bound = req.get("app") or ""
    if bound and app_key(bound) in seen:
        raise ValueError("This app is on your list of apps Jump Master never shares. Remove it in Settings to share it.")


hooks.request_field("exclude_apps", validate=check_list)


@hooks.client_options
def exclude(ctx):
    args = []
    for name in ctx.request.get("exclude_apps") or []:
        args += ["--exclude-app", name.strip()]
    return args


def held_sentence(reason):
    """The client's reason ("frame held: ...") as a plain sentence for the UI."""
    detail = reason.removeprefix("frame held:").strip().rstrip(".")
    if not detail:
        return "The screen is paused."
    return "The screen is paused: " + detail + "."


@hooks.on_client_message("client.state")
def held(ctx, event):
    state = ctx.state.setdefault("frame_mask", {"held": None})
    reason = (event.get("data") or {}).get("frames_held")
    reason = reason if isinstance(reason, str) and reason.strip() else None
    if reason == state["held"]:
        return None
    state["held"] = reason
    if reason is None:
        ctx.emit("frames_held")
    else:
        ctx.emit("frames_held", held_sentence(reason))
    return None
