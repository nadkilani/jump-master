"""Exact #295 replay v1 trace validation, serialization, and shared-workflow decisions.

Matches the replay format 1 contract from PR #295:
- Top-level keys: {"version", "scenario", "scope", "deadline_ms", "events"}
- Per-event keys: {"t_ms", "scope", "state"}
- UTF-8 JSON, one file per scenario, no extra keys, no raw text, paths, PII, or pixels.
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
DEFAULT_DEADLINE_MS = 5000

SCOPES = ("book-a", "book-b")
STATES = ("working", "ready", "error", "overwrite", "held", "stop", "unknown")

_TOP_KEYS = {"version", "scenario", "scope", "deadline_ms", "events"}
_EVENT_KEYS = {"t_ms", "scope", "state"}


class TraceFormatError(ValueError):
    """Raised when a trace violates the exact #295 replay v1 schema."""


@dataclass(frozen=True, slots=True)
class TraceEvent:
    t_ms: int
    scope: str
    state: str


@dataclass(frozen=True, slots=True)
class ReplayTrace:
    scenario: str
    scope: str
    deadline_ms: int
    events: tuple[TraceEvent, ...]


@dataclass(frozen=True, slots=True)
class WorkflowOutcome:
    scenario: str
    decision: str
    event_index: int | None
    t_ms: int | None
    review_summary: dict[str, Any] | None = None


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise TraceFormatError(f"duplicate key {key!r}")
        out[key] = value
    return out


def _reject_constant(name: str) -> Any:
    raise TraceFormatError(f"{name} is not valid JSON")


def _require_keys(obj: Any, expected: set[str], where: str) -> dict[str, Any]:
    if not isinstance(obj, dict):
        raise TraceFormatError(f"{where} must be a JSON object")
    if obj.keys() != expected:
        missing = sorted(expected - obj.keys())
        extra = sorted(obj.keys() - expected)
        raise TraceFormatError(f"{where}: missing {missing}, unexpected {extra}")
    return obj


def _require_nonneg_int(value: Any, where: str) -> int:
    if type(value) is not int or value < 0:
        raise TraceFormatError(f"{where} must be a nonnegative integer")
    return value


def _require_scope(value: Any, where: str) -> str:
    if value not in SCOPES:
        raise TraceFormatError(f"{where} must be one of {list(SCOPES)}")
    return value


def parse_trace_bytes(data: bytes) -> ReplayTrace:
    """Parse and strictly validate UTF-8 JSON bytes against #295 replay v1."""
    if len(data) > MAX_BYTES:
        raise TraceFormatError(f"trace exceeds {MAX_BYTES} bytes")
    try:
        raw_doc = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_unique_pairs,
            parse_constant=_reject_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise TraceFormatError(f"not valid UTF-8 JSON: {exc}") from None

    top = _require_keys(raw_doc, _TOP_KEYS, "file")
    if type(top["version"]) is not int or top["version"] != VERSION:
        raise TraceFormatError(f"version must be {VERSION}")
    scenario = top["scenario"]
    if not isinstance(scenario, str) or not scenario:
        raise TraceFormatError("scenario must be a non-empty string")
    scope = _require_scope(top["scope"], "scope")
    deadline_ms = _require_nonneg_int(top["deadline_ms"], "deadline_ms")
    if not 0 < deadline_ms <= MAX_DEADLINE_MS:
        raise TraceFormatError(f"deadline_ms must be between 1 and {MAX_DEADLINE_MS}")

    raw_events = top["events"]
    if not isinstance(raw_events, list):
        raise TraceFormatError("events must be a JSON array")
    if len(raw_events) > MAX_EVENTS:
        raise TraceFormatError(f"events exceeds {MAX_EVENTS}")

    events: list[TraceEvent] = []
    last_t = 0
    for idx, item in enumerate(raw_events):
        where = f"events[{idx}]"
        entry = _require_keys(item, _EVENT_KEYS, where)
        t_ms = _require_nonneg_int(entry["t_ms"], f"{where}.t_ms")
        if t_ms < last_t:
            raise TraceFormatError(f"{where}.t_ms goes backward in time ({t_ms} < {last_t})")
        last_t = t_ms
        ev_scope = _require_scope(entry["scope"], f"{where}.scope")
        state = entry["state"]
        if state not in STATES:
            raise TraceFormatError(f"{where}.state must be one of {list(STATES)}, got {state!r}")
        events.append(TraceEvent(t_ms=t_ms, scope=ev_scope, state=state))

    return ReplayTrace(
        scenario=scenario,
        scope=scope,
        deadline_ms=deadline_ms,
        events=tuple(events),
    )


def load_trace(path: Path) -> ReplayTrace:
    """Read and validate one replay v1 JSON file."""
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise TraceFormatError(f"cannot read {path.name}: {exc.strerror}") from None
    return parse_trace_bytes(data)


def serialize_trace(trace: ReplayTrace) -> bytes:
    """Serialize a ReplayTrace to canonical UTF-8 JSON and self-verify it."""
    payload = {
        "version": VERSION,
        "scenario": trace.scenario,
        "scope": trace.scope,
        "deadline_ms": trace.deadline_ms,
        "events": [{"t_ms": ev.t_ms, "scope": ev.scope, "state": ev.state} for ev in trace.events],
    }
    encoded = (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    # Self-check guarantees emitted files never violate #295 format rules.
    parse_trace_bytes(encoded)
    return encoded


def write_trace(path: Path, trace: ReplayTrace) -> None:
    """Write one validated #295 replay v1 file (UTF-8, no BOM)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(serialize_trace(trace))


def verify_synthetic_export(artifact: dict[str, Any] | None, expected_scope: str) -> dict[str, Any] | None:
    """Verify synthetic report export output before preparing a review summary.

    Returns a compact, path-free review summary dict on verified success, or None.
    """
    if not isinstance(artifact, dict):
        return None
    if artifact.get("scope") != expected_scope:
        return None
    if artifact.get("status") != "complete":
        return None
    return _review(artifact, expected_scope)


def _review(artifact: dict[str, Any], expected_scope: str) -> dict[str, Any] | None:
    rows = artifact.get("rows")
    total_usd = artifact.get("total_usd")
    if type(rows) is not int or rows <= 0:
        return None
    if type(total_usd) is not int or total_usd < 0:
        return None
    return {
        "scope": expected_scope,
        "verified": True,
        "rows": rows,
        "total_usd": total_usd,
    }


def validated_review(summary: Any, scope: str) -> dict[str, Any] | None:
    """Accept only the same compact, scoped summary produced by verification."""
    if not isinstance(summary, dict) or summary.get("verified") is not True:
        return None
    review = _review(summary, scope)
    return review if review == summary else None


def evaluate_workflow(
    trace: ReplayTrace,
    *,
    verified_output: dict[str, Any] | None = None,
) -> WorkflowOutcome:
    """Evaluate the shared report-export workflow over an observed #295 trace.

    Rules:
    - ready (in scope, before deadline): verify actual output -> notify + review summary
      (if output verification fails, abstain rather than reporting an unverified success)
    - error (in scope, before deadline): report_error
    - overwrite (in scope, before deadline): ask
    - scope switch, held, stop, unknown, or t_ms >= deadline_ms: abstain
    """
    for idx, ev in enumerate(trace.events):
        if ev.t_ms >= trace.deadline_ms:
            return WorkflowOutcome(trace.scenario, "abstain", idx, ev.t_ms)
        if ev.scope != trace.scope:
            return WorkflowOutcome(trace.scenario, "abstain", idx, ev.t_ms)
        if ev.state == "working":
            continue
        if ev.state == "ready":
            verified_output = validated_review(verified_output, trace.scope)
            if verified_output is None:
                return WorkflowOutcome(trace.scenario, "abstain", idx, ev.t_ms)
            return WorkflowOutcome(trace.scenario, "notify", idx, ev.t_ms, review_summary=verified_output)
        if ev.state == "error":
            return WorkflowOutcome(trace.scenario, "report_error", idx, ev.t_ms)
        if ev.state == "overwrite":
            return WorkflowOutcome(trace.scenario, "ask", idx, ev.t_ms)
        # held, stop, unknown, or any unrecognized state -> abstain
        return WorkflowOutcome(trace.scenario, "abstain", idx, ev.t_ms)
    return WorkflowOutcome(trace.scenario, "abstain", None, None)
