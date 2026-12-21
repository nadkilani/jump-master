# Can Windows tell us when a short message appears?

This offline probe compares periodic reads with Windows UI Automation notifications.
It opens a small WPF window for about nine seconds and reads one text control in
that window. It uses no desktop screenshots, input, app credentials or models.

## Run on Windows

From the repository root in PowerShell with .NET Framework 4.8 installed, run

```powershell
$fw = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$output = Join-Path $env:TEMP ("SignalProbe-" + [guid]::NewGuid() + ".exe")
try {
    & "$fw\csc.exe" /nologo /r:System.Xaml.dll /r:"$fw\WPF\UIAutomationClient.dll" `
        /r:"$fw\WPF\UIAutomationTypes.dll" /r:"$fw\WPF\WindowsBase.dll" `
        /r:"$fw\WPF\PresentationCore.dll" /r:"$fw\WPF\PresentationFramework.dll" `
        /out:$output scripts\anticipation_windows\SignalProbe.cs
    if ($LASTEXITCODE -ne 0) { throw "Compilation failed" }
    & $output
    if ($LASTEXITCODE -ne 0) { throw "Probe did not finish" }
} finally {
    if (Test-Path -LiteralPath $output) { Remove-Item -LiteralPath $output }
}
```

The app alternates between Working and Export failed. Each of five gaps precedes
three requested durations. A single worker runs the three readers against the
same control. The poll reader checks every 250 ms. The event reader wakes on
name changes. The batched reader groups wakeups for 12 ms from the first one.
Each reads the current name. A notification by itself scores nothing.

Each trial counts once if a matching read finishes inside its interval. CSV goes
to stdout. The timing columns use the UI thread's text assignments and include
only caught trials for p50 (lower median) and maximum delay. These are neither
display presentation times nor voice response times. Stderr reports all reads
and positive reads outside an interval. Check both streams for missed events,
duplicates and scheduling delays.

## First three runs on one Windows PC

| Requested duration | 250 ms poll | Event | Batched event |
| --- | ---: | ---: | ---: |
| 75 ms | 5/15 | 15/15 | 15/15 |
| 150 ms | 10/15 | 15/15 | 15/15 |
| 300 ms | 15/15 | 15/15 | 15/15 |
| Total reads | 99 | 178 | 90 |
| Longest delay on a hit | 237 ms | 17 ms | 35 ms |

No reader reported a failure outside the measured intervals. All three shared a
worker in one process. The 250 ms reader is a reference point, not a run of
Jump Master's adaptive capture. This measures a cooperative WPF control. Other
apps can omit events or expose the text as a generic pane.

## Next Windows integration steps

1. Run across process boundaries with a scoped listener on one test window.
   Repeat with a browser, WPF and WinForms. Score missing text controls and
   missing notifications separately. Include a silent control that only polling
   can observe.
2. Keep normal capture running. Prototype one extra local refresh after a burst
   of notifications. Drop pending work on stop, hold, target change or a new
   capture generation. Require matching frame geometry before reading a table.
3. Compare baseline and assisted capture with the same cases. Record CPU time,
   extra captures, provider traffic and speech interruption latency. Reject any
   cross-window observations or new remote messages from the local wakeup.
4. Run the eight [replay cases](https://github.com/nadkilani/jump-master/pull/290)
   twice, first from the supplied trace and then from the rendered UI without
   access to fixture state. Separate capture misses, recognition errors and
   incorrect proposals. Leave execution disconnected during these runs.

---

## Cross-process Windows perception lab

Stacked on `SignalProbe.cs` (#293), the lab separates the disposable synthetic UI
into its own OS process (`FixtureHost.cs`, supporting both **WPF** and
**WinForms**) and observes it from a separate read-only process
(`ObserverProbe.cs`), then scores ground truth against measured observations and
emits `#295`-compatible replay v1 observed traces (`perception_lab.py`,
`replay_v1.py`).

### Safety and isolation boundaries

- **Synthetic only**: launches disposable non-activating WPF and WinForms
  windows (`JumpMasterPerceptionFixture-*`) with synthetic report-export
  controls (`jm_scope`, `jm_status`, `jm_hint`, `jm_visual_canvas`). No real
  desktop or user apps.
- **Strict HWND/PID scoping**: `ObserverProbe.exe` verifies `IsWindow`,
  `GetWindowThreadProcessId == expectedPid`, live process state, window title
  prefix, and UIA `ProcessId`/`NativeWindowHandle` before attaching and before
  every read. Never enumerates `AutomationElement.RootElement` or arbitrary
  windows.
- **Read-only**: zero `SendInput`, zero clicks, zero keys, zero `InvokePattern`.
- **Local visual fallback without desktop capture**: uses `PrintWindow`
  (`PW_CLIENTONLY | PW_RENDERFULLCONTENT`, falling back to `PW_CLIENTONLY`) into
  a private offscreen `CreateDIBSection` memory buffer scoped strictly to the
  verified fixture HWND. Never calls `CopyFromScreen`, `GetDesktopWindow`, or
  `GetDC(0)`, never writes pixels to disk or JSON, and **never infers `ready`
  from pixel changes alone**.
- **Separated ground truth**: `FixtureHost.exe` passes only PID, HWND, toolkit,
  title, and control AutomationIds in its handshake. Ground truth is written to
  `ground_truth_<toolkit>.jsonl` and never read by `ObserverProbe.exe`.
- **Output verification on `ready`**: `ObserverProbe.exe` verifies the synthetic
  export file (`book-a-export.json`) before emitting `ready` and preparing a
  compact, path-free review summary. Misleading text and unverified `ready`
  labels are rejected.
- **Offline and self-contained**: compiles with built-in `.NET Framework 4.8`
  `csc.exe` (C# 5, zero NuGet) and uses Python 3.11+ stdlib only (no network).

Workflow deadlines start when the observer arms the fixture, after the baseline read.
The trial suite keeps a shared clock for ground truth and observation times.
Smoke mode checks that ready, transient and conflict lead to notify,
report_error and ask respectively on both toolkits. Each workflow must start
from a confirmed working baseline and show the expected signal in the correct
scope before its deadline, except that late must show verified ready at or
after the deadline. A missing hold, stop, switch, late or visual-only signal
fails smoke even if replay abstains. See `workflow_outcomes[].evidence_ok`
in `summary.json`. Only the triggering observation can verify an in-scope
ready. Another reader or later event cannot supply its review summary.
Trial hit and false positive counts remain separate measurements.

### Exact commands for Codex on Windows

Run from the repository root in PowerShell (`pwsh` or Windows PowerShell 5.1)
with `.NET Framework 4.8` and Python 3.11+ installed:

```powershell
# 1. Quick cross-process smoke test (WPF + WinForms, 18 trials + 8 #295 workflow traces per toolkit)
pwsh -NoProfile -File scripts/anticipation_windows/run_windows_lab.ps1 -Smoke

# 2. Full reproducible dataset run (120 seeded trials: 60 WPF + 60 WinForms, 90 train + 30 holdout,
#    exercising 75/150/300ms transitions, visual-only, misleading text, cancellation, scope switch,
#    unchanged controls, plus 8 #295 observed traces per toolkit)
pwsh -NoProfile -File scripts/anticipation_windows/run_windows_lab.ps1 -Seed 20261220 -Trials 120

# 3. Validate emitted #295 replay v1 observed traces (pass either traces_wpf or traces_winforms to Claude's #295 replay)
python scripts/anticipation_windows/perception_lab.py validate-traces --trace-dir .scratch/anticipation_windows_full_20261220/traces_wpf
python scripts/anticipation_windows/perception_lab.py validate-traces --trace-dir .scratch/anticipation_windows_full_20261220/traces_winforms

# 4. Run the focused Python unit suite
python -m pytest -v scripts/anticipation_windows/test_perception_lab.py
```

To compile only the two C# 5 executables offline without running trials:

```powershell
pwsh -NoProfile -File scripts/anticipation_windows/build_windows.ps1 -OutDir .scratch/anticipation_windows_bin
```

### Offline runnable example (Linux / macOS / Windows without GUI)

The deterministic offline simulator exercises the same seeded 120-trial
generator, train/holdout split, scorer, `#295` trace exporter, and workflow
evaluator (explicitly tagged `"source": "offline_simulation"` so it is never
confused with a real Windows run):

```bash
python3 scripts/anticipation_windows/perception_lab.py simulate --seed 20261220 --trials 120 --out .scratch/perception_sim
python3 scripts/anticipation_windows/perception_lab.py validate-traces --trace-dir .scratch/perception_sim/traces_wpf
pytest -v scripts/anticipation_windows/test_perception_lab.py
```

### Outputs

- `dataset.jsonl`: one sanitized record per trial (no raw UI text, paths, PII,
  or pixels) with `toolkit`, `split` (`train`/`holdout`), `category`,
  `requested_ms`, `actual_interval_ms`, per-method `caught`/`missed`/`latency_ms`/
  `false_positive`, and `best_method`.
- `summary.json`: aggregate metrics across `all`, `train`, and `holdout` splits
  and per toolkit (`wpf`, `winforms`) for `poll`, `uia_event`, `uia_batched`,
  `visual_fallback`, and `combined_uia_visual`, plus reader overhead and
  cancelled reread counts. In each reader and the combined score, false
  positives count affected trials plus individual stray events outside
  trials. Out-of-interval events cannot be assigned to train or holdout
  and only appear in the overall and per-toolkit totals. In-scope ready
  hits require a verified review in the same observation.
- `traces_wpf/*.json` and `traces_winforms/*.json`: exact `#295` replay v1
  UTF-8 JSON traces (`ready`, `transient`, `conflict`, `held`, `stopped`,
  `switched`, `late`, `unknown`) built solely from measured observations with
  zero extra keys.

### Limitations

- Live execution of `FixtureHost.exe` and `ObserverProbe.exe` requires Windows
  with an interactive desktop session and `.NET Framework 4.8`; Linux CI/dev
  checks verify Python logic, `#295` trace invariants, static API scoping, and
  C# 5 compilation via Roslyn against minimal API stubs, not live Win32/UIA
  scheduling.
- `PrintWindow(..., PW_RENDERFULLCONTENT)` renders the verified fixture HWND's
  own composition surface on Windows 10/11 under DWM; in headless or locked
  sessions where `PrintWindow` fails, `ObserverProbe.exe` sets
  `visual_probe_available=false` cleanly instead of falling back to desktop
  capture.
- WinForms `Label` UIA notification timing can vary across Windows builds; the
  harness records WPF and WinForms separately to expose any toolkit divergence.

