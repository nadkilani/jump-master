"""A click where an earlier click landed is a repeat only while the same
control is there. Settings, System and Display are rows at one place on three
pages: after `click #1` opened System, `click #8` on Display (same place, new
page) was refused as a repeat every time the model sent it (the long-task runs
of the Live scorecard, 6 of 10 tries lost to it)."""

import asyncio

from test_live_wait_for import agent, el, sent

SYSTEM = el("row", "System", 60, 120, 500, 40)  # centre 310 140
DISPLAY = el("row", "Display", 60, 120, 500, 40)  # the same place, on the next page
BACK = el("button", "Back", 60, 70, 80, 30)


def test_another_control_at_a_place_already_clicked_is_clicked():
    elements = [SYSTEM]
    a, _calls, act = agent(elements)

    def opened(lines):
        if SYSTEM in elements:
            elements[:] = [BACK, DISPLAY]
        return [f"{lines[0]} (ok)"]

    act.side_effect = opened

    async def run():
        first = await a.tool_act(['click @"System"'])
        return first, await a.tool_act(['click @"Display"'])

    first, second = asyncio.run(run())
    assert first["ok"] is True and second["ok"] is True and "repeated" not in second
    assert sent(act) == ["click 310 140", "click 310 140"]


def test_the_same_control_at_that_place_is_still_not_clicked_twice():
    a, _calls, act = agent([SYSTEM, BACK])

    async def run():
        await a.tool_act(['click @"System"'])
        await a.tool_act(['click @"Back"'])
        return await a.tool_act(['click @"System row"'])

    assert asyncio.run(run()).get("repeated") is True
    assert sent(act) == ["click 310 140", "click 100 85"]
