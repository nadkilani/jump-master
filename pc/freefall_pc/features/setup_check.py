"""Setup check: "Test model connection" (Settings, pc/features/SetupCheck.cs).

The UI starts a worker with `setup_ping: true` only when the person clicks the
button. The worker then sends one short text-only message to the chosen model
(no screenshot, no task, no memory), reports `setup_ping`, and stops before the
native client starts, so nothing on screen is read or shared.

Error text is scrubbed of the key (freefall.redact plus every 8-character piece
of the key itself), because some services echo part of a rejected key.
"""
import asyncio
import os
import re
import time

from freefall_pc import hooks

PROMPT = "Reply with the single word: ok"
# Reasoning models can spend a small budget thinking and return no text
# (upstream pull request 1239): one request with room to answer.
BUDGET = 512
TIMEOUT_S = 30.0
PIECE = 8  # shortest piece of a key that is scrubbed from error text


def check_ping(value, req):
    if value is not True:
        raise ValueError("Start the model check from Settings.")
    if req.get("vendor") == "controls":
        raise ValueError("Local commands use no model, so there is nothing to test.")
    if req.get("app") or req.get("identity"):
        raise ValueError("The model check shares no app.")


hooks.request_field("setup_ping", validate=check_ping)

# The first screen's key check (pc/features/FirstKey.cs) asks the worker to keep
# trying a refused key for this many seconds: Google says a key made a moment
# ago can be refused for up to a minute before it starts working.
WAIT_MAX_S = 90
RETRY_EVERY_S = 5.0


def check_wait(value, req):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= WAIT_MAX_S:
        raise ValueError("The key check waits between 0 and 90 seconds.")
    if req.get("setup_ping") is not True:
        raise ValueError("Start the model check from Settings.")


hooks.request_field("setup_ping_wait", validate=check_wait)


def scrub_key(text, key):
    """`text` without the key or any 8-character piece of it."""
    key = (key or "").strip()
    if not text or len(key) < PIECE:
        return text
    found = [i for i in range(len(key) - PIECE + 1) if key[i:i + PIECE] in text]
    if not found:
        return text
    # Replace the longest runs first so a piece never leaves a tail behind.
    for size in range(len(key), PIECE - 1, -1):
        for i in range(len(key) - size + 1):
            part = key[i:i + size]
            if part in text:
                text = text.replace(part, "[key]")
    return text


# The network's own proxy refused, in words a service uses for a key ("407 Proxy Authentication
# Required", "403 Forbidden"): asked before those.
PROXY = re.compile(r"^proxyerror\b|\bhttp 407\b|proxy authentication")


def reason_for(exc, key):
    """Why the check failed, as one word the first screen acts on: "key" (refused,
    worth one more try for a new key), "location", "billing", "access", "model",
    "quota" (the key is real and limited), "network" or "other"."""
    from freefall.redact import error_text

    low = scrub_key(error_text(exc, limit=200), key).lower()
    name = type(exc).__name__
    if "location is not supported" in low:
        return "location"
    if "free tier is not available" in low or "set up billing" in low:
        return "billing"
    if PROXY.search(low):
        return "network"
    if re.search(r"\b401\b|unauthori[sz]ed|unauthenticated|invalid[ _-]?(api[ _-]?)?key|incorrect[ _-]?(api[ _-]?)?key|"
                 r"api[ _]key[ _]not[ _]valid|api_key_invalid|access_token_type_unsupported|authentication", low):
        return "key"
    if "only available through" in low:
        return "model"
    if re.search(r"\b403\b|forbidden|permission", low):
        return "access"
    if re.search(r"\b404\b|not[ _]found|does not exist|no such model|model_not_found|unknown model", low):
        return "model"
    if re.search(r"\b429\b|rate.?limit|quota|insufficient|resource_exhausted", low):
        return "quota"
    if name in ("ConnectError", "ConnectTimeout", "ReadTimeout", "TimeoutError", "OSError") or "connect" in low:
        return "network"
    return "other"


# Each service as it reads inside a sentence, in the app's own names (pc/App.cs, Names and ServiceWords).
SERVICES = {"openai": "OpenAI", "anthropic": "Anthropic", "gemini": "Google Gemini", "openrouter": "OpenRouter",
            "ollama": "Ollama", "lmstudio": "LM Studio", "deepseek": "DeepSeek", "vercel": "Vercel AI Gateway",
            "openai-compatible": "the server you set", "fake": "the offline demo"}
OTHER_SERVICE = "the model service"


def sentence(text):
    return text[0].upper() + text[1:]


def explain(exc, service, key):
    """One or two sentences: what went wrong and the one thing to do."""
    from freefall.redact import error_text

    detail = scrub_key(error_text(exc, limit=200), key)
    return sentence(plain(detail, service, "test again") or (
        f"{service} did not answer the check ({detail}). Check the model name and key, then test again."))


def plain(detail, service, again):
    """The plain words for a known failure, or None. `detail` is error_text's line with the key
    scrubbed; `again` ends the advice: "test again" for the check, "try again" for a task."""
    low = detail.lower()
    if PROXY.search(low):
        return ("The network's proxy did not let the request through. "
                f"Use another network or ask whoever runs this one, then {again}.")
    if re.search(r"certificate[ _]verify|\[ssl\b|\bssl:", low):
        return (f"The secure connection to {service} failed, which a company network or a wrong clock on this PC can "
                f"cause. Check the PC's date and time or use another network, then {again}.")
    if "location is not supported" in low:
        return f"{service} is not offered from this location. A VPN or a cloud address can cause this."
    if "free tier is not available" in low or "set up billing" in low:
        return f"{service} has no free use for this account. Set up billing with the service, then {again}."
    if re.search(r"\b401\b|unauthori[sz]ed|invalid[ _-]?(api[ _-]?)?key|incorrect[ _-]?(api[ _-]?)?key|"
                 r"api[ _]key[ _]not[ _]valid|api_key_invalid|authentication", low):
        return f"{service} refused the key. Paste the key again in Settings, then {again}."
    if "only available through" in low:
        return f"{service} serves this model for Live voice only. Choose another model for typed tasks in Settings."
    if re.search(r"\b403\b|forbidden|permission", low):
        return f"{service} refused this key for this model. Check the key's access, then {again}."
    if re.search(r"no endpoints found (that|matching)", low):
        return None  # OpenRouter knows the model: what it says is missing (pictures, a data policy) is the reason
    if re.search(r"\b404\b|not[ _]found|does not exist|no such model|model_not_found|unknown model", low):
        return f"{service} does not know this model name. Check the model name in Settings."
    if "larger than the key allows" in low:  # this and the next two are the brain's words (freefall/providers/_http.py)
        return (f"The request is larger than {service} allows this key. Choose another model in Settings or raise "
                f"the key's limit with the service, then {again}.")
    if "used up for today" in low:
        return (f"This key has used up what {service} allows it for today. {sentence(again)} tomorrow, "
                "or choose another model or key in Settings.")
    if re.search(r"\bhttp 402\b|: no credit\b", low):
        return f"This key has no credit with {service} for this model. Add credit or set up billing there, then {again}."
    if re.search(r"\b429\b|rate.?limit|quota|insufficient[ _](\w+[ _])?(credit|balance|funds)", low):
        return (f"{service} is limiting this key or it has no credit left. Wait a minute, then {again}. "
                "If it happens again, check the account's limit or credit.")
    if re.search(r"\bhttp 5(03|29)\b|overloaded|error: unavailable", low):
        return f"{service} is too busy to answer right now. Wait a minute, then {again}."
    if re.match(r"(connecterror|connecttimeout|readerror|readtimeout|timeouterror|writeerror|oserror)\b", low) or "connect" in low:
        return f"Could not reach {service}. Check that it is running or that this PC is online, then {again}."
    return None


# The brain's line for a planner call that failed (freefall/server/session.py, failure_message),
# which it cuts at 300 characters.
CALL_FAILED = re.compile(r"Model call failed \(([^():]*)[^()]*\)(?:: (.*))?$", re.S)
BRAIN_CUT = 300
REASON_CHARS = 160
# Words of a service that may hold a key or an address: never shown.
HOLDS_KEY = re.compile(r"://|\[redacted\]|\[key\]|\*{3}|[\w-]{24,}")


def task_problem(message, key):
    """The brain's error as the person reads it: when a model call ended the task, what went
    wrong and what to do, in the words of the check above. Any other message stays as it is."""
    found = CALL_FAILED.match(message)
    if not found:
        return message
    vendor, detail = found[1], scrub_key(found[2] or "", key)
    cut = len(message) >= BRAIN_CUT
    if vendor == "chatgpt" and detail:
        # The ChatGPT plan has no key here, and Codex's messages say what to do themselves.
        return sentence(detail.rsplit(" ", 1)[0] + "\u2026" if cut else detail)
    service = SERVICES.get(vendor, OTHER_SERVICE)
    known = plain(detail, service, "try again")
    if known:
        return sentence(known)
    status = re.match(r"(HTTP \d{3})(?: from [^\s:]+(?::\d+)?)?(?:: |$)", detail)
    said = detail[status.end():] if status else re.sub(r"^\w+(Error|Exception): ", "", detail)
    why = "" if HOLDS_KEY.search(said) else whole_sentences(said, cut)
    why = ": ".join(filter(None, (status and status[1], why)))
    return sentence(f"{service} could not answer{f' ({why})' if why else ''}. "
                    "Try again, or choose another model in Settings.")


def whole_sentences(text, cut):
    """The first sentences of `text` that fit, never part of one, without what is in brackets and
    without an advice to try again (the caller gives it). `cut`: the end of `text` is missing."""
    while re.search(r" ?\([^()]*\)", text):
        text = re.sub(r" ?\([^()]*\)", "", text)
    text, bracket, _ = text.partition(" (")  # the cut came inside a bracket: the words before it are whole
    parts = re.split(r"(?<=[.!?]) +", text.strip())
    if cut and not bracket:
        parts.pop()
    out = ""
    for part in parts:
        if len(out) + len(part) > REASON_CHARS or re.match(r"(please )?try again", part.lower()):
            break
        out = f"{out} {part}".strip()
    return out.rstrip(".")


async def ping(req, cfg):
    """(ok, text) for one short text-only request to the configured model."""
    ok, text, _reason = await ping_why(req, cfg)
    return ok, text


async def ping_why(req, cfg):
    """(ok, text, reason): `ping`, with reason_for's word when it failed and ""
    when it answered. A refused key is tried again every few seconds for
    `setup_ping_wait` seconds, because a key made a moment ago can be refused
    at first."""
    wait = float(req.get("setup_ping_wait") or 0)
    deadline = time.perf_counter() + wait
    while True:
        ok, text, reason = await _ping_once(req, cfg)
        if ok or reason != "key" or time.perf_counter() + RETRY_EVERY_S > deadline:
            return ok, text, reason
        await asyncio.sleep(RETRY_EVERY_S)


async def _ping_once(req, cfg):
    from freefall.config import DEFAULT_KEY_ENVS
    from freefall.providers import Message, get_provider

    vendor = req["vendor"]
    service = sentence(SERVICES.get(vendor, OTHER_SERVICE))
    key = req.get("key", "") or ""
    if vendor in DEFAULT_KEY_ENVS and key.strip():
        os.environ[DEFAULT_KEY_ENVS[vendor][0]] = key.strip()
    started = time.perf_counter()
    try:
        provider = get_provider(cfg.provider, cfg)

        async def answer():
            text = ""
            async for chunk in provider.stream([Message("user", PROMPT)], max_tokens=BUDGET):
                text += chunk
            return text

        text = await asyncio.wait_for(answer(), TIMEOUT_S)
    except asyncio.TimeoutError:
        return False, f"{service} did not answer within {int(TIMEOUT_S)} seconds. Check that it is running, then test again.", "network"
    except Exception as exc:  # noqa: BLE001 - every failure is reported, scrubbed
        return False, explain(exc, SERVICES.get(vendor, OTHER_SERVICE), key), reason_for(exc, key)
    took = time.perf_counter() - started
    if not text.strip():
        return False, f"{service} answered with no text. Check that the model name is a chat model.", "model"
    return True, f"{service} answered in {took:.1f} s.", ""


@hooks.on_start
async def start(ctx):
    if ctx.request.get("setup_ping") is not True:
        return
    try:
        ok, text, reason = await ping_why(ctx.request, ctx.config)
    except Exception:  # noqa: BLE001 - never echo an unexpected error: it may hold the key
        ok, text, reason = False, "The model check could not run. Check the installed files.", "other"
    ctx.emit("setup_ping", scrub_key(text, ctx.request.get("key", "")), ok=ok, reason=reason)
    # Stop before the native client starts: nothing is captured or shared.
    ctx.stop()
