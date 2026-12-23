"""Stream text commands from the OpenAI Responses SSE endpoint."""

import hashlib
import json
import os
from dataclasses import asdict

import httpx

from ._http import _safe_error_text, _sse_lines, client, read_to_end
from .base import Frame, Message, ProviderError, StreamTiming
from .cutoff import ReplyCutOff


def image_part(frame: Frame):
    return {"type": "input_image", "image_url": frame.data_url()}


def inputs(messages, images):
    items = [{"role": m.role, "content": m.content} for m in messages]
    if images:
        if not items or items[-1]["role"] != "user":
            items.append({"role": "user", "content": ""})
        text = items[-1]["content"]
        parts = [{"type": "input_text", "text": text}] if text else []
        items[-1]["content"] = parts + [image_part(f) for f in images]
    return items


def _prompt_cache_key(messages: list[Message]) -> str | None:
    system = "\n\n".join(m.content for m in messages if m.role == "system")
    if len(system) < 1024:
        return None
    return "ff-" + hashlib.sha256(system.encode("utf-8")).hexdigest()[:16]


class OpenAIResponses:
    supports_images = True
    supports_audio_in = False

    def __init__(self, model="gpt-6-luna", *, api_key=None, base_url="https://api.openai.com/v1"):
        self.model = model
        self.name = f"openai:{model}"
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")

    def _count(self, event) -> bool:
        """The tokens of a reply that ended, whole or cut short: both are billed."""
        response = event.get("response")
        usage = (response.get("usage") if isinstance(response, dict) else None) or {}
        self.timing.input_tokens = usage.get("input_tokens")
        self.timing.output_tokens = usage.get("output_tokens")
        details = usage.get("input_tokens_details")
        self.timing.cached_tokens = details.get("cached_tokens") if isinstance(details, dict) else None
        return True

    async def stream(self, messages: list[Message], *, images=(), tools=(), max_tokens=800):
        self.timing = StreamTiming()
        body = {
            "model": self.model,
            "input": inputs(messages, images),
            "stream": True,
            "store": False,
            "max_output_tokens": max_tokens,
        }
        cache_key = _prompt_cache_key(messages)
        if cache_key is not None:
            body["prompt_cache_key"] = cache_key
        if tools:
            body["tools"] = [{"type": "function", **asdict(t)} for t in tools]
        key = self.api_key or os.environ.get("OPENAI_API_KEY")
        if not key:
            raise ProviderError("no OpenAI API key (set OPENAI_API_KEY)")
        # The pooled client (one per base URL), so the next turn reuses this
        # connection and its TLS session instead of a new handshake.
        async with client(self.base_url).stream(
            "POST",
            f"{self.base_url}/responses",
            headers={"Authorization": f"Bearer {key}"},
            json=body,
        ) as response:
            self.timing.mark_headers()
            host = httpx.URL(self.base_url).host
            if not response.is_success:
                # The body says why (invalid_api_key, model_not_found,
                # rate_limit_exceeded); keys are scrubbed from it.
                reason = _safe_error_text(await response.aread(), limit=200)
                raise ProviderError(f"HTTP {response.status_code} from {host}" + (f": {reason}" if reason else ""))
            saw_event = wrote = False
            lines = _sse_lines(response)
            async for line in lines:
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    # response.completed returns below. A sentinel alone
                    # doesn't confirm that the last command was complete (issue 57).
                    self.timing.allow_final_line = False
                    self.timing.mark_done()
                    return
                try:
                    event = json.loads(data)
                except json.JSONDecodeError:
                    raise ProviderError(f"{host} sent a reply that is not valid JSON") from None
                saw_event = True
                kind = event.get("type") if isinstance(event, dict) else None
                if kind == "response.output_text.delta":
                    self.timing.mark_token()
                    wrote = wrote or not str(event["delta"]).isspace()
                    yield event["delta"]
                elif kind == "response.completed":
                    self.timing.allow_final_line = event["response"].get("status", "completed") == "completed"
                    self.timing.mark_done()
                    self._count(event)
                    await read_to_end(lines, self.base_url)
                    return
                elif kind == "response.incomplete" and self._count(event) and wrote and _incomplete_reason(event) == "max_output_tokens":
                    # Every delta of the reply has been yielded; its last line may be unfinished.
                    self.timing.truncated = True
                    raise ReplyCutOff("OpenAI reply cut off at the token limit (max_output_tokens)")
                elif kind in (
                    "error",
                    "response.failed",
                    "response.incomplete",
                    "response.refusal.done",
                ):
                    raise ProviderError(f"OpenAI Responses: {kind}" + _event_reason(event))
            if not saw_event:
                kind = response.headers.get("content-type", "").split(";")[0] or "no content type"
                raise ProviderError(f"{host} sent no stream events (reply type {kind})")
            raise ProviderError("Responses stream ended prematurely")


def _incomplete_reason(event: dict) -> str | None:
    response = event.get("response")
    details = response.get("incomplete_details") if isinstance(response, dict) else None
    return details.get("reason") if isinstance(details, dict) else None


def _event_reason(event: dict) -> str:
    """Return a scrubbed reason for a failed stream, or an empty string."""
    err = event.get("error")
    if not isinstance(err, dict):
        response = event.get("response")
        err = response.get("error") or response.get("incomplete_details") if isinstance(response, dict) else None
    if not isinstance(err, dict) and event.get("type") == "error":
        # Responses puts these fields on the event itself. Never echo the whole event.
        message = event.get("message")
        code = event.get("code")
        if isinstance(message, str) and message.strip():
            err = {"message": message, "code": code}
        elif isinstance(code, str) and code.strip():
            err = {"message": code}
    if not isinstance(err, dict):
        return ""
    text = _safe_error_text(json.dumps({"error": err}).encode(), limit=200)
    return f": {text}" if text else ""


def create(model, config):
    return OpenAIResponses(
        model,
        api_key=config.api_key("openai"),
        base_url=config.base_url("openai") or "https://api.openai.com/v1",
    )
