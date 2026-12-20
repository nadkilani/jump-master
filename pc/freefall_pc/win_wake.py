"""Content-free wakeups for a Live wait in one approved Windows process.

An event only suggests re-reading accessibility through the normal client.
The existing timer and frame wakeups still work if Windows refuses the hook.
"""

import asyncio
import ctypes as ct
import os
import re
import threading
from ctypes import wintypes as w


def start(identity: str, notify):
    """Return a synchronous stop function or None. Called on the asyncio loop."""
    if os.name != "nt" or not isinstance(identity, str) or not re.fullmatch(r"[0-9]{1,10}-[0-9]{1,20}", identity):
        return None
    pid, created = map(int, identity.split("-"))
    # A zero DWORD would watch the entire desktop, including after integer overflow.
    if not 0 < pid <= 0xFFFFFFFF or pid == os.getpid() or not created:
        return None
    loop = asyncio.get_running_loop()
    kernel, user = ct.WinDLL("kernel32"), ct.WinDLL("user32")
    callback = ct.WINFUNCTYPE(None, w.HANDLE, w.DWORD, w.HWND, w.LONG, w.LONG, w.DWORD, w.DWORD)
    kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel.OpenProcess.restype = w.HANDLE
    kernel.GetProcessTimes.argtypes = [w.HANDLE] + [ct.POINTER(w.FILETIME)] * 4
    kernel.CreateEventW.argtypes = [ct.c_void_p, w.BOOL, w.BOOL, w.LPCWSTR]
    kernel.CreateEventW.restype = w.HANDLE
    kernel.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
    kernel.SetEvent.argtypes = kernel.CloseHandle.argtypes = [w.HANDLE]
    user.SetWinEventHook.argtypes = [w.DWORD, w.DWORD, w.HMODULE, callback, w.DWORD, w.DWORD, w.DWORD]
    user.SetWinEventHook.restype = w.HANDLE
    user.UnhookWinEvent.argtypes = [w.HANDLE]
    user.MsgWaitForMultipleObjectsEx.argtypes = [w.DWORD, ct.POINTER(w.HANDLE), w.DWORD, w.DWORD, w.DWORD]
    user.PeekMessageW.argtypes = [ct.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT]

    process = kernel.OpenProcess(0x101000, False, pid)  # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        return None
    times = [w.FILETIME() for _ in range(4)]
    valid = (
        kernel.GetProcessTimes(process, *times) and (times[0].dwHighDateTime << 32 | times[0].dwLowDateTime) == created
    )
    if not valid or kernel.WaitForSingleObject(process, 0) != 258:  # WAIT_TIMEOUT = still running
        kernel.CloseHandle(process)
        return None
    cancel = kernel.CreateEventW(None, True, False, None)
    if not cancel:
        kernel.CloseHandle(process)
        return None

    closed = pending = False
    lock = threading.Lock()

    def stop():
        nonlocal closed
        with lock:
            if not closed:
                closed = True
                kernel.SetEvent(cancel)

    def deliver():
        nonlocal pending
        pending = False
        with lock:
            if closed or kernel.WaitForSingleObject(process, 0) != 258:
                return
        notify()

    @callback
    def changed(_hook, event, hwnd, obj, _child, _tid, _time):
        nonlocal pending
        # Ignore cursor and geometry traffic. Queue only one callback at a
        # time. The loop's Event coalesces further hints until the next read.
        if closed or pending or not hwnd or obj == -9 or event == 0x800B:
            return
        pending = True
        try:
            loop.call_soon_threadsafe(deliver)
        except RuntimeError:  # Loop shutdown raced this callback.
            stop()

    def listen():
        # OUTOFCONTEXT events are delivered on the thread that installs the hook.
        # Wait for cancellation, process exit or messages without an idle poll.
        handles = (w.HANDLE * 2)(cancel, process)
        message = w.MSG()
        hook = None
        try:
            user.PeekMessageW(ct.byref(message), None, 0, 0, 0)
            if closed or kernel.WaitForSingleObject(process, 0) != 258:
                return
            hook = user.SetWinEventHook(0x8000, 0x800E, None, changed, pid, 0, 0)
            while hook and not closed:
                if user.MsgWaitForMultipleObjectsEx(2, handles, 0xFFFFFFFF, 0x04FF, 4) != 2:
                    break
                user.PeekMessageW(ct.byref(message), None, 0, 0, 1)
        finally:
            stop()
            if hook:
                user.UnhookWinEvent(hook)
            kernel.CloseHandle(cancel)
            kernel.CloseHandle(process)

    try:
        threading.Thread(target=listen, name="Live app events", daemon=True).start()
    except RuntimeError:
        kernel.CloseHandle(cancel)
        kernel.CloseHandle(process)
        return None
    return stop
