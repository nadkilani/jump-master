"""Reusable opt-in reflex test driver orchestrator.

Sets up a harmless UI state transition inside an owned disposable stock Windows
process, reports the exact expected target button label and timestamps, and
independently observes the response produced by a separate Jump Master runner.
Never clicks the expected target button itself and fails closed on every check.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import (
    ConditionReport,
    OptInRequiredError,
    OwnershipError,
    ReflexDriverError,
    RunResult,
    ScenarioError,
    SelfClickForbiddenError,
    VerificationReport,
    normalize_win32_label,
)
from .scenarios import ReflexScenario
from .win32_backend import OwnedProcess, WindowsBackend

OPT_IN_ENV_VAR = "JUMP_MASTER_REFLEX_OPT_IN"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".reflex-ready-", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


class ReflexDriver:
    """Coordinates launch, setup transition, handoff reporting, observation, and cleanup."""

    def __init__(
        self,
        backend: WindowsBackend,
        *,
        opt_in: bool = False,
        event_sink: Callable[[dict[str, Any]], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._backend = backend
        self._opt_in = opt_in
        self._event_sink = event_sink
        self._clock = clock
        self._sleep = sleep

    def _emit(self, event_type: str, **fields: Any) -> None:
        if self._event_sink is None:
            return
        payload: dict[str, Any] = {
            "event": event_type,
            "timestamp_utc": _utc_now_iso(),
            "monotonic_ns": time.monotonic_ns(),
            **fields,
        }
        self._event_sink(payload)

    def _validate_config(
        self,
        scenario: ReflexScenario,
        *,
        arm_delay_s: float,
        startup_timeout_s: float,
        condition_timeout_s: float,
        response_timeout_s: float,
        poll_interval_s: float,
    ) -> None:
        if not self._opt_in:
            raise OptInRequiredError(
                f"Refusing to run without explicit opt-in (pass opt_in=True / --opt-in-live-windows "
                f"or set {OPT_IN_ENV_VAR}=1)."
            )
        for name, val in (
            ("arm_delay_s", arm_delay_s),
            ("startup_timeout_s", startup_timeout_s),
            ("condition_timeout_s", condition_timeout_s),
            ("response_timeout_s", response_timeout_s),
            ("poll_interval_s", poll_interval_s),
        ):
            if val < 0:
                raise ScenarioError(f"{name} must be non-negative, got {val}")
        if poll_interval_s <= 0:
            raise ScenarioError(f"poll_interval_s must be positive, got {poll_interval_s}")

        setup_norm = normalize_win32_label(scenario.setup_button_label).casefold()
        target_norm = normalize_win32_label(scenario.expected_target_label).casefold()
        if not setup_norm or not target_norm:
            raise ScenarioError("Scenario setup and expected target labels must be non-empty")
        if setup_norm == target_norm:
            raise SelfClickForbiddenError(
                f"Scenario setup label {scenario.setup_button_label!r} matches expected target label "
                f"{scenario.expected_target_label!r}; driver must never click the response itself."
            )

    def _wait_for_initial_state(
        self,
        proc: OwnedProcess,
        scenario: ReflexScenario,
        *,
        timeout_s: float,
        poll_interval_s: float,
    ) -> dict[str, Any]:
        deadline = self._clock() + timeout_s
        while True:
            windows = self._backend.list_owned_windows(proc)
            state = scenario.find_initial_state(windows)
            if state is not None:
                return state
            if self._clock() >= deadline:
                raise ScenarioError(
                    f"Timed out after {timeout_s:.1f}s waiting for {scenario.executable_name} initial state "
                    f"(expected button {scenario.setup_button_label!r})"
                )
            self._sleep(poll_interval_s)

    def _wait_arm_delay(self, proc: OwnedProcess, *, arm_delay_s: float, poll_interval_s: float) -> None:
        if arm_delay_s <= 0:
            return
        deadline = self._clock() + arm_delay_s
        while self._clock() < deadline:
            self._backend.verify_owned(proc)
            remaining = deadline - self._clock()
            if remaining <= 0:
                break
            self._sleep(min(poll_interval_s, remaining))

    def _wait_for_condition(
        self,
        proc: OwnedProcess,
        scenario: ReflexScenario,
        initial_state: dict[str, Any],
        *,
        timeout_s: float,
        poll_interval_s: float,
    ) -> dict[str, Any]:
        deadline = self._clock() + timeout_s
        while True:
            windows = self._backend.list_owned_windows(proc)
            cond = scenario.check_condition_arisen(windows, initial_state)
            if cond is not None:
                return cond
            if self._clock() >= deadline:
                raise ScenarioError(
                    f"Timed out after {timeout_s:.1f}s waiting for UI condition "
                    f"(expected target {scenario.expected_target_label!r})"
                )
            self._sleep(poll_interval_s)

    def _observe_response(
        self,
        proc: OwnedProcess,
        scenario: ReflexScenario,
        initial_state: dict[str, Any],
        condition_state: dict[str, Any],
        condition_report: ConditionReport,
        *,
        timeout_s: float,
        poll_interval_s: float,
    ) -> VerificationReport:
        deadline = self._clock() + timeout_s
        last_details: dict[str, Any] = {}
        while True:
            try:
                windows = self._backend.list_owned_windows(proc)
            except OwnershipError as exc:
                now_utc = _utc_now_iso()
                now_epoch = time.time_ns()
                now_mono = time.monotonic_ns()
                return VerificationReport(
                    verified=False,
                    outcome="ownership_lost",
                    reason=f"Owned process lost or exited before expected response: {exc}",
                    observed_timestamp_utc=now_utc,
                    observed_epoch_ns=now_epoch,
                    observed_monotonic_ns=now_mono,
                    response_latency_ms=None,
                    details=last_details,
                )

            ok, details = scenario.check_response_observed(windows, initial_state, condition_state)
            last_details = details
            if ok:
                now_utc = _utc_now_iso()
                now_epoch = time.time_ns()
                now_mono = time.monotonic_ns()
                latency_ms = round(max(0, now_mono - condition_report.condition_monotonic_ns) / 1_000_000.0, 3)
                return VerificationReport(
                    verified=True,
                    outcome="verified",
                    reason="Expected harmless response independently observed",
                    observed_timestamp_utc=now_utc,
                    observed_epoch_ns=now_epoch,
                    observed_monotonic_ns=now_mono,
                    response_latency_ms=latency_ms,
                    details=details,
                )

            if self._clock() >= deadline:
                now_utc = _utc_now_iso()
                now_epoch = time.time_ns()
                now_mono = time.monotonic_ns()
                return VerificationReport(
                    verified=False,
                    outcome="timeout",
                    reason=(
                        f"Timed out after {timeout_s:.1f}s waiting for external Jump Master click "
                        f"on {scenario.expected_target_label!r}"
                    ),
                    observed_timestamp_utc=now_utc,
                    observed_epoch_ns=now_epoch,
                    observed_monotonic_ns=now_mono,
                    response_latency_ms=None,
                    details=last_details,
                )
            self._sleep(poll_interval_s)

    def run(
        self,
        scenario: ReflexScenario,
        *,
        arm_delay_s: float = 0.0,
        startup_timeout_s: float = 10.0,
        condition_timeout_s: float = 5.0,
        response_timeout_s: float = 20.0,
        poll_interval_s: float = 0.05,
        ready_file: Path | None = None,
        graceful_cleanup_timeout_s: float = 2.0,
    ) -> RunResult:
        """Execute one disposable reflex test cycle and fail closed on any anomaly."""
        self._validate_config(
            scenario,
            arm_delay_s=arm_delay_s,
            startup_timeout_s=startup_timeout_s,
            condition_timeout_s=condition_timeout_s,
            response_timeout_s=response_timeout_s,
            poll_interval_s=poll_interval_s,
        )

        exe_path = self._backend.resolve_stock_executable(scenario.executable_name)
        proc: OwnedProcess | None = None
        condition_report: ConditionReport | None = None
        verification_report: VerificationReport | None = None
        cleanup_ok = True
        error_msg: str | None = None

        with tempfile.TemporaryDirectory(prefix="jm-reflex-") as scratch:
            scratch_path = Path(scratch)
            try:
                args = scenario.prepare_launch(scratch_path)
                proc = self._backend.spawn(exe_path, args, cwd=scratch_path)
                initial_state = self._wait_for_initial_state(
                    proc,
                    scenario,
                    timeout_s=startup_timeout_s,
                    poll_interval_s=poll_interval_s,
                )
                self._emit(
                    "instance_ready",
                    scenario=scenario.name,
                    app_image=scenario.executable_name,
                    process_identity=proc.binding.identity,
                    pid=proc.binding.pid,
                    creation_time=proc.binding.creation_time,
                    main_hwnd=initial_state["main_hwnd"],
                    expected_target_label=scenario.expected_target_label,
                    expected_target_role=scenario.expected_target_role,
                )

                self._wait_arm_delay(proc, arm_delay_s=arm_delay_s, poll_interval_s=poll_interval_s)

                # Re-verify ownership and refresh handles immediately before setup transition.
                fresh_windows = self._backend.list_owned_windows(proc)
                fresh_initial = scenario.find_initial_state(fresh_windows)
                if fresh_initial is None:
                    raise ScenarioError(
                        f"{scenario.executable_name} left its expected initial state before setup transition"
                    )
                setup_btn = scenario.setup_control(fresh_initial)
                forbidden = frozenset({scenario.expected_target_label})
                if setup_btn.label.casefold() == normalize_win32_label(scenario.expected_target_label).casefold():
                    raise SelfClickForbiddenError(
                        f"Setup control resolved to expected target label {scenario.expected_target_label!r}"
                    )

                self._backend.post_button_command(proc, setup_btn, forbidden_labels=forbidden)

                condition_state = self._wait_for_condition(
                    proc,
                    scenario,
                    fresh_initial,
                    timeout_s=condition_timeout_s,
                    poll_interval_s=poll_interval_s,
                )

                cond_utc = _utc_now_iso()
                cond_epoch = time.time_ns()
                cond_mono = time.monotonic_ns()
                condition_report = ConditionReport(
                    scenario=scenario.name,
                    app_image=scenario.executable_name,
                    process_identity=proc.binding.identity,
                    pid=proc.binding.pid,
                    creation_time=proc.binding.creation_time,
                    target_window_hwnd=int(condition_state["target_window_hwnd"]),
                    expected_target_label=scenario.expected_target_label,
                    expected_target_role=scenario.expected_target_role,
                    condition_timestamp_utc=cond_utc,
                    condition_epoch_ns=cond_epoch,
                    condition_monotonic_ns=cond_mono,
                    details={k: v for k, v in condition_state.items() if k != "target_window_hwnd"},
                )

                if ready_file is not None:
                    _atomic_write_json(ready_file, condition_report.to_dict())

                self._emit("condition_ready", **condition_report.to_dict())

                # Independently observe response without ever clicking expected_target_label.
                verification_report = self._observe_response(
                    proc,
                    scenario,
                    fresh_initial,
                    condition_state,
                    condition_report,
                    timeout_s=response_timeout_s,
                    poll_interval_s=poll_interval_s,
                )
                event_map = {
                    "verified": "response_verified",
                    "timeout": "response_timeout",
                    "ownership_lost": "response_failed",
                }
                self._emit(
                    event_map.get(verification_report.outcome, "response_failed"),
                    scenario=scenario.name,
                    process_identity=proc.binding.identity,
                    **verification_report.to_dict(),
                )
            except ReflexDriverError as exc:
                error_msg = str(exc)
                self._emit(
                    "driver_error",
                    scenario=scenario.name,
                    process_identity=proc.binding.identity if proc else None,
                    error_type=type(exc).__name__,
                    error=error_msg,
                )
            finally:
                if proc is not None:
                    try:
                        cleanup_ok = self._backend.cleanup_owned(
                            proc,
                            graceful_timeout_s=graceful_cleanup_timeout_s,
                        )
                    except Exception as cleanup_exc:
                        cleanup_ok = False
                        if error_msg is None:
                            error_msg = f"Cleanup error: {cleanup_exc}"
                    self._emit(
                        "cleanup_complete",
                        scenario=scenario.name,
                        process_identity=proc.binding.identity,
                        cleanup_ok=cleanup_ok,
                    )

        ok = error_msg is None and verification_report is not None and verification_report.verified and cleanup_ok
        return RunResult(
            ok=ok,
            scenario=scenario.name,
            process_identity=proc.binding.identity if proc else None,
            condition=condition_report,
            verification=verification_report,
            cleanup_ok=cleanup_ok,
            error=error_msg,
        )
