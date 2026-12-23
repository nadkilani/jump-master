"""Decision model, model speed and pointer grounding (#20).

Request fields, all optional:
- `decider`: who answers the bounded checks (is this step risky, is the task
  done). "local" (the offline check, the default), "structured:<vendor>:<model>"
  (a cloud model with one of your saved keys, or a model on this PC through
  Ollama or LM Studio), or "openai:gpt-6-luna" (OpenAI Decisions).
  The brain gets it as floored:<spec>: the model can make the safety gate ask
  more, never less than the offline check (src/freefall/decide/floored.py).
- `decider_key`: the key for the decision model's service, only when that
  service is not the task's own (whose key is reused). Brain only.
- `model_speed`: "default" or "fast". Fast asks the planner for low effort
  where the provider documents it for the model (Config.effort); it never
  changes how fast Jump Master clicks or types.
- `pointer_url`: a Dexter pointer server, wss://host/... or ws:// on this PC
  only. Used only with one shared app: it sees crops of that app only.

Defaults, as in the original (its config: decider OpenAI Decisions, grounder
Gemini Computer Use): with no `decider` field, a request that carries an
OpenAI key (the task's own, or Live's) gets the Decisions model for its
checks; a request that carries a Gemini key gets the Gemini grounder for
Live's `find`. Each uses that same key and that same service's host, so no
host receives anything it would not already. An explicit `decider`,
"local" included, always wins.

Every host these send to is named in the approval dialog before the task
starts (pc/features/Decisions.cs).
"""
import re
from urllib.parse import urlsplit

from freefall.config import DEFAULT_BASE_URLS, DEFAULT_KEY_ENVS, _is_loopback, split_spec

from freefall_pc import hooks
from freefall_pc.request import CLOUD, LOCAL, carried_key

MODEL = re.compile(r"[a-zA-Z0-9_./:@+-]{1,160}")
DECISIONS = "openai:gpt-6-luna"
GROUNDER = "gemini-computer-use:gemini-3.5-flash-lite"  # the original's default grounder
SPEEDS = ("default", "fast")


def parse_decider(spec):
    """("local"|"decisions"|"structured", vendor, model) or ValueError."""
    if not isinstance(spec, str) or spec.strip() != spec or not spec:
        raise ValueError("Choose a decision model in Settings.")
    if spec == "local":
        return "local", "", ""
    if spec == DECISIONS:
        return "decisions", "openai", "gpt-6-luna"
    kind, rest = split_spec(spec)
    vendor, model = split_spec(rest)
    if kind != "structured" or vendor not in CLOUD | LOCAL or not MODEL.fullmatch(model or ""):
        raise ValueError("Choose a decision model in Settings.")
    return "structured", vendor, model


def check_decider(value, req):
    kind, vendor, _ = parse_decider(value)
    key = req.get("decider_key")
    needs_key = kind != "local" and vendor in CLOUD and vendor != req.get("vendor")
    if needs_key and not (isinstance(key, str) and key.strip()):
        raise ValueError("Add a key for the decision model's service in Settings.")
    if key is not None and not needs_key:
        raise ValueError("A decision model key was sent that this task does not use.")


def check_decider_key(value, req):
    if not isinstance(value, str) or len(value) > 1024 or "decider" not in req:
        raise ValueError("A decision model key was sent that this task does not use.")


def check_speed(value, req):
    if value not in SPEEDS:
        raise ValueError("Choose the default or fast model speed.")


def check_pointer(value, req):
    if not isinstance(value, str) or not value or len(value) > 300:
        raise ValueError("Enter the pointer server address in Settings.")
    try:
        parts = urlsplit(value)
        host = parts.hostname
        _ = parts.port
    except ValueError:
        raise ValueError("Enter the pointer server address in Settings.") from None
    if parts.scheme not in ("ws", "wss") or not host or parts.username is not None or "@" in parts.netloc:
        raise ValueError("The pointer server address must start with wss:// (or ws:// on this PC).")
    if parts.query or parts.fragment:
        raise ValueError("The pointer server address cannot have a query.")
    if parts.scheme == "ws" and not _is_loopback(host):
        raise ValueError("The pointer server on another computer needs wss://, so app images are encrypted.")


hooks.request_field("decider", validate=check_decider)
hooks.request_field("decider_key", validate=check_decider_key)
hooks.request_field("model_speed", validate=check_speed)
hooks.request_field("pointer_url", validate=check_pointer)


@hooks.on_core_config
def choose_decider(cfg, req):
    spec = req.get("decider")
    if req["vendor"] in ("fake", "controls") or spec == "local":
        return None  # the offline check
    if spec is None:
        if carried_key(req, "openai") is not None:
            cfg.decider = "floored:" + DECISIONS  # the original's default, on the key the task already sends
        return None
    _, vendor, _ = parse_decider(spec)
    if vendor in LOCAL:
        # A decision model on this PC stays on this PC, whatever address the
        # task's own model uses (features/endpoints.py sets that one).
        url = req.get("base_url") if vendor == req["vendor"] and req.get("base_url") else DEFAULT_BASE_URLS[vendor]
        if not _is_loopback(urlsplit(url).hostname):
            raise ValueError("The decision model on this PC must run at a 127.0.0.1 address.")
    cfg.decider = "floored:" + spec
    return None


@hooks.on_config
def speed_and_pointer(cfg, req):
    if req.get("model_speed") == "fast":
        cfg.effort = "low"
    if req["vendor"] not in ("fake", "controls") and carried_key(req, "gemini") is not None:
        cfg.grounder = GROUNDER  # Live's `find` past the element table, on the Gemini key already sent
    url = req.get("pointer_url")
    if url and req.get("app") and req["vendor"] not in ("fake", "controls"):
        cfg.pointer = "dexter:" + url
        cfg.dexter_allow_cleartext = False
    return None


@hooks.on_start
def decider_key(ctx):
    spec = ctx.request.get("decider")
    key = ctx.request.get("decider_key")
    if not spec or not key or ctx.request["vendor"] in ("fake", "controls"):
        return
    _, vendor, _ = parse_decider(spec)
    ctx.state.setdefault("brain_keys", {})[DEFAULT_KEY_ENVS[vendor][0]] = key.strip()


def checks_elsewhere(req):
    """Whether a typed task sends text or images to a second model or a pointer server too."""
    spec = req.get("decider")
    default = spec is None and req.get("vendor") not in ("fake", "controls") and carried_key(req, "openai") is not None
    return default or spec not in (None, "local") or bool(req.get("pointer_url") and req.get("app"))


def receivers(req):
    """Hosts that receive task text or app images for this request besides the
    task's own model: the decision model and the pointer server. For tests and
    the settings page; the approval dialog says the same in words."""
    out = []
    spec = req.get("decider")
    if spec and spec != "local":
        _, vendor, _ = parse_decider(spec)
        out.append(urlsplit(DEFAULT_BASE_URLS[vendor]).hostname)
    elif spec is None and req.get("vendor") not in ("fake", "controls") and carried_key(req, "openai"):
        out.append(urlsplit(DEFAULT_BASE_URLS["openai"]).hostname)  # the default decider
    if req.get("vendor") not in ("fake", "controls") and carried_key(req, "gemini"):
        out.append(urlsplit(DEFAULT_BASE_URLS["gemini"]).hostname)  # the default grounder
    if req.get("pointer_url") and req.get("app"):
        out.append(urlsplit(req["pointer_url"]).hostname)
    return out
