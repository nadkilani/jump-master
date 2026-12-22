"""Resolve a spoken target ("the search field", "the second result") to a point.

Order, cheapest first:
1. the accessibility tree from the client (zero model cost, a few ms);
2. a grounding model on the newest frame (configurable: Gemini computer use,
   any vision model through a provider spec, or a local MLX/LM Studio server
   through `openai-compatible:` / `lmstudio:`).

The live model never sends raw coordinates it is unsure of: it names the
target and this module finds it.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import time
import unicodedata
from collections import deque
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Awaitable, Callable

from ..capture.ring import FrameRing
from ..commands import POINTER, Command, element_name, element_role, parse_line, quote
from ..elements import (
    ACTIONABLE,
    FRONT_NOT_ANSWERING,
    MAX_ELEMENTS,
    MAX_OUT_OF_VIEW,
    MAX_TEXT,
    PROMPT_VALUE_CHARS,
    ElementStore,
    ElementTable,
)
from ..providers.base import Message
from ..safety.gate import windows_app
from ..types import Frame

# The Mac client reports AX role names. The Rust clients (Windows, Linux) report
# their own short names (clients/windows/src/uia.rs `role`): both are listed,
# so a target matches in the accessibility tree on either and does not fall
# through to a model call.
TEXT_ROLES = {"AXTextField", "AXTextArea", "AXSearchField", "AXComboBox", "field", "combobox"}
BUTTON_ROLES = {
    "AXButton",
    "AXMenuButton",
    "AXPopUpButton",
    "AXLink",
    "AXCheckBox",
    "AXRadioButton",
    "AXTab",
    "AXMenuItem",
    "button",
    "link",
    "checkbox",
    "radio",
    "tab",
    "menuitem",
}
STATIC_TEXT = {"AXStaticText", "text"}
ROLE_WORDS: dict[str, set[str]] = {
    "field": TEXT_ROLES,
    "box": TEXT_ROLES,
    "input": TEXT_ROLES,
    "textbox": TEXT_ROLES,
    "searchbox": TEXT_ROLES,
    "bar": TEXT_ROLES,
    "button": BUTTON_ROLES,
    "link": {"AXLink", "link"},
    "checkbox": {"AXCheckBox", "checkbox"},
    "tab": {"AXTab", "AXRadioButton", "tab", "radio"},
    "menu": {"AXMenuItem", "AXMenuButton", "AXPopUpButton", "AXMenuBarItem", "menuitem"},
    # "the last row": a list or table line on either client.
    "row": {"AXRow", "AXCell", "row", "cell"},
}
ORDINALS = {
    "first": 1,
    "1st": 1,
    "second": 2,
    "2nd": 2,
    "third": 3,
    "3rd": 3,
    "fourth": 4,
    "4th": 4,
    "fifth": 5,
    "5th": 5,
    "sixth": 6,
    "6th": 6,
    "seventh": 7,
    "eighth": 8,
    "ninth": 9,
    "tenth": 10,
    "last": -1,
}
STOP = {
    "the",
    "a",
    "an",
    "on",
    "in",
    "of",
    "to",
    "at",
    "for",
    "please",
    "that",
    "this",
    "it",
    "one",
    "item",
    "element",
    "named",
    "called",
    "labeled",
    "with",
    "list",
    "page",
    "screen",
    "window",
    "click",
    "open",
    "press",
    "tap",
}
INTERACTIVE = (
    TEXT_ROLES
    | BUTTON_ROLES
    | STATIC_TEXT
    | {"AXCell", "AXRow", "AXMenuBarItem", "AXDisclosureTriangle", "AXImage"}
    | {"cell", "row", "slider", "image"}
)


_WORDS_RE = re.compile(r"[^\W_]+")


@lru_cache(maxsize=2048)
def _words_tuple(text: str) -> tuple[str, ...]:
    text = unicodedata.normalize("NFC", text.lower())
    if not text.isascii():
        # Python's word matcher excludes combining marks. Retain vowel
        # signs in scripts where NFC cannot compose them into one letter.
        tokens = "".join(ch if ch.isalnum() or unicodedata.category(ch).startswith("M") else " " for ch in text).split()
    else:
        tokens = _WORDS_RE.findall(text)
    return tuple(
        w[:-1] if w.isascii() and len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in tokens
    )


@lru_cache(maxsize=2048)
def _word_set(text: str) -> frozenset[str]:
    return frozenset(_words_tuple(text))


def words(text: str) -> list[str]:
    return list(_words_tuple(text))


@dataclass
class Found:
    x: int
    y: int
    label: str
    via: str  # "ax" | "grounder:<name>"
    ms: float
    score: float = 1.0
    role: str = ""
    # The element's rectangle (x, y, w, h) in the same pixels as x, y, when
    # it came from a listed or read element; None for a grounder's point.
    rect: tuple[int, int, int, int] | None = None
    # The element when it is scrolled out of view (LIST_OUT_OF_VIEW): x, y
    # are not on screen, and it is scrolled into view before a click.
    hidden: dict | None = None
    # Why there is no place to click (a row looked for by name in the app's
    # lists was found but could not be shown): x, y mean nothing then.
    error: str | None = None
    # The whole element, when it came from a listed or read one: the safety
    # gate reads the dialog it sits in.
    element: dict | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"x": self.x, "y": self.y, "label": self.label, "via": self.via, "ms": round(self.ms, 1)}


def candidate_text(c: dict) -> str:
    return " ".join(str(c.get(k) or "") for k in ("title", "label", "placeholder", "id", "value"))


def _visible_text(c: dict) -> str:
    return " ".join(str(c.get(k) or "") for k in ("title", "label", "placeholder", "value"))


def describe(c: dict) -> str:
    name = next((c[k] for k in ("title", "label", "placeholder", "id") if c.get(k)), "")
    return f"{c.get('role', '')} '{name}'".strip()


_SYNONYM_GROUPS = (
    {"close", "dismiss", "exit"},
    {"setting", "preference", "option", "gear"},
    {"search", "find", "filter"},
    {"next", "continue", "proceed"},
    {"back", "previou"},  # words("previous") -> "previou" (or "previous")
    {"back", "previous"},
    {"delete", "remove", "trash"},
    {"edit", "rename", "modify"},
    {"refresh", "reload"},
    {"maximize", "fullscreen"},
    {"minimize", "hide"},
)
_SYNONYMS: dict[str, set[str]] = {}
for _group in _SYNONYM_GROUPS:
    _stems = {w for raw in _group for w in words(raw)}
    for _stem in _stems:
        _SYNONYMS.setdefault(_stem, set()).update(_stems - {_stem})


def score_candidate(target_words: list[str], roles: set[str] | None, c: dict, synonyms: bool = False) -> float:
    if c.get("w", 1) <= 0 or c.get("h", 1) <= 0:
        return 0.0
    vis = _word_set(_visible_text(c))
    idw = _word_set(str(c.get("id") or "")) if c.get("id") else frozenset()
    if not target_words:
        s = 0.6 if roles else 0.0
    else:
        hit = 0.0
        for w in target_words:
            if w in vis or any(x.startswith(w) or w.startswith(x) for x in vis if len(x) > 2):
                hit += 1.0
            elif idw and (w in idw or any(x.startswith(w) or w.startswith(x) for x in idw if len(x) > 2)):
                # Internal AutomationId (e.g. System.FileName on Explorer's Name
                # header) ranks below visible text so a 1-of-2 id match cannot
                # beat or mask a visible row.
                hit += 0.85
            elif synonyms and _SYNONYMS.get(w, set()) & (vis | idw):
                hit += 0.85
        s = hit / len(target_words)
    role = c.get("role", "")
    if roles:
        s = s + 0.3 if role in roles else s * 0.5
    if role in STATIC_TEXT:
        s *= 0.8
    elif role not in INTERACTIVE:
        s *= 0.6
    return min(s, 1.0)


def _target_words(target: str) -> tuple[list[str], set[str] | None, int | None]:
    """A description's content words, the roles its role words name, and
    its ordinal ("second result")."""
    toks = words(target)
    ordinal = next((ORDINALS[t] for t in toks if t in ORDINALS), None)
    roles: set[str] | None = None
    for t in toks:
        if t in ROLE_WORDS:
            roles = (roles or set()) | ROLE_WORDS[t]
    content = [t for t in toks if t not in STOP and t not in ORDINALS and t not in ROLE_WORDS]
    return content, roles, ordinal


_PLAIN = {0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"', 0x2013: "-", 0x2014: "-", 0x2026: "...", 0xA0: " "}
_NO_SPACES = re.compile("[\u0900-\u0dff\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]")


def _title(c: dict) -> str:
    label = next((v for k in ("title", "label", "placeholder") if isinstance(v := c.get(k), str) and v.strip()), "")
    return " ".join(unicodedata.normalize("NFC", label.translate(_PLAIN).casefold()).split())


def _literal_control(
    name: str, description: str, roles: set[str] | None, candidates: list[dict], threshold: float
) -> tuple[dict, float] | None:
    """Require a unique whole display name. Never recover it from an id or typed value."""
    visible = [
        c
        for c in candidates
        if not c.get("side") and c.get("w", 1) > 0 and c.get("h", 1) > 0 and (not roles or c.get("role") in roles)
    ]

    exact = [c for c in visible if name and _title(c) == name]
    if exact:
        return (exact[0], 1.0) if len(exact) == 1 and threshold <= 1 else None
    if description in ("text field", "text box"):
        allowed = TEXT_ROLES
    elif description in ("list", "dropdown", "combobox"):
        allowed = {"AXPopUpButton", "AXComboBox", "combobox", "listbox"}
        if description == "list":
            allowed.update(("AXList", "list"))
    else:
        return None
    unnamed = [c for c in visible if c.get("role") in allowed and not _title(c) and not c.get("secure")]
    return (unnamed[0], 0.9) if len(unnamed) == 1 and threshold <= 0.9 else None


def match_ax(target: str, candidates: list[dict], threshold: float = 0.5) -> tuple[dict, float] | None:
    """Best AX candidate for a description, with ordinals ("second result")."""
    target = target.translate(_PLAIN)
    content, roles, ordinal = _target_words(target)
    whole = " ".join(unicodedata.normalize("NFC", target.casefold()).split())
    named = [
        c
        for c in candidates
        if whole and _title(c) == whole and c.get("w", 1) > 0 and c.get("h", 1) > 0 and not c.get("side")
    ]
    # One control with exactly this name. Never a caption, and never one
    # behind an open menu or dialog that has something close to the name.
    if (
        len(named) == 1
        and threshold <= 1
        and named[0].get("role") in INTERACTIVE - STATIC_TEXT
        and (named[0].get("layer") or not any(o.get("layer") and score_candidate(content, roles, o) for o in candidates))
    ):
        return named[0], 1.0
    if ordinal is not None and not content and re.search(r"[^\w\s.,!?]", target):
        # A role and a position alone cannot identify a symbol. Leave
        # ordinal descriptions with unhandled labels to the next resolver.
        return None
    if ordinal is None:
        literal = " ".join(unicodedata.normalize("NFC", target.casefold()).split())
        generic = literal.removeprefix("the ")
        phrase = generic
        parts = phrase.split()
        if len(parts) > 1 and parts[-1] in ROLE_WORDS:
            phrase = " ".join(parts[:-1])
        elif len(parts) > 1 and parts[0] in ROLE_WORDS:
            phrase = " ".join(parts[1:])
        # Do not send names recovered from stopwords or symbols through
        # prefix scoring. "Open" must never select "Open All".
        special = phrase in {"list", "dropdown", "combobox"} or generic in {"text field", "text box"}
        if special or _NO_SPACES.search(literal) or (not content and phrase not in ROLE_WORDS):
            return _literal_control(phrase, generic, roles, candidates, threshold)
    scored = [(score_candidate(content, roles, c), c) for c in candidates]
    scored = [(s, c) for s, c in scored if s > 0]
    best = max((s for s, _ in scored), default=0.0)
    if best < threshold:
        # Synonyms ("settings" for "Preferences") only when the words
        # themselves match nothing, so a direct name always wins, and only
        # for one clear candidate: two that fit as well are a question for
        # the chooser or the grounder, never a guess. No ordinals over them.
        if ordinal is not None or not any(w in _SYNONYMS for w in content):
            return None
        alias = [(score_candidate(content, roles, c, synonyms=True), c) for c in candidates]
        alias = [(s, c) for s, c in alias if s >= threshold]
        if not alias:
            return None
        top = max(s for s, _ in alias)
        winners = [(s, c) for s, c in alias if s >= top - 0.05]
        return (winners[0][1], winners[0][0]) if len(winners) == 1 else None
    if ordinal is None:
        # Equal matches: one on screen wins over one scrolled out of view
        # (LIST_OUT_OF_VIEW, marked with its side), what sits in an open
        # menu, popover, sheet or dialog wins (it is on top; the one behind
        # may be covered), then the higher.
        s, c = max(
            scored, key=lambda sc: (sc[0], not sc[1].get("side"), bool(sc[1].get("layer")), -sc[1].get("y", 0))
        )
        return c, s
    # Ordinals: among good matches, keep the most common role (rows of
    # results rather than the heading that also says "results"), then count
    # in reading order. Only what is on screen is counted.
    group = [(s, c) for s, c in scored if s >= best - 0.15 and not c.get("side")]
    if not group:
        return None
    counts: dict[str, int] = {}
    for _, c in group:
        counts[c.get("role", "")] = counts.get(c.get("role", ""), 0) + 1
    role = max(counts, key=lambda r: (counts[r], r in INTERACTIVE and r not in STATIC_TEXT))
    group = sorted(
        (c for _, c in group if c.get("role", "") == role), key=lambda c: (round(c.get("y", 0) / 8), c.get("x", 0))
    )
    i = len(group) - 1 if ordinal == -1 else ordinal - 1
    if i >= len(group):
        return None
    return group[i], best


# A row or cell of a list. In a list that makes its rows only when they are
# scrolled to (File Explorer's), a row the model names that is not on screen
# has no element at all, and a row that shows with some of its words
# ("jm-file-001.txt" for "jm-file-140.txt") is only the nearest guess.
ITEM_ROLES = {"row", "cell", "AXRow", "AXCell"}


def weak_row(target: str, c: dict) -> bool:
    """Whether `c`, the best match for `target`, is a list row that lacks
    some of the target's words: the row meant may be one the list has
    scrolled away (looked for by name, LIST_OUT_OF_VIEW). Also a field
    matched by part of its value (a row's cell). Never for a button or a
    field matched by its name, and never with an ordinal ("the second row")."""
    content, _, ordinal = _target_words(target)
    if ordinal is not None or not content:
        return False
    name = element_name(c)
    if c.get("role") in ITEM_ROLES:
        return score_candidate(content, None, {"role": "row", "title": name}) < 1.0
    # A control matched only in part through its value, help text (label) or
    # automation id rather than its visible name: File Explorer's details view
    # gives `field "Name" = "jm-file-140.txt"` for each row and `button "Name"`
    # with a file-name id/label on the header. Weak when the words came from
    # those extra fields, not the name, and not all of them matched.
    by_name = score_candidate(content, None, {"role": "row", "title": name})
    by_all = score_candidate(content, None, {**c, "role": "row"})
    return by_name < by_all < 1.0


def tied_rows(target: str, best: dict, candidates: list[dict]) -> list[str]:
    """The names of the rows among `candidates` that fit `target` as well
    as `best`, a weak match (weak_row), does: `best` itself and every other
    row or row's cell with the same share of the target's words."""
    content, _, _ = _target_words(target)

    def fit(c: dict) -> tuple[float, str]:
        name = element_name(c)
        value = c.get("value")
        if c.get("role") in ITEM_ROLES:
            return score_candidate(content, None, {"role": "row", "title": name}), name
        if isinstance(value, str) and value and value != name:
            return score_candidate(content, None, {"role": "row", "title": value}), value
        return 0.0, name

    top, _ = fit(best)
    if top <= 0.0:
        return [element_name(best)]
    names: list[str] = []
    for c in candidates:
        s, n = fit(c)
        if s >= top - 0.05 and n not in names:
            names.append(n)
    return names or [element_name(best)]


def _same_name(a: str, b: str) -> bool:
    return " ".join(a.lower().split()) == " ".join(b.lower().split())


def pick_item(target: str, names: list[str] | tuple[str, ...], threshold: float = 0.5) -> str | None:
    """The one item name among a list's that `target` means: the same name
    (case and spacing ignored), else the best by the resolver's own word
    scoring (score_candidate, as match_ax counts words) when it reaches
    `threshold` and no other name scores as well. None for an ordinal or
    two names that fit as well: a question for the model, never a guess."""
    same = [n for n in names if _same_name(n, target)]
    if same:
        return same[0]
    content, roles, ordinal = _target_words(target)
    if ordinal is not None or not content:
        return None
    scored = sorted(
        ((score_candidate(content, roles, {"role": "row", "title": n}), n) for n in names),
        key=lambda sn: -sn[0],
    )
    if not scored or scored[0][0] < threshold:
        return None
    if len(scored) > 1 and scored[1][0] >= scored[0][0] - 0.05:
        return None
    return scored[0][1]


_SAID_CLICK = re.compile(r'\s*say\s+"\s*(click\s+\d+\s+\d+)\s*"\s*$', re.I)


class ProviderGrounder:
    """Ask a vision model for one `click X Y` line on the newest frame.

    Works with `gemini-computer-use:<model>` (native computer-use actions on
    a 0-999 grid, mapped back to frame pixels by the adapter), any provider
    that takes images, and local servers (MLX via `mlx_vlm.server` or LM
    Studio) through `openai-compatible:` / `lmstudio:` specs.
    """

    def __init__(self, spec: str, config):
        from ..providers import get_provider

        self.spec = spec
        self.provider = get_provider(spec, config)
        self.name = spec
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0

    async def locate(self, target: str, frame: Frame) -> tuple[int, int] | None:
        from ..commands import GRID, NORM1000, coordinate_space, grid_to_frame
        from ..providers.cutoff import ReplyCutOff

        grid = coordinate_space(self.provider) == NORM1000  # e.g. Gemini models point on a 0-1000 grid
        # A computer-use model points on its own grid and its adapter maps the
        # action to pixels. Asked for pixels it sometimes answers in text on
        # the grid instead, which the adapter can only pass on as a say line.
        native = getattr(self.provider, "native_grid", False) is True
        units = (
            f"on a 0-{GRID} grid (0 0 top-left, {GRID} {GRID} bottom-right)"
            if grid or native
            else f"in screenshot pixels (the screenshot is {frame.width}x{frame.height})"
        )
        prompt = (
            f"Click the center of: {target}.\n"
            f'Reply with exactly one line `click X Y` {units}, or `say "not found"` if it is not visible.'
        )
        msgs = [
            Message("system", "You are a GUI grounding model. Output one command line only."),
            Message("user", prompt),
        ]
        text = ""
        self.calls += 1
        try:
            async for chunk in self.provider.stream(msgs, images=[frame], max_tokens=200):
                text += chunk
        except ReplyCutOff:
            # Cut at the token limit: the last line may be unfinished (`click 41`
            # for `click 412 230`), so only the complete lines count.
            text = text.rpartition("\n")[0]
        t = getattr(self.provider, "timing", None)
        self.input_tokens += getattr(t, "input_tokens", 0) or 0
        self.output_tokens += getattr(t, "output_tokens", 0) or 0
        def point(line: str, on_grid: bool) -> tuple[int, int] | None:
            if on_grid:
                p = parse_line(line, width=GRID + 1, height=GRID + 1)
                p = grid_to_frame(p, frame.width, frame.height) if isinstance(p, Command) else p
            else:
                p = parse_line(line, width=frame.width, height=frame.height)
            if isinstance(p, Command) and p.verb in POINTER and "x" in p.args:
                return int(p.args["x"]), int(p.args["y"])
            return None

        for line in text.splitlines():
            found = point(line, grid)
            if found is None and native:
                # The model's answer as text: `say "click 391 505"`, on its grid.
                said = _SAID_CLICK.match(line)
                found = point(said.group(1), True) if said else None
            if found is not None:
                return found
        return None


AxQuery = Callable[[], Awaitable[list[dict] | None]]
# Scroll one element of an answer's out_of_view into view: the answer read
# after it, with `revealed` or `reveal_error` set (Session.ax_reveal).
AxReveal = Callable[[dict], Awaitable[Any]]
# Look for an item by exact name in the app's virtualized lists and scroll it
# into view: the answer read after it (Session.ax_find_item).
AxFindItem = Callable[[str], Awaitable[Any]]
# The caller's look in those lists for a target the screen does not hold
# (find's `virtual`): the target and the row that matched it only in part,
# if any. A Found to use (one with `error` set: nothing to click), or None
# to go on as without it.
VirtualLookup = Callable[[str, "dict | None"], Awaitable["Found | None"]]
AX_POLL_S = 0.25

# ---------------------------------------------------------------- screen list
# During Live the model is sent a numbered list of what is on screen as
# context that starts no turn (LiveBackend.send_context), so it can write
# `click #12` and the agent clicks without a lookup or a model call.
LIST_HEADER = "[Screen list] What is on screen now:"
DIFF_HEADER = "[Screen changes] Controls changed since the last list (unchanged numbers still apply):"
LIST_EMPTY = "(nothing listed)"
# On the header line when the app has more than the list holds: the client gives
# at most MAX_ELEMENTS (controls first, so a busy page loses its text) and this
# list is capped too. Without it an inbox of 25 mails came as 21 and no preview
# text, and nothing told the model there was more.
LIST_PARTIAL = (
    " (Only part of it: there is more than fits here. Scroll to read on, and never say from this list alone "
    "that something is missing or that a count is complete.)"
)
# Under the header when drawn_document says so; the picture goes out with it.
LIST_DRAWN = (
    "This list does not hold what is written in the document in front, only the controls around it: "
    "read the document in the picture of the screen."
)
LIST_MAX_LINES = 150
LIST_MAX_CHARS = 6000
LIST_NAME_CHARS = PROMPT_VALUE_CHARS  # 60
# What a line of text says, and what a field holds, is read from the list
# alone while the picture stays with the client (LIVE_FRAMES_WITH_LIST off):
# cut at 60, a note's third sentence was never seen (10 of 10 tries). Longer
# for text and values, and a cut there is marked so the model knows there is
# more. The name of a control is cut as before.
LIST_TEXT_CHARS = 240
LIST_CUT_MARK = "\u2026"
LIST_KEEP = 5  # lists sent that a number is still looked up in
# Off until it is measured against a real Live model: every accuracy and speed
# figure we have was taken with whole lists, and a model that has to apply
# changes to an earlier list in its head may pick the wrong number.
LIST_DIFFS = False
DIFF_MIN_ENTRIES = 12  # small lists are already cheap; real apps (12+ controls) stream diffs
DIFF_MAX_STREAK = 8    # resend a full list periodically so context compression never drifts
# Worth acting on or reading. A document is the text area of an editor
# (Notepad, Word) or a web page as a whole: one line, so the model knows a
# place to type exists and can click into it. On the Windows runner Notepad's
# list held its menus and status bar and nothing for the text area.
LIST_ROLES = ACTIONABLE | INTERACTIVE | {"document"}
KNOWN_FRESH_S = 1.5  # elements read by ax.query count as the screen now for this long
# Rows, links, buttons and fields the app has but that are scrolled out of
# view are listed too, after everything on screen and marked "(below, out of
# view)", and a click on one scrolls it into view first. On: with
# gemini-live-1, "Click Zebra settings" with the row below the fold was right
# in 20 of 20 tries against 6 of 10 without, in about 0.9 s from the end of
# speech against 4.6 s, and 49 of 50 other requests on real Windows lists
# stayed right. FREEFALL_LIST_OUT_OF_VIEW=0 turns it off (read once, here):
# then nothing is asked of the client and no list changes.
LIST_OUT_OF_VIEW = True
if os.environ.get("FREEFALL_LIST_OUT_OF_VIEW", "").strip() == "0":
    LIST_OUT_OF_VIEW = False
# Mark what sits inside a web page or document: `#43 link "Jump to the end"
# (in page)`. On a real Edge list the model took "open the link" to mean the
# address bar or the browser's own "Manage favorites now" link in 10 of 10
# tries; the page's link was one line among fifty with nothing to tell it
# apart. Off: measured with gemini-live-1 on real Edge, Chrome and Firefox
# lists, "open the link" was right in 27 of 60 tries with the mark and 46 of
# 60 without. FREEFALL_LIST_PAGE_MARK=1 turns it on (read once, here).
LIST_PAGE_MARK = False
if os.environ.get("FREEFALL_LIST_PAGE_MARK", "").strip() == "1":
    LIST_PAGE_MARK = True
PAGE_MIN_PX = 200  # a document smaller than this each way is a field, not a page
# The browser's address bar is listed with the page's address as its value:
# `#34 field "Address and search bar" = "example.com/page"`. Asked to "open
# the link", gemini-live-1 opened or submitted that value in every one of its
# failures (about a quarter of 60 tries on real Edge, Chrome and Firefox
# lists). So the bar is listed without its value, and a text line that only
# repeats the address is left out. Measured on Firefox, 20 tries each way,
# alternating: right in 20 without the value against 15 with it; Edge and
# Chrome were 20 of 20 either way, and "what page am I on" and "go to example
# dot com" stayed 10 of 10. FREEFALL_LIST_ADDRESS_VALUE=1 lists the value
# again (read once, here).
LIST_ADDRESS_VALUE = False
if os.environ.get("FREEFALL_LIST_ADDRESS_VALUE", "").strip() == "1":
    LIST_ADDRESS_VALUE = True
# Tell the Live model it can wait in an act for something to appear: `wait
# @"OK" 30`, then `click @"OK"`. Asked to "click OK when the dialog shows up",
# gemini-live-1 answered that it would keep an eye out and never acted in 10
# of 10 tries, because it only gets a turn when the user speaks. On: with the
# line in the prompt it was right in 8 of 10 with the dialog 3 s later and 5
# of 5 at 10 s and at 25 s, the click landing 0.03 s after the dialog was
# listed; the service kept a tool call open for 24 s without complaint; and
# across the scorecard (148 of 150) the model waited in that task only. The
# line works whatever this says; this only puts it in the prompt.
# FREEFALL_LIVE_WAIT_FOR=0 leaves it out (read once, here).
LIVE_WAIT_FOR = True
if os.environ.get("FREEFALL_LIVE_WAIT_FOR", "").strip() == "0":
    LIVE_WAIT_FOR = False
# When the Live model answers a request with words of agreement and sends no
# tool call ("Sure, on it..." and nothing happens), tell it once so it acts.
# In 410 saved runs that was 13 of 44 misses; a rule of "no tool call, the
# reply opens with a word of agreement, and it is not a question" fit 12 of
# the 13 and none of the 26 turns where saying something and doing nothing
# was right (answers, stops, questions back). Measured live on gemini-live-1:
# the first version sent 100 of 102 notes after the act had run (the model
# speaks its confirmation as a turn of its own). The second, which asks
# whether a tool call came for this request, sent 6 notes in 100 runs, none
# after an act, nothing done twice, and the model then acted in 3 of the 5
# turns that needed it; the whole scorecard with it on at n=5 was 150/150.
# FREEFALL_LIVE_NUDGE=0 turns it off (read once, here).
LIVE_NUDGE = True
if os.environ.get("FREEFALL_LIVE_NUDGE", "").strip() == "0":
    LIVE_NUDGE = False
# The Live model sometimes hears a request and returns nothing at all: no
# voice and no tool call. In three scorecard passes on gemini-live-1 (2a524a6,
# ad045bf, 7b25bda) that was 9 of the 900 tries, and in each one the service
# had sent the words of the request. A few seconds after the last words with
# no answer of any kind, the model is told once what was said. In those
# passes no tool call came before the words it answered, and 99 of 100 first
# tool calls came within 2.5 s of the last words.
# Scored on e872aaa (18 December 2026): in 200 tries with a 9 s wait the note
# went out twice and the model then acted, right both times, and three silent
# tries got no note for a reason not found. On 20 tries of speech meant for
# someone else the note went out every time and the model then spoke in 19,
# where with the note off it stayed quiet in 20 of 20. A reply to every aside
# in the room costs more than one silent turn in a hundred, so it is off.
# FREEFALL_LIVE_SILENT_NOTE=1 turns it on (read once, here).
LIVE_SILENT_NOTE = False
if os.environ.get("FREEFALL_LIVE_SILENT_NOTE", "").strip() == "1":
    LIVE_SILENT_NOTE = True
# Screen frames go to the Live model only while the screen list cannot stand
# in for them (no list yet, an empty one, or the app in front not answering).
# Round 19 on gemini-live-1, the client ending the turn: one frame in the
# context put the first tool call 0.75 s after the end of the turn instead of
# 0.46 s; the instruction, the tool list and the screen list each cost nothing
# measurable, and a low-resolution frame or one sent as a context image still
# cost 0.15 to 0.2 s. Frames still reach the resolver, `check` and the
# change gate; only the copy for the model is held back.
# FREEFALL_LIVE_FRAMES_WITH_LIST=1 sends every frame as before (read once, here).
LIVE_FRAMES_WITH_LIST = False
if os.environ.get("FREEFALL_LIVE_FRAMES_WITH_LIST", "").strip() == "1":
    LIVE_FRAMES_WITH_LIST = True
# Small slips in how the Live model writes a step (a stray quote after a
# number, two steps joined by a comma, a shortcut with no `press`) are read
# as the step they plainly are, where the line used to be refused and sent
# again. See tidy_line in agent.py for the forms and how often each was seen.
# FREEFALL_LIVE_TIDY_LINES=0 turns it off (read once, here).
LIVE_TIDY_LINES = True
if os.environ.get("FREEFALL_LIVE_TIDY_LINES", "").strip() == "0":
    LIVE_TIDY_LINES = False
_ADDRESS_NAME = re.compile(r"\baddress\b", re.I)
_ADDRESS_VALUE = re.compile(r"^(?:[a-z][a-z0-9+.-]*://|[a-z]:[/\\]|www\.|[\w-]+(?:\.[\w-]+)+(?:[/:?#]|$))", re.I)


def address_bar(c: dict) -> bool:
    """A browser's address bar showing an address: a field or combo box
    named for an address whose value is a web address or a file path, in one
    piece. Never a form's "Address" field holding "12 Main St"."""
    value = c.get("value")
    if element_role(c) not in ("field", "textfield", "combobox") or not isinstance(value, str):
        return False
    value = value.strip()
    return bool(_ADDRESS_NAME.search(element_name(c))) and " " not in value and bool(_ADDRESS_VALUE.match(value))
LIST_OUT_OF_VIEW_MAX = 60  # out-of-view entries in one list, at most (the client sends no more)


def centre(c: dict) -> tuple[int, int]:
    return int(c["x"] + c["w"] / 2), int(c["y"] + c["h"] / 2)


def rect_of(c: dict) -> tuple[int, int, int, int] | None:
    """An element's rectangle as whole pixels, or None when it has none."""
    try:
        x, y, w, h = (int(c[k]) for k in ("x", "y", "w", "h"))
    except (KeyError, TypeError, ValueError):
        return None
    return (x, y, w, h) if w > 0 and h > 0 else None


def clear_point(
    c: dict,
    elements: list[dict] | None,
    *,
    min_side: int = 6,
) -> tuple[int, int] | None:
    """Click point for `c`: exact center when unobstructed, else the center of
    the largest uncovered interior square (>= min_side px), or None when fully
    covered by a higher-layer overlay or overlapping interactive sibling."""
    r = rect_of(c)
    if r is None:
        return centre(c)
    tx, ty, tw, th = r
    cx, cy = int(tx + tw / 2), int(ty + th / 2)
    if not elements:
        return cx, cy

    c_layer = bool(c.get("layer"))
    c_name = " ".join(element_name(c).lower().split())
    occluders: list[tuple[int, int, int, int]] = []
    on_top: list[tuple[int, int, int, int]] = []
    inside: list[tuple[int, int, int, int]] = []  # a row's own buttons: never moved onto
    for o in elements:
        if o is c or not isinstance(o, dict) or o.get("side"):
            continue
        or_ = rect_of(o)
        if or_ is None or or_ == r:
            continue
        ox, oy, ow, oh = or_
        if ox + ow <= tx or ox >= tx + tw or oy + oh <= ty or oy >= ty + th:
            continue
        o_layer = bool(o.get("layer"))
        if o_layer and not c_layer:
            occluders.append(or_)
            on_top.append(or_)
            continue
        if o_layer != c_layer:
            continue
        role = o.get("role")
        if role not in INTERACTIVE or role in STATIC_TEXT:
            continue
        if c_name and " ".join(element_name(o).lower().split()) == c_name:
            continue
        o_contains_c = ox <= tx and oy <= ty and ox + ow >= tx + tw and oy + oh >= ty + th
        c_contains_o = tx <= ox and ty <= oy and tx + tw >= ox + ow and ty + th >= oy + oh
        if c_contains_o:
            inside.append(or_)
        elif not o_contains_c:
            occluders.append(or_)

    if not occluders or not any(ox <= cx < ox + ow and oy <= cy < oy + oh for ox, oy, ow, oh in occluders):
        return cx, cy

    taken = occluders + inside
    blocked = any(ox <= cx < ox + ow and oy <= cy < oy + oh for ox, oy, ow, oh in on_top)
    fallback = None if blocked else (cx, cy)
    if tw < min_side or th < min_side:
        return fallback
    step = 1 if tw * th <= 16384 else max(2, int(((tw * th) / 16384) ** 0.5) + 1)
    cols = tw // step
    rows = th // step
    need = max(1, (min_side + step - 1) // step)
    if cols < need or rows < need:
        return fallback

    prev = [0] * cols
    best_side = 0
    best_r = 0
    best_c = 0
    half = step // 2
    for row in range(rows):
        py = ty + row * step + half
        cur = [0] * cols
        for col in range(cols):
            px = tx + col * step + half
            if any(ox <= px < ox + ow and oy <= py < oy + oh for ox, oy, ow, oh in taken):
                continue
            val = 1 if row == 0 or col == 0 else 1 + min(prev[col], cur[col - 1], prev[col - 1])
            cur[col] = val
            if val > best_side:
                best_side = val
                best_r = row
                best_c = col
        prev = cur

    if best_side < need:
        return fallback
    sq_x = tx + (best_c - best_side + 1) * step
    sq_y = ty + (best_r - best_side + 1) * step
    sq_px = best_side * step
    return int(sq_x + sq_px // 2), int(sq_y + sq_px // 2)


# True while tool_draw looks up its targets (see aim).
DRAWING: ContextVar[bool] = ContextVar("live_drawing", default=False)


def aim(c: dict, elements: list[dict] | None) -> tuple[tuple[int, int] | None, str]:
    """Where a line aimed at `c` goes, or None and why it cannot. A click
    needs a clear spot (clear_point). A drawing marks the control itself: its
    centre, also when a part of it is covered, but not when none of it shows."""
    if not DRAWING.get():
        pt = clear_point(c, elements)
        return pt, "" if pt is not None else "is covered by another control on screen"
    on_top = [o for o in elements or () if isinstance(o, dict) and o.get("layer")]
    x, y = centre(c)
    if clear_point(c, on_top, min_side=1) is not None:
        return (x, y), ""
    over = "window"
    for o in on_top:
        r = rect_of(o)
        if r is not None and r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3]:
            over = o["layer"]
            break
    return None, f"is hidden behind an open {over}, so it cannot be marked until that is closed"


def _reading_order(c: dict) -> tuple[int, int]:
    return round(c.get("y", 0) / 8), c.get("x", 0)


def _usable(c: dict) -> bool:
    try:
        return c.get("role") in LIST_ROLES and c.get("w", 0) > 0 and c.get("h", 0) > 0 and "x" in c and "y" in c
    except TypeError:
        return False


@dataclass
class ListEntry:
    """One element in a list sent to the model. The number belongs to
    (role, name, occurrence): it stays with that element across lists."""

    n: int
    role: str  # element_role: "button", "textfield"
    name: str
    occurrence: int  # among elements with this role and name, in reading order
    count: int  # how many had this role and name when it was listed
    x: int
    y: int
    # Out of view when listed (LIST_OUT_OF_VIEW): "above", "below", "left"
    # or "right"; "" for an element on screen. Its numbers are its own.
    side: str = ""

    @property
    def key(self) -> tuple:
        if self.side:
            return (self.role, self.name, self.occurrence, self.side)
        return (self.role, self.name, self.occurrence)

    def describe(self) -> str:
        return f"{self.role} {quote(self.name[:LIST_NAME_CHARS])}" if self.name else self.role


def page_rects(elements: Any) -> list[tuple[int, int, int, int]]:
    """The rectangles of the web pages and documents among these elements,
    only while LIST_PAGE_MARK is on; [] otherwise."""
    if not LIST_PAGE_MARK:
        return []
    out = []
    for c in elements or ():
        if isinstance(c, dict) and _usable(c) and element_role(c) == "document":
            r = rect_of(c)
            if r is not None and r[2] >= PAGE_MIN_PX and r[3] >= PAGE_MIN_PX:
                out.append(r)
    return out


def in_page(c: dict, pages: list[tuple[int, int, int, int]]) -> bool:
    """Is this element inside one of the pages (its centre is), and not a
    page itself?"""
    if not pages or element_role(c) == "document":
        return False
    x, y = centre(c)
    return any(px <= x < px + pw and py <= y < py + ph for px, py, pw, ph in pages)


def _cut(text: str, limit: int, raw: str = "") -> str:
    """`text` at most `limit` characters long, marked where it was cut: here,
    or by the client, which ends a value at MAX_TEXT characters without a
    word (`raw`: the text as it came)."""
    if len(text) <= limit:
        return text + LIST_CUT_MARK if len(raw) == MAX_TEXT else text
    return text[:limit].rstrip() + LIST_CUT_MARK


def list_line(n: int, c: dict, side: str = "", page: bool = False) -> str:
    """`#12 button "Send"`, with value, (disabled) and (in open menu) as
    ElementTable.lines writes them, and no coordinates. `side`: listed out
    of view, `#57 row "Zebra settings" (below, out of view)`. `page`: inside
    a web page or document (LIST_PAGE_MARK), `#43 link "Jump" (in page)`."""
    from ..safety.injection import looks_like_injection, sanitize_screen_text

    raw_name = element_name(c)
    name = sanitize_screen_text(raw_name)
    role = element_role(c)
    line = f"#{n} {role}"
    if name:
        line += " " + quote(_cut(name, LIST_TEXT_CHARS, raw_name) if role in ("text", "document") else name[:LIST_NAME_CHARS])
    raw_value = c.get("value")
    value = sanitize_screen_text(raw_value) if isinstance(raw_value, str) else ""
    if value and value != name and (LIST_ADDRESS_VALUE or not address_bar(c)):
        line += " = " + quote(_cut(value, LIST_TEXT_CHARS, raw_value))
    if c.get("enabled") is False:
        line += " (disabled)"
    if c.get("layer"):
        line += f" (in open {c['layer']})"
    if page:
        line += " (in page)"
    if side:
        line += f" ({side}, out of view)"
    if looks_like_injection(raw_name) or (isinstance(raw_value, str) and looks_like_injection(raw_value)):
        line += " (untrusted text)"
    return line


# Apps whose document a list cannot carry (process names, as gate.windows_app
# spells them): Word gives the first 200 characters of its page, Excel's cells
# come by name without their value, a slide's text by the name of its box.
DRAWN_APPS = frozenset({"winword", "excel", "powerpnt"})
# Google's editors draw the document on a canvas: the list holds the menus and
# toolbar around it and none of its text. By the page's own title.
_DRAWN_PAGE = re.compile(r"- Google (?:Docs|Sheets|Slides)$", re.I)


def drawn_document(elements: list[dict], app: str | None) -> bool:
    """The list shows the controls around a document but not what is in it:
    the model needs the picture as well. An app or page that draws its
    document (DRAWN_APPS, _DRAWN_PAGE), or any document whose text the client
    cut. A page can only gain a picture by its title, never lose one."""
    if windows_app(app) in DRAWN_APPS:
        return True
    return any(
        isinstance(c, dict)
        and element_role(c) == "document"
        and (len(str(c.get("value") or "")) >= MAX_TEXT or bool(_DRAWN_PAGE.search(element_name(c).strip())))
        for c in elements
    )


def repeats_address(c: dict, addresses: list[str]) -> bool:
    """A text line that is the address bar's address again (Firefox lists
    it beside the bar), whole or cut short: with the bar's value not listed
    (LIST_ADDRESS_VALUE off) it is not listed either."""
    if element_role(c) != "text":
        return False
    name = element_name(c).strip()
    return len(name) >= 8 and any(a == name or a.startswith(name) or name.startswith(a) for a in addresses)


def out_of_view(elements: Any) -> list[dict]:
    """What an ax.query answer holds scrolled out of view (its
    `out_of_view`), only while LIST_OUT_OF_VIEW is on; [] otherwise and for
    anything else (a pushed table)."""
    if not LIST_OUT_OF_VIEW:
        return []
    hidden = getattr(elements, "out_of_view", None) or ()
    return [c for c in hidden if isinstance(c, dict) and c.get("side") and _usable(c) and element_name(c)]


def _keyed_out_of_view(hidden: list[dict]) -> list[tuple[tuple, int, dict]]:
    """(key, count of its role, name and side, element) for each element
    out of view, in the order given (nearest to the view first); occurrences
    counted in reading order among those with the same side."""
    seen: dict[tuple[str, str, str], int] = {}
    occ: dict[int, int] = {}
    for c in sorted(hidden, key=_reading_order):
        k = (element_role(c), element_name(c), c["side"])
        occ[id(c)] = seen.get(k, 0)
        seen[k] = occ[id(c)] + 1
    out = []
    for c in hidden:
        role, name, side = element_role(c), element_name(c), c["side"]
        out.append(((role, name, occ[id(c)], side), seen[(role, name, side)], c))
    return out


def _keyed(elements: list[dict]) -> list[tuple[tuple[str, str, int], int, dict]]:
    """(key, count of its role and name, element) for each usable element, in
    the order given; occurrences counted in reading order."""
    usable = [c for c in elements if isinstance(c, dict) and _usable(c)]
    seen: dict[tuple[str, str], int] = {}
    occ: dict[int, int] = {}
    for c in sorted(usable, key=_reading_order):
        rn = (element_role(c), element_name(c))
        occ[id(c)] = seen.get(rn, 0)
        seen[rn] = occ[id(c)] + 1
    out = []
    for c in usable:
        role, name = element_role(c), element_name(c)
        out.append(((role, name, occ[id(c)]), seen[(role, name)], c))
    return out


@dataclass
class SentList:
    t: float
    text: str
    entries: dict[int, ListEntry]


@dataclass
class ScreenList:
    """Numbers for the elements on screen, the lists sent, and the newest
    elements known (to confirm a number before acting on it)."""

    numbers: dict[tuple[str, str, int], int] = field(default_factory=dict)
    next_n: int = 1
    sent: deque = field(default_factory=lambda: deque(maxlen=LIST_KEEP))
    last_text: str = ""
    _last_lines: dict[int, str] = field(default_factory=dict)
    _diffs_since_full: int = 0

    @staticmethod
    def _parse_lines(text: str) -> dict[int, str]:
        out: dict[int, str] = {}
        for line in text.splitlines()[1:]:
            if line.startswith("#"):
                head = line.split(" ", 1)[0][1:]
                if head.isdigit():
                    out[int(head)] = line
        return out

    @staticmethod
    def changed_lines(before: dict[int, str], now: dict[int, str]) -> list[str]:
        """What differs between two lists, by number: `+` a new line, `~` a
        line that reads differently, `- #n` one that is gone."""
        changes: list[str] = []
        for n, line in now.items():
            prev = before.get(n)
            if prev is None:
                changes.append("+ " + line)
            elif prev != line:
                changes.append("~ " + line)
        changes.extend(f"- #{n}" for n in before if n not in now)
        return changes

    def lines_of(self, text: str) -> dict[int, str]:
        """The numbered lines of a list text, by number."""
        return self._parse_lines(text)

    def build(
        self, elements: list[dict], *, not_answering: bool = False, drawn: bool = False
    ) -> tuple[str, dict[int, ListEntry]]:
        """The list text for these elements, and its entries by number.
        Numbers are reused for an element seen before (same role, name and
        occurrence); new ones count up. With LIST_OUT_OF_VIEW on, what an
        ax.query answer holds out of view follows everything on screen,
        nearest first in the room the list has left, so it never pushes an
        element on screen out. `not_answering`: the app in front did not
        answer the client (its table's `front_unread`), so the list holds
        the taskbar alone; one line under the header says so, and the model
        waits instead of acting on the taskbar or calling a control gone.
        When the app has more than the list holds, the header line says so
        (LIST_PARTIAL): the client's answer was full, or this list is.
        `drawn`: one line says the document in front is in the picture only
        (drawn_document)."""
        lines: list[str] = []
        entries: dict[int, ListEntry] = {}
        size = len(LIST_HEADER) + len(LIST_PARTIAL)
        partial = len(elements) >= MAX_ELEMENTS or len(getattr(elements, "out_of_view", ())) >= MAX_OUT_OF_VIEW
        pages = page_rects(elements)
        addresses = [] if LIST_ADDRESS_VALUE else [c["value"].strip() for c in elements if address_bar(c)]
        for key, count, c in _keyed(elements):
            if len(lines) >= LIST_MAX_LINES:
                partial = True
                break
            if addresses and repeats_address(c, addresses):
                continue
            n = self.numbers.get(key)
            line = list_line(n or self.next_n, c, page=in_page(c, pages))
            if size + 1 + len(line) > LIST_MAX_CHARS:
                partial = True
                break
            if n is None:
                n = self.next_n
                self.next_n += 1
                self.numbers[key] = n
            x, y = centre(c)
            entries[n] = ListEntry(n, key[0], key[1], key[2], count, x, y)
            lines.append(line)
            size += 1 + len(line)
        else:
            # Only when everything on screen is in: the list was not cut.
            hidden: list[tuple[str, dict]] = []
            for key, count, c in _keyed_out_of_view(out_of_view(elements))[:LIST_OUT_OF_VIEW_MAX]:
                if len(lines) + len(hidden) >= LIST_MAX_LINES:
                    partial = True
                    break
                n = self.numbers.get(key)
                # What is scrolled out of a page is in that page: the page's
                # rectangle is its view, so go by the scrolling side alone.
                line = list_line(n or self.next_n, c, c["side"], page=bool(pages) and element_role(c) != "document")
                if size + 1 + len(line) > LIST_MAX_CHARS:
                    partial = True
                    break
                if n is None:
                    n = self.next_n
                    self.next_n += 1
                    self.numbers[key] = n
                x, y = centre(c)
                entries[n] = ListEntry(n, key[0], key[1], key[2], count, x, y, side=c["side"])
                hidden.append((line, c))
                size += 1 + len(line)
            # Read top to bottom: what is above the view, then what is below.
            hidden.sort(key=lambda lc: _reading_order(lc[1]))
            lines.extend(line for line, _ in hidden)
        if len(self.numbers) > 20 * LIST_MAX_LINES:
            # A long session: keep the numbers of what was listed lately.
            keep = {e.key for s in self.sent for e in s.entries.values()} | {e.key for e in entries.values()}
            self.numbers = {k: v for k, v in self.numbers.items() if k in keep}
        header = LIST_HEADER + LIST_PARTIAL if partial else LIST_HEADER
        head = [header, *([FRONT_NOT_ANSWERING] if not_answering else []), *([LIST_DRAWN] if drawn else [])]
        return "\n".join([*head, *(lines or [LIST_EMPTY])]), entries

    def format_update(self, full_text: str, entries: dict[int, ListEntry]) -> str:
        """Return a compact `[Screen changes]` diff when the previous list was
        substantial and few controls changed; otherwise return `full_text`."""
        if (
            not LIST_DIFFS
            or not self.sent
            or not self._last_lines
            or len(entries) < DIFF_MIN_ENTRIES
            or len(self._last_lines) < DIFF_MIN_ENTRIES
            or self._diffs_since_full >= DIFF_MAX_STREAK
        ):
            return full_text
        changes = self.changed_lines(self._last_lines, self._parse_lines(full_text))
        # The app in front stopped or started answering: the whole list, so
        # the line that says so goes out or is gone with it.
        busy = FRONT_NOT_ANSWERING in full_text.splitlines()
        if busy != (FRONT_NOT_ANSWERING in self.last_text.splitlines()):
            return full_text
        if not changes:
            return full_text
        diff_text = "\n".join([DIFF_HEADER, *([FRONT_NOT_ANSWERING] if busy else []), *changes])
        return diff_text if len(diff_text) < len(full_text) * 0.6 else full_text

    def record(self, text: str, entries: dict[int, ListEntry], t: float, *, is_diff: bool = False) -> None:
        self.sent.append(SentList(t, text, entries))
        self.last_text = text
        self._last_lines = self._parse_lines(text)
        self._diffs_since_full = self._diffs_since_full + 1 if is_diff else 0

    def entry(self, n: int) -> ListEntry | None:
        """Number n in the newest list sent that has it."""
        for s in reversed(self.sent):
            if n in s.entries:
                return s.entries[n]
        return None

    @property
    def newest(self) -> dict[int, ListEntry]:
        return self.sent[-1].entries if self.sent else {}


def confirm(entry: ListEntry, elements: list[dict]) -> dict | None:
    """The element a list entry stands for among the newest elements: same
    role and name; when several, the same occurrence if as many are there as
    when it was listed, else the one nearest where it was. An entry listed
    out of view stands only for an element on the same side."""
    same = sorted(
        (
            c
            for c in elements
            if isinstance(c, dict)
            and _usable(c)
            and (element_role(c), element_name(c)) == (entry.role, entry.name)
            and (c.get("side") or "") == entry.side
        ),
        key=_reading_order,
    )
    if not same:
        return None
    if len(same) == entry.count and entry.occurrence < len(same):
        return same[entry.occurrence]
    return min(same, key=lambda c: abs(centre(c)[0] - entry.x) + abs(centre(c)[1] - entry.y))


def confirm_same(entry: ListEntry, c: dict) -> bool:
    """Whether `c` has the role and name of a list entry."""
    return _usable(c) and (element_role(c), element_name(c)) == (entry.role, entry.name)


_ROLE_NAME = re.compile(r"""^\s*([A-Za-z][A-Za-z ]{0,30}?)\s+(?:"((?:[^"\\]|\\.)+)"|'([^']+)')\s*$""")


def role_and_name(desc: str) -> tuple[str, str] | None:
    """`button 'Send'` or `button "Send"` -> ("button", "Send")."""
    m = _ROLE_NAME.match(desc)
    if not m:
        return None
    name = m.group(2) if m.group(2) is not None else m.group(3)
    return m.group(1).strip().lower(), name.replace('\\"', '"').replace("\\\\", "\\")


def by_role_and_name(role: str, name: str, elements: list[dict]) -> dict | None:
    """An element whose role is `role` (the model's word or ours) and whose
    name is `name`, case and spacing ignored."""
    want = " ".join(name.lower().split())
    raw = ROLE_WORDS.get(role)
    hits = [
        c
        for c in elements
        if isinstance(c, dict)
        and _usable(c)
        and " ".join(element_name(c).lower().split()) == want
        and (element_role(c) == role or (raw is not None and c.get("role") in raw))
    ]
    return min(hits, key=_reading_order) if hits else None


class Resolver:
    """Tiers: AX fuzzy match (free, ms) -> a choice question over the numbered
    AX table (Decisions API, text only) -> pixel grounder on the frame."""

    def __init__(
        self,
        ax_query: AxQuery | None,
        grounder: ProviderGrounder | None,
        frame: Callable[[], Frame | None],
        chooser=None,
        max_choices: int = 40,
        *,
        elements: ElementStore | None = None,
        ring: FrameRing | None = None,
        ax_out_of_view: AxQuery | None = None,
        ax_reveal: AxReveal | None = None,
        ax_find_item: AxFindItem | None = None,
    ):
        self.ax_query = ax_query
        # The same question that also asks what is out of view, and the one
        # that scrolls an element into view: used only with LIST_OUT_OF_VIEW.
        self.ax_out_of_view = ax_out_of_view
        self.ax_reveal = ax_reveal
        # Also only with LIST_OUT_OF_VIEW: a row looked for by name in the
        # app's lists that make their rows only when scrolled to.
        self.ax_find_item = ax_find_item
        self.elements = elements
        self.ring = ring  # a changed frame wakes a pending AX retry
        self.grounder = grounder
        self.frame = frame
        self.chooser = chooser  # a Decider; None disables the choice tier
        self.max_choices = max_choices
        self.stats = {"ax": 0, "ax_known": 0, "ax_choice": 0, "grounder": 0, "grounder_cache": 0, "miss": 0, "list": 0, "weak_tie": 0}
        self.screen = ScreenList()
        # The newest elements an ax.query returned, when (time.monotonic), and
        # the ring's changed-frame count at that read.
        self._seen: list[dict] | None = None
        self._seen_t = -1e9
        self._seen_changes = 0
        # What the newest answer that asked held out of view (LIST_OUT_OF_VIEW).
        self._hidden: list[dict] = []
        # Frame-scoped grounding cache: (sha256(frame.jpeg), {normalized_target: (x, y)}).
        self._ground_cache: tuple[bytes, dict[str, tuple[int, int]]] | None = None

    def _note(self, cands: list[dict] | None) -> None:
        if cands is not None:
            self._seen, self._seen_t = cands, time.monotonic()
            self._seen_changes = self.ring.changes if self.ring is not None else 0
            if self.lists_out_of_view:
                self._hidden = out_of_view(cands)

    @property
    def lists_out_of_view(self) -> bool:
        """LIST_OUT_OF_VIEW is on and the session can ask for it."""
        return LIST_OUT_OF_VIEW and self.ax_out_of_view is not None

    def hidden(self) -> list[dict]:
        """What the newest answer that asked held scrolled out of view."""
        return list(self._hidden) if self.lists_out_of_view else []

    async def _ask(self) -> list[dict] | None:
        if self.lists_out_of_view:
            return await self.ax_out_of_view()
        return await self.ax_query()

    @property
    def finds_items(self) -> bool:
        """LIST_OUT_OF_VIEW is on and the session can look for a row by name
        in the app's lists."""
        return self.lists_out_of_view and self.ax_find_item is not None

    async def find_item(self, name: str):
        """Have the client look for an item named exactly `name` in the app's
        virtualized lists and scroll it into view. Its answer (the elements
        after it, with `revealed`, or `reveal_error` and, when no list has
        the name, `item_names`), noted as the newest; None when it gave none."""
        if not self.finds_items:
            return None
        answer = await self.ax_find_item(name)
        self._note(answer)
        # Why the last lookup showed no row, for the error a weak match
        # that is not clicked gives.
        self.lookup_note = "the client gave no answer" if answer is None else (answer.reveal_error or "")
        return answer

    async def reveal(self, c: dict):
        """Have the client scroll `c`, one of hidden(), into view. Its answer
        (the elements after the scroll, with `revealed` or `reveal_error`),
        noted as the newest; None when it gave none."""
        if self.ax_reveal is None:
            return None
        answer = await self.ax_reveal(c)
        self._note(answer)
        return answer

    def known(self, *, fresh_s: float | None = KNOWN_FRESH_S) -> list[dict] | None:
        """The newest elements known without asking the client: the pushed
        table for the newest frame's size, else what the last ax.query
        returned (only while younger than `fresh_s`, when given)."""
        if self.elements is not None and self.elements.latest is not None:
            f = self.frame()
            t = self.elements.latest
            if f is None or t.fits(f.width, f.height):
                return list(t.elements.values())
        return self._recent_query(fresh_s)

    def _recent_query(self, fresh_s: float | None) -> list[dict] | None:
        """Recheck a direct query without falling back to a pushed table."""
        if self._seen is None:
            return None
        if fresh_s is not None and (
            time.monotonic() - self._seen_t > fresh_s
            or (self.ring is not None and self.ring.changes != self._seen_changes)
        ):
            return None
        return self._seen

    async def refresh(self) -> list[dict] | None:
        """Ask the client for its elements now (the same ax.query find uses)."""
        if self.ax_query is None:
            return None
        cands = await self._ask()
        self._note(cands)
        return cands

    async def current(self) -> list[dict] | None:
        """The newest elements, read again when what is known is stale."""
        known = self.known()
        if known is not None:
            return known
        return await self.refresh()

    def _found(
        self, c: dict, via: str, t0: float, score: float, *, elements: list[dict] | None = None
    ) -> Found:
        pt, why = aim(c, elements) if elements and not c.get("side") else (centre(c), "")
        if pt is None:
            return Found(
                -1,
                -1,
                describe(c),
                via,
                (time.perf_counter() - t0) * 1000,
                score,
                c.get("role", ""),
                rect_of(c),
                error=f"{describe(c)} {why}",
            )
        return Found(
            pt[0],
            pt[1],
            describe(c),
            via,
            (time.perf_counter() - t0) * 1000,
            score,
            c.get("role", ""),
            rect_of(c),
            c if c.get("side") else None,
            element=c,
        )

    async def _choose(self, target: str, cands: list[dict]) -> dict | None:
        from ..decide.base import Question

        usable = [c for c in cands if c.get("w", 0) > 0 and c.get("h", 0) > 0][: self.max_choices]
        if not usable:
            return None
        # Reading order, numbered, so "second" and "below X" are answerable.
        usable.sort(key=lambda c: (round(c.get("y", 0) / 8), c.get("x", 0)))
        options = [
            f"{i + 1}. {describe(c)}" + (f" = {c['value'][:40]!r}" if c.get("value") else "")
            for i, c in enumerate(usable)
        ]
        options.append("none of these")
        q = Question(
            name="target",
            kind="choice",
            instructions=f"Elements of the app on screen, in reading order (top to bottom). Which one does the user mean by: {target!r}?",
            options=options,
        )
        try:
            async with asyncio.timeout(6):
                answers = await self.chooser.decide([q])
        except Exception:
            return None
        a = answers[0] if answers else None
        if a is None or not a.choice or a.choice == "none of these":
            return None
        p = (a.probabilities or {}).get(a.choice, a.confidence if a.confidence is not None else 1.0)
        if p is not None and p < 0.4:
            return None
        return usable[options.index(a.choice)] if a.choice in options else None

    async def _matching_table(self, target: str | None, previous: ElementTable | None) -> None:
        while True:
            previous = await self.elements.next_table(previous)
            if target is None or match_ax(target, list(previous.elements.values())):
                return

    async def _wait_for_retry(self, target: str | None, previous: ElementTable | None, delay: float, seq: int) -> None:
        """Wait up to `delay` for a reason to query AX again: a pushed table
        that matches (any new table when `target` is None; never act on its
        coordinates) or a changed screen frame
        after `seq` (public #71: the control usually appears with the frame,
        so the retry runs then instead of at the end of a fixed delay)."""
        waits = []
        if self.elements is not None:
            waits.append(self._matching_table(target, previous))
        if self.ring is not None:
            waits.append(self.ring.wait_for(lambda f: f.seq > seq and f.changed, timeout=delay))
        if not waits:
            await asyncio.sleep(delay)
            return
        tasks = [asyncio.ensure_future(w) for w in waits]
        try:
            # The table can be truncated or the client may not push one: the delay still bounds the wait.
            await asyncio.wait(tasks, timeout=delay, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def find(
        self, target: str, *, wait_s: float = 1.5, virtual: VirtualLookup | None = None, fresh: bool = False
    ) -> Found | None:
        """AX first (retrying briefly: the element may be about to appear),
        then the grounder. A client that cannot give elements (None), or not
        those of the window in front (`final`: a game, an excluded app), is
        not asked again: the grounder looks at once.

        `fresh`: the screen may have changed since the list was sent (earlier
        lines of the same act ran), so the client is asked before anything
        known is matched.

        `virtual` (a click with LIST_OUT_OF_VIEW on): once the target is
        certainly not on screen nor listed out of view (the AX retries are
        over), or matched only a list row that lacks some of its words, it
        is looked for in the app's lists by `virtual` before the choice
        question and the grounder. A target found whole on screen never
        waits for it."""
        t0 = time.perf_counter()
        deadline = t0 + wait_s
        # A list row that matched only in part, with `virtual`: kept for
        # when the lists do not have the row meant either.
        weak: tuple[dict, float, str] | None = None
        if self.screen.sent and not (fresh and self.ax_query is not None):
            # A list was sent, so the elements on screen are known: match
            # them first, without a round trip to the client.
            known = self.known()
            m = match_ax(target, known + self.hidden()) if known else None
            if m:
                c, s = m
                if virtual is not None and weak_row(target, c):
                    weak = (c, s, "ax_known")
                else:
                    self.stats["ax_known"] += 1
                    return self._found(c, "ax", t0, s, elements=known)
        cands: list[dict] | None = None
        while weak is None and self.ax_query is not None:
            # A table can arrive while the client is answering ax.query.
            previous = self.elements.latest if self.elements is not None else None
            seq = self.ring.seq if self.ring is not None else 0  # a frame during the query wakes the retry
            cands = await self._ask()
            self._note(cands)
            if cands is None:  # client cannot answer AX queries
                break
            m = match_ax(target, cands + self.hidden())
            if m:
                c, s = m
                if virtual is not None and weak_row(target, c):
                    weak = (c, s, "ax")
                    break
                self.stats["ax"] += 1
                return self._found(c, "ax", t0, s, elements=cands)
            if getattr(cands, "final", False):
                break
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                break
            await self._wait_for_retry(target, previous, min(AX_POLL_S, remaining), seq)
        # Here a miss is certain: the app's lists, before any model is asked.
        readable = cands is not None and not getattr(cands, "final", False)
        if virtual is not None and (weak is not None or readable):
            changes = self.ring.changes if self.ring is not None else 0
            v = await virtual(target, weak[0] if weak is not None else None)
            if v is not None:
                return v
            # The lookup may have refreshed the cache after a frame change.
            # Its miss cannot validate coordinates from the previous frame.
            if weak is not None and self.ring is not None and self.ring.changes != changes:
                return None
        if weak is not None:
            c, s, via = weak
            current = self.known() if via == "ax_known" else self._recent_query(KNOWN_FRESH_S)
            if current is None or (c not in current and c not in self.hidden()):
                return None
            same = tied_rows(target, c, current)
            if len(same) > 1:
                # File Explorer, "file 075" with rows 127 to 141 showing
                # and a lookup that gave nothing: the first of fifteen rows
                # that each had one of its two words was clicked. Several
                # rows that fit as poorly as each other is no row found.
                self.stats["weak_tie"] += 1
                shown = ", ".join(quote(n[:40]) for n in same[:3])
                why = (
                    f"could not find {target!r}: {len(same)} rows on screen fit only in part "
                    f"({shown}{', ...' if len(same) > 3 else ''}) and the app's list gave no better one"
                )
                note = getattr(self, "lookup_note", "")
                why += f" ({note})" if note else ""
                return Found(-1, -1, target, "ax", (time.perf_counter() - t0) * 1000, error=why)
            self.stats[via] += 1
            return self._found(c, "ax", t0, s, elements=self.known() if via == "ax_known" else cands)
        # The choice question is over the window's elements; a final answer
        # holds none of them (only the taskbar's, already matched by name).
        if cands and self.chooser is not None and not getattr(cands, "final", False):
            c = await self._choose(target, cands)
            if c is not None:
                self.stats["ax_choice"] += 1
                return self._found(c, "ax+choice", t0, 0.8, elements=cands)
        frame = self.frame()
        if self.grounder is not None and frame is not None:
            digest = hashlib.sha256(frame.jpeg).digest()
            key = " ".join(target.lower().split())
            if self._ground_cache is not None and self._ground_cache[0] == digest:
                cached = self._ground_cache[1].get(key)
                if cached is not None:
                    self.stats["grounder_cache"] += 1
                    return Found(
                        cached[0],
                        cached[1],
                        target,
                        f"grounder-cache:{self.grounder.name}",
                        (time.perf_counter() - t0) * 1000,
                        0.7,
                    )
            else:
                self._ground_cache = (digest, {})
            try:
                async with asyncio.timeout(15):
                    pt = await self.grounder.locate(target, frame)
            except Exception:
                pt = None
            if pt:
                entries = self._ground_cache[1]
                if len(entries) >= 64:
                    entries.pop(next(iter(entries)))
                entries[key] = pt
                self.stats["grounder"] += 1
                return Found(
                    pt[0], pt[1], target, f"grounder:{self.grounder.name}", (time.perf_counter() - t0) * 1000, 0.7
                )
        self.stats["miss"] += 1
        return None
