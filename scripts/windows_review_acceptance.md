# Windows comparison acceptance script

[windows_review_acceptance.ps1](windows_review_acceptance.ps1) runs an end-to-end integration check on Windows against an already-staged `JumpMaster.exe` build (the standard `pc/ui.ps1` output with the bundled `freefall.parallel_review` module from #316 under `runtime\`). It drives the real WPF **Compare files** button and the real bundled Python worker on disposable `.NET`-generated files with no mocks.

## Prerequisites

- Windows x64 with **Windows PowerShell 5.1** (64-bit Desktop CLR 4.8) started with `-STA`.
  - Desktop CLR 4.8 is required to load the `.NET Framework 4.8` x64 `JumpMaster.exe` assembly and point `static readonly Desktop.Root` at the staged folder via reflection.
- An already-staged `JumpMaster.exe` directory containing `JumpMaster.exe` and `runtime\python.exe` with `freefall.parallel_review` installed (default: `.\dist\JumpMaster`). This script performs no builds.

## Run

```powershell
powershell.exe -NoProfile -STA -File scripts\windows_review_acceptance.ps1 -StageDir .\dist\JumpMaster
```

Script self-test (separate from normal acceptance; runs without a desktop, staged build, or file reads to verify recording the first success, recording the first failure, and stage-label guarding):

```powershell
powershell.exe -NoProfile -File scripts\windows_review_acceptance.ps1 -SelfTest
```

Optional bounded timeouts (milliseconds):

- `-TimeoutMs` (default `30000`, range `1000..120000`): per-comparison and Stop completion bound.
- `-EditTimeoutMs` (default `5000`, range `500..30000`): edit invalidation and reactivation recheck bound.
- `-DrainTimeoutMs` (default `2000`, range `200..15000`): single Dispatcher-to-idle pump bound.

## What it exercises

Via reflection on the staged `JumpMaster.exe`, the script creates `Desktop(testing=true, workspaceOnly=true)`, binds static `Desktop.Root` to the staged directory, installs `DispatcherSynchronizationContext`, calls `Init_ParallelReview` and `OpenParallelReview`, calls `parallelReviewPanel.HandleWindowActivated()` (because test mode sets `ShowActivated = false`), verifies `parallelReviewExecutor` is `null` (no mock seam), selects disposable files with `SetFilesForCheck`, clicks the real WPF `ActionButton` via `RaiseEvent(ButtonBase.ClickEvent)`, and pumps the WPF `Dispatcher` to idle with bounded timeouts.

Checks:

1. `revisions_text`: compares disposable `Monday` -> `Friday` `.txt` files, verifies a single `Verified in parallel` line, active metadata monitoring, path privacy, and unchanged before/after SHA-256 hashes.
2. `edit_invalidation`: edits the disposable `After` file while active, verifies the stale review clears without losing selection or auto-rerunning, monitoring stops, and the untouched `Before` file hash stays unchanged.
3. `inactive_edit_invalidation`: re-compares the same selected pair, deactivates the window via `HandleWindowDeactivated()`, edits `After` while inactive, verifies zero extra metadata reads and no auto-compare while inactive, then calls `HandleWindowActivated()` and verifies observation-only recheck clears the stale result with the same selected pair, no auto-compare, path privacy, and unchanged hashes.
4. `exports_reconciled`: compares disposable multi-entry ledger and summary `.csv` files, verifies reconciled per-account totals and grand total, path privacy, and unchanged before/after SHA-256 hashes.
5. `exports_mismatch_withheld`: compares the ledger against a summary with the same grand total but mismatched per-account totals, verifies no verified result is shown, mismatch problem and preserved-selection guidance appear, monitoring stays stopped, and before/after SHA-256 hashes stay unchanged.
6. `stop_in_flight`: clicks Compare to start the real bundled Python worker on a larger valid disposable `.txt` pair, immediately clicks the real **Stop** button, and verifies cancellation, cleared output, `"Comparison stopped"` status, halted monitoring, and unchanged source hashes.

## Timing scope and test-mode polling

- **Button-to-result excludes file selection:** comparison timers start immediately before `ActionButton.RaiseEvent(ButtonBase.ClickEvent)` and stop once `ActiveTask.IsCompleted` and the Dispatcher has drained to idle. `SelectWorkflow`, `SetFilesForCheck`, and SHA-256 hash checks run outside the timer.
- **Test-mode polling vs production:** `Desktop(testing=true, workspaceOnly=true)` sets `ParallelReviewPairMonitor` to poll every **60 ms** instead of the **400 ms** production default (`ParallelReviewPairMonitor.DefaultPollIntervalMs`), and sets `Window.ShowActivated = false`. The `edit_invalidation` duration reflects test-mode polling latency rather than production's 400 ms cadence, and `inactive_edit_invalidation` times reactivation-to-invalidation after an edit while inactive.

## Privacy, cleanup, and boundaries

- Emits compact timings and `PASS`/`FAIL` lines only. Never prints user data, directory paths, file names, or file contents (even on error).
- Labels uncaught failures by phase (`preflight`, `fixture_setup`, or `post_preflight`) so a post-preflight fixture or check error is never misreported as a `preflight` failure.
- Creates disposable files exclusively under a fresh `.NET` GUID directory inside `[IO.Path]::GetTempPath()`, rejects reparse points, deletes only its own created files, and removes the empty directory in `finally`.
- Does not build binaries, create links, capture screenshots, edit UI/product code, or scan running processes.

## Limitations

- Runs on Windows x64 under Windows PowerShell 5.1 `-STA` against a staged build; cannot execute live on Linux or macOS (`-SelfTest` runs without WPF or a staged build wherever PowerShell is available).
- Supplies disposable paths via `SetFilesForCheck` rather than the interactive Win32 `OpenFileDialog`, and drives window focus transitions via `HandleWindowActivated()` / `HandleWindowDeactivated()` because test mode disables window activation.
- Verifies real WPF button-to-worker integration and freshness invalidation; does not replace interactive tray usage, MSI installation checks, or `JumpMaster.exe --check` rendering checks.
