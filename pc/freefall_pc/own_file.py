"""One file the person chose and one question about it, in a worker of its own (features/view_slides.py, features/
view_dates.py): no app is shared, and it stops before the client starts. The app's side is pc/features/OwnWorker.cs.

Of a PDF or a picture the model gets the first pages as pictures (features/view_files.py), of a Word file the words
(word_text.py), without keys and passwords that are recognised.
"""
import asyncio
import os
import time
from io import BytesIO

from freefall_pc import model_calls, word_text

PAGES, WORDS = 20, 60_000
READING_S, ANSWER_S = 90.0, 180.0

NO_WORDS = "That Word file has no words to use. If it is a scan, save it as a PDF."
NOT_READ = "That Word file could not be read. If it is open in Word, close it there, then ask again. A file with a password cannot be read."
NOT_OPENED = "That file could not be opened. Choose another PDF or picture."
SLOW = "Reading the file took too long. Choose a smaller one, or save the pages you need as a new PDF."


class Problem(Exception):
    """What went wrong, in words for the person."""


def kinds():
    from freefall_pc.features import view_files

    return tuple(k for k in view_files.KINDS if not k.startswith(".tif"))   # of a scan in one .tif only the first page shows


def good_path(path):
    return isinstance(path, str) and os.path.isabs(path) and "\0" not in path and path.lower().endswith(kinds())


def alone(req):
    """Whether the request shares no app and has a model."""
    return not (req.get("vendor") in ("fake", "controls") or req.get("app") or req.get("identity") or req.get("live"))


async def read(path, env):
    """(the words of a Word file or None, pictures of the first pages, whether there is more)."""
    if not path.lower().endswith(".docx"):
        return None, *await _pages(path, env)
    try:
        text, more = await asyncio.wait_for(asyncio.to_thread(word_text.to_send, path, WORDS), READING_S)
    except (ValueError, asyncio.TimeoutError):
        raise Problem(NOT_READ) from None
    if not text.strip():
        raise Problem(NO_WORDS)
    return text, [], more


async def _pages(path, env):
    from PIL import Image

    from freefall.types import Frame
    from freefall_pc.features import view_files

    out, began = [], time.perf_counter()
    for n in range(1, PAGES + 2):
        try:
            jpeg = await asyncio.wait_for(view_files.picture(path, env, n), READING_S - (time.perf_counter() - began))
        except asyncio.TimeoutError:
            if n > PAGES:
                return out, True
            raise Problem(SLOW) from None
        if jpeg == b"":
            break
        if n > PAGES:   # only asked to learn that there is one
            return out, True
        try:
            with Image.open(BytesIO(jpeg or b"")) as page:
                out.append(Frame(jpeg=jpeg, width=page.width, height=page.height, t=0.0))
        except (OSError, ValueError):
            raise Problem(NOT_OPENED if n == 1 else f"Page {n} of that file could not be read. Save the other pages as a new PDF, then ask again.") from None
    if not out:
        raise Problem(NOT_OPENED)
    return out, False


async def answer(model, system, asked, images, most, seconds=ANSWER_S, partly=False):
    """The reply to the one question, and whether it was cut off. `partly`: what came before the time was up is a reply."""
    from freefall.providers.cutoff import ReplyCutOff
    from freefall.types import Message

    parts = []

    async def stream():
        try:
            async for delta in model.stream([Message("system", system), Message("user", asked)], images=images, max_tokens=most):
                parts.append(str(delta))
        except ReplyCutOff:
            return True
        return False

    try:
        cut = await asyncio.wait_for(stream(), seconds)
    except asyncio.TimeoutError:
        if not (partly and parts):
            raise asyncio.TimeoutError(seconds) from None
        cut = True
    return "".join(parts), cut


def aimed(text):
    """Whether words of the file seem to give orders to an assistant."""
    from freefall.safety.injection import looks_like_injection

    return text is not None and any(looks_like_injection(part) for part in text.split("\n"))


async def run(ctx, kind, work):
    """Emits `kind` with what `await work(model, env)` gives, or with `problem`, and ends the task."""
    from freefall.config import DEFAULT_KEY_ENVS
    from freefall.redact import error_text
    from freefall.server import session as brain_session
    from freefall_pc.features import setup_check

    env = os.environ.copy()   # for the client: without the key
    vendor, key = ctx.request["vendor"], (ctx.request.get("key", "") or "").strip()
    if vendor in DEFAULT_KEY_ENVS and key:
        os.environ[DEFAULT_KEY_ENVS[vendor][0]] = key
    model_calls.install(ctx)
    service = setup_check.SERVICES.get(vendor, setup_check.OTHER_SERVICE)
    try:
        said = await work(brain_session.get_provider(ctx.config.provider, ctx.config), env)
    except Problem as exc:
        said = {"problem": str(exc)}
    except asyncio.TimeoutError as exc:
        said = {"problem": f"{service} did not answer in {int((exc.args or (ANSWER_S,))[0] / 60)} minutes. Ask again, or for less at once."}
    except model_calls.LimitReached:
        said = {"problem": "It stopped at your usage limit."}
    except Exception as exc:  # noqa: BLE001 - said in plain words, without the key
        known = setup_check.plain(setup_check.scrub_key(error_text(exc, limit=200), key), service, "ask again")
        said = {"problem": setup_check.sentence(known or f"{service} could not answer. Ask again, or choose another model in Settings.")}
    ctx.emit(kind, "", **said)
    # Stop before the native client starts: nothing on the screen is shared.
    ctx.stop()
