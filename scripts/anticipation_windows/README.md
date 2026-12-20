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
