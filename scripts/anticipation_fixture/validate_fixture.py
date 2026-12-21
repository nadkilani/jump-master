#!/usr/bin/env python3
"""Offline validator and self-test for the Jump Master anticipation browser fixture.

Validates Replay Format 1 JSON files against the shared specification in
docs/windows/anticipation.md (PR #290) and verifies oracle separation.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

VALID_SCOPES = frozenset({"book-a", "book-b"})
VALID_STATES = frozenset({"working", "ready", "error", "overwrite", "held", "stop", "unknown"})
VALID_DECISIONS = frozenset({"notify", "report_error", "ask", "abstain"})
EXPECTED_SCENARIOS = (
    "ready",
    "transient",
    "conflict",
    "switched",
    "held",
    "stopped",
    "late",
    "unknown",
)
TOP_KEYS = frozenset({"version", "scenario", "scope", "deadline_ms", "events"})
EVENT_KEYS = frozenset({"t_ms", "scope", "state"})
MAX_BYTES = 1024 * 1024
MAX_EVENTS = 1000
MAX_DEADLINE_MS = 60_000


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_replay_bytes(raw: bytes) -> list[str]:
    """Validate UTF-8 Replay Format 1 JSON bytes; return list of errors."""
    errors: list[str] = []
    if len(raw) > MAX_BYTES:
        errors.append(f"Payload size {len(raw)} exceeds 1 MiB limit ({MAX_BYTES}).")
        return errors

    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [f"Invalid UTF-8 JSON: {exc}"]

    if not isinstance(payload, dict):
        return ["Top-level JSON value must be an object."]

    extra_keys = set(payload.keys()) - TOP_KEYS
    missing_keys = TOP_KEYS - set(payload.keys())
    if extra_keys:
        errors.append(f"Unexpected top-level keys (possible oracle leak): {sorted(extra_keys)}")
    if missing_keys:
        errors.append(f"Missing required top-level keys: {sorted(missing_keys)}")

    if not _is_int(payload.get("version")) or payload.get("version") != 1:
        errors.append("version must be integer 1.")

    scenario = payload.get("scenario")
    if not isinstance(scenario, str) or not scenario.strip():
        errors.append("scenario must be a non-empty string.")

    scope = payload.get("scope")
    if not isinstance(scope, str) or scope not in VALID_SCOPES:
        errors.append(f"scope must be one of {sorted(VALID_SCOPES)}, got {scope!r}.")

    deadline = payload.get("deadline_ms")
    if not _is_int(deadline) or deadline <= 0 or deadline > MAX_DEADLINE_MS:
        errors.append(f"deadline_ms must be int in 1..{MAX_DEADLINE_MS}, got {deadline!r}.")

    events = payload.get("events")
    if not isinstance(events, list):
        errors.append("events must be a list.")
        return errors

    if len(events) > MAX_EVENTS:
        errors.append(f"events length {len(events)} exceeds {MAX_EVENTS}.")

    prev_t = -1
    for idx, ev in enumerate(events):
        if not isinstance(ev, dict):
            errors.append(f"events[{idx}] must be an object.")
            continue
        ev_extra = set(ev.keys()) - EVENT_KEYS
        ev_missing = EVENT_KEYS - set(ev.keys())
        if ev_extra:
            errors.append(f"events[{idx}] unexpected keys: {sorted(ev_extra)}")
        if ev_missing:
            errors.append(f"events[{idx}] missing keys: {sorted(ev_missing)}")

        t_ms = ev.get("t_ms")
        if not _is_int(t_ms) or t_ms < 0:
            errors.append(f"events[{idx}].t_ms must be non-negative int, got {t_ms!r}.")
        elif t_ms < prev_t:
            errors.append(f"events[{idx}].t_ms ({t_ms}) < previous ({prev_t}).")
        else:
            prev_t = t_ms

        if not isinstance(ev.get("scope"), str) or ev["scope"] not in VALID_SCOPES:
            errors.append(f"events[{idx}].scope invalid: {ev.get('scope')!r}.")
        if not isinstance(ev.get("state"), str) or ev["state"] not in VALID_STATES:
            errors.append(f"events[{idx}].state invalid: {ev.get('state')!r}.")

    return errors


def run_self_tests(fixture_dir: Path) -> int:
    """Verify static fixture files, oracle separation, and negative validation cases."""
    failures: list[str] = []

    # 1. Validate literal common example
    common_path = fixture_dir / "examples" / "common_ready.json"
    common_errs = validate_replay_bytes(common_path.read_bytes())
    if common_errs:
        failures.append(f"{common_path.name}: {common_errs}")

    # 2. Validate expected_oracle.json structure & coverage of all 8 scenarios
    oracle_path = fixture_dir / "expected_oracle.json"
    oracle = json.loads(oracle_path.read_text(encoding="utf-8"))
    scenarios = oracle.get("scenarios", {})
    for name in EXPECTED_SCENARIOS:
        if name not in scenarios:
            failures.append(f"expected_oracle.json missing scenario: {name}")
            continue
        decision = scenarios[name].get("decision")
        if decision not in VALID_DECISIONS:
            failures.append(f"expected_oracle.json invalid decision for {name}: {decision!r}")

    # 3. Verify scenarios.js never embeds expected oracle decisions
    scenarios_js = (fixture_dir / "scenarios.js").read_text(encoding="utf-8")
    for forbidden in ("report_error", "abstain", "expected_decision", "common_example_expected"):
        if forbidden in scenarios_js:
            failures.append(f"scenarios.js leaked oracle token: {forbidden!r}")

    # 4. Negative tests: validator must reject malformed/leaked payloads
    negative_cases = [
        (
            "oracle_leak",
            b'{"version":1,"scenario":"ready","scope":"book-a","deadline_ms":5000,"decision":"notify","events":[]}',
        ),
        ("bad_version", b'{"version":2,"scenario":"ready","scope":"book-a","deadline_ms":5000,"events":[]}'),
        (
            "unordered",
            b'{"version":1,"scenario":"ready","scope":"book-a","deadline_ms":5000,"events":[{"t_ms":200,"scope":"book-a","state":"working"},{"t_ms":100,"scope":"book-a","state":"ready"}]}',
        ),
        (
            "bad_state",
            b'{"version":1,"scenario":"ready","scope":"book-a","deadline_ms":5000,"events":[{"t_ms":0,"scope":"book-a","state":"completed"}]}',
        ),
        ("bad_deadline", b'{"version":1,"scenario":"ready","scope":"book-a","deadline_ms":60001,"events":[]}'),
    ]
    for value in ([], {}):
        for field in ("scope", "event_scope", "state"):
            payload = json.loads(common_path.read_bytes())
            target = payload if field == "scope" else payload["events"][0]
            target[field.removeprefix("event_")] = value
            negative_cases.append((f"{field}={value}", json.dumps(payload).encode()))
    for label, raw in negative_cases:
        if not validate_replay_bytes(raw):
            failures.append(f"Negative test {label!r} unexpectedly passed validation.")

    if failures:
        for item in failures:
            print(f"FAIL: {item}", file=sys.stderr)
        return 1

    print(
        f"OK: validated {common_path.name}, all {len(EXPECTED_SCENARIOS)} oracle scenarios, "
        f"oracle isolation, and {len(negative_cases)} negative cases."
    )
    return 0


def main(argv: list[str]) -> int:
    fixture_dir = Path(__file__).resolve().parent
    if len(argv) <= 1:
        return run_self_tests(fixture_dir)

    exit_code = 0
    for arg in argv[1:]:
        path = Path(arg)
        errs = validate_replay_bytes(path.read_bytes())
        if errs:
            print(f"FAIL {path}: {errs}", file=sys.stderr)
            exit_code = 1
        else:
            print(f"OK {path}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
