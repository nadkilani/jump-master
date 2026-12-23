"""Anthropic Messages API (streaming SSE) over httpx."""

from __future__ import annotations

from typing import AsyncIterator, Sequence

from ._http import read_to_end, sse_json
from .base import Frame, Message, ProviderError, StreamTiming, ToolSpec
from .cutoff import ReplyCutOff

API_VERSION = "2023-06-01"

# `output_config.effort` values each model accepts, from Anthropic's API docs
# (Thinking & Effort, checked 2026-12). A value a model does not take is a 400 on
# every request, so a model not listed here gets no effort field at all (Haiku
# 4.5 refuses it). Config.effort is sent only when it is in the model's set.
_ALL_EFFORTS = frozenset({"low", "medium", "high", "xhigh", "max"})
EFFORT_LEVELS: dict[str, frozenset[str]] = {
    **{
        m: _ALL_EFFORTS
        for m in (
            "claude-fable-5-2",
            "claude-fable-5-1",
            "claude-fable-5",
            "claude-opus-5-5",
            "claude-opus-5",
            "claude-opus-4-8",
            "claude-opus-4-7",
            "claude-sonnet-5-5",
            "claude-sonnet-5",
            "claude-haiku-5-5",
        )
    },
    "claude-opus-4-6": frozenset({"low", "medium", "high", "max"}),
    "claude-sonnet-4-6": frozenset({"low", "medium", "high", "max"}),
}


def effort_for(model: str, effort: str) -> str | None:
    """The effort to send for `model`, or None to send none."""
    effort = (effort or "").strip().lower()
    return effort if effort and effort in EFFORT_LEVELS.get(model, ()) else None


def build_payload(model: str, messages: list[Message], images: Sequence[Frame], max_tokens: int) -> dict:
    system = "\n\n".join(m.content for m in messages if m.role == "system")
    convo: list[dict] = []
    for m in messages:
        if m.role == "system":
            continue
        convo.append({"role": m.role, "content": [{"type": "text", "text": m.content}]})
    if images:
        if not convo or convo[-1]["role"] != "user":
            convo.append({"role": "user", "content": []})
        blocks = [
            {"type": "image", "source": {"type": "base64", "media_type": f.mime, "data": f.b64()}} for f in images
        ]
        # Images before the text of the last user turn, as Anthropic recommends.
        convo[-1]["content"] = blocks + convo[-1]["content"]
    payload = {"model": model, "max_tokens": max_tokens, "messages": convo, "stream": True}
    if system:
        if len(system) >= 1024:
            payload["system"] = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
        else:
            payload["system"] = system
    return payload


class AnthropicProvider:
    supports_images = True
    supports_audio_in = False
    hand_back_limits = False

    def __init__(self, model: str, api_key: str | None, base_url: str, effort: str = ""):
        self.model = model
        self.effort = effort_for(model, effort)
        self.name = f"anthropic:{model}"
        self._key = api_key
        self.base_url = base_url
        self.timing = StreamTiming()

    async def stream(
        self,
        messages: list[Message],
        *,
        images: Sequence[Frame] = (),
        tools: Sequence[ToolSpec] = (),
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        if not self._key:
            raise ProviderError("no Anthropic API key (set ANTHROPIC_API_KEY)")
        self.timing = StreamTiming()
        finished = False
        headers = {"x-api-key": self._key, "anthropic-version": API_VERSION, "content-type": "application/json"}
        payload = build_payload(self.model, messages, images, max_tokens)
        if self.effort:
            payload["output_config"] = {"effort": self.effort}
        events = sse_json(
            f"{self.base_url}/messages",
            headers=headers,
            payload=payload,
            timing=self.timing,
            base_url=self.base_url,
            hand_back_limits=self.hand_back_limits,
        )
        cut_off = wrote = False
        async for ev in events:
            kind = ev.get("type")
            if kind == "content_block_delta":
                delta = ev.get("delta")
                if not isinstance(delta, dict):
                    raise ProviderError("Anthropic sent an invalid content block delta")
                if delta.get("type") != "text_delta":
                    continue
                text = delta.get("text")
                if not isinstance(text, str):
                    raise ProviderError("Anthropic sent an invalid content block delta")
                if text:
                    self.timing.mark_token()
                    wrote = wrote or not text.isspace()
                    yield text
            elif kind == "message_start":
                usage = ev.get("message", {}).get("usage", {})
                base_in = usage.get("input_tokens")
                if isinstance(base_in, int):
                    cache_create = usage.get("cache_creation_input_tokens") or 0
                    cache_read = usage.get("cache_read_input_tokens") or 0
                    self.timing.input_tokens = base_in + (cache_create if isinstance(cache_create, int) else 0) + (
                        cache_read if isinstance(cache_read, int) else 0
                    )
                    self.timing.cached_tokens, self.timing.cache_write_tokens = cache_read, cache_create
                else:
                    self.timing.input_tokens = base_in
            elif kind == "message_delta":
                self.timing.output_tokens = ev.get("usage", {}).get("output_tokens")
                delta = ev.get("delta")
                reason = delta.get("stop_reason") if isinstance(delta, dict) else None
                # A reply cut at max_tokens still ends with message_stop.
                cut_off = cut_off or reason == "max_tokens"
                if cut_off:
                    self.timing.truncated = True
                if reason is not None:
                    finished = True
                    self.timing.allow_final_line &= reason in ("end_turn", "stop_sequence")
            elif kind == "error":
                raise ProviderError(f"Anthropic error: {ev.get('error', {}).get('type', 'unknown')}")
            elif kind == "message_stop":
                self.timing.allow_final_line &= finished
                self.timing.mark_done()
                await read_to_end(events, self.base_url)
                if cut_off and wrote:  # an empty reply stays "no text"
                    raise ReplyCutOff("Anthropic reply cut off at the token limit (max_tokens)")
                return
        raise ProviderError("Anthropic stream ended before message_stop")


def create(model: str, config) -> AnthropicProvider:
    return AnthropicProvider(
        model, config.api_key("anthropic"), config.base_url("anthropic"), getattr(config, "effort", "")
    )
