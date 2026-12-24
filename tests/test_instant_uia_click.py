"""Zero-latency UIA click fast-path in instant.py."""

from __future__ import annotations

from freefall import instant


ELEMENTS = {
    1: {"role": "button", "title": "Export", "x": 10, "y": 10, "w": 80, "h": 28},
    2: {"role": "button", "title": "Save", "x": 100, "y": 10, "w": 70, "h": 28},
    3: {"role": "tab", "title": "Settings", "x": 180, "y": 10, "w": 80, "h": 28},
    4: {"role": "button", "title": "Settings", "x": 180, "y": 50, "w": 80, "h": 28},
    5: {"role": "button", "title": "Submit", "enabled": False, "x": 10, "y": 90, "w": 80, "h": 28},
    6: {"role": "AXStaticText", "title": "Welcome", "x": 10, "y": 130, "w": 120, "h": 24},
    7: {"role": "field", "title": "Search", "x": 10, "y": 160, "w": 160, "h": 28},
}


def test_matches_unambiguous_visible_control():
    for phrase in ("click Export", "please click the Export button", 'tap "Export"', "press Save"):
        intent = instant.match_element(phrase, ELEMENTS)
        assert intent is not None and intent.kind == "click_element", phrase
    assert instant.resolve_element("Export", "button", ELEMENTS) == 1
    assert instant.resolve_element("Save", "", ELEMENTS) == 2


def test_refuses_ambiguous_match_unless_role_hint_disambiguates():
    # Two enabled controls named "Settings" (tab #3 and button #4) -> ambiguous without role hint.
    assert instant.match_element("click Settings", ELEMENTS) is None
    tab_intent = instant.match_element("click the Settings tab", ELEMENTS)
    assert tab_intent is not None and tab_intent.role_hint == "tab"
    assert instant.resolve_element(tab_intent.text, tab_intent.role_hint, ELEMENTS) == 3

    btn_intent = instant.match_element("click the Settings button", ELEMENTS)
    assert btn_intent is not None and btn_intent.role_hint == "button"
    assert instant.resolve_element(btn_intent.text, btn_intent.role_hint, ELEMENTS) == 4


def test_ignores_disabled_non_actionable_tasky_and_pointer_phrases():
    assert instant.match_element("click Submit", ELEMENTS) is None  # disabled
    assert instant.match_element("click Welcome", ELEMENTS) is None  # static text
    assert instant.match_element("click Search", ELEMENTS) is None  # text field (not pressable in Background)
    assert instant.match_element("click Export and save to Desktop", ELEMENTS) is None  # multi-step
    assert instant.match_element("click here", ELEMENTS) is None  # pointer click
    assert instant.match_element("click Nonexistent", ELEMENTS) is None


def test_re_resolution_tracks_shifted_element_id():
    shifted = {
        9: {"role": "button", "title": "Cancel", "x": 10, "y": 10, "w": 80, "h": 28},
        14: {"role": "button", "title": "Export", "x": 100, "y": 10, "w": 80, "h": 28},
    }
    intent = instant.match_element("click Export", ELEMENTS)
    assert intent is not None
    assert instant.resolve_element(intent.text, intent.role_hint, shifted) == 14


def _pressed(said, *names, off=()):
    table = {
        n: {"role": "link" if name.startswith("Insert.") else "button", "title": name, "enabled": name not in off}
        for n, name in enumerate(names, 1)
    }
    intent = instant.match_element(said, table)
    return intent and names[instant.resolve_element(intent.text, intent.role_hint, table) - 1]


def test_the_dots_of_a_menu_entry_are_part_of_its_name():
    both = ("Font", "Font...")
    for said in ("Font...", "Font…", "font ...", "Font….", "Font...?", "Font....", '"Font..."', "the Font... button"):
        assert _pressed(f"click {said}", *both) == "Font...", said
        assert _pressed(f"please click {said} please", *both) == "Font...", said
        assert _pressed(f"click {said}", *both, off=("Font...",)) is None, said
        assert _pressed(f"click {said}", "Font") is None, said
    for said in ("Font", "Font.", "Font?", '"Font"', "the Font button"):
        assert _pressed(f"click {said}", *both) == "Font", said
        assert _pressed(f"click {said}", "Font...") is None, said
    assert _pressed("click Save As...", "Save As …", "Save") == "Save As …"
    assert _pressed("click Save As...", "Save As...", "Save As…") is None  # two of them
    assert _pressed("click Save As...", "Save As!…") is _pressed("click Masse", "Maße") is None  # other names
    assert _pressed("click Insert Link...", "Insert...", "Insert Link...") == "Insert Link..."
