"""Tests for occlusion-aware clear interior point targeting in live.resolve."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest

from freefall.live.resolve import Resolver, clear_point


def _btn(title: str, x: int, y: int, w: int, h: int, **extra) -> dict:
    return {"role": "AXButton", "title": title, "x": x, "y": y, "w": w, "h": h, **extra}


def test_unobstructed_element_returns_exact_center():
    one = _btn("Save", 100, 50, 80, 30)
    other = _btn("Cancel", 220, 50, 80, 30)
    assert clear_point(one, [one, other]) == (140, 65)


def test_parent_container_and_child_label_never_occlude_target():
    container = {"role": "AXGroup", "title": "Toolbar", "x": 0, "y": 0, "w": 400, "h": 200}
    target = _btn("Save", 100, 50, 80, 30)
    child_text = {"role": "AXStaticText", "title": "Save", "x": 110, "y": 55, "w": 60, "h": 20}
    assert clear_point(target, [container, target, child_text]) == (140, 65)


def test_partially_occluded_button_shifts_to_clear_interior_square():
    # Exact MiniWoB++ seed 6 overlap geometry: ONE (81, 70, 40, 40) covered at center by TWO (96, 68, 40, 40).
    one = _btn("ONE", 81, 70, 40, 40)
    two = _btn("TWO", 96, 68, 40, 40)
    pt = clear_point(one, [one, two])
    assert pt is not None
    px, py = pt
    assert 81 <= px < 96, f"point x={px} must lie inside uncovered left strip of ONE"
    assert 70 <= py < 110, f"point y={py} must lie inside ONE"


def test_sliver_and_full_overlay_abstain_with_none():
    target = _btn("Resume", 100, 100, 40, 30)
    # Which of two siblings is in front is not known: with no 6x6 clear square
    # the centre is kept, never refused.
    sibling = _btn("Other", 104, 100, 40, 30)
    assert clear_point(target, [target, sibling]) == (120, 115)

    # Open modal dialog overlay fully covering a base-layer button.
    dialog_overlay = {"role": "AXGroup", "title": "Confirm", "x": 80, "y": 80, "w": 200, "h": 150, "layer": "dialog"}
    assert clear_point(target, [target, dialog_overlay]) is None


def test_resolver_find_uses_clear_point_and_abstains_when_fully_covered():
    primary = _btn("Primary", 81, 70, 40, 40)
    secondary = _btn("Secondary", 96, 68, 40, 40)
    covered = _btn("Resume", 300, 100, 40, 30)
    modal = {"role": "AXGroup", "title": "Dialog", "x": 280, "y": 80, "w": 120, "h": 100, "layer": "dialog"}
    table = [primary, secondary, covered, modal]

    async def ax_query():
        return [dict(c) for c in table]

    resolver = Resolver(ax_query=ax_query, grounder=None, frame=lambda: None)

    async def go():
        hit = await resolver.find("Primary button")
        assert hit is not None and hit.error is None
        assert 81 <= hit.x < 96 and 70 <= hit.y < 110

        blocked = await resolver.find("Resume button")
        assert blocked is not None and blocked.error is not None
        assert "covered" in blocked.error

    asyncio.run(go())


def test_same_name_wrapper_and_inner_button_do_not_occlude_each_other():
    # Exact MiniWoB++ click-collapsible overlap: jQuery wrapper + inner Submit button.
    wrapper = {"role": "AXTab", "title": "Submit", "x": 38, "y": 131, "w": 84, "h": 42}
    inner = _btn("Submit", 38, 142, 95, 31)
    assert clear_point(wrapper, [wrapper, inner]) == (80, 152)
    assert clear_point(inner, [wrapper, inner]) == (85, 157)


def test_live_agent_numbered_uses_clear_point_and_abstains_when_covered():
    from test_live_screen_list import agent

    primary = _btn("Primary", 81, 70, 40, 40)
    secondary = _btn("Secondary", 96, 68, 40, 40)
    covered = _btn("Resume", 300, 100, 40, 30)
    modal = {"role": "AXGroup", "title": "Dialog", "x": 280, "y": 80, "w": 120, "h": 100, "layer": "dialog"}
    a, _calls, _act = agent([primary, secondary, covered, modal])

    async def go():
        await a.refresh_list()
        # Find the list numbers for Primary and Resume.
        nums = {e.name: n for n, e in a.resolver.screen.newest.items()}
        hit, err = await a._numbered(nums["Primary"])
        assert err is None and hit is not None
        assert 81 <= hit.x < 96 and 70 <= hit.y < 110

        blocked, berr = await a._numbered(nums["Resume"])
        assert blocked is None and berr is not None and "covered" in berr

    asyncio.run(go())


def test_a_moved_click_never_lands_on_a_button_inside_the_row():
    row = {"role": "AXRow", "title": "Report", "x": 0, "y": 0, "w": 400, "h": 40}
    undo = _btn("Undo", 0, 0, 280, 40, layer="popover")
    delete = _btn("Delete", 300, 0, 90, 40)
    x, _ = clear_point(row, [row, undo, delete])
    assert 280 <= x < 300


@pytest.mark.parametrize("target", ["#{n}", "@\"button 'Resume'\"", '@"Resume button"'])
def test_a_drawing_marks_a_covered_control_unless_a_dialog_hides_all_of_it(target):
    from test_live_screen_list import agent

    # 5 px of the button show beside the dialog: too few to click, enough to mark.
    covered = _btn("Resume", 300, 100, 40, 30)
    modal = {"role": "AXGroup", "title": "Dialog", "x": 305, "y": 80, "w": 120, "h": 100, "layer": "dialog"}

    async def draw_and_click(table):
        a, _, act = agent(table)
        a.s.live_act = act = AsyncMock(side_effect=lambda lines, rects=None: [f"{lines[0]} (ok)"])
        await a.refresh_list()
        n = next(n for n, e in a.resolver.screen.newest.items() if e.name == "Resume")
        drawn = await a.tool_draw([f'step 1 {target.format(n=n)} "Here"'])
        clicked = await a.tool_act([f"click {target.format(n=n)}"])
        assert not clicked["ok"] and "is covered by another control" in clicked["error"]
        return drawn, act

    drawn, act = asyncio.run(draw_and_click([covered, modal]))
    assert drawn["ok"] is True, drawn
    act.assert_awaited_once_with(['step 1 320 115 "Here"'], rects={0: (300, 100, 40, 30)})

    drawn, act = asyncio.run(draw_and_click([covered, {**modal, "x": 280}]))
    assert drawn["ok"] is False and "hidden behind an open dialog" in drawn["error"]
    act.assert_not_awaited()
