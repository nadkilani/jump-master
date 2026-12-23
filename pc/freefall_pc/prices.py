"""What a model request costs, estimated from the counts the model service reported.

The standard paid prices of the models Jump Master suggests (pc/features/Models.cs), in USD per million tokens,
as each service's own page gave them on 2026-12-23:

  https://aistudio.google.com/docs/pricing
  https://developers.openai.com/api/docs/pricing
  https://platform.claude.com/docs/en/about-claude/pricing
  https://api-docs.deepseek.com/quick_start/pricing

A model that is not here has no known price, and neither has a request whose counts are missing: None, never 0.
Free quotas, discounts, batch prices and taxes are not known here, so this is an estimate and not a bill.
"""
from datetime import datetime, timezone


def _flash(when, size):
    """Gemini 3.6 and 3.8 Flash: the price doubles with the new year."""
    return (0.75, 0.075, 0.75, 3.75) if when.year < 2027 else (1.50, 0.15, 1.50, 7.50)


def _haiku(when, size):
    """Claude Haiku 5.5: another price for a request of more than 100,000 tokens."""
    return (0.10, 0.01, 0.125, 0.50) if size <= 100_000 else (0.50, 0.05, 0.625, 2.50)


def _deepseek(when, size):
    """DeepSeek: twice the price in its peak hours, Monday to Friday (UTC). Its public holidays are not known here."""
    peak = when.weekday() < 5 and (1 <= when.hour < 4 or 6 <= when.hour < 10)
    return (0.30, 0.006, 0.30, 1.20) if peak else (0.15, 0.003, 0.15, 0.60)


# What was sent, what of it was read from the service's cache, what of it was written there, what came back.
PRICES = {
    ("openai", "gpt-4.1-mini"): (0.40, 0.10, 0.40, 1.60),
    ("anthropic", "claude-sonnet-5-5"): (2.00, 0.10, 2.50, 10.00),
    ("anthropic", "claude-opus-5-5"): (4.00, 0.20, 5.00, 20.00),
    ("anthropic", "claude-haiku-5-5"): _haiku,
    ("anthropic", "claude-fable-5-2"): (8.00, 0.20, 10.00, 40.00),
    ("gemini", "gemini-3.5-flash-lite"): (0.30, 0.03, 0.30, 2.50),
    # Google answers requests for 3.5 Flash with 3.6 Flash and lists no price for 3.5 Flash any more.
    ("gemini", "gemini-3.5-flash"): _flash,
    ("gemini", "gemini-3.6-flash"): _flash,
    ("gemini", "gemini-3.8-flash"): _flash,
    ("deepseek", "deepseek-flash"): _deepseek,
}


def _count(value):
    return value if type(value) is int and value >= 0 else None


def cost(vendor, model, timing, when=None):
    """USD for one request with these counts (`StreamTiming`), or None when the price or the counts are not known."""
    price = PRICES.get((vendor, str(model).strip().removeprefix("models/")))
    sent, came = _count(getattr(timing, "input_tokens", None)), _count(getattr(timing, "output_tokens", None))
    if price is None or sent is None or came is None:
        return None
    if callable(price):
        price = price((when or datetime.now(timezone.utc)).astimezone(timezone.utc), sent)
    full, cached, written, out = price
    read = min(sent, _count(getattr(timing, "cached_tokens", None)) or 0)
    wrote = min(sent - read, _count(getattr(timing, "cache_write_tokens", None)) or 0)
    thought = _count(getattr(timing, "thinking_tokens", None)) or 0
    return ((sent - read - wrote) * full + read * cached + wrote * written + (came + thought) * out) / 1e6
