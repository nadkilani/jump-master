"""OpenAI-compatible Chat Completions streaming: Ollama, LM Studio, vLLM, any
server that speaks /v1/chat/completions. OpenRouter subclasses this."""

from __future__ import annotations

from typing import AsyncIterator, Sequence
from urllib.parse import urlsplit

from ..commands import model_space
from ..config import _is_loopback
from ..redact import redact_provider_text
from ._http import sse_json
from .base import Frame, Message, ProviderError, StreamTiming, ToolSpec
from .cutoff import ReplyCutOff

OLLAMA_PORT = 11434
# Thinking off on Ollama. /v1/chat/completions reads `reasoning_effort`
# ("none" turns thinking off; GPT-OSS maps it to "low"); the native /api/chat
# reads `think`. Ollama ignores fields it does not know, so both are sent and
# whichever this Ollama version reads takes effect.
OLLAMA_THINK_OFF = {"reasoning_effort": "none", "think": False}
# finish_reason of a reply that stopped at max_tokens (OpenAI, OpenRouter,
# Ollama and LM Studio say "length"; a few servers say "max_tokens").
CUT_OFF_REASONS = ("length", "max_tokens")


def temperature_for(model: str) -> float | None:
    """0.2 for steady commands, except where the model family refuses it:
    Kimi accepts only 1, and newer Claude models reject `temperature` (None:
    not sent), also behind a gateway (OpenRouter's anthropic/claude-*)."""
    leaf = model.rsplit("/", 1)[-1].lower()
    if leaf.startswith("kimi-"):
        return 1
    if leaf.startswith("claude"):
        return None
    return 0.2


def build_payload(model: str, messages: list[Message], images: Sequence[Frame], max_tokens: int) -> dict:
    out: list[dict] = [{"role": m.role, "content": m.content} for m in messages]
    if images:
        if not out or out[-1]["role"] != "user":
            out.append({"role": "user", "content": ""})
        text = out[-1]["content"]
        parts: list[dict] = [{"type": "image_url", "image_url": {"url": f.data_url()}} for f in images]
        if text:
            parts.append({"type": "text", "text": text})
        out[-1]["content"] = parts
    payload = {
        "model": model,
        "messages": out,
        "stream": True,
        "max_tokens": max_tokens,
        "stream_options": {"include_usage": True},
    }
    temperature = temperature_for(model)
    if temperature is not None:
        payload["temperature"] = temperature
    return payload


class OpenAICompatibleProvider:
    supports_images = True
    supports_audio_in = False
    hand_back_limits = False
    vendor = "openai-compatible"

    def __init__(
        self,
        model: str,
        api_key: str | None,
        base_url: str,
        vendor: str | None = None,
        think_off: bool = False,
        reasoning_effort: str = "",
    ):
        if vendor:
            self.vendor = vendor
        # Ollama thinking models spend seconds thinking before the first
        # command line; off unless config keeps it on (is_ollama, create).
        self.think_off = think_off
        # Config reasoning_effort, only from create() below: the OpenRouter,
        # DeepSeek and Vercel subclasses build their own and never send it.
        self.reasoning_effort = reasoning_effort.strip()
        self.model = model
        self.name = f"{self.vendor}:{model}"
        self._key = api_key
        self.base_url = base_url
        self.timing = StreamTiming()
        self.coordinate_space = model_space(model)

    def headers(self) -> dict[str, str]:
        h = {"content-type": "application/json"}
        if self._key:
            h["authorization"] = f"Bearer {self._key}"
        return h

    def payload(self, messages: list[Message], images: Sequence[Frame], max_tokens: int) -> dict:
        p = build_payload(self.model, messages, images, max_tokens)
        if self.think_off:
            p.update(OLLAMA_THINK_OFF)
        elif self.reasoning_effort:
            p["reasoning_effort"] = self.reasoning_effort
        return p

    async def stream(
        self,
        messages: list[Message],
        *,
        images: Sequence[Frame] = (),
        tools: Sequence[ToolSpec] = (),
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        if not self.base_url:
            raise ProviderError(f"no base URL for {self.vendor}")
        self.timing = StreamTiming()
        cut_off = wrote = thought = finished = False
        async for ev in sse_json(
            f"{self.base_url}/chat/completions",
            headers=self.headers(),
            payload=self.payload(messages, images, max_tokens),
            timing=self.timing,
            base_url=self.base_url,
            hand_back_limits=self.hand_back_limits,
        ):
            if "error" in ev:
                err = ev["error"]
                msg = err.get("message", "") if isinstance(err, dict) else str(err)
                raise ProviderError(f"{self.vendor} error: {redact_provider_text(msg)[:200]}")
            for choice in ev.get("choices") or []:
                reason = choice.get("finish_reason")
                cut_off = cut_off or reason in CUT_OFF_REASONS
                if cut_off:
                    self.timing.truncated = True
                if reason is not None:
                    finished = True
                    self.timing.allow_final_line &= reason == "stop"
                delta = choice.get("delta") or {}
                thought = thought or bool(delta.get("reasoning_content") or delta.get("reasoning"))
                text = delta.get("content")
                if text:
                    self.timing.mark_token()
                    wrote = wrote or not text.isspace()
                    yield text
            usage = ev.get("usage")
            if usage:
                self.timing.input_tokens = usage.get("prompt_tokens")
                self.timing.output_tokens = usage.get("completion_tokens")
                self.timing.cached_tokens = usage.get("prompt_cache_hit_tokens")  # DeepSeek's name for it
                details = usage.get("prompt_tokens_details")
                if self.timing.cached_tokens is None and isinstance(details, dict):
                    self.timing.cached_tokens = details.get("cached_tokens")
        # Some Chat Completions servers send [DONE] without a finish_reason.
        # An explicit non-stop reason still vetoes the buffered command.
        self.timing.allow_final_line &= finished or self.timing.saw_done_marker
        self.timing.mark_done()
        if not wrote:
            # Local and custom servers: say why the reply has no text (upstream pull request 1737).
            if thought and cut_off:
                self.timing.empty_reason = "the model was still thinking at the token limit"
            elif thought:
                self.timing.empty_reason = "the model only thought and wrote no reply"
            elif cut_off:
                self.timing.empty_reason = "the reply hit the token limit before any text"
        if cut_off and wrote:  # an empty reply stays "no text"
            raise ReplyCutOff(f"{self.vendor} reply cut off at the token limit (finish_reason length)")


def is_ollama(vendor: str, base_url: str) -> bool:
    """The `ollama:` spec, or any compatible spec at Ollama's port on this Mac."""
    if vendor == "ollama":
        return True
    try:
        parts = urlsplit(base_url)
        return parts.port == OLLAMA_PORT and _is_loopback(parts.hostname)
    except ValueError:
        return False


def create(model: str, config, vendor: str = "openai-compatible") -> OpenAICompatibleProvider:
    key_vendor = vendor if vendor in config.key_envs else "openai-compatible"
    base_url = config.base_url(vendor)
    think_off = is_ollama(vendor, base_url) and not config.ollama_think(model)
    return OpenAICompatibleProvider(
        model,
        config.api_key(key_vendor),
        base_url,
        vendor=vendor,
        think_off=think_off,
        reasoning_effort=config.reasoning_effort,
    )
