"""Scoped Win32 ctypes backend with PID + creation-time binding and no global input.

All live Win32 DLL calls are gated behind `sys.platform == "win32"`. Struct
definitions use fixed-width ctypes integers so layout tests can run on any OS.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .models import (
    ControlInfo,
    OwnershipError,
    PlatformUnsupportedError,
    ProcessBinding,
    SelfClickForbiddenError,
    WindowSnapshot,
    normalize_win32_label,
)

# Win32 constants
CREATE_SUSPENDED = 0x00000004
CREATE_NEW_PROCESS_GROUP = 0x00000200
STARTF_USESHOWWINDOW = 0x00000001
SW_SHOWNOACTIVATE = 4

JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000

WAIT_OBJECT_0 = 0x00000000
WAIT_TIMEOUT = 0x00000102

TH32CS_SNAPTHREAD = 0x00000004
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

WM_GETTEXT = 0x000D
WM_CLOSE = 0x0010
WM_COMMAND = 0x0111
BN_CLICKED = 0
SMTO_ABORTIFHUNG = 0x0002

# Only button text is ever read across processes via WM_GETTEXT; never read
# Edit, ComboBox, ListView, or Static text to avoid touching any user data.
READABLE_CONTROL_CLASSES = frozenset({"button"})


class FILETIME(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", ctypes.c_uint32),
        ("dwHighDateTime", ctypes.c_uint32),
    ]

    def to_int(self) -> int:
        return (int(self.dwHighDateTime) << 32) | int(self.dwLowDateTime)


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_int32),
        ("top", ctypes.c_int32),
        ("right", ctypes.c_int32),
        ("bottom", ctypes.c_int32),
    ]


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_uint32),
        ("lpReserved", ctypes.c_wchar_p),
        ("lpDesktop", ctypes.c_wchar_p),
        ("lpTitle", ctypes.c_wchar_p),
        ("dwX", ctypes.c_uint32),
        ("dwY", ctypes.c_uint32),
        ("dwXSize", ctypes.c_uint32),
        ("dwYSize", ctypes.c_uint32),
        ("dwXCountChars", ctypes.c_uint32),
        ("dwYCountChars", ctypes.c_uint32),
        ("dwFillAttribute", ctypes.c_uint32),
        ("dwFlags", ctypes.c_uint32),
        ("wShowWindow", ctypes.c_uint16),
        ("cbReserved2", ctypes.c_uint16),
        ("lpReserved2", ctypes.c_void_p),
        ("hStdInput", ctypes.c_void_p),
        ("hStdOutput", ctypes.c_void_p),
        ("hStdError", ctypes.c_void_p),
    ]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("hProcess", ctypes.c_void_p),
        ("hThread", ctypes.c_void_p),
        ("dwProcessId", ctypes.c_uint32),
        ("dwThreadId", ctypes.c_uint32),
    ]


class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
    ]


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
    ]


class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class THREADENTRY32(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_uint32),
        ("cntUsage", ctypes.c_uint32),
        ("th32ThreadID", ctypes.c_uint32),
        ("th32OwnerProcessID", ctypes.c_uint32),
        ("tpBasePri", ctypes.c_int32),
        ("tpDeltaPri", ctypes.c_int32),
        ("dwFlags", ctypes.c_uint32),
    ]


@dataclass
class OwnedProcess:
    """Live handle wrapper for a single disposable process launched by this driver."""

    binding: ProcessBinding
    process_handle: int = 0
    thread_handle: int = 0
    job_handle: int = 0
    closed: bool = False


class WindowsBackend(Protocol):
    """Minimal OS boundary required by `ReflexDriver`; fakes implement this offline."""

    def resolve_stock_executable(self, image_name: str) -> Path: ...

    def spawn(self, executable: Path, args: list[str], cwd: Path) -> OwnedProcess: ...

    def verify_owned(self, proc: OwnedProcess) -> None: ...

    def is_alive_and_owned(self, proc: OwnedProcess) -> bool: ...

    def list_owned_windows(self, proc: OwnedProcess) -> list[WindowSnapshot]: ...

    def post_button_command(
        self,
        proc: OwnedProcess,
        control: ControlInfo,
        *,
        forbidden_labels: frozenset[str],
    ) -> None: ...

    def cleanup_owned(self, proc: OwnedProcess, *, graceful_timeout_s: float = 2.0) -> bool: ...


def resolve_system32_executable(image_name: str, *, system_root: str | None = None, check_exists: bool = True) -> Path:
    """Resolve a stock Windows executable strictly inside `%SystemRoot%\\System32`."""
    if not image_name or "/" in image_name or "\\" in image_name or ".." in image_name:
        raise OwnershipError(f"Refusing non-basename executable name: {image_name!r}")
    if not image_name.casefold().endswith(".exe"):
        raise OwnershipError(f"Expected a .exe image name, got: {image_name!r}")
    root = system_root if system_root is not None else os.environ.get("SystemRoot") or os.environ.get("WINDIR")
    if not root:
        raise OwnershipError("SystemRoot/WINDIR environment variable is not set")
    candidate = Path(root) / "System32" / image_name
    if check_exists and not candidate.is_file():
        raise OwnershipError(f"Stock Windows executable not found in System32: {candidate}")
    return candidate


def _make_wparam_bn_clicked(control_id: int) -> int:
    return ((BN_CLICKED & 0xFFFF) << 16) | (control_id & 0xFFFF)


class Win32Backend:
    """Real Windows backend using only Python stdlib `ctypes`.

    Safety invariants:
    - Launches disposable instances via `CreateProcessW` with `lpApplicationName`
      pinned to `%SystemRoot%\\System32\\<image>.exe`, `CREATE_SUSPENDED`,
      `SW_SHOWNOACTIVATE`, and a per-instance Job Object (`KILL_ON_JOB_CLOSE`).
    - Binds ownership to `(pid, creation_time)` via `GetProcessTimes` on the
      retained process handle before resuming the process.
    - Inspects windows exclusively through `EnumThreadWindows` on the owned
      process's thread(s) and `EnumChildWindows` on verified owned HWNDs. Never
      calls `EnumWindows`, `FindWindowW`, `GetForegroundWindow`, `SendInput`,
      `SetForegroundWindow`, or `SetFocus`.
    - Sends state-transition commands exclusively via `PostMessageW(WM_COMMAND)`
      to verified owned child button parents, and refuses any control matching
      `forbidden_labels`.
    - Cleans up only the owned process handle after re-verifying PID and
      creation time.
    """

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise PlatformUnsupportedError(
                f"Win32Backend requires Windows (sys.platform == 'win32'), got {sys.platform!r}"
            )
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._wndenumproc = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t)
        self._configure_signatures()

    def _configure_signatures(self) -> None:
        k = self._kernel32
        u = self._user32

        k.CreateProcessW.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_wchar_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_wchar_p,
            ctypes.POINTER(STARTUPINFOW),
            ctypes.POINTER(PROCESS_INFORMATION),
        ]
        k.CreateProcessW.restype = ctypes.c_int

        k.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
        k.CreateJobObjectW.restype = ctypes.c_void_p

        k.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
        k.SetInformationJobObject.restype = ctypes.c_int

        k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        k.AssignProcessToJobObject.restype = ctypes.c_int

        k.ResumeThread.argtypes = [ctypes.c_void_p]
        k.ResumeThread.restype = ctypes.c_uint32

        k.GetProcessTimes.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(FILETIME),
            ctypes.POINTER(FILETIME),
            ctypes.POINTER(FILETIME),
            ctypes.POINTER(FILETIME),
        ]
        k.GetProcessTimes.restype = ctypes.c_int

        k.GetProcessId.argtypes = [ctypes.c_void_p]
        k.GetProcessId.restype = ctypes.c_uint32

        k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        k.WaitForSingleObject.restype = ctypes.c_uint32

        k.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        k.TerminateProcess.restype = ctypes.c_int

        k.CloseHandle.argtypes = [ctypes.c_void_p]
        k.CloseHandle.restype = ctypes.c_int

        k.CreateToolhelp32Snapshot.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
        k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p

        k.Thread32First.argtypes = [ctypes.c_void_p, ctypes.POINTER(THREADENTRY32)]
        k.Thread32First.restype = ctypes.c_int

        k.Thread32Next.argtypes = [ctypes.c_void_p, ctypes.POINTER(THREADENTRY32)]
        k.Thread32Next.restype = ctypes.c_int

        u.EnumThreadWindows.argtypes = [ctypes.c_uint32, self._wndenumproc, ctypes.c_ssize_t]
        u.EnumThreadWindows.restype = ctypes.c_int

        u.EnumChildWindows.argtypes = [ctypes.c_void_p, self._wndenumproc, ctypes.c_ssize_t]
        u.EnumChildWindows.restype = ctypes.c_int

        u.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        u.GetWindowThreadProcessId.restype = ctypes.c_uint32

        u.IsWindow.argtypes = [ctypes.c_void_p]
        u.IsWindow.restype = ctypes.c_int

        u.IsWindowVisible.argtypes = [ctypes.c_void_p]
        u.IsWindowVisible.restype = ctypes.c_int

        u.IsWindowEnabled.argtypes = [ctypes.c_void_p]
        u.IsWindowEnabled.restype = ctypes.c_int

        u.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
        u.GetClassNameW.restype = ctypes.c_int

        u.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
        u.GetWindowTextW.restype = ctypes.c_int

        u.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(RECT)]
        u.GetWindowRect.restype = ctypes.c_int

        u.GetParent.argtypes = [ctypes.c_void_p]
        u.GetParent.restype = ctypes.c_void_p

        u.GetDlgCtrlID.argtypes = [ctypes.c_void_p]
        u.GetDlgCtrlID.restype = ctypes.c_int

        u.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_size_t, ctypes.c_size_t]
        u.PostMessageW.restype = ctypes.c_int

        u.SendMessageTimeoutW.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_size_t,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_size_t),
        ]
        u.SendMessageTimeoutW.restype = ctypes.c_ssize_t

    def resolve_stock_executable(self, image_name: str) -> Path:
        return resolve_system32_executable(image_name, check_exists=True)

    def _read_creation_time(self, process_handle: int) -> int:
        created, exited, kernel_t, user_t = FILETIME(), FILETIME(), FILETIME(), FILETIME()
        ok = self._kernel32.GetProcessTimes(
            ctypes.c_void_p(process_handle),
            ctypes.byref(created),
            ctypes.byref(exited),
            ctypes.byref(kernel_t),
            ctypes.byref(user_t),
        )
        if not ok:
            raise OwnershipError(f"GetProcessTimes failed (winerror={ctypes.get_last_error()})")
        value = created.to_int()
        if value <= 0:
            raise OwnershipError("GetProcessTimes returned a zero creation time")
        return value

    def _attach_kill_on_close_job(self, process_handle: int) -> int:
        job = self._kernel32.CreateJobObjectW(None, None)
        if not job:
            raise OwnershipError(f"CreateJobObjectW failed (winerror={ctypes.get_last_error()})")
        limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = self._kernel32.SetInformationJobObject(
            ctypes.c_void_p(job),
            JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
            ctypes.byref(limits),
            ctypes.sizeof(limits),
        )
        if not ok:
            err = ctypes.get_last_error()
            self._kernel32.CloseHandle(ctypes.c_void_p(job))
            raise OwnershipError(f"SetInformationJobObject failed (winerror={err})")
        if not self._kernel32.AssignProcessToJobObject(ctypes.c_void_p(job), ctypes.c_void_p(process_handle)):
            err = ctypes.get_last_error()
            self._kernel32.CloseHandle(ctypes.c_void_p(job))
            raise OwnershipError(f"AssignProcessToJobObject failed (winerror={err})")
        return int(job)

    def spawn(self, executable: Path, args: list[str], cwd: Path) -> OwnedProcess:
        cmd_line = subprocess.list2cmdline([str(executable), *args])
        # CreateProcessW may mutate lpCommandLine in place; pass a mutable buffer.
        cmd_buf = ctypes.create_unicode_buffer(cmd_line)
        startup = STARTUPINFOW()
        startup.cb = ctypes.sizeof(STARTUPINFOW)
        startup.dwFlags = STARTF_USESHOWWINDOW
        startup.wShowWindow = SW_SHOWNOACTIVATE
        proc_info = PROCESS_INFORMATION()

        ok = self._kernel32.CreateProcessW(
            str(executable),
            cmd_buf,
            None,
            None,
            0,
            CREATE_SUSPENDED | CREATE_NEW_PROCESS_GROUP,
            None,
            str(cwd),
            ctypes.byref(startup),
            ctypes.byref(proc_info),
        )
        if not ok:
            raise OwnershipError(f"CreateProcessW failed for {executable} (winerror={ctypes.get_last_error()})")

        h_proc = int(proc_info.hProcess or 0)
        h_thread = int(proc_info.hThread or 0)
        pid = int(proc_info.dwProcessId)
        tid = int(proc_info.dwThreadId)
        h_job = 0

        try:
            if not h_proc or not h_thread or pid <= 0 or tid <= 0:
                raise OwnershipError("CreateProcessW returned incomplete process or thread identity")
            h_job = self._attach_kill_on_close_job(h_proc)
            creation_time = self._read_creation_time(h_proc)
            res = self._kernel32.ResumeThread(ctypes.c_void_p(h_thread))
            if res == 0xFFFFFFFF:
                raise OwnershipError(f"ResumeThread failed (winerror={ctypes.get_last_error()})")
            binding = ProcessBinding(
                pid=pid,
                creation_time=creation_time,
                main_tid=tid,
                executable=str(executable),
            )
            return OwnedProcess(
                binding=binding,
                process_handle=h_proc,
                thread_handle=h_thread,
                job_handle=h_job,
            )
        except Exception:
            if h_proc:
                self._kernel32.TerminateProcess(ctypes.c_void_p(h_proc), 1)
                self._kernel32.CloseHandle(ctypes.c_void_p(h_proc))
            if h_thread:
                self._kernel32.CloseHandle(ctypes.c_void_p(h_thread))
            if h_job:
                self._kernel32.CloseHandle(ctypes.c_void_p(h_job))
            raise

    def verify_owned(self, proc: OwnedProcess) -> None:
        if proc.closed or not proc.process_handle:
            raise OwnershipError("Owned process handle is closed")
        wait_state = self._kernel32.WaitForSingleObject(ctypes.c_void_p(proc.process_handle), 0)
        if wait_state != WAIT_TIMEOUT:
            raise OwnershipError(
                f"Owned process {proc.binding.identity} is no longer alive (wait_state={wait_state:#x})"
            )
        current_pid = int(self._kernel32.GetProcessId(ctypes.c_void_p(proc.process_handle)))
        if current_pid != proc.binding.pid:
            raise OwnershipError(f"Process PID mismatch: expected {proc.binding.pid}, got {current_pid}")
        current_created = self._read_creation_time(proc.process_handle)
        if current_created != proc.binding.creation_time:
            raise OwnershipError(
                f"Process creation time mismatch for PID {proc.binding.pid}: "
                f"expected {proc.binding.creation_time}, got {current_created}"
            )

    def is_alive_and_owned(self, proc: OwnedProcess) -> bool:
        try:
            self.verify_owned(proc)
            return True
        except OwnershipError:
            return False

    def _window_pid(self, hwnd: int) -> int:
        pid = ctypes.c_uint32(0)
        self._user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
        return int(pid.value)

    def _owned_thread_ids(self, proc: OwnedProcess) -> list[int]:
        """Return thread IDs belonging exclusively to `proc.binding.pid`."""
        tids: list[int] = [proc.binding.main_tid]
        snap = self._kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0)
        if not snap or snap == INVALID_HANDLE_VALUE:
            return tids
        try:
            entry = THREADENTRY32()
            entry.dwSize = ctypes.sizeof(THREADENTRY32)
            ok = self._kernel32.Thread32First(ctypes.c_void_p(snap), ctypes.byref(entry))
            while ok:
                if int(entry.th32OwnerProcessID) == proc.binding.pid:
                    tid = int(entry.th32ThreadID)
                    if tid not in tids:
                        tids.append(tid)
                ok = self._kernel32.Thread32Next(ctypes.c_void_p(snap), ctypes.byref(entry))
        finally:
            self._kernel32.CloseHandle(ctypes.c_void_p(snap))
        return tids

    def _class_name(self, hwnd: int) -> str:
        buf = ctypes.create_unicode_buffer(256)
        length = self._user32.GetClassNameW(ctypes.c_void_p(hwnd), buf, len(buf))
        return buf.value[: max(0, length)]

    def _top_level_title(self, hwnd: int) -> str:
        buf = ctypes.create_unicode_buffer(256)
        length = self._user32.GetWindowTextW(ctypes.c_void_p(hwnd), buf, len(buf))
        return buf.value[: max(0, length)]

    def _control_text(self, hwnd: int) -> str:
        # Cross-process child controls require WM_GETTEXT (GetWindowTextW returns empty).
        buf = ctypes.create_unicode_buffer(256)
        result = ctypes.c_size_t(0)
        ok = self._user32.SendMessageTimeoutW(
            ctypes.c_void_p(hwnd),
            WM_GETTEXT,
            len(buf),
            ctypes.cast(buf, ctypes.c_void_p),
            SMTO_ABORTIFHUNG,
            500,
            ctypes.byref(result),
        )
        if not ok:
            return ""
        return buf.value[: min(int(result.value), len(buf) - 1)]

    def _snapshot_controls(self, proc: OwnedProcess, root_hwnd: int) -> tuple[ControlInfo, ...]:
        controls: list[ControlInfo] = []

        def on_child(child_raw: int, _lparam: int) -> int:
            child_hwnd = int(child_raw)
            if not child_hwnd or self._window_pid(child_hwnd) != proc.binding.pid:
                return 1
            cls = self._class_name(child_hwnd)
            parent = int(self._user32.GetParent(ctypes.c_void_p(child_hwnd)) or 0)
            ctrl_id = int(self._user32.GetDlgCtrlID(ctypes.c_void_p(child_hwnd)))
            visible = bool(self._user32.IsWindowVisible(ctypes.c_void_p(child_hwnd)))
            enabled = bool(self._user32.IsWindowEnabled(ctypes.c_void_p(child_hwnd)))
            raw_text = self._control_text(child_hwnd) if cls.casefold() in READABLE_CONTROL_CLASSES else ""
            controls.append(
                ControlInfo(
                    hwnd=child_hwnd,
                    parent_hwnd=parent,
                    control_id=ctrl_id,
                    class_name=cls,
                    raw_text=raw_text,
                    visible=visible,
                    enabled=enabled,
                )
            )
            return 1

        cb = self._wndenumproc(on_child)
        self._user32.EnumChildWindows(ctypes.c_void_p(root_hwnd), cb, 0)
        return tuple(controls)

    def list_owned_windows(self, proc: OwnedProcess) -> list[WindowSnapshot]:
        self.verify_owned(proc)
        hwnds: list[int] = []
        seen: set[int] = set()

        def on_thread_window(hwnd_raw: int, _lparam: int) -> int:
            hwnd = int(hwnd_raw)
            if hwnd and hwnd not in seen and self._window_pid(hwnd) == proc.binding.pid:
                seen.add(hwnd)
                hwnds.append(hwnd)
            return 1

        cb = self._wndenumproc(on_thread_window)
        # Fast path: primary UI thread only (zero enumeration outside our thread).
        self._user32.EnumThreadWindows(proc.binding.main_tid, cb, 0)
        # Fallback only if the owned process hosts its UI on a secondary thread of the same PID.
        if not hwnds:
            for tid in self._owned_thread_ids(proc):
                if tid != proc.binding.main_tid:
                    self._user32.EnumThreadWindows(tid, cb, 0)

        snapshots: list[WindowSnapshot] = []
        for hwnd in hwnds:
            self.verify_owned(proc)
            if not self._user32.IsWindow(ctypes.c_void_p(hwnd)):
                continue
            if self._window_pid(hwnd) != proc.binding.pid:
                continue
            rect = RECT()
            self._user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(rect))
            snapshots.append(
                WindowSnapshot(
                    hwnd=hwnd,
                    pid=proc.binding.pid,
                    class_name=self._class_name(hwnd),
                    title=self._top_level_title(hwnd),
                    visible=bool(self._user32.IsWindowVisible(ctypes.c_void_p(hwnd))),
                    enabled=bool(self._user32.IsWindowEnabled(ctypes.c_void_p(hwnd))),
                    rect=(int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)),
                    controls=self._snapshot_controls(proc, hwnd),
                )
            )
        return snapshots

    def post_button_command(
        self,
        proc: OwnedProcess,
        control: ControlInfo,
        *,
        forbidden_labels: frozenset[str],
    ) -> None:
        self.verify_owned(proc)
        normalized = control.label.casefold()
        normalized_forbidden = {normalize_win32_label(lbl).casefold() for lbl in forbidden_labels}
        if normalized in normalized_forbidden:
            raise SelfClickForbiddenError(f"Refusing to invoke expected target response button {control.label!r}")
        if control.class_name.casefold() != "button":
            raise OwnershipError(f"Refusing WM_COMMAND on non-Button control class {control.class_name!r}")
        if control.control_id <= 0:
            raise OwnershipError(f"Refusing WM_COMMAND with non-positive control ID {control.control_id}")
        if not control.hwnd or not control.parent_hwnd:
            raise OwnershipError("Refusing WM_COMMAND with null control or parent HWND")
        if self._window_pid(control.hwnd) != proc.binding.pid:
            raise OwnershipError(f"Control HWND {control.hwnd:#x} does not belong to PID {proc.binding.pid}")
        if self._window_pid(control.parent_hwnd) != proc.binding.pid:
            raise OwnershipError(f"Parent HWND {control.parent_hwnd:#x} does not belong to PID {proc.binding.pid}")

        wparam = _make_wparam_bn_clicked(control.control_id)
        ok = self._user32.PostMessageW(
            ctypes.c_void_p(control.parent_hwnd),
            WM_COMMAND,
            wparam,
            control.hwnd,
        )
        if not ok:
            raise OwnershipError(f"PostMessageW(WM_COMMAND) failed (winerror={ctypes.get_last_error()})")

    def _close_handles(self, proc: OwnedProcess) -> None:
        if proc.thread_handle:
            self._kernel32.CloseHandle(ctypes.c_void_p(proc.thread_handle))
            proc.thread_handle = 0
        if proc.process_handle:
            self._kernel32.CloseHandle(ctypes.c_void_p(proc.process_handle))
            proc.process_handle = 0
        if proc.job_handle:
            self._kernel32.CloseHandle(ctypes.c_void_p(proc.job_handle))
            proc.job_handle = 0
        proc.closed = True

    def cleanup_owned(self, proc: OwnedProcess, *, graceful_timeout_s: float = 2.0) -> bool:
        if proc.closed or not proc.process_handle:
            self._close_handles(proc)
            return True

        cleaned = False
        try:
            # Step 1: graceful WM_CLOSE to owned top-level windows if identity still matches.
            if self.is_alive_and_owned(proc):
                try:
                    windows = self.list_owned_windows(proc)
                except OwnershipError:
                    windows = []
                for win in windows:
                    if self._window_pid(win.hwnd) == proc.binding.pid:
                        self._user32.PostMessageW(ctypes.c_void_p(win.hwnd), WM_CLOSE, 0, 0)
                deadline = time.monotonic() + max(0.0, graceful_timeout_s)
                while time.monotonic() < deadline:
                    wait_state = self._kernel32.WaitForSingleObject(ctypes.c_void_p(proc.process_handle), 50)
                    if wait_state == WAIT_OBJECT_0:
                        cleaned = True
                        break

            # Step 2: if still alive, re-verify PID + creation time before TerminateProcess.
            if not cleaned:
                wait_state = self._kernel32.WaitForSingleObject(ctypes.c_void_p(proc.process_handle), 0)
                if wait_state == WAIT_OBJECT_0:
                    cleaned = True
                elif self.is_alive_and_owned(proc):
                    self._kernel32.TerminateProcess(ctypes.c_void_p(proc.process_handle), 0)
                    final_wait = self._kernel32.WaitForSingleObject(ctypes.c_void_p(proc.process_handle), 3000)
                    cleaned = final_wait == WAIT_OBJECT_0
        finally:
            self._close_handles(proc)
        return cleaned
