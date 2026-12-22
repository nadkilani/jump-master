"""Read one calendar link (iCal) for the Due this week list. Not part of a task worker.

    runtime\\python.exe -I -B -m freefall_pc.calendar_link

The app (pc/features/DueLink.cs) writes the link to stdin: whoever has it can read the
calendar, so it is never an argument, and nothing here prints or keeps it. Stdout is one
line, "ok" or "error" and a sentence for the person, and after "ok" the feed, its lines unfolded.

One plain GET over https with no cookies, no proxy and no credentials, to public addresses
only: a name is looked up once and the connection goes to the address that was checked.
"""

from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import ssl
import sys
import time
from urllib.parse import urljoin, urlsplit

MAX_BYTES = 8_000_000
MAX_SECONDS = 30
MAX_HOPS = 5
MAX_LINK = 4096


class LinkError(Exception):
    """Words for the person. Never the link, nor a page's own text."""


def public(address: str) -> bool:
    """True for an address on the internet: not this PC, its network or a tunnel into them."""
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6:
        inner = ip.ipv4_mapped or ip.sixtofour or (ip.teredo and ip.teredo[1])
        if not inner and ip in ipaddress.ip_network("64:ff9b::/96"):
            inner = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        if inner:
            return public(str(inner))
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def lookup(host: str, port: int) -> list[str]:
    """The host's addresses. One that is not public refuses them all."""
    try:
        found = list(dict.fromkeys(a[4][0] for a in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))
    except (OSError, UnicodeError):
        raise LinkError("The site could not be found. Check the internet connection.") from None
    if not found or not all(public(a) for a in found):
        raise LinkError("The link points inside a private network, so it was not opened.")
    return found[:3]


def tls() -> ssl.SSLContext:
    """Certifi's roots, as for updates: a new Windows adds a root only once something asks for it."""
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:   # it is a pinned dependency
        return ssl.create_default_context()


def unfold(feed: bytes) -> bytes:
    """Long lines whole again. A feed is folded by bytes, so a fold can fall inside a character."""
    return re.sub(rb"(?:\r\n|\r|\n)[ \t]", b"", feed)


class Connection(http.client.HTTPSConnection):
    """HTTPS to an address that was already checked, with the host's own name in TLS."""

    def __init__(self, host: str, port: int, address: str, timeout: float) -> None:
        self.context = tls()
        super().__init__(host, port, timeout=timeout, context=self.context)
        self.address = address

    def connect(self) -> None:
        sock = socket.create_connection((self.address, self.port), self.timeout)
        self.sock = self.context.wrap_socket(sock, server_hostname=self.host)


def connect(host: str, port: int, deadline: float) -> http.client.HTTPConnection:
    problem: OSError | None = None
    for address in lookup(host, port):
        conn = Connection(host, port, address, left(deadline))
        try:
            conn.connect()
            return conn
        except OSError as exc:
            conn.close()
            problem = exc
    if isinstance(problem, ssl.SSLCertVerificationError):
        raise LinkError("The site could not prove who it is, so nothing was read.")
    raise LinkError("The site could not be reached.")


def left(deadline: float) -> float:
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise LinkError("The site took too long to answer.")
    return seconds


def answered(status: int) -> str:
    if status in (400, 401, 403, 404, 410):
        return f"The site no longer accepts the link ({status}). Copy a new one from your calendar page."
    return f"The site cannot send the calendar right now ({status})."


def fetch(link: str) -> bytes:
    deadline = time.monotonic() + MAX_SECONDS
    for _ in range(MAX_HOPS + 1):
        try:
            at = urlsplit(link)
            host, port = at.hostname or "", at.port or 443
            host = host if ":" in host else host.encode("idna").decode("ascii")
        except ValueError:   # also UnicodeError
            raise LinkError("The link is not a web address.") from None
        if at.scheme != "https" or not host or at.username is not None or at.password is not None or len(link) > MAX_LINK:
            raise LinkError("The link does not stay on a secure https address, so it was not opened.")
        target = (at.path or "/") + ("?" + at.query if at.query else "")
        if any(not "!" <= c <= "~" for c in target):
            raise LinkError("The link is not a web address.")
        conn = connect(host, port, deadline)
        try:
            sock = conn.sock   # http.client lets go of it once the answer says it is the last
            conn.request("GET", target, headers={
                "User-Agent": "CalendarReader/1.0", "Accept": "text/calendar, */*;q=0.1",
                "Accept-Encoding": "identity", "Connection": "close"})
            reply = conn.getresponse()
            if reply.status in (301, 302, 303, 307, 308):
                link = urljoin(link, reply.getheader("Location") or "")
                continue
            if reply.status != 200:
                raise LinkError(answered(reply.status))
            body = bytearray()
            while True:
                sock.settimeout(left(deadline))
                part = reply.read1(65536)
                if not part:
                    if reply.length:   # it promised more than it sent
                        raise LinkError("Only part of the calendar arrived.")
                    return unfold(bytes(body))
                body += part
                if len(body) > MAX_BYTES:
                    raise LinkError("The calendar is too large to read.")
        except TimeoutError:
            raise LinkError("The site took too long to answer.") from None
        except (OSError, http.client.HTTPException, ValueError):
            raise LinkError("The site did not answer properly.") from None
        finally:
            conn.close()
    raise LinkError("The link was sent on from site to site too many times.")


def main() -> int:
    try:
        # The app's first write can start with a byte order mark (worker.py).
        link = sys.stdin.buffer.readline(MAX_LINK * 4).decode("utf-8-sig").strip()
        out = b"ok\n" + fetch(link)
    except LinkError as exc:
        out = f"error {exc}\n".encode()
    except Exception:   # a traceback could hold the link
        out = b"error The calendar could not be read.\n"
    sys.stdout.buffer.write(out)
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
