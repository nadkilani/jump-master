"""Text typed into a listed field that the field does not show afterwards,
while something new came on screen during the act, is reported in the act's
result. A "Connection lost" dialog that came up after the third step of a
form fill swallowed the rest; every line came back "(ok)", and the model
saved the form with four empty fields and said it was all filled in (6 of 10
tries lost in the long-task runs of the Live scorecard).

Both signs are needed. Many apps do not say what a field holds, and a wrong
"did not land" would have the text typed twice."""

import asyncio

from freefall.live.agent import ACT_DONE, ACT_NOT_SHOWN
from test_live_wait_for import agent, el, sent

RETRY = el("button", "Retry", 380, 350)
SAVE = el("button", "Save", 40, 300)


def form():
    name = el("field", "Name", 40, 60, value="")  # centre 80 72
    company = el("field", "Company", 40, 100, value="")  # centre 80 112
    return name, company, [name, company, SAVE]


def typing(elements, fields, *, dialog_after=None, readable=True):
    """What the app does with each line: text goes into the field clicked
    last, unless the dialog is up. The dialog comes after `dialog_after` lines."""
    state = {"n": 0, "focus": None, "dialog": False}

    def run(lines):
        line = lines[0]
        state["n"] += 1
        if line.startswith("click"):
            x, y = (int(v) for v in line.split()[1:3])
            state["focus"] = next(
                (f for f in fields if f["x"] <= x <= f["x"] + f["w"] and f["y"] <= y <= f["y"] + f["h"]), None
            )
            if state["dialog"] and x == 420:
                state["dialog"] = False
                elements.remove(RETRY)
        elif line.startswith("type") and state["focus"] is not None and not state["dialog"] and readable:
            state["focus"]["value"] += line.split('"')[1]
        if dialog_after == state["n"]:
            state["dialog"] = True
            elements.insert(0, RETRY)
        return [f"{line} (ok)"]

    return run


LINES = ['click @"Name"', 'type "Priya Nair"', 'click @"Company"', 'type "Lisbon Folders"']


def test_text_swallowed_by_a_dialog_is_reported_and_can_be_sent_again():
    name, company, elements = form()
    a, _calls, act = agent(elements)
    act.side_effect = typing(elements, [name, company], dialog_after=2)

    async def run():
        first = await a.tool_act(LINES)
        await a.tool_act(['click @"Retry"'])
        return first, await a.tool_act(LINES[2:])

    first, again = asyncio.run(run())
    assert first["ok"] is True and first["note"] == ACT_NOT_SHOWN
    assert first["not_shown"] == ['click @"Company", type "Lisbon Folders"']
    assert 'button "Retry"' in first["screen_changes"]
    # The same two lines again are not a repeat: they never landed.
    assert again["ok"] is True and "repeated" not in again and again["note"] == ACT_DONE
    assert name["value"] == "Priya Nair" and company["value"] == "Lisbon Folders"


def test_text_that_landed_is_done_as_before():
    name, company, elements = form()
    a, _calls, act = agent(elements)
    act.side_effect = typing(elements, [name, company])
    out = asyncio.run(a.tool_act(LINES))
    assert out["note"] == ACT_DONE and "not_shown" not in out


def test_a_field_the_app_does_not_read_out_is_not_reported_when_nothing_new_came_up():
    # No value before, none after, and no new element: nothing says it failed.
    name, company, elements = form()
    a, _calls, act = agent(elements)
    act.side_effect = typing(elements, [name, company], readable=False)
    out = asyncio.run(a.tool_act(LINES))
    assert out["note"] == ACT_DONE and "not_shown" not in out


def test_text_sent_with_enter_is_not_checked():
    # A chat box is empty again once its text is sent, and a reply appears.
    name, company, elements = form()
    a, _calls, act = agent(elements)
    reply = el("text", "Thanks!", 40, 200)

    def run(lines):
        if lines[0].startswith("press"):
            elements.append(reply)
        return [f"{lines[0]} (ok)"]

    act.side_effect = run
    out = asyncio.run(a.tool_act(['click @"Name"', 'type "hello"', "press enter"]))
    assert out["note"] == ACT_DONE and "not_shown" not in out
    assert sent(act) == ["click 80 72", 'type "hello"', "press enter"]


def test_secure_password_field_is_never_reported_not_shown():
    # A password field exposes no plaintext value; a new toast/banner on screen
    # must never cause _not_shown to tell the model to type the password twice.
    pw = el("field", "Password", 40, 60, value="", secure=True)
    toast = el("text", "Caps Lock is on", 40, 200)
    elements = [pw, SAVE]
    a, _calls, act = agent(elements)

    def run(lines):
        if lines[0].startswith("type"):
            elements.append(toast)
            a.resolver._seen_t = 0.0
        return [f"{lines[0]} (ok)"]

    act.side_effect = run
    out = asyncio.run(a.tool_act(['click @"Password"', 'type "s3cret"']))
    assert out["note"] == ACT_DONE and "not_shown" not in out


def test_duplicate_field_labels_are_never_reported_not_shown():
    # Two fields sharing the same label ("Address"): typing into the second one
    # leaves the first empty, which must not falsely trigger not_shown.
    first_addr = el("field", "Address", 40, 60, value="")
    second_addr = el("field", "Address", 40, 110, value="")
    toast = el("text", "Validated", 40, 200)
    elements = [first_addr, second_addr, SAVE]
    a, _calls, act = agent(elements)

    def run(lines):
        if lines[0].startswith("type"):
            second_addr["value"] = "42 Main St"
            elements.append(toast)
            a.resolver._seen_t = 0.0
        return [f"{lines[0]} (ok)"]

    act.side_effect = run
    out = asyncio.run(a.tool_act(['click @"second Address"', 'type "42 Main St"']))
    assert out["note"] == ACT_DONE and "not_shown" not in out
