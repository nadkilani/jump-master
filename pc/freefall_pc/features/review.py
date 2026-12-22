"""Single-use desktop review of one sensitive action (issue 1).

When the safety gate asks to confirm a step in a mode that acts (Background or
Drive, with or without Live), this worker does not pass `confirm.request` to
the native client (which declines every one). It waits for the next
accessibility table (at most 4 s with a shared app, 1 s on a display or the
whole desktop), sends the UI a `review`
event with the step, up to five visible non-secret fields by name with their
values, how many more there are, and the
screen region (none when the app is minimized, off screen or on another
display: the UI then shows the review by its own window) and the destination
when the step or a visible field names one, and waits up to 45 s for the
answer. Only the UI's own stdin pipe can answer: a control line `{"op": "review", "id": <challenge>,
"approve": true|false}`. A challenge is a fresh random token, used once;
unknown, repeated and late answers are ignored, and no answer is a decline.
`dismiss` tells the UI to close the window.

An approved step is bound to the screen it was reviewed on: its command must
come back alone, with the same id, and is sent to the client with
`reviewed_seq`. The client re-reads that screen before acting and refuses
the step (`stale_target`) if the layout, a form value or the process changed.
Anything else stops the task: the step is never sent unbound.

On a display or the whole desktop (no shared app) the client has no app to
re-read, so it cannot recheck a reviewed screen (it refuses `reviewed_seq`
without an app). There the review is asked with what is known: the step, and
the visible fields only when a fresh table arrived in time. An approved step
still has to come back alone with the same id, and goes out without
`reviewed_seq`.
"""
import asyncio
import re
import secrets

from freefall_pc import events, hooks

ANSWER_S = 45   # the UI says "declined in 45 seconds" (pc/Session.cs ReviewSeconds)
FRESH_S = 4     # wait for a table of the screen as it is now
FRESH_WHOLE_S = 1  # the same on a display or the whole desktop, where a table may never come

# Open challenges of this worker: token -> future. One task per worker.
_pending = {}

# A field whose name says where the step goes: a recipient, an address or a path.
DESTINATION = re.compile(r"^\s*(to|recipients?|send to|cc|bcc|address|e-?mail( address)?|phone( number)?|number|"
                         r"url|web address|link|file ?name|save as|path|folder|location|destination)\b", re.I)
# A field whose name says its value is secret: never shown, even when the app does not mark it secure.
SECRET = re.compile(r"pass(word|code|phrase)?|\bpin\b|secret|token|\bkey\b|cvv|cvc|security code|card number|one-time", re.I)


def reply(packet):
    """An answer from the UI. Anything but a known, open challenge is ignored."""
    if not isinstance(packet, dict) or not isinstance(packet.get("id"), str):
        return
    future = _pending.pop(packet["id"], None)
    if future and not future.done():
        future.set_result(packet.get("approve") is True)


@hooks.on_op("review")
def answer(ctx, msg):
    reply(msg)


@hooks.on_start
def start(ctx):
    ctx.on_stop(decline_all)


def decline_all():
    """Stop: every open challenge is answered no at once, not after its expiry."""
    for token in list(_pending):
        future = _pending.pop(token, None)
        if future and not future.done():
            future.set_result(False)


async def ask(ctx, summary, region, where=None):
    token = secrets.token_hex(24)
    future = _pending[token] = asyncio.get_running_loop().create_future()
    ctx.emit("review", summary, id=token, region=region, destination=where)
    try:
        return await asyncio.wait_for(future, ANSWER_S)
    except asyncio.TimeoutError:
        return False
    finally:
        _pending.pop(token, None)
        ctx.emit("dismiss", id=token)


def _state(ctx):
    return ctx.state.setdefault("review", {"latest": None, "elements": [], "reviewed": {},
                                           "fresh": asyncio.Event()})


def _name(el):
    return " ".join(str(el.get(k) or "") for k in ("label", "title", "placeholder")).strip()


def _shown(el):
    """A field whose value the review may show: not secure, not named like a secret."""
    return (el.get("role") == "field" and el.get("value") and not el.get("secure")
            and not SECRET.search(_name(el)))


MOST_FIELDS = 5   # the fields a review shows; the rest are counted
NAME_CHARS = 60
VALUE_CHARS = 140


def _short(text, most):
    """One line, so what an app puts in a field cannot look like another field; a cut is said."""
    text = " ".join(str(text).split())
    return text if len(text) <= most else text[:most].rstrip() + " (cut)"


def visible_fields(elements):
    """The fields the review shows, one per line as "Name: value". Those past MOST_FIELDS are counted in the
    heading, which stays when a desk cuts a long text (pc/features/Desks.cs). Secret fields are not here at all."""
    shown = [el for el in elements if _shown(el)]
    if not shown:
        return ""
    more = len(shown) - MOST_FIELDS
    lines = ["Visible fields" + (f" (the first {MOST_FIELDS}, and {more} more)" if more > 0 else "")]
    for el in shown[:MOST_FIELDS]:
        lines.append(_short(_name(el) or "Field with no name", NAME_CHARS) + ": " + _short(el["value"], VALUE_CHARS))
    return "\n".join(lines)


def destination(elements, summary=""):
    """Where the step goes, when the step or a visible field names it ("To · bob@example.com"), else None."""
    opened = re.match(r'open "([^"]{1,200})"', summary)
    if opened:
        return "Opens · " + opened[1]
    for el in elements:
        name = _name(el)
        if _shown(el) and DESTINATION.match(name):
            return (name[:40] + " · " + str(el["value"])[:140]).strip()
    return None


def _region(frame):
    """The app's screen region for placing the review beside it, or None (then the UI
    shows the review by Jump Master's own window): only frames of display 1 are in
    desktop pixels."""
    if not isinstance(frame, dict) or frame.get("display", 1) != 1:
        return None
    region = frame.get("region")
    if isinstance(region, list) and len(region) == 4 and all(isinstance(v, (int, float)) for v in region):
        return region
    return None


# Modes where a step acts on the desktop (request.ACTING), so a confirmation
# needs the person's answer. Dry run and Guide never ask.
ACTING = ("background", "drive")


def _enabled(ctx):
    """The desktop app in a mode that acts (Background or Drive, Live or not):
    the person answers in the app's review window. Anywhere else the client
    declines the confirmation."""
    return ctx.request.get("desktop") is True and ctx.request.get("mode") in ACTING


def _bound(ctx):
    """Whether the client can recheck a reviewed screen: only with a shared app,
    or a desk (the session is bound to its browser the same way)."""
    return bool(ctx.request.get("app")) or isinstance(ctx.request.get("desk"), dict)


@hooks.on_client_message("ax.elements")
def observe(ctx, event):
    s = _state(ctx)
    data = event["data"]
    s["latest"] = data.get("frame_seq")
    if "elements" in data and data["elements"] is not None:
        s["elements"] = data["elements"]
    s["fresh"].set()


@hooks.on_brain_message("confirm.request")
async def review(ctx, event):
    if not _enabled(ctx):
        return None  # the client declines it
    try:
        data = event["data"]
        key = data["confirm_id"]
        hub = ctx.hub
        session = next((s for s in (hub.sessions if hub else ()) if s.owner and key in s.pending), None)
        if session is None:
            events.log("review: no authenticated session for a confirmation; stopping")
            ctx.stop()
            return hooks.DROP
        s = _state(ctx)
        bound = _bound(ctx)
        approved = unreadable = False
        try:
            s["fresh"].clear()
            frames = ctx.activity.frames if ctx.activity is not None else {}
            try:
                await asyncio.wait_for(s["fresh"].wait(), FRESH_S if bound else FRESH_WHOLE_S)
                seq, elements = s["latest"], s["elements"]
            except asyncio.TimeoutError:
                if bound:
                    raise
                # No app to re-read: ask with what is known, never with an
                # older table's field values (they may show another screen).
                seq, elements = None, []
            # No region (minimized, off screen, another display, or no app to
            # sit beside): the UI shows the review by its own window instead.
            # Same token and expiry.
            region = _region(frames.get(seq)) if bound else None
            summary = data["summary"]
            fields = visible_fields(elements)
            if fields:
                summary += "\n\n" + fields
            if len(summary) <= 4000 and data.get("cmd_id"):
                approved = await ask(ctx, summary, region, destination(elements, data["summary"]))
                if approved:
                    # None: comes back alone with this id, sent without reviewed_seq.
                    s["reviewed"][data["cmd_id"]] = seq if bound else None
        except asyncio.TimeoutError:
            unreadable = True
        session.resolve(key, approved)
        # A Live session goes on after a step is declined: the app shows a
        # "Not done" row (kind `declined`, as features/live.py does) and the
        # model is told. A task shows it as its error.
        live = isinstance(ctx.request.get("live"), dict)
        step = " ".join(str(data.get("summary") or "A step").split())[:120]
        if unreadable:
            if live:
                ctx.emit("declined", step + " (Jump Master could not read the app to show it for review)")
            else:
                ctx.emit("error", "Jump Master could not read the app to show this step for review, so the step was declined.")
        elif not approved:
            if live:
                ctx.emit("declined", step + " (declined, or the review ran out of time)")
            else:
                ctx.emit("error", "Review cancelled or expired. The action was declined.")
        return hooks.DROP
    except Exception as exc:  # noqa: BLE001 - a safety hook never passes the request on by failing
        events.log("review failed: " + repr(exc)[:300])
        ctx.stop()
        return hooks.DROP


@hooks.on_brain_message("computer.commands")
def bind(ctx, event):
    """The approved step goes out alone, bound to the screen it was reviewed on."""
    reviewed = _state(ctx)["reviewed"]
    if not reviewed:
        return None
    cmds = event["data"].get("cmds") or []
    if len(cmds) != 1 or cmds[0].get("cmd_id") not in reviewed:
        events.log("review: the reviewed command changed; stopping")
        reviewed.clear()
        ctx.stop()
        return hooks.DROP
    seq = reviewed.pop(cmds[0]["cmd_id"])
    if seq is not None:
        cmds[0]["reviewed_seq"] = seq
    return event
