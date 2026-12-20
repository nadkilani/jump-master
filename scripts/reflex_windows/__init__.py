"""Opt-in Python stdlib Windows reflex test driver for stock Windows apps."""

from __future__ import annotations

from .driver import OPT_IN_ENV_VAR, ReflexDriver
from .models import (
    ConditionReport,
    ControlInfo,
    OptInRequiredError,
    OwnershipError,
    PlatformUnsupportedError,
    ProcessBinding,
    ReflexDriverError,
    RunResult,
    ScenarioError,
    SelfClickForbiddenError,
    VerificationReport,
    WindowSnapshot,
    normalize_win32_label,
)
from .scenarios import (
    SCENARIOS,
    MstscOptionsScenario,
    OdbcAd32DialogScenario,
    ReflexScenario,
    get_scenario,
)

__all__ = [
    "ConditionReport",
    "ControlInfo",
    "MstscOptionsScenario",
    "OPT_IN_ENV_VAR",
    "OdbcAd32DialogScenario",
    "OptInRequiredError",
    "OwnershipError",
    "PlatformUnsupportedError",
    "ProcessBinding",
    "ReflexDriver",
    "ReflexDriverError",
    "ReflexScenario",
    "RunResult",
    "SCENARIOS",
    "ScenarioError",
    "SelfClickForbiddenError",
    "VerificationReport",
    "WindowSnapshot",
    "get_scenario",
    "normalize_win32_label",
]
