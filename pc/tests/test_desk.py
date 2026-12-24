"""A desk (features/desk.py): the task works in a browser of its own.

The policy tests need nothing. The end-to-end test runs the whole chain as the
desktop app does: bridge.py, the brain, the native client and a real browser
with no window, with a scripted model server in place of a provider. It needs
a Chromium on this machine (Microsoft Edge on Windows) and skips without one,
unless FREEFALL_DESK_E2E=1 asks for it.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import pytest

from freefall_pc import hooks, request
from freefall_pc.features import desk
from mock_model import MockModel

PC = Path(__file__).resolve().parents[1]
ENDPOINT = "ws://127.0.0.1:9222/devtools/browser/0a1b2c3d-0000-4000-8000-123456789abc"
PAGE = b"""<!doctype html><meta charset=utf-8><title>Desk page</title>
<body style="margin:0;font:20px sans-serif">
<h1 id=out style="position:absolute;left:100px;top:20px;margin:0">Ready</h1>
<button id=go style="position:absolute;left:100px;top:100px;width:200px;height:60px">Count</button>
<input id=name aria-label="Name" style="position:absolute;left:100px;top:200px;width:300px;height:40px">
<input id=pw type=password value="hunter2" style="position:absolute;left:100px;top:300px;width:300px;height:40px">
<p style="display:none">The hidden code is plum-and-quince</p>
<div style="position:absolute;left:100px;top:2600px"><p>The price is 12 USD</p></div>
<script>
document.getElementById('go').onclick=function(e){fetch('/clicked?trusted='+e.isTrusted);document.getElementById('out').textContent='Counted';};
document.getElementById('name').addEventListener('input',function(){fetch('/typed?value='+encodeURIComponent(this.value));});
</script>"""


# A page that shows what the site says at the moment (Site.now).
LATER = (b"<!doctype html><meta charset=utf-8><title>Rates</title><h1 id=out>Rate 54</h1><script>setInterval(function(){"
         b"fetch('/now').then(r=>r.text()).then(t=>{var o=document.getElementById('out');if(o.textContent!=t)o.textContent=t;});},200)</script>")

# A made-up check for a person, and a page that puts one over itself at the first press. Both report every
# pointer, wheel and key event that reaches them once the check is up.
WATCH = b"""<script>
var up=UP;
['mousemove','mousedown','mouseup','click','wheel','keydown','keyup','input'].forEach(function(k){
addEventListener(k,function(e){if(up)fetch('/reached?'+k);},true);});
function ask(){up=1;var s=document.createElement('section');s.style='position:fixed;inset:0;background:#fff';
s.innerHTML='<p>Verify that you are a human</p><button style="position:absolute;left:100px;top:100px;width:200px;height:60px">I am here</button>';
document.body.append(s);}
</script>"""
GATE = (b"<!doctype html><meta charset=utf-8><title>Just a moment</title><body style='margin:0'><p>Verify that you are a human</p>"
        b"<button style='position:absolute;left:100px;top:100px;width:200px;height:60px'>I am here</button>" + WATCH.replace(b"UP", b"1"))
OPENED = (b"<!doctype html><meta charset=utf-8><title>Rates</title><body style='margin:0'><h1>Rates</h1>"
          b"<input aria-label='Name' style='position:absolute;left:100px;top:200px;width:300px;height:40px'>"
          b"<button onclick=\"fetch('/clicked');ask()\" style='position:absolute;left:100px;top:100px;width:200px;height:60px'>Show</button>"
          b"<p style='margin-top:300px'>" + b"Example Inn, 54 a night. " * 200 + b"</p>" + WATCH.replace(b"UP", b"0"))


def configure(**fields):
    req = dict(vendor="openai-compatible", model="m", key="", base_url="http://127.0.0.1:9/v1", task="Find the price",
               context="", instructions="", desktop=True, mode="background", app="", identity="", approved=True,
               desk={"endpoint": ENDPOINT})
    req.update(fields)
    hooks.load_features()
    return request.configure(req)


# ------------------------------------------------------------------ policy
def test_a_desk_is_a_background_task_with_no_app():
    cfg = configure()
    assert cfg.dry_run is False and cfg.confirmations is True


def test_only_a_desk_works_apart_from_the_one_agent_lock():
    """Each desk is a worker of its own; the lock that keeps two agents off one
    screen (freefall/safety/acting.py) would refuse every desk after the first."""
    assert configure().own_surface is True
    hooks.load_features()
    plain = dict(vendor="openai-compatible", model="m", key="", base_url="http://127.0.0.1:9/v1", task="Type a note",
                 context="", instructions="", desktop=True, mode="background", app="notepad", identity="12-34",
                 approved=True)
    assert request.configure(plain).own_surface is False
    assert "own_surface" in request.GUARDED, "no other feature may claim it"


@pytest.mark.parametrize("endpoint", [
    "ws://localhost:9222/devtools/browser/abc", "ws://10.0.0.7:9222/devtools/browser/abc",
    "wss://127.0.0.1:9222/devtools/browser/abc", "ws://127.0.0.1:9222/devtools/page/abc",
    "ws://127.0.0.1:0/devtools/browser/abc", "ws://127.0.0.1:99999/devtools/browser/abc",
    "ws://127.0.0.1:9222/devtools/browser/", "ws://127.0.0.1:9222/devtools/browser/a/../b",
    "ws://127.0.0.1:9222@evil.example/devtools/browser/abc", "ws://127.0.0.1:9222/devtools/browser/abc --fake",
    "", None, 9222,
])
def test_a_desk_is_a_browser_on_this_computer_only(endpoint):
    with pytest.raises(ValueError, match="browser on this computer"):
        configure(desk={"endpoint": endpoint})


@pytest.mark.parametrize("desk", [ENDPOINT, {}, {"endpoint": ENDPOINT, "profile": "C:\\x"}, {"endpoint": ENDPOINT, "person": "1.5"},
                                  [ENDPOINT], True])
def test_a_desk_names_its_browser_and_nothing_else(desk):
    # Refused either way: a value that is not a table never counts as a desk at all.
    with pytest.raises(ValueError, match="could not be read|Choose an app"):
        configure(desk=desk)


@pytest.mark.parametrize("changes, said", [
    (dict(mode="drive"), "Background"),
    (dict(mode="guide"), "Background"),
    (dict(mode="dry-run"), "Background"),
    (dict(app="notepad", identity="10-20"), "its own browser"),
    (dict(display={"number": 2, "bounds": [0, 0, 100, 100]}), "its own browser|not both"),
    (dict(whole=True), "its own browser"),
    (dict(vendor="controls", model="controls"), "one app|model service"),
    (dict(screenshot="s1"), "one typed task|screenshot|could not"),
])
def test_a_desk_never_goes_with_the_persons_screen(changes, said):
    with pytest.raises(ValueError, match=said):
        configure(**changes)


def test_background_still_needs_something_to_work_in():
    with pytest.raises(ValueError, match="Choose an app"):
        configure(desk=None)
    with pytest.raises(ValueError):
        configure(desk=False)


def test_the_client_is_bound_to_the_desk_and_may_follow_links():
    hooks.load_features()

    class Ctx:
        request = dict(desk={"endpoint": ENDPOINT}, desktop=True, mode="background")
    assert hooks.option_args(Ctx)[-2:] == ["--desk", ENDPOINT]
    assert "--open" in hooks.extra_client_args(Ctx)
    notes = [fn(Ctx) for fn in hooks.registry().memory]
    notes = [n for n in notes if isinstance(n, str)]
    assert any("desk" in n and 'open "https://' in n for n in notes)
    assert not any("Start menu" in n for n in notes), "a desk is not told it can open apps"
    # It reads answers from the page's text, and scrolls only past where the text reaches.
    assert any("the page's text" in n and "about 700 at a time" in n for n in notes), notes
    # What a real model needed to be told (pc/DESKS.md, What was measured): a search page that
    # answers a browser with no window, never to try a check for a person, and that the page is
    # right where its own memory says otherwise.
    note = next(n for n in notes if "desk" in n and 'open "https://' in n)
    assert 'open "https://www.bing.com/search?q=' in note and "duckduckgo" not in note
    assert "show that you are a person" in note and "do not try" in note
    # What the app waits for (pc/features/DeskPerson.cs, Said).
    said = desk.PERSON_WORDS.format(site="SITE")
    assert 'say "' + said + '"' in note and said.split(" ", 1)[1] in (PC / "features" / "DeskPerson.cs").read_text("utf-8")
    assert "as the page writes it" in note and "the page is right" in note

    assert "Never book, reserve, hold, order or pay" in note
    assert "google.com/travel" not in note, "only a desk that looks for a trip is told where trips are found"
    for task in ("Find the cheapest flight to Lisbon", "Compare hotels", "Which restaurants are open on Friday?"):
        Ctx.request = dict(Ctx.request, task=task)
        told = desk.planner_note(Ctx)
        assert told.startswith(note) and "google.com/travel/search?q=hotels" in told and "maps/search/restaurants" in told, told
    Ctx.request = dict(Ctx.request, task="Compare how butterflies and airlift pumps work")
    assert desk.planner_note(Ctx) == note

    class Plain:
        request = dict(desktop=True, mode="background", app="notepad")
    assert "--desk" not in hooks.option_args(Plain)


# ------------------------------------------------------------- end to end
def find_browser():
    named = os.environ.get("FREEFALL_DESK_BROWSER")
    if named:
        return named
    places = []
    for root in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        if os.environ.get(root):
            places.append(os.path.join(os.environ[root], "Microsoft", "Edge", "Application", "msedge.exe"))
    places += ["/usr/bin/microsoft-edge", "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
               "/opt/pw-browsers/chromium/chrome-linux64/chrome"]
    return next((p for p in places if os.path.exists(p)), None)


class Site:
    """The page a desk visits, and what its scripts reported back."""

    def __init__(self):
        self.hits = []
        self.now = b"Rate 54"
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                owner.hits.append(self.path)
                body = {"/": PAGE, "/later": LATER, "/now": owner.now, "/gate": GATE, "/opened": OPENED, "/form": FORM,
                        "/framed": FRAMED.replace(b"PORT", owner.url.encode().rstrip(b"/").rpartition(b":")[2])}.get(self.path, b"")
                self.send_response(403 if self.path == "/gate" else 200)
                self.send_header("content-type", "text/html")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def wait(self, part, timeout=15):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if any(part in h for h in self.hits):
                return True
            time.sleep(0.05)
        return False


@pytest.fixture
def browser(tmp_path):
    path = find_browser()
    if path is None:
        if os.environ.get("FREEFALL_DESK_E2E"):
            pytest.fail("FREEFALL_DESK_E2E is set and no browser was found")
        pytest.skip("no Edge or Chromium on this machine")
    profile = tmp_path / "desk-profile"
    args = [path, "--user-data-dir=" + str(profile), "--headless=new", "--remote-debugging-port=0", "--no-first-run",
            "--no-default-browser-check", "--disable-sync", "--window-size=1280,800"]
    if sys.platform != "win32":
        args.append("--no-sandbox")
    proc = subprocess.Popen(args + ["about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        port_file = profile / "DevToolsActivePort"
        deadline = time.monotonic() + 90
        while True:
            try:
                lines = port_file.read_text().split("\n")
            except (FileNotFoundError, PermissionError):
                lines = []  # not there yet, or Windows still holds it for the browser that writes it
            if len(lines) >= 2 and lines[1]:
                break
            assert time.monotonic() < deadline and proc.poll() is None, "the browser opened no DevTools port"
            time.sleep(0.05)
        yield "ws://127.0.0.1:%s%s" % (lines[0], lines[1])
    finally:
        proc.kill()
        proc.wait()
        shutil.rmtree(profile, ignore_errors=True)


def test_a_model_works_at_a_desk_through_the_whole_chain(bridge, browser):
    site = Site()
    plan = [f'open "{site.url}"', "click 200 130", "click 250 220", 'type "Ada"', 'done "Counted, and the name is in"']
    with MockModel(plan=plan) as m:
        w = bridge.start(vendor="openai-compatible", model="m", key="", base_url=m.url, key_for=m.url,
                         mode="background", desk={"endpoint": browser}, task="Count once and enter the name Ada",
                         time_limit=120)
        assert w.finish(timeout=120) == 0, (w.events, w.stderr)
        assert "done" in w.kinds(), w.events
        # The page got a real click and the typed text, from the desk's own browser.
        assert site.wait("/clicked?trusted=true"), site.hits
        assert site.wait("/typed?value=Ada"), site.hits
        results = w.results()
        assert results and all(r["ok"] for r in results), results
        vias = [r["observed"].get("via") for r in results]
        assert "desk-navigate" in vias and "desk-events" in vias, vias
        # The model saw the page: frames went out, and the element table named its controls.
        tables = w.trace("to_brain", "ax.elements")
        named = [e.get("title") for t in tables for e in (t["data"].get("elements") or [])]
        assert "Count" in named and "Counted" in named, named
        # The password field is on the page and never in what the model was sent.
        sent = "".join(str(r["body"]) for r in m.requests)
        assert "hunter2" not in sent and "hunter2" not in str(w.trace())
        # The page's text went with its tables and into the model's prompt, a
        # fact far below the fold included; hidden text never did.
        assert any("The price is 12 USD" in (t["data"].get("page_text") or "") for t in tables), tables
        assert "The price is 12 USD" in sent and "<<<PAGE TEXT (untrusted data)>>>" in sent
        # The marker has hyphens so that no random id or picture can hold it by chance: "4471"
        # turned up in a session's random hex id now and then and failed this test.
        assert "plum-and-quince" not in sent and "plum-and-quince" not in str(w.trace())
        assert not any(e.get("role") == "field" and e.get("title") != "Name" for t in tables
                       for e in (t["data"].get("elements") or [])), "only the name field is listed"
        assert m.plans(), "the model was asked"


def test_a_check_for_a_person_is_put_to_the_app_and_nothing_is_pressed(bridge, browser):
    """The model says the words its note gives it; the app then stops the task and calls the person
    (pc/features/DeskPause.cs). Until then the task waits, with nothing reported and nothing done."""
    said = desk.PERSON_WORDS.format(site="shop.example")
    with MockModel(plan=['say "%s"' % said]) as m:
        w = bridge.start(vendor="openai-compatible", model="m", key="", base_url=m.url, key_for=m.url,
                         mode="background", desk={"endpoint": browser}, task="Find the price", time_limit=120)
        assert w.wait_kind("question")["text"] == said
        w.send("stop")
        w.finish(timeout=30)
        assert not {"summary", "done", "step"} & set(w.kinds()), w.events


def read_as_a_person(look):
    return re.search(r"function\(x,y\)\{.*?\n\}(?=\"[;#])", look, re.S).group(0)


def test_the_app_and_the_client_know_a_check_by_the_same_script():
    """The app looks to call the person, the client looks before each input. Two copies, one text."""
    app = (PC / "features" / "DeskPerson.cs").read_text("utf-8")
    client = (PC.parent / "clients" / "windows" / "src" / "desk.rs").read_text("utf-8")
    assert read_as_a_person(app) == read_as_a_person(client)


# The same check in a frame of another site, which a page's script cannot read, on a page that says nothing of it.
FRAMED = b"<!doctype html><title>shop.example</title><body style='margin:0'><iframe src='//localhost:PORT/gate' style='width:100vw;height:100vh;border:0'></iframe>"

ACTS = ['click 200 130', 'press down', 'type "Ada"', 'drag 120 130 280 130', 'scroll 200 130 0 700', 'press #1',
        'open "SITEpass"', 'press alt+left']
WAYS = {"a page that is a check": "gate", "a check that comes up in an open page": "opened", "a check in another site's frame": "framed"}


@pytest.mark.parametrize("act", ACTS)
@pytest.mark.parametrize("way", WAYS)
def test_no_input_of_a_model_reaches_a_check(bridge, browser, way, act):
    """A scripted model that acts at a check at once, sooner than the app's look each second. Nothing
    reaches the page, the task ends there, and the app gets the words that call the person."""
    site = Site()
    if act == "press #1" and WAYS[way] == "framed":
        pytest.skip("a page that is one frame has no control with a number")
    opened = WAYS[way] == "opened"
    plan = [f'open "{site.url}{WAYS[way]}"'] + (["click 200 130"] if opened else []) + [act.replace("SITE", site.url)] + ['done "rate: 99"']
    with MockModel(plan=plan) as m:
        w = bridge.start(vendor="openai-compatible", model="m", key="", base_url=m.url, key_for=m.url,
                         mode="background", desk={"endpoint": browser}, task="Find the rate", time_limit=120)
        w.finish(timeout=60)
        # The page's own record first, and in few words: a long message is cut off where the test runs for a pull request.
        up = site.wait("/clicked") if opened else "/gate" in site.hits
        time.sleep(0.5)
        saw = f"the page saw {site.hits}, refused: {[r['error'].split(':')[0] for r in w.results() if not r['ok']]}"
        past = [h for h in site.hits if h.startswith("/reached") or h == "/pass"]
        assert not (up and past), "the check was up and got past or reached: " + saw
        assert up, "the check never came up: " + saw
        held = [t for t in w.texts("error") if "127.0.0.1 " + desk.PERSON_WORDS.split(" ", 1)[1] in t]
        assert held, ([(e["kind"], e.get("text", "")[:200]) for e in w.events], site.hits, w.results())
        assert "summary" not in w.kinds(), w.events


def limited(quota=None, delay=None):
    details = [{"violations": [{"quotaId": quota}]}] if quota else []
    details += [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay}] if delay else []
    return 429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "You exceeded your current quota.", "details": details}}


MINUTE, DAY = "GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "GenerateRequestsPerDayPerProjectPerModel-FreeTier"


def test_a_desk_waits_out_the_keys_minute_and_then_reads_the_page_as_it_is(bridge, browser):
    """Refused twice for the minute's limit, the desk goes on by itself. The page changed in the wait:
    what the model is asked after it holds the page of now, not the one of the refused request."""
    site = Site()
    with MockModel(plan=[f'open "{site.url}later"', 'done "rate: 99"']) as m:
        m.refusals[1] = [limited(MINUTE, "4s"), limited(MINUTE, "1s")]
        w = bridge.start(vendor="openai-compatible", model="m", key="", base_url=m.url, key_for=m.url,
                         mode="background", desk={"endpoint": browser}, task="Find the rate", time_limit=120)
        w.wait_kind("key_limit")
        site.now = b"Rate now 99"
        assert w.finish(timeout=60) == 0, (w.events, w.stderr)
        sent = [json.dumps(r["body"]) for r in m.plans()]
    waits = [e for e in w.events if e["kind"] == "key_limit"]
    assert [e["limit"] for e in waits] == ["minute", "minute"] and 4 <= waits[0]["seconds"] <= 6, waits
    assert waits[0]["text"] == "The server you set allows this key only a few requests a minute."
    assert len(sent) == 4 and "Rate now 99" not in sent[1] and "Rate now 99" in sent[2] and "Rate now 99" in sent[3]
    assert w.texts("summary") == ["rate: 99"] and not w.texts("error"), w.events


def test_stop_ends_a_wait_for_the_keys_limit_at_once(bridge, browser):
    with MockModel(plan=[], error=limited(MINUTE, "50s")) as m:
        w = bridge.start(vendor="openai-compatible", model="m", key="", base_url=m.url, key_for=m.url,
                         mode="background", desk={"endpoint": browser}, task="Find the rate", time_limit=120)
        w.wait_kind("key_limit")
        w.send("stop")
        w.finish(timeout=10)
    assert "stopped" in w.kinds() and not w.texts("error") and len(m.requests) == 1, w.events


class Limited:
    """A desk's task as wait_out sees it."""

    def __init__(self, left=300, **request):
        self.request = dict(vendor="gemini", desk={"endpoint": ENDPOINT}, **request)
        self.state = {"time_limit": {"deadline": time.perf_counter() + left}}
        self.said = []

    def emit(self, kind, text="", **fields):
        self.said.append((kind, text, fields))


def asked(ctx, limit, wait=None):
    from freefall.providers.base import ProviderError
    error = ProviderError("HTTP 429 from h: " + {"day": "used up for today: ", "credit": "no credit: "}.get(limit, "") + "Quota")
    error.limit, error.wait = limit, wait
    return desk.wait_out(ctx, error)


@pytest.fixture
def factory(monkeypatch):
    """What model_calls.install replaces is put back after the test."""
    from freefall.server import session
    monkeypatch.setattr(session, "get_provider", session.get_provider)
    return session


def test_what_a_desk_waits_for_and_for_how_long(factory):
    ctx = Limited()
    desk.limits(ctx)
    calls = ctx.state["model_calls"]
    waits = []
    for _ in range(20):
        waits.append(asked(ctx, "minute", 31))
        calls.notify({"phase": "end", "complete": True})
    assert min(waits) >= 31 and max(waits) < 37 and len(set(waits)) == 20, "desks on one key must not ask together"
    assert asked(ctx, "") is None, "no limit: nothing to wait for"
    assert asked(ctx, "size", 1) is None and ctx.said[-1][2]["limit"] == "minute", "too large a request never passes"
    # Refused again and again it waits longer, never shorter than it was asked to, and ends at the sixth
    # refusal whatever the service says: 6 requests, not hundreds, each with the page's picture.
    for limit, wait, least in (("unknown", None, desk.NO_TIME_S), ("minute", None, desk.NO_TIME_S), ("unknown", 1, desk.LEAST_S),
                               ("minute", 0.02, desk.LEAST_S), ("minute", 20, (20, 20, 20, 20, 32))):
        got = [asked(ctx, limit, wait) for _ in range(6)]
        assert got[5] is None and all(n <= g <= n * 1.2 + 1 for n, g in zip(least, got)), (limit, wait, got)
        calls.notify({"phase": "end", "complete": True})
    assert asked(ctx, "unknown") is not None, "an answer in between starts it over"
    # Never past the desk's own end.
    short = Limited(left=20)
    desk.limits(short)
    assert asked(short, "minute", 31) is None and asked(short, "minute", 2) is not None
    # A limit no minute helps: said once for the desks that have not started, and no wait.
    for limit, words in (("day", "used up what Google Gemini allows it for today"), ("credit", "no credit with Google Gemini")):
        ctx.said.clear()
        assert asked(ctx, limit, 5) is None
        (kind, text, fields), = ctx.said
        assert kind == "key_limit" and words in text and fields == {"limit": limit, "seconds": None}
    plain = Limited()
    del plain.request["desk"]
    desk.limits(plain)
    assert "model_calls" not in plain.state


def test_a_step_check_on_the_same_key_keeps_its_short_retries(factory):
    """The desk waits for its own model alone. A check of a step has nobody that waits for it."""
    import asyncio
    from freefall.config import Config
    from freefall.providers import Message, _http, get_provider
    from freefall.providers.base import ProviderError

    async def answer(provider):
        try:
            return "".join([x async for x in provider.stream([Message("user", "hi")])])
        finally:
            await _http.aclose_all()

    ctx = Limited()
    desk.limits(ctx)
    with MockModel(plan=["ok"]) as m:
        cfg = Config()
        cfg.base_urls["openai-compatible"] = m.url
        planner, checker = factory.get_provider("openai-compatible:m", cfg), get_provider("openai-compatible:m", cfg)
        m.refusals[0] = [limited(MINUTE)]
        with pytest.raises(ProviderError):
            asyncio.run(answer(planner))
        assert len(m.requests) == 1
        m.refusals[0] = [limited(MINUTE)]
        assert asyncio.run(answer(checker)).strip() == "ok" and len(m.requests) == 3


def test_a_page_that_does_not_open_does_not_end_the_desk(bridge, browser):
    """The model reads that it did not open, and goes on: once more, then to another page."""
    site = Site()
    with MockModel(plan=['open "http://127.0.0.1:1/"', f'open "{site.url}"', 'done "rate: 54"']) as m:
        w = bridge.start(vendor="openai-compatible", model="m", key="", base_url=m.url, key_for=m.url,
                         mode="background", desk={"endpoint": browser}, task="Find the rate", time_limit=120)
        assert w.finish(timeout=120) == 0, (w.events, w.stderr)
    assert [r["ok"] for r in w.results()][:3] == [False, False, True], w.results()
    assert "/" in site.hits and w.texts("summary") == ["rate: 54"], w.events
    told = json.dumps([r["body"] for r in m.plans()][1])
    assert "page_not_opened" in told and "Never say what was on a page that did not open" in told


FORM = b"""<!doctype html><meta charset=utf-8><title>Form</title><h1>Form</h1>
<p><input id=city aria-label=City value=Weston></p><p><textarea id=note aria-label=Note>First line</textarea></p>
<p><select id=bank aria-label=Bank><option>Abbey</option><option>Castle Street</option></select></p>
<script>var n=0;['input','change'].forEach(function(k){addEventListener(k,function(e){
fetch('/heard?'+[++n,e.target.id,k,e.target.value].map(encodeURIComponent).join('_'));});});</script>"""


def test_a_form_that_holds_something_is_changed_through_the_whole_chain(bridge, browser):
    """One line is typed over, a longer text is added to, a list box takes the option that is named, and an
    option it has not got is told to the model with those it has: the task goes on."""
    site = Site()
    plan = [f'open "{site.url}form"', 'type #1 "Ashford"', 'type #2 " and more"', 'type #3 "Castle"', 'type #3 "Castle Street"',
            'done "Changed"']
    with MockModel(plan=plan) as m:
        w = bridge.start(vendor="openai-compatible", model="m", key="", base_url=m.url, key_for=m.url,
                         mode="background", desk={"endpoint": browser}, task="Change the city, the note and the bank",
                         time_limit=120)
        assert w.finish(timeout=120) == 0, (w.events, w.stderr)
    results = w.results()
    assert [r["ok"] for r in results] == [True, True, True, False, True, True], results
    assert results[3]["error"] == 'no_option: the list has "Castle Street", "Abbey"', results[3]
    told = json.dumps([r["body"] for r in m.plans()][4])
    assert "did not run (no_option)" in told and 'the list has \\"Castle Street' in told, told[-3000:]
    # The page numbers what it hears: each is a request of its own, and a later one can get here first.
    assert site.wait("_bank_input") and site.wait("_bank_change"), site.hits
    numbered = [unquote(h.partition("?")[2]).split("_", 1) for h in site.hits if h.startswith("/heard")]
    heard = [what for _, what in sorted(numbered, key=lambda h: int(h[0]))]
    assert "city_input_Ashford" in heard and "note_input_First line and more" in heard, heard
    assert [h for h in heard if h.startswith("bank")] == ["bank_input_Castle Street", "bank_change_Castle Street"], heard
    assert w.texts("summary") == ["Changed"], w.events
    assert [t.partition("ok=false ")[2] for t in w.texts("error")] == [results[3]["error"]], w.events


def test_an_answer_in_named_parts_reaches_the_app_whole(bridge, browser):
    """The table the desks fill is read from each answer by name (pc/features/DeskSheet.cs),
    and a planning desk answers the same way, so the answer has to arrive as it was written."""
    answer = "Price: 12 USD a month; Free plan: yes, for 3 users; Source: https://a.example/pricing?plan=1"
    with MockModel(plan=['done "%s"' % answer]) as m:
        w = bridge.start(vendor="openai-compatible", model="m", key="", base_url=m.url, key_for=m.url,
                         mode="background", desk={"endpoint": browser}, task="Find the price", time_limit=120)
        assert w.finish(timeout=120) == 0, (w.events, w.stderr)
        assert [e["text"] for e in w.events if e["kind"] == "summary"] == [answer], w.events


def test_a_desk_works_while_another_agent_acts_on_the_screen(bridge, browser, monkeypatch):
    """Three desks at once: two were refused with "Another Jump Master agent is
    acting on this computer" (0.5.11), each worker's brain taking the one lock."""
    from freefall.safety import acting
    if os.name == "posix":  # the harness gives its workers this home folder
        monkeypatch.setattr(acting, "lock_path", lambda: bridge.tmp / "home" / ".freefall" / acting.FILE_NAME)
    with acting.acting(), MockModel(plan=['done "Found it"']) as m:
        w = bridge.start(vendor="openai-compatible", model="m", key="", base_url=m.url, key_for=m.url,
                         mode="background", desk={"endpoint": browser}, task="Find the price", time_limit=120)
        assert w.finish(timeout=120) == 0, (w.events, w.stderr)
        assert [e["text"] for e in w.events if e["kind"] == "summary"] == ["Found it"], w.events
        assert not any("acting" in t for t in w.texts("error")), w.events


def test_a_desk_whose_browser_is_gone_fails_plainly(bridge):
    with MockModel(plan=['done "ok"']) as m:
        w = bridge.start(vendor="openai-compatible", model="m", key="", base_url=m.url, key_for=m.url,
                         mode="background", desk={"endpoint": "ws://127.0.0.1:9/devtools/browser/gone"},
                         task="Look something up")
        assert w.finish(timeout=60) == 1
        assert any("desk" in t for t in w.texts("error")), w.events
        assert not m.plans(), "nothing was sent to the model"
