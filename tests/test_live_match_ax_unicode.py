"""Regression tests for Unicode, CJK, accented, and symbol button matching in match_ax."""

from __future__ import annotations

from freefall.live.resolve import match_ax, words


def _btn(title: str, x: int) -> dict:
    return {"role": "AXButton", "title": title, "x": x, "y": 40, "w": 60, "h": 28}


def test_words_preserves_unicode_and_accented_tokens():
    assert words("确定") == ["确定"]
    assert words("ヘルプ") == ["ヘルプ"]
    assert words("Télécharger") == ["télécharger"]
    assert words("ÖK Cancél") == ["ök", "cancél"]


def test_match_ax_resolves_cjk_katakana_accented_and_symbol_buttons():
    # Exact button set from MiniWoB++ unicode-test plus French/Cyrillic controls.
    cands = [
        _btn("ÖK", 10),
        _btn("Cancél", 80),
        _btn("♥♥♥", 150),
        _btn("确定", 220),
        _btn("取消", 290),
        _btn("ヘルプ", 360),
        _btn("Télécharger", 430),
        _btn("Закрыть", 500),
    ]
    for label in ("ÖK", "Cancél", "♥♥♥", "确定", "取消", "ヘルプ", "Télécharger", "Закрыть"):
        hit = match_ax(label, cands)
        assert hit is not None and hit[0]["title"] == label, f"failed to match {label!r}: {hit}"


def test_preserve_combining_marks_and_prefer_the_whole_label():
    assert words("Te\u0301le\u0301charger") == words("Télécharger")
    assert words("खोलें") != words("खेलें")
    for label, other in (("保存", "保存して閉じる"), ("删除", "删除全部"), ("खोलें", "खेलें")):
        exact = _btn(label, 40)
        longer = _btn(other, 10)
        assert match_ax(label, [longer, exact])[0] is exact
        assert match_ax(label, [longer]) is None
        assert match_ax(label, [exact, _btn(label, 110)]) is None
    assert match_ax("Te\u0301le\u0301charger", [_btn("Télécharger", 10)]) is not None


def test_ordinal_and_role_alone_cannot_identify_symbol():
    assert match_ax("second + button", [_btn("Save", 10), _btn("Delete", 90)]) is None
