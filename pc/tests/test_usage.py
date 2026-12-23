"""Usage and the usage limit (#15): pc/freefall_pc/model_calls.py,
pc/freefall_pc/features/usage.py and the session meter in
pc/features/UsageRules.cs (built for .NET 8 with pc/check/meter/Program.cs).

The worker reports each model request twice (start, end) with a unique id and
only counts; a count the model service did not report is null, never 0. A
usage limit refuses the request that would go past it before it is sent,
drops queued steps and stops the task. The UI meter counts each request once
however often its events arrive, says unknown as unknown, and stays paused
until the person allows more."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest

PC = Path(__file__).resolve().parents[1]

# A test feature: the fake model reports token counts, like a real service does.
REPORTS_TOKENS = '''
from freefall.providers import fake

_stream = fake.FakeProvider.stream

async def stream(self, messages, **kw):
    async for piece in _stream(self, messages, **kw):
        yield piece
    self.timing.input_tokens = 1200
    self.timing.output_tokens = 34

fake.FakeProvider.stream = stream
'''

# A test feature: the model's reply comes slowly, so a time limit runs out mid-task.
SLOW = '''
import asyncio
from freefall.providers import fake

_stream = fake.FakeProvider.stream

async def stream(self, messages, **kw):
    await asyncio.sleep(0.6)
    async for piece in _stream(self, messages, **kw):
        yield piece

fake.FakeProvider.stream = stream
'''

TWO_TURNS = ['click 10 20\n', 'say "second"\ndone "ok"\n']


def feature(tmp_path, name, code):
    path = tmp_path / name
    path.write_text(code, encoding="utf-8")
    return path


def usage(w, phase=None):
    return [e for e in w.events if e["kind"] == "usage" and (phase is None or e["phase"] == phase)]


def test_each_request_is_reported_once_with_unknown_tokens_as_null(bridge):
    w = bridge.start()
    assert w.finish() == 0, w.events
    starts, ends = usage(w, "start"), usage(w, "end")
    assert len(starts) == 1 and len(ends) == 1
    assert starts[0]["call"] == ends[0]["call"] and re.fullmatch(r"[0-9a-f]{12}-1", starts[0]["call"])
    assert starts[0]["images"] >= 1
    # The fake model reports no token counts: null, never 0.
    assert ends[0]["input_tokens"] is None and ends[0]["output_tokens"] is None
    assert ends[0]["complete"] is True
    assert "checks_uncounted" not in ends[0]


def test_reported_tokens_pass_through_and_ids_differ_per_request(bridge, tmp_path):
    w = bridge.start(scripts={"demo": TWO_TURNS}, features=[feature(tmp_path, "tokens.py", REPORTS_TOKENS)])
    assert w.finish() == 0, w.events
    ends = usage(w, "end")
    assert len(ends) == 2 and len({e["call"] for e in ends}) == 2
    assert all(e["input_tokens"] == 1200 and e["output_tokens"] == 34 for e in ends)


def test_usage_events_carry_counts_only(bridge):
    secret = "SENTINEL-usage-4417"
    w = bridge.start(task="Type " + secret, scripts={"demo": f'type "{secret}"\ndone "{secret}"\n'})
    assert w.finish() == 0
    for e in usage(w):
        assert secret not in json.dumps(e)
        assert set(e) <= {"kind", "text", "call", "phase", "images", "input_tokens", "output_tokens", "complete",
                          "checks_uncounted"}


def test_a_request_limit_stops_before_the_request_that_would_pass_it(bridge):
    w = bridge.start(scripts={"demo": TWO_TURNS}, usage_budget={"requests": 1})
    assert w.finish() == 0, w.events
    assert len(usage(w, "start")) == 1          # the second request was never sent
    limit = w.wait_kind("usage_limit")
    assert limit["limit"] == "requests"
    assert w.kinds()[-1] == "stopped" and "done" not in w.kinds()
    assert w.kinds().index("usage_limit") < w.kinds().index("stopped")


def test_a_used_up_limit_sends_nothing(bridge):
    w = bridge.start(usage_budget={"requests": 0, "seconds": None})
    assert w.finish() == 0, w.events
    assert usage(w) == []
    assert w.commands() == []
    assert w.wait_kind("usage_limit")["limit"] == "requests" and "stopped" in w.kinds()


def test_a_time_limit_stops_mid_task_and_drops_queued_steps(bridge, tmp_path):
    w = bridge.start(scripts={"demo": TWO_TURNS}, usage_budget={"seconds": 0.3},
                     features=[feature(tmp_path, "slow.py", SLOW)])
    assert w.finish() == 0, w.events
    assert w.wait_kind("usage_limit")["limit"] == "time"
    assert "stopped" in w.kinds() and "done" not in w.kinds()
    # The timer stopped the task while the first reply was still coming: no step went out.
    assert w.commands() == []
    assert len(usage(w, "start")) <= 1


def test_no_limit_means_no_pause(bridge):
    w = bridge.start(scripts={"demo": TWO_TURNS})
    assert w.finish() == 0
    assert "usage_limit" not in w.kinds() and "done" in w.kinds()
    assert len(usage(w, "start")) == 2


@pytest.mark.parametrize("budget", [{}, {"requests": -1}, {"requests": True}, {"requests": "3"}, {"seconds": -1},
                                    {"other": 1}, [], "5", {"requests": 10 ** 9}])
def test_bad_budgets_are_refused(bridge, budget):
    w = bridge.start(usage_budget=budget)
    assert w.finish() == 1
    assert w.texts("error") == ["The usage limit could not be read. Check Settings."]
    assert w.commands() == []


def test_the_guard_runs_before_the_model_is_called():
    """In process: a refused request never reaches the model, and a broken guard refuses."""
    import asyncio
    from freefall_pc import model_calls

    class Model:
        name = "m"
        sent = 0

        async def stream(self, messages, **kw):
            Model.sent += 1
            yield "x"

    class Ctx:
        state = {}

    calls = model_calls.Calls(Ctx())
    model = model_calls.Metered(Model(), calls)
    seen = []
    calls.observers.append(seen.append)

    async def run():
        return "".join([d async for d in model.stream([], images=["a", "b"])])
    assert asyncio.run(run()) == "x" and Model.sent == 1
    assert [r["phase"] for r in seen] == ["start", "end"] and seen[0]["images"] == 2
    assert seen[1]["input_tokens"] is None

    calls.guards.append(lambda c: 1 / 0)
    with pytest.raises(model_calls.LimitReached):
        asyncio.run(run())
    assert Model.sent == 1 and calls.refused == "guard"
    calls.guards.clear()
    with pytest.raises(model_calls.LimitReached):   # once refused, refused for the rest of the task
        asyncio.run(run())
    assert Model.sent == 1
    assert model.name == "m"


# ---- the session meter (C#), built for .NET 8

def dotnet():
    found = os.environ.get("DOTNET") or shutil.which("dotnet")
    if not found and Path("/opt/dotnet/dotnet").exists():
        found = "/opt/dotnet/dotnet"
    return found


@pytest.fixture(scope="module")
def meter_cases(tmp_path_factory):
    exe = dotnet()
    if not exe:
        pytest.skip("dotnet is not installed")
    out = tmp_path_factory.mktemp("meter")
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    build = subprocess.run([exe, "build", str(PC / "check" / "meter" / "meter.csproj"), "-v", "q", "-o", str(out),
                            "--artifacts-path", str(out / "artifacts")], capture_output=True, text=True, env=env)
    assert build.returncode == 0, build.stdout + build.stderr
    run = subprocess.run([exe, str(out / "MeterRules.dll")], capture_output=True, text=True, env=env, timeout=120)
    return run


def test_meter_rules_run(meter_cases):
    assert meter_cases.returncode == 0, meter_cases.stdout + meter_cases.stderr
    assert "passed" in meter_cases.stdout


def test_usd_spend_budget_validates_and_trips():
    from freefall_pc import hooks
    from freefall_pc.context import TaskContext
    from freefall_pc.features import usage

    base = dict(approved=True, vendor="fake", model="demo", mode="dry-run", task="demo")
    hooks.registry().validate_fields(dict(base, usage_budget={"usd": 0.5}))
    hooks.registry().validate_fields(dict(base, usage_budget={"requests": 5, "usd": 2}))
    for bad in (-0.01, 1000.01, True, "1.0", float("nan"), float("inf")):
        with pytest.raises(ValueError, match="usage limit"):
            hooks.registry().validate_fields(dict(base, usage_budget={"usd": bad}))

    emitted = []
    ctx = TaskContext(dict(base, usage_budget={"usd": 0.25}), None)
    ctx.emit = lambda kind, text="", **attrs: emitted.append((kind, text, attrs))
    assert usage.check_cost(ctx, 0.10) is False and not ctx.stopping and emitted == []
    assert usage.check_cost(ctx, 0.25) is True and ctx.stopping
    assert emitted == [("usage_limit", "Paused at your usage limit.", {"limit": "cost"})]
