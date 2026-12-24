"""Request validation and the brain Config. Every check here is a policy gate:
see pc/tests/test_policy.py before changing one."""
import copy
import re

from freefall.commands import quote
from freefall.config import Config
from freefall.instant import without_ending

from . import hooks
from .discovery import called, discover, guide_script, suggest

CLOUD = {"openai", "anthropic", "gemini", "openrouter", "deepseek", "vercel"}
LOCAL = {"ollama", "lmstudio"}
# A server at an address the user enters (features/endpoints.py); its key is optional.
CUSTOM = {"openai-compatible"}
# The user's ChatGPT plan through their own Codex CLI (features/chatgpt_plan.py): no key.
PLAN = {"chatgpt"}
MODES = ("dry-run", "guide", "background", "drive")
# Modes that act on the desktop: Background posts to one app, Drive uses the
# real mouse and keyboard (the original's Drive). The others post nothing.
ACTING = ("background", "drive")
# The longest task: the worker hands it to the client in an environment
# variable, and Windows holds at most 32,767 characters in one.
MAX_TASK = 32000
# Live providers the desktop app offers -> the vendor whose key they use
# (features/live.py). Qwen's host is not offered, as in the original app.
LIVE_PROVIDERS = {"gemini-live": "gemini", "gemini-duplex": "gemini", "openai-realtime": "openai"}

# Config fields a feature's on_config hook may not change (or, for dry_run,
# may only turn on). Checked after every hook.
GUARDED = ("provider", "decider", "confirmations", "drive_allowed", "log_sessions", "app_notes",
           "key_envs", "allowed_providers", "allowed_deciders", "runs_dir", "data_dir", "own_surface")


def control_script(text, elements, mode):
    """Resolve exact, unique UI Automation labels only. All lines still go through Jump Master."""
    return control_plan(text, elements, mode)[0]


def control_plan(text, elements, mode):
    """Keep suggested labels in the temporary picker, outside the command stream."""
    command = without_ending(text)
    default = 'say "Try list controls or show me followed by an exact name."\ndone "No matching command"\n'
    results = discover(text, elements)
    if results is not None:
        return guide_script(results, mode), results
    if not command.isprintable() or len(command)>200:
        return default, None
    match = re.fullmatch(r"(show me|point to|where is|click|tap|select)\s+(.+)", command, re.I)
    if not match:
        return default, None
    verb, name = match[1].lower(), match[2].strip()
    acting = verb in {"click","tap","select"} and mode != "guide"
    choices = called(name, elements)
    if not choices:
        nearby = suggest(name.removesuffix("..."), elements)
        if nearby:
            return 'say "Nothing clicked. Choose a close match to see it in Guide."\ndone "Similar controls found"\n', nearby
    if len(choices)!=1:
        return 'say "I need one enabled control with that exact name."\ndone "No unique match"\n', None
    n = choices[0]["n"]
    if acting:
        return f'press #{n}\ndone "Button request finished"\n', None
    return f'point #{n} {quote(name)}\nsay {quote("Here is "+name)}\ndone "Control located"\n', None


def core_config(req):
    vendor, mode = req["vendor"], req["mode"]
    demo = vendor == "fake"
    if vendor not in CLOUD | LOCAL | CUSTOM | PLAN | {"fake","controls"} or mode not in MODES:
        raise ValueError("Choose a supported model service and mode.")
    scope = req.get("app", "")
    if vendor == "controls" and not scope:
        raise ValueError("Local commands need one app. Choose it from the list.")
    if demo and (mode != "dry-run" or scope):
        raise ValueError("The offline demo only runs a dry run on the simulated screen.")
    if not demo and req.get("approved") is not True:
        raise ValueError("Confirm the model and what is shared first.")
    if mode == "background" and not (scope or req.get("display") or req.get("whole") is True
                                     or isinstance(req.get("desk"), dict)):
        raise ValueError("Choose an app, a display or the whole desktop for Background.")
    if scope and (not re.fullmatch(r"\d+-\d+", req.get("identity", "")) or
                  not re.fullmatch(r'[^\\/:*?"<>|\x00-\x1f]{1,200}', scope)):
        raise ValueError("Select a running app again.")
    model = "demo" if demo else req["model"].strip()
    if not re.fullmatch(r"[a-zA-Z0-9_./:@+-]{1,160}", model):
        raise ValueError("Enter the model name in Settings.")
    if vendor in CLOUD and not req.get("key", "").strip():
        raise ValueError("Add your key in Settings.")
    task = req["task"]
    if not isinstance(task, str) or len(task) > MAX_TASK or "\0" in task:
        raise ValueError("Enter a shorter task.")
    if not task.strip() and not req.get("live"):
        raise ValueError("Enter a task.")
    provider = "fake:controls" if vendor == "controls" else vendor + ":" + model
    return Config(provider=provider, decider="local", grounder="", app_notes=False,
                  log_sessions=False, confirmations=True, dry_run=mode not in ACTING,
                  assistant_name="Jump Master")


def configure(req):
    """Validate the request and build the brain Config: the core checks, then the
    feature field validators, then the feature config hooks."""
    if not isinstance(req, dict):
        raise ValueError("This task could not be read. Try again.")
    registry = hooks.registry()
    registry.refuse_unknown(req)
    cfg = core_config(req)
    registry.validate_fields(req)
    for fn in registry.core:
        changed = fn(cfg, req)
        if changed is not None:
            cfg = changed
        if not isinstance(cfg, Config):
            raise ValueError("A feature returned an invalid configuration.")
    for fn in registry.config:
        before = {name: copy.deepcopy(getattr(cfg, name)) for name in GUARDED + ("dry_run",)}
        changed = fn(cfg, req)
        if changed is not None:
            cfg = changed
        if not isinstance(cfg, Config):
            raise ValueError("A feature returned an invalid configuration.")
        for name in GUARDED:
            if getattr(cfg, name) != before[name]:
                raise ValueError("A feature tried to change a protected setting: " + name)
        if before["dry_run"] and not cfg.dry_run:
            raise ValueError("A feature tried to change a protected setting: dry_run")
    return cfg


def carried_key(req, vendor):
    """The key for `vendor` this request carries, or None: the task's own key
    when the task uses that vendor, else the Live key when Live uses it."""
    if req.get("vendor") == vendor and isinstance(req.get("key"), str) and req["key"].strip():
        return req["key"].strip()
    live = req.get("live")
    if isinstance(live, dict) and LIVE_PROVIDERS.get(live.get("provider")) == vendor:
        key = req.get("live_key")
        if isinstance(key, str) and key.strip():
            return key.strip()
    return None


def check_display(value, req):
    """The request field `display` (issue 23): the one whole display the person
    chose, `{"number": n, "bounds": [x, y, w, h]}` in physical pixels, where it
    was when they chose it. The client refuses the run when display n is not
    there any more. Any mode; never with a shared app or the whole desktop,
    never in the offline demo, never for local commands (they need one app)."""
    if not isinstance(value, dict) or set(value) != {"number", "bounds"}:
        raise ValueError("Choose the display to share again.")
    number, bounds = value["number"], value["bounds"]
    if type(number) is not int or not 1 <= number <= 16:
        raise ValueError("Choose the display to share again.")
    if (not isinstance(bounds, list) or len(bounds) != 4 or not all(type(v) is int for v in bounds)
            or not all(-1_000_000 <= v <= 1_000_000 for v in bounds[:2])
            or not all(1 <= v <= 100_000 for v in bounds[2:])):
        raise ValueError("Choose the display to share again.")
    if req.get("app"):
        raise ValueError("Share one app or one display, not both.")
    if req.get("whole") is not None:
        raise ValueError("Share one display or the whole desktop, not both.")
    if req.get("vendor") == "fake":
        raise ValueError("The offline demo only runs a dry run on the simulated screen.")
