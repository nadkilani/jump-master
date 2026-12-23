"""A refusal for a key's limit: which limit, how long to wait, and the wait. Offline."""

import asyncio
import time

import httpx
import pytest

from freefall.providers import _http
from freefall.providers.base import ProviderError
from freefall.providers.openai_compatible import OpenAICompatibleProvider
from test_cutoff_and_retry_after import run_with, sse
from test_brain import _clicks, _live
from test_unreadable_reply_retry import Planner, turn_of

OK = [{"choices": [{"delta": {"content": "ok\n"}}]}]


def google(quota=None, delay=None, message="You exceeded your current quota."):
    details = []
    if quota:
        details.append({"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{"quotaId": quota}]})
    if delay:
        details.append({"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay})
    return {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": message, "details": details}}


def openai(message, code="rate_limit_exceeded"):
    return {"error": {"message": message, "code": code, "type": "requests"}}


MINUTE = "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"
TOO_LARGE = (
    "Request too large for gpt-4o in organization org-x on tokens per min (TPM): Limit 30000, Requested 45000. "
    "The input or output tokens must be reduced in order to run successfully."
)
DAY = "GenerateRequestsPerDayPerProjectPerModel-FreeTier"


@pytest.mark.parametrize(
    "status, headers, body, limit, wait",
    [
        (429, {}, google(MINUTE, "31s"), "minute", 31),
        (429, {}, [google(MINUTE, "31.5s")], "minute", 31.5),
        (429, {}, google(DAY, "31s"), "day", 31),
        (429, {}, google("GenerateContentInputTokensPerModelPerDay-FreeTier"), "day", None),
        (429, {}, google(), "unknown", None),
        (429, {}, google(message="Quota exceeded, limit: 20, model: m\nPlease retry in 45.07s."), "unknown", 45.07),
        (429, {}, google(DAY, message="Quota exceeded for metric: x, limit: 0, model: m"), "credit", None),
        (
            429,
            {},
            openai("Rate limit reached on requests per min (RPM): Limit 3. Please try again in 1.2s. Visit x"),
            "minute",
            1.2,
        ),
        (429, {}, openai("Rate limit reached on tokens per min (TPM). Please try again in 20ms."), "minute", 0.02),
        (429, {}, openai("Rate limit reached on requests per day (RPD). Please try again in 7m12s."), "day", 432),
        (429, {}, openai("You exceeded your current quota.", "insufficient_quota"), "credit", None),
        (429, {}, openai("Rate limit exceeded: free-models-per-day. Add 10 credits", 429), "day", None),
        (429, {"retry-after": "3"}, google(MINUTE, "31s"), "minute", 3),
        (429, {"retry-after": "1"}, openai(TOO_LARGE), "size", 1),
        (429, {}, openai(TOO_LARGE.replace("Request too large", "Rate limit reached")), "minute", None),
        (402, {}, openai("Insufficient credits", 402), "credit", None),
        (503, {"retry-after": "4"}, "busy", "", 4),
        (429, {}, "slow down", "unknown", None),
        (
            429,
            {},
            {"error": {"message": None, "details": ["x", {"retryDelay": 5}, {"violations": 1}]}},
            "unknown",
            None,
        ),
    ],
)
def test_the_limit_and_the_wait_are_read(status, headers, body, limit, wait):
    resp = httpx.Response(
        status,
        headers=headers,
        request=httpx.Request("POST", "https://h.example/v1"),
        **({"text": body} if isinstance(body, str) else {"json": body}),
    )
    error = _http.refusal(resp, resp.content)
    assert (error.limit, error.wait) == (limit, wait)
    assert str(error).startswith(f"HTTP {status} from h.example")
    assert ("used up for today" in str(error)) == (limit == "day") and ("no credit" in str(error)) == (
        limit == "credit"
    )


def test_a_wait_in_the_body_is_kept_up_to_the_same_bound(monkeypatch):
    go, seen, slept = run_with(monkeypatch, [httpx.Response(429, json=google(MINUTE, "7s")), sse(OK)])
    assert asyncio.run(go()) == ["ok\n"] and slept == [7.0]
    go, seen, slept = run_with(monkeypatch, [httpx.Response(429, json=google(MINUTE, "31s"))])
    with pytest.raises(ProviderError):
        asyncio.run(go())
    assert len(seen) == 1 and slept == []


@pytest.mark.parametrize("body", [google(DAY, "2s"), openai("Quota.", "insufficient_quota"), openai(TOO_LARGE)])
def test_a_limit_no_minute_helps_is_not_asked_again(monkeypatch, body):
    go, seen, slept = run_with(monkeypatch, [httpx.Response(429, json=body)])
    with pytest.raises(ProviderError):
        asyncio.run(go())
    assert len(seen) == 1 and slept == []


def test_a_caller_that_waits_itself_gets_the_limit_at_once_and_a_busy_server_is_asked_again(monkeypatch):
    monkeypatch.setattr(OpenAICompatibleProvider, "hand_back_limits", True)
    go, seen, slept = run_with(monkeypatch, [httpx.Response(429, json=google(MINUTE, "2s"))])
    with pytest.raises(ProviderError):
        asyncio.run(go())
    assert len(seen) == 1 and slept == []
    go, seen, slept = run_with(monkeypatch, [httpx.Response(503, text="busy"), sse(OK)])
    assert asyncio.run(go()) == ["ok\n"] and len(seen) == 2


def planned(*replies, wait, max_turns=2, stop_after=None):
    brain, _, backend, _ = _live("", max_turns=max_turns, early_done_threshold=None)
    brain.provider = Planner(*replies)
    brain.provider.wait_out = lambda exc: wait if "429" in str(exc) else None
    brain.feedback.append("press #4 did not run")

    async def go():
        if stop_after is not None:
            asyncio.get_running_loop().call_later(stop_after, brain.killswitch.trigger, "esc")
        return await brain.run("open the report")

    start = time.monotonic()
    result = asyncio.run(go())
    return result, brain.provider, backend, time.monotonic() - start


def test_the_refused_turn_is_planned_again_after_the_wait_and_uses_no_turn():
    limited = ProviderError("HTTP 429 from h: slow down")
    result, provider, backend, took = planned(limited, limited, "click 100 200\n", wait=0.3, max_turns=1)
    assert [turn_of(c) for c in provider.calls] == ["Turn 1 of 1"] * 3 and result.turns == 1
    assert _clicks(backend) == 1 and took >= 0.6 and result.status != "error"
    # What the model was to be told is not lost with the request that was refused.
    assert all(c["messages"][1].content.count("press #4 did not run") == 1 for c in provider.calls)


def test_a_stop_ends_the_wait_at_once():
    result, provider, _, took = planned(ProviderError("HTTP 429 from h: slow down"), wait=30, stop_after=0.3)
    assert result.status == "stopped" and len(provider.calls) == 1 and took < 3


def test_a_line_that_went_out_is_never_planned_again():
    result, provider, _, _ = planned(["click 100 200\n", ProviderError("HTTP 429 from h: slow down")], wait=0.1)
    assert result.status == "error" and len(provider.calls) == 1
