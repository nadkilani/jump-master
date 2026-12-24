"""Single-use desktop review of one sensitive action (issue 1).

When the safety gate asks to confirm a step in a mode that acts (Background or
Drive, with or without Live), this worker does not pass `confirm.request` to
the native client (which declines every one). It waits for the next
accessibility table (at most 4 s with a shared app, 1 s on a display or the
whole desktop), sends the UI a `review`
event with the step, up to five visible non-secret fields by name with their
values, what of them is missing (review_text), and the
screen region (none when the app is minimized, off screen or on another
display: the UI then shows the review by its own window) and the destination
when the step or a visible field names one, and waits for the answer: 10
minutes when the client can tell that the screen is still the same one (below),
so that the person can be away for a moment, else 45 s: the whole screen, Live,
and an app that shows no controls or more than its table holds. The task's time
limit stands still meanwhile. Before it is sent, the task's own model is asked whether that screen
matches the request (match_check.py), for at most CHECK_S: a no is the event's
`mismatch` (true), for which the UI shows a line of its own first. It changes
nothing else.
Only the UI's own stdin pipe can answer: a control line `{"op": "review", "id": <challenge>,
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
import unicodedata

from freefall_pc import events, hooks, match_check
from freefall_pc.features import time_limit, usage

ANSWER_S = 600        # with a shared app; the UI says how long, from the event's `seconds`
ANSWER_UNSEEN_S = 45  # when nothing can check the screen again after the answer, and in Live, where the person is there
FRESH_S = 4     # wait for a table of the screen as it is now
CHECK_S = 2.5   # the longest a review waits to hear whether the screen matches the request
FRESH_WHOLE_S = 1  # the same on a display or the whole desktop, where a table may never come

# Open challenges of this worker: token -> future. One task per worker.
_pending = {}
_unseen = set()  # those of them whose review is not on the screen yet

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


def answer_s(req, seen=True):
    """How long a step waits. `seen`: the screen it is reviewed on gave a whole table, which the client compares with
    the one before the step runs. Without one, nothing would notice that the screen is another one by then."""
    checked = seen and (req.get("app") or isinstance(req.get("desk"), dict)) and not isinstance(req.get("live"), dict)
    return ANSWER_S if checked else ANSWER_UNSEEN_S


@hooks.on_config
def patience(cfg, req):
    cfg.confirm_wait_s = max(cfg.confirm_wait_s, answer_s(req) + 15)   # the brain waits longer than the review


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


async def ask(ctx, summary, region, where=None, wait=None, check=None):
    """`check`: a coroutine that says whether the screen may not match the request (_mismatch). It is waited for at most
    CHECK_S, and a stop ends that wait like the one for the answer."""
    token = secrets.token_hex(24)
    future = _pending[token] = asyncio.get_running_loop().create_future()
    checking = asyncio.ensure_future(check) if check is not None else None
    asked = False
    try:
        mismatch = False
        if checking is not None:
            _unseen.add(token)
            await asyncio.wait({checking, future}, timeout=CHECK_S, return_when=asyncio.FIRST_COMPLETED)
            if future.done():
                return future.result()
            if checking.done():
                mismatch = checking.result()
            else:
                events.log("match check: no answer in time")
        asked = True
        _unseen.discard(token)
        # Never longer than the usage limit in minutes lets the task run: it ends the task, waiting or not.
        wait = min(wait or ANSWER_UNSEEN_S, max(1, int(min(ANSWER_S, usage.seconds_left(ctx)))))
        ctx.emit("review", summary, id=token, region=region, destination=where, mismatch=mismatch, seconds=wait)
        with time_limit.waiting(ctx):
            return await asyncio.wait_for(future, wait)
    except asyncio.TimeoutError:
        return False
    finally:
        if checking is not None:
            checking.cancel()
        _pending.pop(token, None)
        _unseen.discard(token)
        if asked:
            ctx.emit("dismiss", id=token)


async def _mismatch(ctx, session, step, data):
    """Whether the task's model says that the screen does not match the request. Never fails."""
    try:
        if data is not None:  # no private field's value, also not one the app does not mark secure
            data = dict(data, elements=[{k: v for k, v in el.items() if k != "value"} if _private(el) else el
                                        for el in data["elements"]])
        return await match_check.doubt(ctx, session, _clean(step), data)
    except Exception as exc:  # noqa: BLE001 - the review is asked as it is
        events.log("match check failed: " + type(exc).__name__)
        return False


def _state(ctx):
    return ctx.state.setdefault("review", {"latest": None, "elements": [], "data": None, "partial": False,
                                           "reviewed": {}, "approved": set(), "fresh": asyncio.Event()})


def _clean(text):
    """One line, so what an app puts in a field cannot look like another field, and without the control and
    format characters (Cc, Cf: right-to-left overrides, zero-width ones), which change what a person reads."""
    text = " ".join(str(text).split())
    return " ".join("".join(c for c in text if unicodedata.category(c) not in ("Cc", "Cf", "Cs")).split())


def _raw_name(el):
    return " ".join(str(el.get(k) or "") for k in ("label", "title", "placeholder"))


def _same(step, elements):
    """A step and what the visible fields hold, the same for the same button with the same contents: without the
    number or the place of the control, which change with every screen."""
    step = re.sub(r"^(\w+) (?:#\d+|\d+ \d+(?: left)?)(?= \()", "", _clean(step))
    return step, tuple(sorted((_name(el), _clean(el["value"])) for el in elements if _shown(el)))


def _name(el):
    return _clean(_raw_name(el))


HOLDS = ("field", "combobox")  # what holds a value of its own: a text field, and a list with its chosen entry


def _private(el):
    """A field held back: marked secure, or named like a secret as written or as read."""
    return el.get("role") in HOLDS and bool(
        el.get("secure") or (el.get("value") and (SECRET.search(_name(el)) or SECRET.search(_raw_name(el)))))


def _shown(el):
    """A field whose value the review may show: not secure, not named like a secret."""
    return el.get("role") in HOLDS and el.get("value") and not _private(el)


MOST_FIELDS = 5   # the fields a review shows; the rest are counted
NAME_CHARS = 60
VALUE_CHARS = 140
RECIPIENT_CHARS = 36  # the least a recipient is shortened to, so that its domain still shows
DESK_CHARS = 600  # the most a desk's tile shows (pc/features/DeskBrowser.cs ReviewChars)
UNREAD = "The fields could not be read in time."
PARTIAL = "There may be more fields than Jump Master could read."
AGAIN = "You approved a step of this name with the same fields before in this task. Check that it is not done twice."
NO_RECIPIENT = "Jump Master could not read who this goes to. Check that in the app."
# A step that sends: a control named so, or the send shortcut of a mail or chat app.
SENDS = re.compile(r'\((?:button|menu ?item|link) "\W*(?:re-?)?(?:send|envoyer|enviar|senden|invia|verzenden|versturen)\b|'
                   r"\b(?:ctrl|control|cmd|command)\s?\+\s?(?:enter|return)\b|\b(?:alt|option)\s?\+\s?s\b", re.I)


def _units(text):
    """Its length as the app counts it: some characters are two."""
    return len(text.encode("utf-16-le")) // 2


def _short(text, most):
    text = _clean(text)
    return text if _units(text) <= most else \
        text.encode("utf-16-le")[:most * 2].decode("utf-16-le", "ignore").rstrip() + " (cut)"


def _middle(text, most):
    """A long step loses its middle: what it does comes first and what it does it to last."""
    if _units(text) <= most:
        return text
    raw, end = text.encode("utf-16-le"), most // 3
    return (raw[:(most - end) * 2].decode("utf-16-le", "ignore").rstrip() + " (cut) "
            + raw[-end * 2:].decode("utf-16-le", "ignore").lstrip())


# A field that says who receives: shown before the others. Then any other with an address in it.
RECIPIENT = re.compile(r"^\W*(to|cc|bcc|cci|recipients?|send to|an|à|para|destinataires?|destinatarios?|empfänger)\b", re.I)
ADDRESS = re.compile(r'(?<![^\s@,;<>()"])[^\s@,;<>()"]+@[^\s@,;<>()"]+')


def _rank(el):
    if RECIPIENT.match(unicodedata.normalize("NFC", _name(el))):
        return 0
    return 1 if ADDRESS.search(_clean(el["value"])) else 2


def _end(text, most):
    return text.encode("utf-16-le")[-most * 2:].decode("utf-16-le", "ignore")


def _address(address, most):
    """An address too long to show loses its middle: the domain says where it goes, so its end stays."""
    if _units(address) <= most:
        return address
    local, domain = address.rsplit("@", 1)
    head = most - _units(" (cut) @" + domain)
    if head < 1:
        return "(cut) " + _end(domain, most - 6)
    return local.encode("utf-16-le")[:head * 2].decode("utf-16-le", "ignore") + " (cut) @" + domain


def _read(text, recipient=False):
    """A field's value as one line, and as recipients when it is a list of them (else none)."""
    text = _clean(text)
    if "@" not in text:
        return text, []
    parts = [p.strip() for p in re.findall(r'(?:"[^"]*"|[^",;]|")+', text) if p.strip()]
    found = [ADDRESS.findall(p) for p in parts]
    # A recipient field, only addresses, or a list whose every part ends with one ("Ann" <ann@x.example>).
    listed = not re.search(r"\w", ADDRESS.sub("", text)) or len(parts) > 1 and all(
        f and p.rstrip("<>()., ").endswith(f[-1]) for f, p in zip(found, parts))
    if any(found) and (recipient or listed):
        return text, [a for f, p in zip(found, parts) for a in f or [_short(p, 30)]]
    return text, []


def _fit(value, most):
    """What _read gave, in at most `most` characters and " (cut)". Recipients stay whole and the rest are
    counted; other text is never cut inside an address."""
    text, items = value
    if _units(text) <= most:
        return text
    if items:
        best = ""
        for n in range(1, len(items) + 1):
            whole = ", ".join(items[:n])
            if _units(whole) > most + 6:
                break
            out = whole + (f" and {len(items) - n} more" if n < len(items) else " (cut)")
            if _units(out) <= most + 6:
                best = out
        if best:
            return best
        rest = f" and {len(items) - 1} more" if len(items) > 1 else ""
        first = items[0] if ADDRESS.search(items[0]) else next(i for i in items if ADDRESS.search(i))
        return _address(first, most + 6 - _units(rest)) + rest
    kept = text.encode("utf-16-le")[:most * 2].decode("utf-16-le", "ignore")
    for a in ADDRESS.finditer(text, 0, len(kept) + 1000):
        if a.start() < len(kept) < a.end():
            if not text[:a.start()].strip():
                return _address(a[0], most) + " (cut)"
            kept = text[:a.start()]
    return kept.rstrip() + " (cut)"


def tile_shows(text, where):
    """Whether these lines hold the destination whole: as a field's value, or quoted in the step.
    The app asks the same (pc/features/DeskBrowser.cs, Review) and puts it first when they do not."""
    value = where.split(" · ", 1)[-1]
    return f'"{value}"' in text or any(line.endswith(": " + value) for line in text.split("\n"))


def desk_text(step, elements, missing="", where=None):
    """The review for a desk's tile: all of it, and the destination over it when it is not in it."""
    text = review_text(step, elements, missing, DESK_CHARS)
    if where and not tile_shows(text, where):
        text = review_text(step, elements, missing, DESK_CHARS - _units(where) - 1)
    return text


def review_text(step, elements, missing="", most=None):
    """What the review shows: the step, its visible fields one per line as "Name: value", and what is
    missing: those past MOST_FIELDS (counted in the heading), private ones (counted, never named) and
    `missing`. Recipients come first. With `most`, the other values are shortened alike, then the step and the
    names, then recipients, until all of it fits; last, fewer fields are shown and more counted."""
    shown = sorted((el for el in elements if _shown(el)), key=lambda el: (_rank(el), el["role"] != "field"))
    held = sum(1 for el in elements if _private(el))
    notes = [f"{held} field{'s are' if held > 1 else ' is'} not shown because {'they look' if held > 1 else 'it looks'}"
             " private."] if held else []
    notes += [missing] if missing else []

    rows = [(_name(el) or "Field with no name", _read(el["value"], not _rank(el)), _rank(el)) for el in shown[:MOST_FIELDS]]

    def text(fields, step_most, name_most, value_most, recipient_most):
        more = len(shown) - fields
        lines = [_clean(step) if step_most is None else _middle(_clean(step), step_most)]
        if shown or notes:
            lines.append("")
        if shown:
            lines.append("Visible fields" + (f" ({fields} shown, and {more} more)" if more > 0 else ""))
        for name, value, rank in rows[:fields]:
            lines.append(_short(name, name_most) + ": " + _fit(value, recipient_most if rank < 2 else value_most))
        return "\n".join(lines + notes)

    out = text(MOST_FIELDS, None, NAME_CHARS, VALUE_CHARS, VALUE_CHARS)
    if most is None or _units(out) <= most:
        return out
    tries = [(MOST_FIELDS, step_most, name_most, value_most, VALUE_CHARS)
             for step_most, name_most, least in ((240, NAME_CHARS, 40), (120, NAME_CHARS, 40), (120, 20, 20))
             for value_most in range(VALUE_CHARS, least - 1, -5)]
    tries += [(MOST_FIELDS, 60, 20, 20, n) for n in range(VALUE_CHARS, RECIPIENT_CHARS - 1, -4)]
    tries += [(n, 60, 20, 20, RECIPIENT_CHARS) for n in range(MOST_FIELDS - 1, 0, -1)]
    for one in tries:
        out = text(*one)
        if _units(out) <= most:
            return out
    return out


def destination(elements, summary=""):
    """Where the step goes, when the step or a visible field names it ("To · bob@example.com"), else None."""
    opened = re.match(r'open "([^"]{1,200})"', _clean(summary))
    if opened:
        return "Opens · " + opened[1]
    for el in elements:
        name = _name(el)
        if el.get("role") == "field" and _shown(el) and DESTINATION.match(name):
            return (name[:40] + " · " + _fit(_read(el["value"], not _rank(el)), VALUE_CHARS)).strip()
    return None


def unread_recipient(elements, summary):
    """What the review says when a step sends and no visible field names who receives it, else "". A mail
    app can show the recipients beside the field, not in it. A copy (Cc) alone does not name them."""
    if not SENDS.search(_clean(summary)):
        return ""
    named = any(_shown(el) and _rank(el) == 0 and not re.match(r"\W*(?:b?cc|cci)\b", _name(el), re.I) for el in elements)
    return "" if named else NO_RECIPIENT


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
        s["elements"], s["data"] = data["elements"], data
        # The client lists 150 controls at most, and says when it could not read the window in front.
        s["partial"] = data.get("truncated") is True or bool(data.get("front_unread"))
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
                seq, elements, seen = s["latest"], s["elements"], s["data"]
                missing = PARTIAL if s["partial"] else ""
            except asyncio.TimeoutError:
                if bound:
                    raise
                # No app to re-read: ask with what is known, never with an
                # older table's field values (they may show another screen).
                seq, elements, seen, missing = None, [], None, UNREAD
            # No region (minimized, off screen, another display, or no app to
            # sit beside): the UI shows the review by its own window instead.
            # Same token and expiry.
            region = _region(frames.get(seq)) if bound else None
            if missing != UNREAD:
                missing = "\n".join(filter(None, (missing, unread_recipient(elements, data["summary"]))))
            same = _same(data["summary"], elements)
            if same in s["approved"] and missing != UNREAD:
                missing = "\n".join(filter(None, (AGAIN, missing)))
            # Too long for the window is a decline, on a desk too, where less of it is shown.
            whole = review_text(data["summary"], elements, missing)
            where = destination(elements, data["summary"])
            summary = desk_text(data["summary"], elements, missing, where) \
                if isinstance(ctx.request.get("desk"), dict) else whole
            if max(len(whole), len(data["summary"])) <= 4000 and data.get("cmd_id"):
                approved = await ask(ctx, summary, region, where, answer_s(ctx.request, bool(elements) and not s["partial"]),
                                     _mismatch(ctx, session, data["summary"], seen))
                if approved:
                    s["approved"].add(same)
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
