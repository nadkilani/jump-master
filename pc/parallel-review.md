# Compare files on Windows

Open the Jump Master tray menu and choose **Compare files**. Pick either **Revisions (before and after .txt)** or **Exports (ledger and summary .csv)**, select two local files on this PC, and choose **Compare files**.

Choosing **Compare files** authorizes reading only those two selected files on this PC. Nothing is written, saved, or sent off the machine, and results are shown as plain text only (never executed as commands). Press **Stop**, press **Esc**, close the window, or lock Windows to cancel an in-flight comparison. Selecting a new file or switching workflows clears previous results immediately.

## Shared Windows process contract

`ParallelReviewRunner` (`pc/features/ParallelReviewRunner.cs`) runs the bundled Python module directly without a shell or `PATH` lookup:

- **Executable:** `<Root>\runtime\python.exe`
- **Arguments:** `-I -B -m freefall.parallel_review`
- **Working directory:** `<Root>\runtime`
- **Environment:** cleared before launch; only `SystemRoot`, `WINDIR`, `TEMP`, and `TMP` are forwarded (no API keys, tokens, `FREEFALL_*`, or `PATH` inherited).
- **Stdin:** one UTF-8 JSON line (no BOM), followed by EOF:
  ```json
  {"version":1,"workflow":"revisions","left":"C:\\path\\before.txt","right":"C:\\path\\after.txt"}
  ```
  Supported workflows:
  - `revisions` — two local `.txt` files (Before / After)
  - `exports` — two local `.csv` files (Ledger / Summary)
- **Stdout:** one UTF-8 JSON object, capped at **256 KiB** (`262144` bytes):
  - Success (requires exit code `0`, `ok: true`, `parallel: true`, `verified: true`, and non-empty `review`):
    ```json
    {"version":1,"ok":true,"review":"multiline plain text for the user","parallel":true,"verified":true}
    ```
  - Error (nonzero exit code or `ok: false`):
    ```json
    {"version":1,"ok":false,"error":"safe message"}
    ```
- **Stderr:** drained asynchronously in a fixed buffer and never rendered to the user.
- **Bounds & cancellation:** default 60 s timeout, 256 KiB stdout cap, Windows Job Object (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`) plus process kill on user Stop, timeout, reply overflow, window close, app exit, or Windows session lock.

## Codex integration: invoking the real runner via reflection

The compiled `JumpMaster.exe` exposes a public static reflection entry point that always invokes the real bundled `runtime\python.exe` process (never bypassed by the UI offline seam):

- **Type:** `ParallelReviewRunner` (global namespace)
- **Method:** `public static ParallelReviewResult RunReal(string root, string workflow, string leftPath, string rightPath, int timeoutMs)`
- **Async overload:** `public static Task<ParallelReviewResult> RunAsync(string root, string workflow, string leftPath, string rightPath, CancellationToken cancel, int timeoutMs)`
- **Return type (`ParallelReviewResult` public fields):**
  - `bool Ok`
  - `string Review`
  - `string Error`
  - `bool Parallel`
  - `bool Verified`
  - `bool Cancelled`
  - `bool TimedOut`
  - `int ExitCode`

Example PowerShell invocation against a staged build with synthetic data:

```powershell
$asm = [System.Reflection.Assembly]::LoadFrom("$stage\JumpMaster.exe")
$runner = $asm.GetType("ParallelReviewRunner", $true)
$method = $runner.GetMethod(
    "RunReal",
    [Type[]]@([string], [string], [string], [string], [int])
)
$result = $method.Invoke($null, @($stage, "revisions", $leftPath, $rightPath, 30000))
# Check $result.Ok, $result.Parallel, $result.Verified, $result.ExitCode, $result.Review, $result.Error
```

## Offline self-test seam

`Desktop.Check_ParallelReview` (`pc/features/ParallelReview.cs`) runs during `JumpMaster.exe --check` without requiring `freefall.parallel_review` to be staged yet by swapping the internal `Desktop.parallelReviewExecutor` delegate in a `try`/`finally` block. It checks tray registration, single-filled-button layout, path privacy, strict response validation, missing-runtime failure via `ParallelReviewRunner.RunReal`, acceptance comparison of two saved revisions with one change, stale-result clearing on new selections, cancellation on Stop, session lock, and window close.

## Privacy and limits

- **Path privacy:** full directory paths are never persisted, logged, or shown in visible UI labels or error messages. Labels display the file name only (plus the immediate parent folder name when both files share the same name). Paths travel only over stdin JSON, never on the process command line.
- **Input constraints:** only two distinct, canonical, local, non-reparse `.txt` (revisions) or `.csv` (exports) files are accepted; network shares, relative paths, alternate data streams, directories, and symlinks/junctions are rejected.
- **No silent success:** malformed JSON, missing/false `parallel` or `verified` flags, nonzero exit codes, missing `runtime\python.exe`, timeouts, or replies over 256 KiB always fail closed with a brief actionable error. Raw errors, tracebacks, and stderr are never rendered.
- **Verification scope:** C# 5 compilation (`net48` reference assemblies), token/word checks, and Linux process-contract tests run offline on Linux; live WPF rendering, tray interaction, `OpenFileDialog`, Windows Job Objects, `SessionSwitch`, and `JumpMaster.exe --check` require a Windows runner.
