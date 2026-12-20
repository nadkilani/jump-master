"""Offline unit tests for scripts/reflex_windows (stdlib only, no live Windows apps)."""

from __future__ import annotations

import ctypes
import io
import json
import os
import sys
import tempfile
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from scripts.reflex_windows import (  # noqa: E402
    ControlInfo,
    MstscOptionsScenario,
    OdbcAd32DialogScenario,
    OptInRequiredError,
    OwnershipError,
    PlatformUnsupportedError,
    ProcessBinding,
    ReflexDriver,
    SelfClickForbiddenError,
    WindowSnapshot,
    normalize_win32_label,
)
from scripts.reflex_windows.cli import main as cli_main  # noqa: E402
from scripts.reflex_windows.win32_backend import (  # noqa: E402
    FILETIME,
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
    PROCESS_INFORMATION,
    RECT,
    STARTUPINFOW,
    THREADENTRY32,
    OwnedProcess,
    Win32Backend,
    resolve_system32_executable,
)


@dataclass
class FakeAppState:
    """In-memory state machine simulating a single disposable Win32 process."""

    app: str
    pid: int
    creation_time: int
    alive: bool = True
    actual_creation_time: int = 0
    windows: list[WindowSnapshot] = field(default_factory=list)
    rdp_snapshot: str | None = None
    terminated_forcefully: bool = False
    closed_gracefully: bool = False

    def __post_init__(self) -> None:
        if self.actual_creation_time == 0:
            self.actual_creation_time = self.creation_time


class FakeWindowsBackend:
    """Deterministic fake WindowsBackend for offline tests across Linux/macOS/Windows."""

    def __init__(self, *, app_kind: str, missing_setup_button: bool = False) -> None:
        self.app_kind = app_kind
        self.missing_setup_button = missing_setup_button
        self.next_pid = 4100
        self.processes: dict[int, FakeAppState] = {}
        self.posted_commands: list[tuple[int, ControlInfo]] = []
        self.cleanup_calls: list[int] = []
        self.terminate_refused_mismatch: list[int] = []

    def resolve_stock_executable(self, image_name: str) -> Path:
        return Path("C:/Windows/System32") / image_name

    def _make_mstsc_window(self, pid: int, *, expanded: bool) -> WindowSnapshot:
        btn_text = "Hide &Options" if expanded else "Show &Options"
        if self.missing_setup_button and expanded:
            btn_text = "Different Label"
        controls = (
            ControlInfo(
                hwnd=0x2001,
                parent_hwnd=0x1001,
                control_id=13003,
                class_name="Button",
                raw_text=btn_text,
                visible=True,
                enabled=True,
            ),
            ControlInfo(
                hwnd=0x2002,
                parent_hwnd=0x1001,
                control_id=13004,
                class_name="SysTabControl32",
                raw_text="",
                visible=expanded,
                enabled=expanded,
            ),
        )
        rect = (100, 100, 560, 620) if expanded else (100, 100, 560, 310)
        return WindowSnapshot(
            hwnd=0x1001,
            pid=pid,
            class_name="#32770",
            title="Remote Desktop Connection",
            visible=True,
            enabled=True,
            rect=rect,
            controls=controls,
        )

    def _make_odbc_windows(self, pid: int, *, modal_open: bool) -> list[WindowSnapshot]:
        add_label = "Other" if self.missing_setup_button else "&Add..."
        main_win = WindowSnapshot(
            hwnd=0x3001,
            pid=pid,
            class_name="#32770",
            title="ODBC Data Source Administrator (64-bit)",
            visible=True,
            enabled=not modal_open,
            rect=(120, 120, 680, 540),
            controls=(
                ControlInfo(
                    hwnd=0x3101,
                    parent_hwnd=0x3050,
                    control_id=1001,
                    class_name="Button",
                    raw_text=add_label,
                    visible=True,
                    enabled=True,
                ),
            ),
        )
        if not modal_open:
            return [main_win]
        modal_win = WindowSnapshot(
            hwnd=0x3002,
            pid=pid,
            class_name="#32770",
            title="Create New Data Source",
            visible=True,
            enabled=True,
            rect=(180, 180, 620, 480),
            controls=(
                ControlInfo(
                    hwnd=0x3201,
                    parent_hwnd=0x3002,
                    control_id=2,
                    class_name="Button",
                    raw_text="Cancel",
                    visible=True,
                    enabled=True,
                ),
            ),
        )
        return [main_win, modal_win]

    def spawn(self, executable: Path, args: list[str], cwd: Path) -> OwnedProcess:
        pid = self.next_pid
        self.next_pid += 1
        ctime = 133800000000000000 + pid
        rdp_text: str | None = None
        if self.app_kind == "mstsc_options":
            if len(args) == 2 and args[0] == "/edit":
                rdp_path = Path(args[1])
                rdp_text = rdp_path.read_bytes().decode("utf-16")
            windows = [self._make_mstsc_window(pid, expanded=True)]
        elif self.app_kind == "odbcad32_dialog":
            windows = self._make_odbc_windows(pid, modal_open=False)
        else:
            raise AssertionError(f"Unsupported fake app_kind {self.app_kind!r}")

        state = FakeAppState(app=self.app_kind, pid=pid, creation_time=ctime, windows=windows, rdp_snapshot=rdp_text)
        self.processes[pid] = state
        binding = ProcessBinding(pid=pid, creation_time=ctime, main_tid=pid + 1000, executable=str(executable))
        return OwnedProcess(binding=binding, process_handle=pid, thread_handle=pid + 1, job_handle=pid + 2)

    def state_of(self, proc: OwnedProcess) -> FakeAppState:
        return self.processes[proc.binding.pid]

    def verify_owned(self, proc: OwnedProcess) -> None:
        if proc.closed:
            raise OwnershipError("Handle closed")
        state = self.processes.get(proc.binding.pid)
        if state is None or not state.alive:
            raise OwnershipError(f"Process {proc.binding.identity} exited")
        if state.actual_creation_time != proc.binding.creation_time:
            raise OwnershipError(
                f"Creation time mismatch: expected {proc.binding.creation_time}, got {state.actual_creation_time}"
            )

    def is_alive_and_owned(self, proc: OwnedProcess) -> bool:
        try:
            self.verify_owned(proc)
            return True
        except OwnershipError:
            return False

    def list_owned_windows(self, proc: OwnedProcess) -> list[WindowSnapshot]:
        self.verify_owned(proc)
        return list(self.state_of(proc).windows)

    def post_button_command(
        self,
        proc: OwnedProcess,
        control: ControlInfo,
        *,
        forbidden_labels: frozenset[str],
    ) -> None:
        self.verify_owned(proc)
        normalized_forbidden = {normalize_win32_label(lbl).casefold() for lbl in forbidden_labels}
        if control.label.casefold() in normalized_forbidden:
            raise SelfClickForbiddenError(f"Forbidden target button {control.label!r}")
        self.posted_commands.append((proc.binding.pid, control))
        state = self.state_of(proc)
        if self.app_kind == "mstsc_options" and control.label == "Hide Options":
            state.windows = [self._make_mstsc_window(state.pid, expanded=False)]
        elif self.app_kind == "odbcad32_dialog" and control.label == "Add...":
            state.windows = self._make_odbc_windows(state.pid, modal_open=True)

    def simulate_external_jump_master_click(self, pid: int, button_label: str) -> None:
        """Simulate the separate Jump Master runner clicking the expected target button."""
        state = self.processes[pid]
        if not state.alive:
            raise AssertionError("Cannot click dead process")
        if self.app_kind == "mstsc_options" and button_label == "Show Options":
            state.windows = [self._make_mstsc_window(pid, expanded=True)]
        elif self.app_kind == "odbcad32_dialog" and button_label == "Cancel":
            state.windows = self._make_odbc_windows(pid, modal_open=False)
        else:
            raise AssertionError(f"Unexpected external click {button_label!r} on {self.app_kind!r}")

    def cleanup_owned(self, proc: OwnedProcess, *, graceful_timeout_s: float = 2.0) -> bool:
        self.cleanup_calls.append(proc.binding.pid)
        state = self.processes.get(proc.binding.pid)
        if state is None:
            proc.closed = True
            return True
        if state.actual_creation_time != proc.binding.creation_time:
            # Never terminate a process whose creation time no longer matches.
            self.terminate_refused_mismatch.append(proc.binding.pid)
            proc.closed = True
            return False
        if state.alive:
            state.closed_gracefully = True
            state.alive = False
        proc.closed = True
        return True


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, dt: float) -> None:
        self.now += max(0.0, dt)


class ReflexWindowsTests(unittest.TestCase):
    def test_normalize_win32_label(self) -> None:
        self.assertEqual(normalize_win32_label("&Add..."), "Add...")
        self.assertEqual(normalize_win32_label("Hide &Options"), "Hide Options")
        self.assertEqual(normalize_win32_label("Show &Options"), "Show Options")
        self.assertEqual(normalize_win32_label("Save && Close"), "Save & Close")
        self.assertEqual(normalize_win32_label("  &Cancel  "), "Cancel")

    def test_resolve_system32_executable_safety(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sys32 = Path(tmp) / "System32"
            sys32.mkdir()
            exe = sys32 / "mstsc.exe"
            exe.write_bytes(b"MZ")
            self.assertEqual(resolve_system32_executable("mstsc.exe", system_root=tmp), exe)
            with self.assertRaises(OwnershipError):
                resolve_system32_executable("../mstsc.exe", system_root=tmp)
            with self.assertRaises(OwnershipError):
                resolve_system32_executable("sub\\mstsc.exe", system_root=tmp)
            with self.assertRaises(OwnershipError):
                resolve_system32_executable("mstsc.bat", system_root=tmp)
            with self.assertRaises(OwnershipError):
                resolve_system32_executable("missing.exe", system_root=tmp)
            with self.assertRaises(OwnershipError):
                resolve_system32_executable("mstsc.exe", system_root="")

    def test_win32_ctypes_struct_layouts(self) -> None:
        self.assertEqual(ctypes.sizeof(FILETIME), 8)
        self.assertEqual(ctypes.sizeof(RECT), 16)
        self.assertEqual(ctypes.sizeof(THREADENTRY32), 28)
        ptr_size = ctypes.sizeof(ctypes.c_void_p)
        if ptr_size == 8:
            self.assertEqual(ctypes.sizeof(STARTUPINFOW), 104)
            self.assertEqual(ctypes.sizeof(PROCESS_INFORMATION), 24)
            self.assertEqual(ctypes.sizeof(JOBOBJECT_EXTENDED_LIMIT_INFORMATION), 144)
        else:
            self.assertEqual(ctypes.sizeof(STARTUPINFOW), 68)
            self.assertEqual(ctypes.sizeof(PROCESS_INFORMATION), 16)
        ft = FILETIME(dwLowDateTime=0x12345678, dwHighDateTime=0x01DB0000)
        self.assertEqual(ft.to_int(), (0x01DB0000 << 32) | 0x12345678)

    def test_opt_in_required_fails_closed(self) -> None:
        backend = FakeWindowsBackend(app_kind="mstsc_options")
        driver = ReflexDriver(backend, opt_in=False)
        with self.assertRaises(OptInRequiredError):
            driver.run(MstscOptionsScenario())
        self.assertEqual(backend.processes, {})

    def test_win32_backend_fails_closed_on_non_windows(self) -> None:
        if sys.platform == "win32":
            self.skipTest("Running on Windows")
        with self.assertRaises(PlatformUnsupportedError):
            Win32Backend()

    def test_mstsc_options_happy_path_and_temp_rdp_cleanup(self) -> None:
        backend = FakeWindowsBackend(app_kind="mstsc_options")
        clock = FakeClock()
        events: list[dict[str, Any]] = []

        def on_event(ev: dict[str, Any]) -> None:
            events.append(ev)
            if ev["event"] == "condition_ready":
                # Simulate the separate Jump Master runner clicking the named target button.
                self.assertEqual(ev["expected_target_label"], "Show Options")
                self.assertEqual(ev["expected_target_role"], "button")
                backend.simulate_external_jump_master_click(ev["pid"], ev["expected_target_label"])

        with tempfile.TemporaryDirectory() as out_dir:
            ready_file = Path(out_dir) / "ready.json"
            driver = ReflexDriver(backend, opt_in=True, event_sink=on_event, clock=clock, sleep=clock.sleep)
            result = driver.run(
                MstscOptionsScenario(),
                arm_delay_s=0.1,
                response_timeout_s=5.0,
                poll_interval_s=0.05,
                ready_file=ready_file,
            )
            self.assertTrue(result.ok, result)
            self.assertTrue(result.cleanup_ok)
            self.assertIsNotNone(result.condition)
            self.assertIsNotNone(result.verification)
            assert result.condition is not None and result.verification is not None
            self.assertEqual(result.condition.expected_target_label, "Show Options")
            self.assertTrue(result.verification.verified)
            self.assertEqual(result.verification.outcome, "verified")
            self.assertIsNotNone(result.verification.response_latency_ms)

            # Ready file was atomically written with exact expected target & identity.
            ready_payload = json.loads(ready_file.read_text(encoding="utf-8"))
            self.assertEqual(ready_payload["expected_target_label"], "Show Options")
            self.assertEqual(ready_payload["process_identity"], result.process_identity)

            # Verify disposable .rdp contained no personal data and used .invalid host.
            state = next(iter(backend.processes.values()))
            assert state.rdp_snapshot is not None
            self.assertIn("full address:s:reflex-disposable.invalid", state.rdp_snapshot)
            self.assertIn("username:s:", state.rdp_snapshot)
            self.assertFalse(state.alive)

            # Driver only posted Hide Options (setup), never Show Options (target).
            self.assertEqual([ctrl.label for _, ctrl in backend.posted_commands], ["Hide Options"])
            self.assertEqual(
                [e["event"] for e in events],
                ["instance_ready", "condition_ready", "response_verified", "cleanup_complete"],
            )

    def test_odbcad32_dialog_happy_path(self) -> None:
        backend = FakeWindowsBackend(app_kind="odbcad32_dialog")
        clock = FakeClock()
        events: list[dict[str, Any]] = []

        def on_event(ev: dict[str, Any]) -> None:
            events.append(ev)
            if ev["event"] == "condition_ready":
                self.assertEqual(ev["expected_target_label"], "Cancel")
                self.assertEqual(ev["target_window_hwnd"], 0x3002)
                backend.simulate_external_jump_master_click(ev["pid"], ev["expected_target_label"])

        driver = ReflexDriver(backend, opt_in=True, event_sink=on_event, clock=clock, sleep=clock.sleep)
        result = driver.run(OdbcAd32DialogScenario(), response_timeout_s=5.0, poll_interval_s=0.05)

        self.assertTrue(result.ok, result)
        self.assertTrue(result.cleanup_ok)
        assert result.condition is not None and result.verification is not None
        self.assertEqual(result.condition.expected_target_label, "Cancel")
        self.assertTrue(result.verification.verified)
        self.assertEqual([ctrl.label for _, ctrl in backend.posted_commands], ["Add..."])
        self.assertEqual(
            [e["event"] for e in events],
            ["instance_ready", "condition_ready", "response_verified", "cleanup_complete"],
        )

    def test_driver_refuses_self_click_structurally(self) -> None:
        backend = FakeWindowsBackend(app_kind="mstsc_options")
        driver = ReflexDriver(backend, opt_in=True)
        bad_scenario = MstscOptionsScenario(setup_button_label="Show Options", expected_target_label="Show Options")
        with self.assertRaises(SelfClickForbiddenError):
            driver.run(bad_scenario)
        self.assertEqual(backend.processes, {})

        # Even if a custom scenario returns a control matching expected_target_label,
        # the driver fails closed before posting and still cleans up the spawned process.
        class SneakyScenario(MstscOptionsScenario):
            def setup_control(self, initial_state: dict[str, Any]) -> ControlInfo:
                return ControlInfo(
                    hwnd=0x2001,
                    parent_hwnd=0x1001,
                    control_id=13003,
                    class_name="Button",
                    raw_text="Show &Options",
                    visible=True,
                    enabled=True,
                )

        result = driver.run(SneakyScenario(), poll_interval_s=0.01)
        self.assertFalse(result.ok)
        self.assertIn("expected target label", result.error or "")
        self.assertEqual(backend.posted_commands, [])
        self.assertEqual(len(backend.cleanup_calls), 1)
        self.assertFalse(next(iter(backend.processes.values())).alive)

    def test_fail_closed_on_pid_creation_time_mismatch(self) -> None:
        backend = FakeWindowsBackend(app_kind="odbcad32_dialog")
        clock = FakeClock()

        def on_event(ev: dict[str, Any]) -> None:
            if ev["event"] == "instance_ready":
                # Simulate PID reuse / foreign creation time before setup transition.
                backend.processes[ev["pid"]].actual_creation_time += 999

        driver = ReflexDriver(backend, opt_in=True, event_sink=on_event, clock=clock, sleep=clock.sleep)
        result = driver.run(OdbcAd32DialogScenario(), poll_interval_s=0.01)

        self.assertFalse(result.ok)
        self.assertIn("Creation time mismatch", result.error or "")
        self.assertEqual(backend.posted_commands, [])
        # Cleanup refused to kill the foreign creation-time process!
        self.assertEqual(len(backend.terminate_refused_mismatch), 1)
        self.assertFalse(result.cleanup_ok)
        self.assertTrue(next(iter(backend.processes.values())).alive)

    def test_fail_closed_on_premature_exit_during_observation(self) -> None:
        backend = FakeWindowsBackend(app_kind="odbcad32_dialog")
        clock = FakeClock()
        events: list[dict[str, Any]] = []

        def on_event(ev: dict[str, Any]) -> None:
            events.append(ev)
            if ev["event"] == "condition_ready":
                # Killing the app instead of clicking Cancel must NOT verify as success.
                backend.processes[ev["pid"]].alive = False

        driver = ReflexDriver(backend, opt_in=True, event_sink=on_event, clock=clock, sleep=clock.sleep)
        result = driver.run(OdbcAd32DialogScenario(), response_timeout_s=2.0, poll_interval_s=0.05)

        self.assertFalse(result.ok)
        assert result.verification is not None
        self.assertFalse(result.verification.verified)
        self.assertEqual(result.verification.outcome, "ownership_lost")
        self.assertIn("response_failed", [e["event"] for e in events])

    def test_fail_closed_on_response_timeout_and_cleans_up(self) -> None:
        backend = FakeWindowsBackend(app_kind="mstsc_options")
        clock = FakeClock()
        events: list[dict[str, Any]] = []

        driver = ReflexDriver(backend, opt_in=True, event_sink=events.append, clock=clock, sleep=clock.sleep)
        result = driver.run(MstscOptionsScenario(), response_timeout_s=0.2, poll_interval_s=0.05)

        self.assertFalse(result.ok)
        self.assertTrue(result.cleanup_ok)
        assert result.verification is not None
        self.assertFalse(result.verification.verified)
        self.assertEqual(result.verification.outcome, "timeout")
        self.assertIn("response_timeout", [e["event"] for e in events])
        self.assertFalse(next(iter(backend.processes.values())).alive)

    def test_fail_closed_on_missing_setup_button_still_cleans_up(self) -> None:
        backend = FakeWindowsBackend(app_kind="mstsc_options", missing_setup_button=True)
        clock = FakeClock()
        driver = ReflexDriver(backend, opt_in=True, clock=clock, sleep=clock.sleep)
        result = driver.run(MstscOptionsScenario(), startup_timeout_s=0.1, poll_interval_s=0.05)

        self.assertFalse(result.ok)
        self.assertTrue(result.cleanup_ok)
        self.assertIn("initial state", result.error or "")
        self.assertEqual(backend.posted_commands, [])
        self.assertFalse(next(iter(backend.processes.values())).alive)

    def test_cli_list_describe_opt_in_and_fake_run(self) -> None:
        out = io.StringIO()
        err = io.StringIO()
        self.assertEqual(cli_main(["list"], stdout=out, stderr=err), 0)
        listed = json.loads(out.getvalue())
        names = [item["name"] for item in listed]
        self.assertEqual(names, ["mstsc_options", "odbcad32_dialog"])
        self.assertTrue(all("charmap" not in item["executable_name"].casefold() for item in listed))

        out = io.StringIO()
        self.assertEqual(cli_main(["describe", "odbcad32_dialog"], stdout=out, stderr=err), 0)
        desc = json.loads(out.getvalue())
        self.assertEqual(desc["executable_name"], "odbcad32.exe")
        self.assertEqual(desc["expected_target_label"], "Cancel")

        # Missing opt-in fails closed with exit code 2.
        old_env = os.environ.pop("JUMP_MASTER_REFLEX_OPT_IN", None)
        try:
            out, err = io.StringIO(), io.StringIO()
            rc = cli_main(["run", "mstsc_options"], stdout=out, stderr=err)
            self.assertEqual(rc, 2)
            self.assertIn("OptInRequiredError", err.getvalue())
        finally:
            if old_env is not None:
                os.environ["JUMP_MASTER_REFLEX_OPT_IN"] = old_env

        # End-to-end CLI run with fake backend + events file + ready file.
        backend = FakeWindowsBackend(app_kind="odbcad32_dialog")
        orig_list = backend.list_owned_windows
        clicks_done = {"done": False}

        def list_with_external_click(proc: OwnedProcess) -> list[WindowSnapshot]:
            wins = orig_list(proc)
            # Once modal opens, simulate external Jump Master click on the following poll.
            if not clicks_done["done"] and any(w.hwnd == 0x3002 for w in wins):
                clicks_done["done"] = True
                return wins
            if clicks_done["done"] and any(w.hwnd == 0x3002 for w in wins):
                backend.simulate_external_jump_master_click(proc.binding.pid, "Cancel")
                return orig_list(proc)
            return wins

        backend.list_owned_windows = list_with_external_click  # type: ignore[method-assign]
        with tempfile.TemporaryDirectory() as tmp:
            events_file = Path(tmp) / "events.jsonl"
            ready_file = Path(tmp) / "ready.json"
            out, err = io.StringIO(), io.StringIO()
            rc = cli_main(
                [
                    "run",
                    "odbcad32_dialog",
                    "--opt-in-live-windows",
                    "--poll-interval-s",
                    "0.001",
                    "--response-timeout-s",
                    "2.0",
                    "--events-file",
                    str(events_file),
                    "--ready-file",
                    str(ready_file),
                ],
                backend=backend,
                stdout=out,
                stderr=err,
            )
            self.assertEqual(rc, 0, err.getvalue())
            lines = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
            self.assertEqual(
                [line["event"] for line in lines],
                ["instance_ready", "condition_ready", "response_verified", "cleanup_complete", "run_result"],
            )
            self.assertTrue(lines[-1]["ok"])
            self.assertTrue(events_file.is_file())
            self.assertTrue(ready_file.is_file())

        # Opt-in on non-Windows with real backend fails closed with exit code 2.
        if sys.platform != "win32":
            out, err = io.StringIO(), io.StringIO()
            rc = cli_main(["run", "mstsc_options", "--opt-in-live-windows"], stdout=out, stderr=err)
            self.assertEqual(rc, 2)
            self.assertIn("PlatformUnsupportedError", err.getvalue())

    def test_arm_delay_verifies_ownership_before_setup(self) -> None:
        backend = FakeWindowsBackend(app_kind="mstsc_options")
        clock = FakeClock()
        verify_count = {"n": 0}
        orig_verify = backend.verify_owned

        def counting_verify(proc: OwnedProcess) -> None:
            verify_count["n"] += 1
            orig_verify(proc)

        backend.verify_owned = counting_verify  # type: ignore[method-assign]

        def on_event(ev: dict[str, Any]) -> None:
            if ev["event"] == "condition_ready":
                # Clock must have advanced at least arm_delay_s before condition arose.
                self.assertGreaterEqual(clock.now, 100.5)
                backend.simulate_external_jump_master_click(ev["pid"], ev["expected_target_label"])

        driver = ReflexDriver(backend, opt_in=True, event_sink=on_event, clock=clock, sleep=clock.sleep)
        result = driver.run(MstscOptionsScenario(), arm_delay_s=0.5, poll_interval_s=0.1, response_timeout_s=2.0)
        self.assertTrue(result.ok, result)
        self.assertGreaterEqual(verify_count["n"], 5)


if __name__ == "__main__":
    unittest.main()
