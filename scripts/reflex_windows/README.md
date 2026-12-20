# Windows Reflex Test Driver (`scripts/reflex_windows/`)

Reusable, opt-in Python standard-library test driver for Mission 1 anticipation
tests against **two stock Windows 10/11 Win32 applications** (other than
Character Map).

The driver launches a fresh disposable instance bound by `(pid, creation_time)`,
triggers a harmless UI state transition without global input or focus stealing,
reports the exact expected target button label and timestamps, and independently
observes whether a **separate Jump Master runner** clicks that named button.
The driver **never clicks the expected target button itself** and fails closed
on any ownership, state, or timeout anomaly.

## Stock Windows Scenarios

| Scenario | Stock Executable | Harmless Setup Transition (Driver) | Expected Target Button (Jump Master) | Independent Verification (Driver) |
| --- | --- | --- | --- | --- |
| `mstsc_options` | `%SystemRoot%\System32\mstsc.exe /edit <temp.rdp>` | Posts targeted `WM_COMMAND` to `Hide Options` on the owned `#32770` dialog so the dialog collapses and `Show Options` appears | `Show Options` | Button flips back to `Hide Options`, tab control becomes visible again and/or dialog height expands, while `(pid, creation_time)` stays alive |
| `odbcad32_dialog` | `%SystemRoot%\System32\odbcad32.exe` | Posts targeted `WM_COMMAND` to `Add...` on the owned property page so the modal dialog (`Create New Data Source`) appears with `Cancel` while the main sheet disables | `Cancel` | Owned modal dialog closes and main property sheet re-enables (`IsWindowEnabled == True`), while `(pid, creation_time)` stays alive |

### Why these two apps (and not UWP Calculator or Win11 Notepad)

- Both `mstsc.exe` and `odbcad32.exe` are standalone, non-admin (`asInvoker`)
  stock Win32 executables present under `%SystemRoot%\System32` on Windows 10
  and Windows 11 Home/Pro/Enterprise/Server.
- Each `CreateProcessW` launch creates a dedicated child process whose kernel
  handle, PID, primary thread ID, and `GetProcessTimes` creation time belong
  exclusively to the driver.
- By contrast, `calc.exe` is a launcher stub for single-process Store
  `CalculatorApp.exe` hosted in shared `ApplicationFrameHost.exe`, and Windows
  11 `notepad.exe` redirects to the tabbed Store Notepad that can attach to a
  user's open tabs.

## Safety Invariants

- **Opt-in only**: live execution requires `--opt-in-live-windows` or
  `JUMP_MASTER_REFLEX_OPT_IN=1` and `sys.platform == "win32"`.
- **PID + creation-time binding**: launched with `CREATE_SUSPENDED`, bound to a
  per-instance Job Object (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`), and recorded
  with `GetProcessTimes` before `ResumeThread`. The `process_identity` emitted
  is `f"{pid}-{creation_time}"`, matching Jump Master's `FREEFALL_PC_TARGET`.
- **No broad desktop inspection**: enumerates only the owned process's own
  thread windows (`EnumThreadWindows`) and verified child controls
  (`EnumChildWindows`). Never calls `EnumWindows`, `FindWindowW`, or
  `GetForegroundWindow`. Only reads text (`WM_GETTEXT`) from `Button` controls.
- **No global input or focus**: sets `SW_SHOWNOACTIVATE` on launch and triggers
  setup exclusively via `PostMessageW(WM_COMMAND, ...)` to the verified owned
  parent HWND. Never calls `SendInput`, `SetForegroundWindow`, or `SetFocus`.
- **No self-click**: structurally blocked in both `ReflexDriver` and
  `Win32Backend` (`SelfClickForbiddenError`).
- **No personal data, network, or persistent changes**: `mstsc_options` passes
  `/edit` with a disposable temp `.rdp` file containing
  `full address:s:reflex-disposable.invalid` and blank `username:s:` (never
  connects; deleted on exit). `odbcad32_dialog` opens and cancels the modal
  dialog without modifying any DSN.
- **Fail-closed cleanup**: cleans up only its own `(pid, creation_time)`
  process handle (`WM_CLOSE` -> wait -> re-verified `TerminateProcess` ->
  close handles & Job Object).

## CLI Usage

Offline inspection (safe on Linux, macOS, and Windows):

```bash
python3 -m scripts.reflex_windows list
python3 -m scripts.reflex_windows describe mstsc_options
python3 -m unittest discover -s scripts/reflex_windows -v
```

Opt-in live run on Windows (PowerShell 7):

```powershell
python -m scripts.reflex_windows run mstsc_options `
  --opt-in-live-windows `
  --arm-delay-s 1.5 `
  --response-timeout-s 20 `
  --ready-file "$env:TEMP\reflex-ready.json" `
  --events-file "$env:TEMP\reflex-events.jsonl"
```

```powershell
python -m scripts.reflex_windows run odbcad32_dialog `
  --opt-in-live-windows `
  --arm-delay-s 1.5 `
  --response-timeout-s 20
```

## Event Contract for a Separate Jump Master Runner

Each line printed to stdout (and mirrored to `--events-file`) is a JSON object:

1. `instance_ready` — emitted as soon as the disposable app opens, giving
   `process_identity` (`"<pid>-<creation_time>"`), `app_image`, `main_hwnd`,
   and `expected_target_label` so Jump Master can bind `FREEFALL_PC_TARGET`
   before the condition arises.
2. `condition_ready` — emitted (and atomically written to `--ready-file` if
   configured) the instant the UI condition arises, containing:
   - `process_identity`, `pid`, `creation_time`
   - `target_window_hwnd`
   - `expected_target_label` (`"Show Options"` or `"Cancel"`)
   - `expected_target_role` (`"button"`)
   - `condition_timestamp_utc`, `condition_epoch_ns`, `condition_monotonic_ns`
3. `response_verified` / `response_timeout` / `response_failed` — independent
   post-click observation with `observed_timestamp_utc`, `observed_monotonic_ns`,
   and `response_latency_ms`.
4. `cleanup_complete` and final `run_result` (`ok: true` only if verified and
   cleaned up cleanly; process exits `0` on success, `1` on failure/timeout,
   `2` on missing opt-in or unsupported platform).

Example external Jump Master runner handoff (PowerShell concept):

```powershell
# 1. Start the driver in a background job/process writing --ready-file.
# 2. Wait for --ready-file to appear, read process_identity and expected_target_label:
$cond = Get-Content "$env:TEMP\reflex-ready.json" | ConvertFrom-Json
$env:FREEFALL_PC_TARGET = $cond.process_identity
# 3. Ask Jump Master (background mode, bound to $cond.process_identity) to click
#    $cond.expected_target_label (e.g. "Click Show Options" or "Click Cancel").
# 4. Wait for the driver process to exit 0 and inspect response_verified latency.
```

## Manual Windows Validation Checklist

Because cloud Linux hosts cannot execute live Win32 GUI apps, validate on a
real Windows 10/11 desktop session before relying on live timings:

1. Run offline checks first:
   `py -3 -m unittest discover -s scripts/reflex_windows -v`
2. Verify fail-closed opt-in gate (must exit `2` without opening any window):
   `py -3 -m scripts.reflex_windows run mstsc_options`
3. Validate `mstsc_options` live:
   - Run with `--opt-in-live-windows --response-timeout-s 25`.
   - Confirm `mstsc.exe` opens displaying `reflex-disposable.invalid`, collapses
     to show `Show Options`, and prints `condition_ready`.
   - Have Jump Master (or a manual click during initial driver validation)
     click `Show Options`.
   - Confirm `response_verified` (`verified: true`), `cleanup_complete`, exit
     code `0`, and zero leftover `mstsc.exe` instances or temp `.rdp` files.
4. Validate `odbcad32_dialog` live:
   - Run with `--opt-in-live-windows --response-timeout-s 25`.
   - Confirm `odbcad32.exe` opens `Create New Data Source` with `Cancel`
     enabled and prints `condition_ready`.
   - Have Jump Master click `Cancel`.
   - Confirm modal closes, main sheet re-enables, `response_verified` prints,
     and `odbcad32.exe` exits cleanly on cleanup.
5. Validate negative cases:
   - Do not click until timeout -> confirm exit code `1`, `response_timeout`,
     and automatic cleanup of the launched instance.
   - Manually close the app before clicking the target -> confirm exit code
     `1`, `response_failed` (`outcome: "ownership_lost"`), never a false pass.

## Limitations

- **Unverified on live Windows from this Linux host**: all Win32 `ctypes`
  calls and live app behaviors (`mstsc.exe /edit`, `odbcad32.exe`) were checked
  against Microsoft Win32 specifications and offline unit tests with a fake
  backend, not executed against a live Windows desktop on this host.
- **English Windows labels by default**: `Hide Options` / `Show Options` and
  `Add...` / `Cancel` match English Windows UI. On non-English Windows builds,
  pass `--setup-label` and `--target-label` (otherwise startup fails closed).
- **Initial window activation**: the driver requests `SW_SHOWNOACTIVATE` and
  never calls `SetForegroundWindow` or `SetFocus`, but Windows itself may still
  activate newly created `#32770` dialogs on some builds.
- **User DSN list visibility (`odbcad32_dialog`)**: while the driver never
  reads `SysListView32` text (only `Button` controls), the `User DSN` tab is
  briefly visible behind `Create New Data Source` if custom user DSNs exist on
  the test machine. Prefer a clean test profile or `mstsc_options` on personal
  machines with sensitive DSN names.
- **Headless / Session 0 unsupported**: interactive desktop session is required
  for real Win32 windows to render and receive `WM_COMMAND`.
