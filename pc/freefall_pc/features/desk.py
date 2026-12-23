"""A desk: the task works in a browser of its own, not on the person's screen.

The desktop app starts Microsoft Edge with its own profile folder and no
window, one per desk (pc/features/Desks.cs), and names it in the request:

    "desk": {"endpoint": "ws://127.0.0.1:PORT/devtools/browser/ID"}

The native client then binds the session to that browser instead of an app
(`--desk`, clients/windows/src/desk.rs): frames are the page, the element
table is the page's controls, input goes to the page over the DevTools
protocol. Nothing touches the person's pointer, keyboard or windows, so
several desks run at once, each in its own worker, while the person works.

A desk is a Background task bound to one thing, so every rule of a bound app
holds: the safety gate and the review of risky steps, password fields blacked
out and never read, the time limit and Stop. `open` lines go to links in the
desk's browser; the client refuses an app or a folder there.

The endpoint is this computer's loopback address and nothing else. It is
checked here and again in the client. A desk never goes with a shared app, a
display or the whole desktop, never with Live, local commands or the demo.

Desks share one key, and nobody's pointer is held up, so a limit for the minute
is waited out (`wait_out`). The wait uses the desk's time, which the person set
as the most it may take, and none of its turns.

worker to UI  `key_limit`  `text` why, `limit` minute, day, credit or unknown,
                           `seconds` until the desk goes on, null when it does not
"""
import random
import re
import time

from freefall_pc import hooks, model_calls
from freefall_pc.features.setup_check import OTHER_SERVICE, SERVICES, plain, sentence

ENDPOINT = re.compile(r"ws://127\.0\.0\.1:([1-9][0-9]{0,4})/devtools/browser/[A-Za-z0-9-]{1,64}")


# What the model says at a page that asks for a person. The app knows these words (pc/features/DeskPerson.cs,
# Said) and calls the person, also when its own look at the page did not know the check.
PERSON_WORDS = "{site} asks for a check that you are a person"

# What a desk that looks for a trip is told besides: addresses that open on results for someone who
# is not signed in, each tried with the page's text read as a desk reads it (pc/DESKS.md).
TRIP = re.compile(r"\b(?:flights?|fly|airports?|airlines?|hotels?|motels?|hostels?|restaurants?|diners?|places? to eat)\b", re.I)
TRIP_NOTE = (
    " Search addresses that show results without signing in, with the dates and places of your task in them: "
    "hotels https://www.google.com/travel/search?q=hotels+in+Lisbon+Jan+15+to+Jan+18+2027 (check that the page shows "
    "your dates before you take a price); restaurants https://www.google.com/maps/search/restaurants+in+Alfama+Lisbon; "
    "flights https://www.google.com/travel/flights?q=flights+from+SFO+to+JFK+on+2027-01-15 (it may fill in only the "
    "dates: then type the two airports into the form). A price belongs to the dates, the number of people and the "
    "currency the page shows with it. Give the name of each hotel, airline or restaurant you report."
)


def check_desk(value, req):
    if not isinstance(value, dict) or set(value) != {"endpoint"}:
        raise ValueError("This desk could not be read. Start it again.")
    endpoint = value["endpoint"]
    match = ENDPOINT.fullmatch(endpoint) if isinstance(endpoint, str) else None
    if match is None or int(match.group(1)) > 65535:
        raise ValueError("A desk is a browser on this computer. Start it again.")
    if req.get("mode") != "background":
        raise ValueError("A desk works in Background.")
    if req.get("app") or req.get("identity") or req.get("display") is not None or req.get("whole") is not None:
        raise ValueError("A desk works in its own browser, not in an app or on a display.")
    if req.get("vendor") in ("fake", "controls"):
        raise ValueError("A desk needs a model service.")
    if req.get("live") or req.get("screenshot"):
        raise ValueError("A desk runs one typed task.")


hooks.request_field("desk", validate=check_desk)


@hooks.on_core_config
def apart(cfg, req):
    """A desk posts nothing to the person's pointer, keyboard or windows, so it
    does not take the lock that keeps two agents off one screen. Without this
    the second desk was refused while the first one worked."""
    if isinstance(req.get("desk"), dict):
        cfg.own_surface = True


def on_desk(ctx):
    return isinstance(ctx.request.get("desk"), dict)


# Seconds to wait after each refusal in a row; after one more the desk ends, whatever the service says.
# With no time named: once for a moment's crowd, then until a minute that had just begun is over (30 and
# 35), then a whole one twice. With one: at least these, so a short time that does not help soon grows.
NO_TIME_S = (2, 30, 35, 60, 60)
LEAST_S = (2, 4, 8, 16, 32)


@hooks.on_start
def limits(ctx):
    if not on_desk(ctx):
        return
    calls = model_calls.install(ctx)
    state = ctx.state["key_limit"] = {"in_a_row": 0}

    def answered(record):
        if record.get("complete"):
            state["in_a_row"] = 0
    calls.observers.append(answered)
    calls.wait_out = lambda error: wait_out(ctx, error)


def wait_out(ctx, error):
    """Seconds until the desk asks again, or None when `error` ends it: no limit, one that no minute
    helps, one that stays, or one that outlasts the desk."""
    kind = getattr(error, "limit", "")
    if kind in ("", "size"):  # another desk's request can be small enough: it finds out by itself
        return None
    service = SERVICES.get(ctx.request.get("vendor"), OTHER_SERVICE)
    if kind in ("day", "credit"):
        ctx.emit("key_limit", sentence(plain(str(error), service, "try again")), limit=kind, seconds=None)
        return None
    state = ctx.state["key_limit"]
    n = state["in_a_row"]
    if n >= len(NO_TIME_S):
        return None
    state["in_a_row"] += 1
    wait = NO_TIME_S[n] if error.wait is None else max(error.wait, LEAST_S[n])
    # Every desk on the key was told the same moment: a random part keeps them from asking together.
    wait += random.uniform(0, 1 + wait / 8)
    ends = ctx.state.get("time_limit", {}).get("deadline")  # features/time_limit.py, the same clock
    if ends is not None and time.perf_counter() + wait >= ends:
        return None
    why = " allows this key only a few requests a minute." if kind == "minute" else " is limiting this key for now."
    ctx.emit("key_limit", sentence(service + why), limit=kind, seconds=round(wait))
    return wait


@hooks.client_options
def bind(ctx):
    return ["--desk", ctx.request["desk"]["endpoint"]] if on_desk(ctx) else []


@hooks.memory_lines
def planner_note(ctx):
    if not on_desk(ctx):
        return None
    task = ctx.request.get("task")
    trip = TRIP_NOTE if isinstance(task, str) and TRIP.search(task) else ""
    return (
        "You are working at a desk: a web browser of your own that the person is not using and is not signed in "
        "to anything. It shows one page, with no address bar, no tabs and no back button. To go to a page write "
        'open "https://..." with the full address. When you know the address of the site that holds the answer, '
        'open it. To search, open a search address such as open "https://www.bing.com/search?q=words+to+find". '
        "When a page asks you to show that you are a person (a box to tick, a puzzle, a slider, pictures to pick), "
        "do not try it and do not click, type or press anything there: the person at this computer decides about it. "
        "Write only say \"" + PERSON_WORDS.format(site="SITE") + "\" with the site's name, and stop. "
        "When a page refuses you with no such check (access denied, too many requests), look on another site and "
        "name in your answer the one that refused. press alt+left goes back. A link that opens a new tab moves you to that tab. You "
        "cannot open apps or folders, download files or sign in here. Under the list of controls you get the "
        "page's text, from the top of what the picture shows and on below it: read answers from that text and "
        "give each value as the page writes it. Where the page and what you remember differ, the page is right. "
        "Scroll (about 700 at a time; the picture is 800 high) only when what you need lies further down than "
        "the text reaches. Never book, reserve, hold, order or pay for anything: a desk only looks. "
        "Give what you found in your final answer, with the address of each page you took it "
        "from." + trip
    )
