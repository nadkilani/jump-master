"""Data models, error taxonomy, and label normalization for the Windows reflex driver."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


class ReflexDriverError(RuntimeError):
    """Base error for fail-closed reflex driver failures."""


class OptInRequiredError(ReflexDriverError):
    """Raised when a live Windows run is attempted without explicit opt-in."""


class PlatformUnsupportedError(ReflexDriverError):
    """Raised when the live Win32 backend is requested on a non-Windows host."""


class OwnershipError(ReflexDriverError):
    """Raised when process PID/creation-time or window ownership cannot be proven."""


class ScenarioError(ReflexDriverError):
    """Raised when a scenario cannot establish or observe its expected state."""


class SelfClickForbiddenError(ReflexDriverError):
    """Raised if code attempts to invoke the expected target response button."""


def normalize_win32_label(text: str) -> str:
    """Strip Win32 mnemonic ampersands (keeping '&&' as '&') and normalize whitespace."""
    out: list[str] = []
    i = 0
    length = len(text)
    while i < length:
        if text[i] == "&":
            if i + 1 < length and text[i + 1] == "&":
                out.append("&")
                i += 2
                continue
            i += 1
            continue
        out.append(text[i])
        i += 1
    return " ".join("".join(out).split())


@dataclass(frozen=True)
class ProcessBinding:
    """Kernel-bound identity of a single disposable process instance."""

    pid: int
    creation_time: int
    main_tid: int
    executable: str

    @property
    def identity(self) -> str:
        """Process identity matching Jump Master's FREEFALL_PC_TARGET (`pid-creation_time`)."""
        return f"{self.pid}-{self.creation_time}"


@dataclass(frozen=True)
class ControlInfo:
    """Snapshot of a single child control belonging to an owned window."""

    hwnd: int
    parent_hwnd: int
    control_id: int
    class_name: str
    raw_text: str
    visible: bool
    enabled: bool

    @property
    def label(self) -> str:
        return normalize_win32_label(self.raw_text)


@dataclass(frozen=True)
class WindowSnapshot:
    """Snapshot of a top-level window belonging strictly to an owned process."""

    hwnd: int
    pid: int
    class_name: str
    title: str
    visible: bool
    enabled: bool
    rect: tuple[int, int, int, int]
    controls: tuple[ControlInfo, ...] = ()

    @property
    def width(self) -> int:
        return max(0, self.rect[2] - self.rect[0])

    @property
    def height(self) -> int:
        return max(0, self.rect[3] - self.rect[1])

    def find_button(
        self, expected_label: str, *, require_visible: bool = True, require_enabled: bool = True
    ) -> ControlInfo | None:
        """Return the first owned Button control matching `expected_label` (case-insensitive)."""
        want = normalize_win32_label(expected_label).casefold()
        for ctrl in self.controls:
            if ctrl.class_name.casefold() != "button":
                continue
            if require_visible and not ctrl.visible:
                continue
            if require_enabled and not ctrl.enabled:
                continue
            if ctrl.label.casefold() == want:
                return ctrl
        return None


@dataclass(frozen=True)
class ConditionReport:
    """Structured report emitted when the known UI condition arises."""

    scenario: str
    app_image: str
    process_identity: str
    pid: int
    creation_time: int
    target_window_hwnd: int
    expected_target_label: str
    expected_target_role: str
    condition_timestamp_utc: str
    condition_epoch_ns: int
    condition_monotonic_ns: int
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class VerificationReport:
    """Independent observation of whether the external runner produced the expected response."""

    verified: bool
    outcome: str
    reason: str
    observed_timestamp_utc: str
    observed_epoch_ns: int
    observed_monotonic_ns: int
    response_latency_ms: float | None
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RunResult:
    """Final outcome of a single reflex driver run."""

    ok: bool
    scenario: str
    process_identity: str | None
    condition: ConditionReport | None
    verification: VerificationReport | None
    cleanup_ok: bool
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "scenario": self.scenario,
            "process_identity": self.process_identity,
            "condition": self.condition.to_dict() if self.condition else None,
            "verification": self.verification.to_dict() if self.verification else None,
            "cleanup_ok": self.cleanup_ok,
            "error": self.error,
        }
