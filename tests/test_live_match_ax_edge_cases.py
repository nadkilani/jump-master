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


def test_literal_names_take_priority_over_prefixes_and_role_only_matches():
    for name, other in (("Open", "Open All"), ("Dropdown", "Submit"), ("×", "Close All"), ("+", "Delete")):
        wrong = dict(role="button", title=other, y=1)
        right = dict(role="button", title=name, y=100)
        query = f"{name} button"
        hit = match_ax(query, [wrong, right])
        assert hit is not None and hit[0] is right
        assert match_ax(query, [wrong]) is None
        assert match_ax(query, [right, dict(right, y=150)]) is None


def test_stopwords_do_not_change_row_order_or_select_hidden_rows():
    rows = [dict(role="row", title=t, y=i * 30) for i, t in enumerate(("The first", "Next", "The third"))]
    assert match_ax("the second row", rows)[0] is rows[1]
    assert match_ax("second text field", [dict(role="field", title="Text", side="below")]) is None


def test_generic_controls_abstain_on_ambiguity_and_skip_browser_chrome():
    address = dict(role="combobox", title="Search with Google or enter address", y=5)
    page = dict(role="combobox", title="", y=50)
    assert match_ax("the list", [address, page])[0] is page
    assert match_ax("the list", [address]) is None
    assert match_ax("dropdown", [page, dict(page, y=70)]) is None
    fields = [dict(role="field", title=t) for t in ("Password", "Email")]
    assert match_ax("text field", fields) is None
    assert match_ax("text field", [dict(role="field", title="", secure=True)]) is None


def test_typographic_punctuation_accents_and_full_names_still_match():
    def b(title, y=10, role="button", **k):
        return dict(role=role, title=title, x=10, y=y, w=80, h=20, **k)

    assert match_ax("Don’t Save", [b("Save"), b("Don't Save", 50)])[0]["title"] == "Don't Save"
    assert match_ax("Save As…", [b("Save As..."), b("Cancel", 50)])[0]["title"] == "Save As..."
    assert match_ax("Résumé final", [b("Résumé final.docx", role="row"), b("Notes", 50, "row")])[0]["y"] == 10
    assert match_ax("second Télécharger button", [b("Télécharger"), b("Télécharger", 50)])[0]["y"] == 50
    assert match_ax("Télécharger", [b("Télécharger", 900, side="below")]) is not None
    assert match_ax("The One", [b("One"), b("The One", 50)])[0]["y"] == 50
    assert match_ax("Text Field", [b("", role="field"), b("Text Field", 50, "field")])[0]["y"] == 50


def test_a_whole_name_never_beats_the_control_it_labels_or_an_open_dialog():
    def c(title, role, y=10, **k):
        return dict(role=role, title=title, x=10, y=y, w=80, h=20, **k)

    field = c("Email (required)", "field", 40)
    assert match_ax("Email", [c("Email", "text"), field])[0] is field
    save = c("Save (Ctrl+S)", "button", 40)
    assert match_ax("Save", [c("Save", "text"), save])[0] is save
    links = [c("Result one", "link", 40), c("Result two", "link", 80)]
    assert match_ax("second result", [c("Second result", "text"), *links])[0] is links[1]
    asked = c("Delete file", "button", 80, layer="dialog")
    assert match_ax("Delete", [c("Delete", "button"), asked])[0] is asked
    here = c("Reports 2026", "row", 40)
    assert match_ax("Reports", [here, c("Reports", "row", 900, side="below")])[0] is here
