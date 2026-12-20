"""Two stock Windows 10/11 application scenarios (excluding Character Map).

Both scenarios target standalone Win32 executables under `%SystemRoot%\\System32`
that spawn fresh, isolated, non-admin child processes with direct PID +
creation-time ownership, no network activity, and no persistent changes:

1. `mstsc_options` (`mstsc.exe /edit <temp.rdp>`):
   In-place layout & control toggle. The driver collapses the `/edit` dialog via
   targeted `WM_COMMAND` on `Hide Options` so `Show Options` arises; an external
   Jump Master runner clicks `Show Options`; the driver independently observes
   the button revert to `Hide Options` and the dialog expand.

2. `odbcad32_dialog` (`odbcad32.exe`):
   Modal child dialog lifecycle. The driver posts targeted `WM_COMMAND` to
   `Add...` so the owned modal dialog ("Create New Data Source") appears with a
   `Cancel` button while the main property sheet disables; an external Jump
   Master runner clicks `Cancel`; the driver independently observes the modal
   dialog close and the main sheet re-enable.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from .models import ControlInfo, WindowSnapshot

DIALOG_CLASS = "#32770"
TAB_CLASS = "systabcontrol32"


class ReflexScenario(ABC):
    """Contract for a harmless, disposable stock Windows reflex test scenario."""

    name: str
    app_display_name: str
    executable_name: str
    description: str
    setup_button_label: str
    expected_target_label: str
    expected_target_role: str = "button"

    @abstractmethod
    def prepare_launch(self, scratch_dir: Path) -> list[str]:
        """Prepare any disposable scratch inputs and return CLI args for the app."""

    @abstractmethod
    def find_initial_state(self, windows: list[WindowSnapshot]) -> dict[str, Any] | None:
        """Return initial state once the launched app is ready for setup, else None."""

    def setup_control(self, initial_state: dict[str, Any]) -> ControlInfo:
        """Return the owned setup button to trigger the state transition."""
        ctrl = initial_state["setup_button"]
        assert isinstance(ctrl, ControlInfo)
        return ctrl

    @abstractmethod
    def check_condition_arisen(
        self,
        windows: list[WindowSnapshot],
        initial_state: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Return condition details once the expected UI condition has arisen, else None."""

    @abstractmethod
    def check_response_observed(
        self,
        windows: list[WindowSnapshot],
        initial_state: dict[str, Any],
        condition_state: dict[str, Any],
    ) -> tuple[bool, dict[str, Any]]:
        """Independently check whether Jump Master's click produced the expected result."""

    def metadata(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "app_display_name": self.app_display_name,
            "executable_name": self.executable_name,
            "description": self.description,
            "setup_button_label": self.setup_button_label,
            "expected_target_label": self.expected_target_label,
            "expected_target_role": self.expected_target_role,
        }


class MstscOptionsScenario(ReflexScenario):
    """Remote Desktop Connection (`mstsc.exe /edit <temp.rdp>`) Options toggle."""

    name = "mstsc_options"
    app_display_name = "Remote Desktop Connection (edit mode)"
    executable_name = "mstsc.exe"
    description = (
        "Launches mstsc.exe /edit against a disposable blank .rdp file using an RFC 2606 "
        ".invalid address (no network, no user MRU shown), collapses the dialog via Hide Options "
        "so Show Options arises, and verifies that an external Jump Master click on Show Options "
        "re-expands the dialog."
    )

    def __init__(
        self,
        *,
        setup_button_label: str = "Hide Options",
        expected_target_label: str = "Show Options",
    ) -> None:
        self.setup_button_label = setup_button_label
        self.expected_target_label = expected_target_label

    def prepare_launch(self, scratch_dir: Path) -> list[str]:
        rdp_path = scratch_dir / "reflex_disposable.rdp"
        # RFC 2606 .invalid host + blank username; /edit never opens a network socket.
        content = "full address:s:reflex-disposable.invalid\r\nusername:s:\r\n"
        rdp_path.write_bytes(content.encode("utf-16"))
        return ["/edit", str(rdp_path)]

    @staticmethod
    def _has_visible_tab_control(win: WindowSnapshot) -> bool:
        return any(c.class_name.casefold() == TAB_CLASS and c.visible for c in win.controls)

    def find_initial_state(self, windows: list[WindowSnapshot]) -> dict[str, Any] | None:
        for win in windows:
            if not win.visible or not win.enabled or win.class_name != DIALOG_CLASS:
                continue
            setup_btn = win.find_button(self.setup_button_label, require_visible=True, require_enabled=True)
            if setup_btn is not None:
                return {
                    "main_hwnd": win.hwnd,
                    "setup_button": setup_btn,
                    "initial_height": win.height,
                    "initial_tab_visible": self._has_visible_tab_control(win),
                }
        return None

    def check_condition_arisen(
        self,
        windows: list[WindowSnapshot],
        initial_state: dict[str, Any],
    ) -> dict[str, Any] | None:
        main_hwnd = initial_state["main_hwnd"]
        main_win = next((w for w in windows if w.hwnd == main_hwnd), None)
        if main_win is None or not main_win.visible or not main_win.enabled:
            return None

        target_btn = main_win.find_button(self.expected_target_label, require_visible=True, require_enabled=True)
        if target_btn is None:
            return None
        if main_win.find_button(self.setup_button_label, require_visible=True, require_enabled=False) is not None:
            return None

        tab_visible = self._has_visible_tab_control(main_win)
        collapsed_height = main_win.height
        height_shrunk = collapsed_height < initial_state["initial_height"]
        tab_hid = bool(initial_state["initial_tab_visible"]) and not tab_visible
        if not (height_shrunk or tab_hid):
            return None

        return {
            "target_window_hwnd": main_win.hwnd,
            "target_button_hwnd": target_btn.hwnd,
            "collapsed_height": collapsed_height,
            "initial_height": initial_state["initial_height"],
            "tab_visible_at_condition": tab_visible,
            "height_shrunk": height_shrunk,
            "tab_hid": tab_hid,
        }

    def check_response_observed(
        self,
        windows: list[WindowSnapshot],
        initial_state: dict[str, Any],
        condition_state: dict[str, Any],
    ) -> tuple[bool, dict[str, Any]]:
        main_hwnd = initial_state["main_hwnd"]
        main_win = next((w for w in windows if w.hwnd == main_hwnd), None)
        if main_win is None or not main_win.visible or not main_win.enabled:
            return False, {"reason": "main window missing or disabled"}

        reverted_btn = main_win.find_button(self.setup_button_label, require_visible=True, require_enabled=True)
        still_target = main_win.find_button(self.expected_target_label, require_visible=True, require_enabled=False)
        if reverted_btn is None or still_target is not None:
            return False, {"reason": "button label has not transitioned back"}

        current_height = main_win.height
        tab_visible = self._has_visible_tab_control(main_win)
        if condition_state["height_shrunk"] and current_height <= condition_state["collapsed_height"]:
            return False, {"reason": "window height has not expanded"}
        if condition_state["tab_hid"] and not tab_visible:
            return False, {"reason": "options tab control is not visible again"}

        return True, {
            "main_hwnd": main_win.hwnd,
            "restored_button_label": reverted_btn.label,
            "restored_height": current_height,
            "collapsed_height": condition_state["collapsed_height"],
            "tab_visible": tab_visible,
        }


class OdbcAd32DialogScenario(ReflexScenario):
    """ODBC Data Source Administrator (`odbcad32.exe`) modal dialog Cancel check."""

    name = "odbcad32_dialog"
    app_display_name = "ODBC Data Source Administrator"
    executable_name = "odbcad32.exe"
    description = (
        "Launches a disposable odbcad32.exe instance, triggers Add... via targeted WM_COMMAND "
        "so an owned modal dialog ('Create New Data Source') appears with a Cancel button while "
        "the main sheet disables, and verifies that an external Jump Master click on Cancel "
        "dismisses the modal dialog and re-enables the main sheet without closing the app."
    )

    def __init__(
        self,
        *,
        setup_button_label: str = "Add...",
        expected_target_label: str = "Cancel",
    ) -> None:
        self.setup_button_label = setup_button_label
        self.expected_target_label = expected_target_label

    def prepare_launch(self, scratch_dir: Path) -> list[str]:
        return []

    def find_initial_state(self, windows: list[WindowSnapshot]) -> dict[str, Any] | None:
        visible_dialogs = [w for w in windows if w.visible and w.class_name == DIALOG_CLASS]
        if len(visible_dialogs) != 1:
            return None
        main_win = visible_dialogs[0]
        if not main_win.enabled:
            return None
        setup_btn = main_win.find_button(self.setup_button_label, require_visible=True, require_enabled=True)
        if setup_btn is None:
            return None
        return {
            "main_hwnd": main_win.hwnd,
            "setup_button": setup_btn,
        }

    def check_condition_arisen(
        self,
        windows: list[WindowSnapshot],
        initial_state: dict[str, Any],
    ) -> dict[str, Any] | None:
        main_hwnd = initial_state["main_hwnd"]
        main_win = next((w for w in windows if w.hwnd == main_hwnd), None)
        if main_win is None or not main_win.visible or main_win.enabled:
            # Main property sheet must be disabled while the modal dialog is open.
            return None

        for win in windows:
            if win.hwnd == main_hwnd or not win.visible or not win.enabled or win.class_name != DIALOG_CLASS:
                continue
            target_btn = win.find_button(self.expected_target_label, require_visible=True, require_enabled=True)
            if target_btn is not None:
                return {
                    "target_window_hwnd": win.hwnd,
                    "target_button_hwnd": target_btn.hwnd,
                    "modal_hwnd": win.hwnd,
                    "modal_title": win.title,
                    "main_hwnd": main_hwnd,
                }
        return None

    def check_response_observed(
        self,
        windows: list[WindowSnapshot],
        initial_state: dict[str, Any],
        condition_state: dict[str, Any],
    ) -> tuple[bool, dict[str, Any]]:
        main_hwnd = initial_state["main_hwnd"]
        modal_hwnd = condition_state["modal_hwnd"]

        modal_still_visible = any(w.hwnd == modal_hwnd and w.visible for w in windows)
        if modal_still_visible:
            return False, {"reason": "modal dialog is still visible"}

        main_win = next((w for w in windows if w.hwnd == main_hwnd), None)
        if main_win is None or not main_win.visible or not main_win.enabled:
            return False, {"reason": "main property sheet has not re-enabled"}

        return True, {
            "main_hwnd": main_hwnd,
            "dismissed_modal_hwnd": modal_hwnd,
            "main_enabled": main_win.enabled,
        }


SCENARIOS: dict[str, type[ReflexScenario]] = {
    MstscOptionsScenario.name: MstscOptionsScenario,
    OdbcAd32DialogScenario.name: OdbcAd32DialogScenario,
}


def get_scenario(
    name: str,
    *,
    setup_button_label: str | None = None,
    expected_target_label: str | None = None,
) -> ReflexScenario:
    """Instantiate a registered scenario by name with optional localized label overrides."""
    cls = SCENARIOS.get(name)
    if cls is None:
        known = ", ".join(sorted(SCENARIOS))
        raise KeyError(f"Unknown scenario {name!r}. Available scenarios: {known}")
    kwargs: dict[str, str] = {}
    if setup_button_label is not None:
        kwargs["setup_button_label"] = setup_button_label
    if expected_target_label is not None:
        kwargs["expected_target_label"] = expected_target_label
    return cls(**kwargs)
