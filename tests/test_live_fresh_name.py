"""A name in an act is looked up on the screen as it is once earlier lines of
the same act have run. `click #17` opened the Country menu and the next line,
`click "Portugal"`, was matched against the list from before the menu: it
clicked the text "Country: Portugal" beside the form, and the form was saved
with no country (the long-task runs of the Live scorecard, 3 of 20 forms)."""

import asyncio

from test_live_wait_for import agent, el, sent

RECORD = el("text", "Country: Portugal", 40, 290, 460, 24)  # centre 270 302
COUNTRY = el("combobox", "Country", 600, 393, 220, 24)  # centre 710 405
PORTUGAL = el("menuitem", "Portugal", 860, 460, 220, 24)  # centre 970 472


def form():
    elements = [RECORD, COUNTRY]
    a, calls, act = agent(elements)

    def ran(lines):
        if lines[0] == "click 710 405" and PORTUGAL not in elements:
            elements.append(PORTUGAL)  # the menu opens
        return [f"{lines[0]} (ok)"]

    act.side_effect = ran
    return a, calls, act


def test_a_name_after_a_click_is_matched_on_the_screen_that_click_left():
    a, _calls, act = form()

    async def run():
        await a.refresh_list(force=True)  # the model has read the list: the menu is not on it
        return await a.tool_act(['click @"Country combobox"', 'click "Portugal"'])

    out = asyncio.run(run())
    assert out["ok"] is True, out
    assert sent(act) == ["click 710 405", "click 970 472"]


def test_the_first_line_of_an_act_still_matches_the_list_without_asking_the_client():
    a, calls, act = form()

    async def run():
        await a.refresh_list(force=True)
        asked = len(calls)
        out = await a.tool_act(['click @"Country combobox"'])
        return out, len(calls) - asked

    out, asked = asyncio.run(run())
    assert out["ok"] is True and sent(act) == ["click 710 405"]
    assert asked == 0
