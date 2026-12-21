"""Regression tests for match_ax stopword control names and 'text field' phrases."""

from __future__ import annotations

from freefall.live.resolve import match_ax


def test_match_ax_rescues_controls_named_with_stopwords():
    cands = [
        {"role": "AXButton", "title": "TWO", "x": 96, "y": 68, "w": 40, "h": 40},
        {"role": "AXButton", "title": "ONE", "x": 81, "y": 70, "w": 40, "h": 40},
        {"role": "AXButton", "title": "Open", "x": 200, "y": 70, "w": 60, "h": 30},
        {"role": "AXButton", "title": "Cancel", "x": 280, "y": 70, "w": 60, "h": 30},
    ]
    hit_one = match_ax("ONE", cands)
    assert hit_one is not None and hit_one[0]["title"] == "ONE"

    hit_one_btn = match_ax("button ONE", cands)
    assert hit_one_btn is not None and hit_one_btn[0]["title"] == "ONE"

    hit_open = match_ax("Open button", cands)
    assert hit_open is not None and hit_open[0]["title"] == "Open"


def test_match_ax_matches_unlabeled_text_field_phrase_without_shadowing_named_text():
    unlabeled = [
        {"role": "AXTextField", "title": "", "x": 10, "y": 10, "w": 120, "h": 24},
        {"role": "AXButton", "title": "Submit", "x": 10, "y": 50, "w": 60, "h": 24},
    ]
    hit = match_ax("the text field", unlabeled)
    assert hit is not None and hit[0]["role"] == "AXTextField"

    hit_box = match_ax("text box", unlabeled)
    assert hit_box is not None and hit_box[0]["role"] == "AXTextField"

    # When a field is literally named "Text", it still wins over another text field.
    named = [
        {"role": "AXTextField", "title": "Title", "x": 10, "y": 10, "w": 120, "h": 24},
        {"role": "AXTextField", "title": "Text", "x": 10, "y": 50, "w": 120, "h": 24},
    ]
    hit_named = match_ax("text field", named)
    assert hit_named is not None and hit_named[0]["title"] == "Text"


def test_match_ax_matches_unlabeled_dropdown_and_list_without_penalizing_named_buttons():
    cands = [
        {"role": "AXPopUpButton", "title": "", "x": 10, "y": 10, "w": 150, "h": 24},
        {"role": "AXButton", "title": "Submit", "x": 10, "y": 50, "w": 60, "h": 24},
    ]
    for query in ("the list", "dropdown", "combobox"):
        hit = match_ax(query, cands)
        assert hit is not None and hit[0]["role"] == "AXPopUpButton", query

    # A button literally named "Reading List" must still match cleanly.
    with_named = [
        *cands,
        {"role": "AXButton", "title": "Reading List", "x": 10, "y": 90, "w": 100, "h": 24},
    ]
    hit_btn = match_ax("Reading List", with_named)
    assert hit_btn is not None and hit_btn[0]["title"] == "Reading List"
