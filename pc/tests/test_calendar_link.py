"""The read of a calendar link (pc/freefall_pc/calendar_link.py), against a server of its own
on this PC, never the internet."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import http.client
import io
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from freefall_pc import calendar_link

PC = Path(__file__).resolve().parents[1]
FEED = b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"
SECRET = "user_Zq81secret"
LINK = f"https://canvas.example.edu/feeds/calendars/{SECRET}.ics?a=1"


@pytest.fixture
def site(monkeypatch):
    """`answers[path]` is (status, headers, body or a function that writes it). The connection is
    plain http to this PC; what the reader decides about addresses is tested apart from it."""
    seen, answers = [], {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            seen.append((self.path, dict(self.headers)))
            status, headers, body = answers.get(self.path.split("?")[0], (200, {}, FEED))
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            try:
                body(self.wfile) if callable(body) else self.wfile.write(body)
            except OSError:
                pass   # the reader hung up, as it should

    hosts = []

    def connect(host, port, deadline):
        hosts.append((host, port))
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=calendar_link.left(deadline))
        conn.connect()
        return conn

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        monkeypatch.setattr(calendar_link, "connect", connect)
        yield SimpleNamespace(answers=answers, seen=seen, hosts=hosts)
        server.shutdown()


def refused(link=LINK):
    with pytest.raises(calendar_link.LinkError) as why:
        calendar_link.fetch(link)
    assert SECRET not in str(why.value) and "://" not in str(why.value)
    return str(why.value)


def test_a_plain_get_with_nothing_that_says_who_asks(site):
    assert calendar_link.fetch(LINK) == FEED
    [(path, headers)] = site.seen
    assert path == f"/feeds/calendars/{SECRET}.ics?a=1" and site.hosts == [("canvas.example.edu", 443)]
    assert not {"cookie", "authorization", "referer"} & {h.lower() for h in headers}
    assert headers["User-Agent"] == "CalendarReader/1.0"


def test_a_fold_inside_a_character(site):
    whole = "SUMMARY:Übung für Größen, 東京".encode()
    for ends in (b"\r\n ", b"\n\t", b"\r "):
        for cut in range(1, len(whole)):
            site.answers[f"/{cut}"] = (200, {}, whole[:cut] + ends + whole[cut:] + b"\r\nEND:VCALENDAR\r\n")
            assert calendar_link.fetch(f"https://canvas.example.edu/{cut}") == whole + b"\r\nEND:VCALENDAR\r\n"


def test_redirects_stay_on_https_and_carry_no_cookie(site):
    first = f"/feeds/calendars/{SECRET}.ics"
    site.answers[first] = (302, {"Location": "https://files.example.edu:8443/c.ics", "Set-Cookie": "a=b"}, b"")
    assert calendar_link.fetch(LINK) == FEED
    assert site.hosts[-1] == ("files.example.edu", 8443) and "Cookie" not in site.seen[-1][1]
    for to in ("http://files.example.edu/c.ics", "file:///etc/passwd", "https://me:pw@example.com/"):
        site.answers[first] = (301, {"Location": to}, b"")
        before = len(site.seen)
        assert "was not opened" in refused()
        assert len(site.seen) == before + 1
    site.answers[first] = (301, {"Location": first}, b"")
    assert "too many times" in refused()


def test_what_a_site_can_answer(site, monkeypatch):
    path = f"/feeds/calendars/{SECRET}.ics"
    site.answers[path] = (404, {}, b"no")
    assert "Copy a new one" in refused()
    site.answers[path] = (503, {}, b"later")
    assert "right now (503)" in refused()
    site.answers[path] = (200, {"Content-Length": "9999"}, FEED)
    assert refused() == "Only part of the calendar arrived."
    monkeypatch.setattr(calendar_link, "MAX_BYTES", 100_000)
    site.answers[path] = (200, {}, b"x" * 100_001)
    assert "too large" in refused()
    # A little at a time, for ever: the whole read has one limit.
    monkeypatch.setattr(calendar_link, "MAX_SECONDS", 1)

    def drip(out):
        for _ in range(100):
            out.write(b"x")
            out.flush()
            time.sleep(0.1)

    site.answers[path] = (200, {}, drip)
    began = time.monotonic()
    assert "too long" in refused() and time.monotonic() - began < 5


@pytest.mark.parametrize("link", ["http://canvas.example.edu/a.ics", "webcal://canvas.example.edu/a.ics", "canvas.example.edu",
                                  "https://", "https://me:pw@example.com/", "https://a.example.edu:99999/",
                                  "https://a.example.edu/a b", "https://a.example.edu/\u00e9", "https://a.example.edu/" + "x" * 5000])
def test_links_that_are_never_opened(site, link):
    refused(link)
    assert not site.hosts


@pytest.mark.parametrize("address, ok", [
    ("93.184.215.14", True), ("2606:4700::1111", True), ("127.0.0.1", False), ("10.1.2.3", False), ("192.168.1.1", False),
    ("172.16.0.1", False), ("169.254.169.254", False), ("100.64.0.1", False), ("0.0.0.0", False), ("224.0.0.1", False),
    ("255.255.255.255", False), ("::1", False), ("::", False), ("fe80::1%eth0", False), ("fd00::1", False), ("ff02::1", False),
    ("::ffff:127.0.0.1", False), ("::ffff:93.184.215.14", True), ("64:ff9b::7f00:1", False), ("2002:7f00:1::", False)])
def test_public_addresses_only(address, ok):
    assert calendar_link.public(address) is ok


def test_the_checked_address_is_the_one_connected_to(monkeypatch):
    found = ["93.184.215.14"]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", (ip, 443)) for ip in found])
    went = []

    def refuse(address, *args):
        went.append(address)
        raise ConnectionRefusedError

    monkeypatch.setattr(socket, "create_connection", refuse)
    assert refused() == "The site could not be reached." and went == [("93.184.215.14", 443)]
    # One private answer among public ones refuses the name.
    found.append("127.0.0.1")
    assert "private network" in refused() and len(went) == 1
    monkeypatch.undo()
    assert "private network" in refused(f"https://127.0.0.1/{SECRET}")


def test_the_roots_are_certifis(monkeypatch):
    certifi, seen = pytest.importorskip("certifi"), []
    monkeypatch.setattr(calendar_link.ssl, "create_default_context", lambda **k: seen.append(k))
    calendar_link.tls()
    assert seen == [{"cafile": certifi.where()}]


def test_the_link_comes_in_by_stdin_and_never_goes_out():
    # .NET can put a byte order mark before the first line.
    run = subprocess.run([sys.executable, "-B", "-m", "freefall_pc.calendar_link"], input=f"\ufeffhttps://127.0.0.1/{SECRET}\n".encode(),
                         capture_output=True, cwd=PC, timeout=30)
    assert run.returncode == 0 and run.stdout.startswith(b"error The link points inside a private network") and not run.stderr
    assert run.stdout.count(b"\n") == 1 and SECRET.encode() not in run.stdout


def test_an_unexpected_failure_says_nothing_of_the_link(monkeypatch, capfdbinary):
    def boom(link):
        raise RuntimeError(link)

    monkeypatch.setattr(calendar_link, "fetch", boom)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(LINK.encode())))
    assert calendar_link.main() == 0
    out, err = capfdbinary.readouterr()
    assert out == b"error The calendar could not be read.\n" and not err


def test_only_these_files_touch_the_saved_link():
    """The link is a secret: a request to the worker, a log or another feature has no use for it.
    PrivateDraft.cs masks it in a draft, like a key; DueHome.cs has a made-up one in its self-test."""
    named = {p.name for p in (PC / "features").rglob("*.cs") if ".DueLink" in p.read_text(encoding="utf-8")}
    named |= {p.name for p in PC.glob("*.cs") if ".DueLink" in p.read_text(encoding="utf-8")}
    assert named == {"DueLink.cs", "Due.cs", "DueHome.cs", "PrivateDraft.cs"}
