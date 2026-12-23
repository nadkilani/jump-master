"""Usage and the usage limit (#15, pc/features/Usage.cs).

Every model request of the task is counted (freefall_pc/model_calls.py) and
reported to the UI as two `usage` events, one when it starts and one when it
ends, each with a `call` id that is unique to that request:

  phase "start"   images: the screenshots and crops sent with it (Jump Master's count)
  phase "end"     input_tokens, output_tokens: the model service's own counts,
                  null when the service did not report them (never 0 for unknown);
                  cost_usd: what the request cost by the service's price list (freefall_pc/prices.py),
                  null when the price or the counts are not known (Live reports its own in `live`);
                  complete: false when the reply was cut short

Only counts are sent: never the task, a prompt, a reply or a screenshot.

Request field `usage_budget` (optional): what is left of the person's limit
for this session when the task starts, {"requests": n or null, "seconds": s or
null, "usd": d or null}. The worker refuses the model request that would go past it before it
is sent (what a request costs is known when it has ended: after the one that reaches `usd` no more is sent), says `usage_limit` to the UI, drops any step still queued and stops
the task. Nothing here, not the model and not a spoken phrase, can raise the
limit: only a new request from the UI, after the person chose to allow more.
"""
import asyncio
import secrets
import time

from freefall_pc import hooks, model_calls, prices

MAX_REQUESTS = 100000
MAX_SECONDS = 7 * 24 * 3600
MAX_USD = 1000.0


def check_budget(value, req):
    if not isinstance(value, dict) or not value or set(value) - {"requests", "seconds", "usd"}:
        raise ValueError("The usage limit could not be read. Check Settings.")
    requests, seconds, usd = value.get("requests"), value.get("seconds"), value.get("usd")
    if requests is not None and (type(requests) is not int or not 0 <= requests <= MAX_REQUESTS):
        raise ValueError("The usage limit could not be read. Check Settings.")
    if seconds is not None and (type(seconds) not in (int, float) or not 0 <= seconds <= MAX_SECONDS):
        raise ValueError("The usage limit could not be read. Check Settings.")
    if usd is not None and (type(usd) not in (int, float) or not 0 <= usd <= MAX_USD):
        raise ValueError("The usage limit could not be read. Check Settings.")


hooks.request_field("usage_budget", validate=check_budget)


def _state(ctx):
    return ctx.state.setdefault("usage", {"id": secrets.token_hex(6), "started": time.perf_counter(),
                                          "tripped": None, "timer": None, "usd": 0.0, "live_usd": 0.0})


def seconds_left(ctx):
    """What is left of the usage limit in minutes; no limit is infinite."""
    seconds = (ctx.request.get("usage_budget") or {}).get("seconds")
    return float("inf") if seconds is None else seconds - (time.perf_counter() - _state(ctx)["started"])


def trip(ctx, reason):
    """The limit is reached: no more model requests, no more steps, stop the task."""
    s = _state(ctx)
    if s["tripped"] is not None:
        return
    s["tripped"] = reason
    calls = ctx.state.get("model_calls")
    if calls is not None and calls.refused is None:
        calls.refused = reason
    ctx.emit("usage_limit", "Paused at your usage limit.", limit=reason)
    ctx.stop()


def check_cost(ctx, cost_usd):
    """Trip the budget if an estimated USD spend, `cost_usd` of Live and what its tasks asked the model for, reaches the
    session's `usd` ceiling."""
    budget = ctx.request.get("usage_budget") or {}
    limit = budget.get("usd")
    if limit is None or type(cost_usd) not in (int, float):
        return False
    s = _state(ctx)
    s["live_usd"] = cost_usd
    if cost_usd + s["usd"] >= limit:
        trip(ctx, "cost")
        return True
    return False


@hooks.on_start
def start(ctx):
    s = _state(ctx)
    if ctx.request.get("vendor") == "controls" or ctx.request.get("screenshot"):
        return  # local commands: no model, nothing to count or limit
    calls = model_calls.install(ctx)
    budget = ctx.request.get("usage_budget") or {}
    checks = ctx.request.get("decider", "local") != "local"

    def observe(record):
        fields = {"call": s["id"] + "-" + str(record["n"]), "phase": record["phase"], "images": record["images"]}
        spent = None
        if record["phase"] == "end":
            spent = prices.cost(ctx.request.get("vendor"), ctx.request.get("model"), record["timing"])
            fields.update(input_tokens=record["input_tokens"], output_tokens=record["output_tokens"],
                          complete=record["complete"], cost_usd=spent)
        if checks:
            fields["checks_uncounted"] = True  # a separate decision model's requests are not counted here
        ctx.emit("usage", "", **fields)
        s["usd"] += spent or 0.0
    calls.observers.append(observe)

    requests, seconds, usd = budget.get("requests"), budget.get("seconds"), budget.get("usd")
    if requests is None and seconds is None and usd is None:
        return

    def guard(calls):
        if s["tripped"] is not None:
            return s["tripped"]
        if requests is not None and calls.started >= requests:
            trip(ctx, "requests")
        elif seconds is not None and time.perf_counter() - s["started"] >= seconds:
            trip(ctx, "time")
        elif usd is not None and s["usd"] + s["live_usd"] >= usd:
            trip(ctx, "cost")
        return s["tripped"]
    calls.guards.append(guard)
    if seconds is not None:
        # The time runs out between model requests too: stop there, not at the next request.
        s["timer"] = asyncio.get_running_loop().call_later(max(0.0, seconds), trip, ctx, "time")


@hooks.on_brain_message("computer.commands")
def hold_back(ctx, event):
    """Steps still queued when the limit is reached never reach the app."""
    if _state(ctx)["tripped"] is not None:
        return hooks.DROP
    return None


@hooks.on_end
def end(ctx, outcome):
    timer = _state(ctx)["timer"]
    if timer is not None:
        timer.cancel()
