"""Small shared HTTP helpers for adapters (httpx only, no vendor SDKs)."""

from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any, AsyncIterator

import httpx

from ..config import _is_loopback
from ..redact import redact_provider_text
from .base import ProviderError, StreamTiming

DEFAULT_TIMEOUT = httpx.Timeout(connect=10.0, read=60.0, write=30.0, pool=10.0)
# A model server on this computer (Ollama, LM Studio) can take minutes before
# its first token on a CPU-only PC, especially with a screenshot to read.
LOOPBACK_TIMEOUT = httpx.Timeout(connect=10.0, read=300.0, write=30.0, pool=10.0)
USER_AGENT = "freefall/0.1"
# A reply is complete at its last event ([DONE], message_stop), but the
# server still has to end the response, and a connection is only kept for
# the next request when its response was read to that end. The end follows
# the last event at once. A server that holds it back is waited for this
# long, once, then left alone for REPLY_END_RETRY_S.
REPLY_END_S = 0.25
REPLY_END_RETRY_S = 60.0
_no_reply_end: dict[str, float] = {}  # origin -> monotonic time until which its replies are not read to the end

# base URL -> (event loop, pooled client). An httpx.AsyncClient belongs to
# the loop that first used it (its pool holds loop-owned sockets and locks),
# so a client from a finished loop must never be handed to the next one: the
# CLI runs several asyncio.run() blocks in one process.
_clients: dict[str, tuple[asyncio.AbstractEventLoop, httpx.AsyncClient]] = {}


def _origin(url: str) -> str:
    """Keep local and remote pools separate without caching paths or query strings."""
    target = httpx.URL(url)
    return f"{target.scheme}://{target.netloc.decode('ascii')}"


def _timeout_for(base_url: str) -> httpx.Timeout:
    """A longer read for a loopback model server; remote hosts keep 60 s."""
    if base_url and _is_loopback(httpx.URL(base_url).host):
        return LOOPBACK_TIMEOUT
    return DEFAULT_TIMEOUT


_POOL_LIMITS = httpx.Limits(max_keepalive_connections=10, max_connections=20, keepalive_expiry=60.0)


def _supports_http2(base_url: str) -> bool:
    if not base_url or _is_loopback(httpx.URL(base_url).host) or not base_url.lower().startswith("https://"):
        return False
    import importlib.util

    return importlib.util.find_spec("h2") is not None


def client(base_url: str = "") -> httpx.AsyncClient:
    """One pooled client per base URL and event loop so TLS sessions are reused."""
    loop = asyncio.get_running_loop()
    entry = _clients.get(base_url)
    if entry is None or entry[0] is not loop or entry[1].is_closed:
        # Match doctor: a local model should not require NO_PROXY to be reachable.
        c = httpx.AsyncClient(
            timeout=_timeout_for(base_url),
            limits=_POOL_LIMITS,
            http2=_supports_http2(base_url),
            headers={"user-agent": USER_AGENT},
            trust_env=not _is_loopback(httpx.URL(base_url).host),
        )
        _clients[base_url] = (loop, c)
    else:
        c = entry[1]
    return c


async def aclose_all() -> None:
    """Close this loop's pooled clients. Clients from another loop cannot be
    closed safely from here; they are dropped and reclaimed by the GC."""
    loop = asyncio.get_running_loop()
    for key in [k for k, (owner, _) in _clients.items() if owner is loop]:
        await _clients.pop(key)[1].aclose()


def _error_of(text: str) -> Any:
    """The error an error body holds. ValueError when the body is not JSON."""
    data = json.loads(text)
    err = data.get("error", data) if isinstance(data, dict) else data
    if isinstance(err, list) and err and isinstance(err[0], dict):
        err = err[0].get("error", err[0])
    return err


def _safe_error_text(body: bytes, limit: int = 400) -> str:
    """Error message only, with credentials scrubbed. Drops account ids and
    other echoed fields; keeps the error code when the body has one."""
    text = body.decode("utf-8", "replace")
    try:
        err = _error_of(text)
        if isinstance(err, dict):
            text = str(err.get("message") or err.get("type") or err.get("status") or err)
            code = err.get("code") or err.get("status")
            if isinstance(code, (str, int)) and str(code) not in text:
                # After the message, not before: "invalid_api_key: Incorrect..."
                # reads to redact() as "api_key: <value>" and loses a word.
                text = f"{text} ({code})"
        else:
            text = str(err)
    except (ValueError, AttributeError):
        pass
    # Scrub before cutting, so a key is never left half-visible at the limit.
    return redact_provider_text(text)[:limit]


async def read_to_end(rest: AsyncIterator[Any], url: str | httpx.URL) -> None:
    """Call after the last event of a reply, with what is left to iterate.

    Stopping there left the response unread, so the connection was closed
    and every planner turn opened a new one: a TCP and a TLS handshake
    before each request. Reading the rest (the end of the response, nothing
    more) keeps the connection for the next turn. HTTPS only: without a TLS
    handshake a new connection costs next to nothing, so a local server is
    read exactly as before. The reply is already complete, so nothing here
    fails or holds it: see REPLY_END_S."""
    target = httpx.URL(url)
    if target.scheme != "https":
        return
    origin = _origin(str(target))
    if _no_reply_end.get(origin, 0.0) > time.monotonic():
        return
    try:
        async with asyncio.timeout(REPLY_END_S):
            async for _ in rest:
                pass
    except TimeoutError:
        _no_reply_end[origin] = time.monotonic() + REPLY_END_RETRY_S
    except Exception:
        pass  # a connection that broke after the last event is simply not reused


async def _sse_lines(resp: httpx.Response) -> AsyncIterator[str]:
    """Only CR, LF and CRLF end SSE lines. HTTPX's aiter_lines also splits Unicode text."""
    parts: list[str] = []
    trailing_cr = False
    async for chunk in resp.aiter_text():
        if not chunk:
            continue
        # Emit CR immediately, then absorb a possible LF in the next chunk.
        if trailing_cr:
            chunk = chunk.removeprefix("\n")
        trailing_cr = chunk.endswith("\r")
        start = 0
        for match in re.finditer(r"\r\n?|\n", chunk):
            parts.append(chunk[start : match.start()])
            yield "".join(parts)
            parts.clear()
            start = match.end()
        if start < len(chunk):
            parts.append(chunk[start:])
    if parts:
        yield "".join(parts)


async def _sse_data(resp: httpx.Response, timing: StreamTiming | None = None) -> AsyncIterator[str | None]:
    """Mark event boundaries with None, including a missing final blank line."""
    saw_data = False
    lines = _sse_lines(resp)
    async for line in lines:
        if not line:
            yield None
        elif line.startswith("data:"):
            data = line[5:].strip()
            if not data:
                continue
            saw_data = True
            if data == "[DONE]":
                if timing is not None:
                    timing.saw_done_marker = True
                await read_to_end(lines, resp.url)
                break
            yield data
    if not saw_data:
        kind = resp.headers.get("content-type", "").split(";")[0] or "no content type"
        raise ProviderError(f"{resp.url.host} sent no stream events (reply type {kind})")
    yield None


# A request that fails before any event arrived is sent again: a dropped
# connection (RemoteProtocolError: "Server disconnected without sending a
# response"), a refused or timed-out connect, or a busy server. A read timeout
# is not retried (the model may be slow, not gone), and nothing is retried once
# an event was yielded, so a reply is never doubled.
RETRY_DELAYS_S = (0.5, 1.5)
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
_RETRY_ERRORS = (
    httpx.RemoteProtocolError,
    httpx.ConnectError,
    httpx.ReadError,
    httpx.WriteError,
    httpx.ConnectTimeout,
    httpx.PoolTimeout,
)


# The wait a busy server asks for is honoured up to this many seconds. A longer
# wait is not slept through mid-task: the request fails at once with its error.
RETRY_AFTER_MAX_S = 10.0


def retry_after_s(value: str | None, now: float | None = None) -> float | None:
    """Seconds a Retry-After header asks for (delta-seconds or an HTTP date),
    or None when it is missing or unreadable."""
    if not value or not value.strip():
        return None
    value = value.strip()
    try:
        seconds = float(value)
    except ValueError:
        from email.utils import parsedate_to_datetime

        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError, IndexError):
            return None
        if when is None or when.tzinfo is None:
            return None
        seconds = when.timestamp() - (time.time() if now is None else now)
    if seconds != seconds or seconds in (float("inf"), float("-inf")):
        return None
    return max(0.0, seconds)


# Which limit a refusal is about, in the names services use: Google's quotaId (GenerateRequestsPerDay...),
# OpenAI's "requests per min (RPM)" and insufficient_quota, OpenRouter's free-models-per-day. Google's
# "limit: 0" is a model this key may not use without billing. OpenAI's "Request too large ... on tokens per
# min (TPM)" can never pass, however long the wait. The first that matches counts.
_LIMITS = (
    ("size", re.compile(r"request too large", re.I)),
    (
        "credit",
        re.compile(r"insufficient[ _](quota|credit|balance|funds)|credits? (is|are) depleted|limit: 0(?![\d.])", re.I),
    ),
    ("day", re.compile(r"per[ _-]?day|\([rt]pd\)|daily", re.I)),
    ("minute", re.compile(r"per[ _-]?min|\([rt]pm\)", re.I)),
)
_WAIT_WORDS = re.compile(r"(?:try again|retry) in ((?:\d+(?:\.\d+)?\s*(?:ms|[hms])[a-z]*\s*)+)", re.I)
# Said before the service's own words, which seldom name the limit. The app reads them (pc, setup_check.py).
# No wait helps against these.
_LIMIT_WORDS = {"day": "used up for today", "credit": "no credit", "size": "larger than the key allows"}


def _duration(text: str) -> float | None:
    """Seconds in "31s", "6m0s", "1.2 seconds" or "20ms"."""
    parts = re.findall(r"(\d+(?:\.\d+)?)\s*(ms|[hms])", text.lower())
    return sum(float(n) * {"h": 3600, "m": 60, "s": 1, "ms": 0.001}[unit] for n, unit in parts) if parts else None


def refusal(resp: httpx.Response, body: bytes, limit: int = 400) -> ProviderError:
    """The error for a reply of 400 or more. `wait` and `limit` come from the Retry-After header, from
    Google's `details` (RetryInfo, QuotaFailure) or from the message. Some 429s say neither."""
    text = body.decode("utf-8", "replace")
    try:
        err = _error_of(text)
    except (ValueError, AttributeError):
        err = None
    err = err if isinstance(err, dict) else {"message": text}
    details = err.get("details")
    details = [d for d in details if isinstance(d, dict)] if isinstance(details, list) else []
    message = str(err.get("message") or "")[:2000]
    wait = retry_after_s(resp.headers.get("retry-after"))
    if wait is None:
        wait = next((_duration(d["retryDelay"]) for d in details if isinstance(d.get("retryDelay"), str)), None)
    if wait is None and (said := _WAIT_WORDS.search(message)):
        wait = _duration(said[1])
    kind = ""
    if resp.status_code == 402:
        kind = "credit"
    elif resp.status_code == 429:
        quotas = [str(d.get("violations"))[:2000] for d in details if "violations" in d]
        words = " ".join([*quotas, str(err.get("code")), str(err.get("type")), message])
        kind = next((name for name, pattern in _LIMITS if pattern.search(words)), "unknown")
    reason = ": ".join(filter(None, (_LIMIT_WORDS.get(kind), _safe_error_text(body, limit))))
    error = ProviderError(f"HTTP {resp.status_code} from {resp.url.host}" + (f": {reason}" if reason else ""))
    error.limit, error.wait = kind, wait
    return error


class _Retry(Exception):
    def __init__(self, error: ProviderError):
        self.error = error


async def sse_json(
    url: str,
    *,
    headers: dict[str, str],
    payload: dict[str, Any],
    timing: StreamTiming | None = None,
    base_url: str = "",
    hand_back_limits: bool = False,
) -> AsyncIterator[dict[str, Any]]:
    """POST `payload` and yield each SSE `data:` JSON object as it arrives.
    Retried (RETRY_DELAYS_S) only while nothing has been yielded. `hand_back_limits`: the caller
    waits out a key's limit itself, so a refusal for one goes to it at once."""
    for attempt in range(len(RETRY_DELAYS_S) + 1):
        last = attempt == len(RETRY_DELAYS_S)
        yielded = False
        try:
            async for event in _sse_once(url, headers=headers, payload=payload, timing=timing, base_url=base_url):
                yielded = True
                yield event
            return
        except _Retry as exc:
            after, limit = exc.error.wait, exc.error.limit
            if last or limit in _LIMIT_WORDS or (limit and hand_back_limits) or (after or 0) > RETRY_AFTER_MAX_S:
                raise exc.error from None
            delay = max(after or 0, RETRY_DELAYS_S[attempt])
            await asyncio.sleep(delay)
            continue
        except _RETRY_ERRORS:
            if yielded or last:
                raise
        await asyncio.sleep(RETRY_DELAYS_S[attempt])


async def _sse_once(
    url: str,
    *,
    headers: dict[str, str],
    payload: dict[str, Any],
    timing: StreamTiming | None,
    base_url: str,
) -> AsyncIterator[dict[str, Any]]:
    c = client(base_url or _origin(url))
    async with c.stream("POST", url, headers=headers, json=payload) as resp:
        if timing:
            timing.mark_headers()
        if resp.status_code >= 400:
            error = refusal(resp, await resp.aread())
            if resp.status_code in RETRY_STATUSES:
                raise _Retry(error)
            raise error
        pending: list[str] = []
        async for data in _sse_data(resp, timing):
            if data is None:
                if not pending:
                    continue
                raw = "\n".join(pending)
                pending.clear()
            elif pending:
                pending.append(data)
                continue
            else:
                # Some compatible servers omit separators between complete objects.
                raw = data
            try:
                event = json.loads(raw)
            except json.JSONDecodeError as exc:
                # Only an incomplete first line can continue after a newline.
                if data is not None and exc.pos == len(raw):
                    pending.append(data)
                continue
            if isinstance(event, dict):
                yield event


async def post_json(
    url: str, *, headers: dict[str, str], payload: dict[str, Any], base_url: str = "", timeout: float | None = None
) -> dict[str, Any]:
    c = client(base_url or _origin(url))
    resp = await c.post(url, headers=headers, json=payload, timeout=timeout or DEFAULT_TIMEOUT)
    if resp.status_code >= 400:
        raise ProviderError(f"HTTP {resp.status_code} from {httpx.URL(url).host}: {_safe_error_text(resp.content)}")
    return resp.json()
