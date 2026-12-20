"""Replay format 1 (docs/windows/anticipation.md): read one file, or refuse it.

Everything is checked before the first event is replayed, so the engine never
sees a half-valid trace. A file that is not exactly the documented shape is
rejected rather than repaired: a guess about what a producer meant would hide
a disagreement between the fixture and the replay.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

VERSION = 1
MAX_BYTES = 1024 * 1024
MAX_EVENTS = 1000
MAX_DEADLINE_MS = 60_000
SCOPES = ("book-a", "book-b")

_TOP_KEYS = {"version", "scenario", "scope", "deadline_ms", "events"}
_EVENT_KEYS = {"t_ms", "scope", "state"}


class ReplayError(ValueError):
    """The file is not a valid format 1 replay."""


@dataclass(frozen=True, slots=True)
class Event:
    t_ms: int
    scope: str
    state: str


@dataclass(frozen=True, slots=True)
class Replay:
    scenario: str
    scope: str
    deadline_ms: int
    events: tuple[Event, ...]


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    # json keeps the last of two equal keys; two readers could then disagree.
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise ReplayError(f"duplicate key {key!r}")
        out[key] = value
    return out


def _no_constant(name: str) -> Any:
    raise ReplayError(f"{name} is not JSON")


def _keys(obj: Any, want: set[str], where: str) -> dict[str, Any]:
    if not isinstance(obj, dict):
        raise ReplayError(f"{where} must be an object")
    if obj.keys() != want:
        missing, extra = sorted(want - obj.keys()), sorted(obj.keys() - want)
        raise ReplayError(f"{where}: missing {missing}, unexpected {extra}")
    return obj


def _time(value: Any, where: str) -> int:
    # bool is an int in Python, and 850.0 is not an integer in the file.
    if type(value) is not int or value < 0:
        raise ReplayError(f"{where} must be a nonnegative integer")
    return value


def _scope(value: Any, where: str) -> str:
    if value not in SCOPES:
        raise ReplayError(f"{where} must be one of {list(SCOPES)}")
    return value


def parse(data: bytes) -> Replay:
    if len(data) > MAX_BYTES:
        raise ReplayError(f"more than {MAX_BYTES} bytes")
    try:
        doc = json.loads(data.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_no_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ReplayError(f"not UTF-8 JSON: {exc}") from None
    top = _keys(doc, _TOP_KEYS, "file")
    if type(top["version"]) is not int or top["version"] != VERSION:
        raise ReplayError(f"version must be {VERSION}")
    if not isinstance(top["scenario"], str):
        raise ReplayError("scenario must be a string")
    scope = _scope(top["scope"], "scope")
    deadline = _time(top["deadline_ms"], "deadline_ms")
    if not 0 < deadline <= MAX_DEADLINE_MS:
        raise ReplayError(f"deadline_ms must be 1 to {MAX_DEADLINE_MS}")
    raw = top["events"]
    if not isinstance(raw, list):
        raise ReplayError("events must be an array")
    if len(raw) > MAX_EVENTS:
        raise ReplayError(f"more than {MAX_EVENTS} events")
    events = []
    last = 0
    for i, item in enumerate(raw):
        where = f"events[{i}]"
        item = _keys(item, _EVENT_KEYS, where)
        t_ms = _time(item["t_ms"], f"{where}.t_ms")
        if t_ms < last:
            raise ReplayError(f"{where}.t_ms goes back in time")
        last = t_ms
        # Any string is a state. One the plan does not know invalidates it at
        # replay time, the same as the literal "unknown".
        if not isinstance(item["state"], str):
            raise ReplayError(f"{where}.state must be a string")
        events.append(Event(t_ms, _scope(item["scope"], f"{where}.scope"), item["state"]))
    return Replay(top["scenario"], scope, deadline, tuple(events))


def load(path: Path) -> Replay:
    try:
        with path.open("rb") as handle:
            data = handle.read(MAX_BYTES + 1)
    except OSError as exc:
        raise ReplayError(f"cannot read {path.name}: {exc.strerror}") from None
    return parse(data)
