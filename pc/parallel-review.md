# Compare files on Windows

Open the Jump Master tray menu and choose **Compare files**. Pick either **Revisions (before and after .txt)** or **Exports (ledger and summary .csv)**, select two local files on this PC, and choose **Compare files**.

Choosing **Compare files** authorizes reading only those two selected files on this PC. Nothing is written, saved, or sent off the machine, and results are shown as plain text only (never executed as commands). A verified result shows a single summary line (`Verified in parallel · <left> · <right>`). Press **Stop**, press **Esc**, close the window, or lock Windows to cancel an in-flight comparison. Selecting a new file or switching workflows clears previous results immediately. On an exports amount mismatch (or other comparison problem), both selected files stay selected with contextual guidance so you can fix or swap a file and compare again.

## What the files must be

- Two different local files of the same kind: `.txt` for revisions, `.csv` for exports.
- Plain UTF-8 text, not empty, without control characters (tabs and line breaks are fine) or marks that reverse text direction.
- At most 256 KB (262,144 bytes) and 3,000 lines each.
- On this PC. Files in a OneDrive folder work. An online-only file is refused, and nothing is downloaded: right-click it, choose **Always keep on this device**, and compare again.
- Not a shortcut, symlink or junction, nor inside one.

An export also has a fixed layout, which the window shows when **Exports** is chosen:

```
account,entry,amount_cents        account,amount_cents
rent,june,1250                    rent,1250
TOTAL,,1250                       TOTAL,1250
```

Amounts are whole cents. Each file ends with a `TOTAL` row that equals the sum of its rows. The ledger lists an account and entry once; the summary lists an account once.

The worker has 5 seconds. The window waits up to 60.

## Keeping verified reviews current

`ParallelReviewFileStamp` and `ParallelReviewPairMonitor` (`pc/features/ParallelReviewWatcher.cs`) keep verified results honest without broad filesystem watching or repeated content scans:

- **Exact paths only:** observes only the two explicitly selected file paths via metadata (`CreateFile` with `FILE_READ_ATTRIBUTES` and `FILE_FLAG_OPEN_REPARSE_POINT`, `GetFileInformationByHandle`, and `GetFileInformationByHandleEx(FileBasicInfo)` on Windows). No `FileSystemWatcher`, no folder or sibling-file watching, and zero file-content reads during observation.
- **What invalidates a result:** in-place edits, atomic saves/replacements (new NTFS file index, creation/change/write time, or size), deletes, renames, or replacement with a directory or a link.
- **Edits after a verified result:** immediately clears the old verified review, keeps both selected files intact, stops observing, and invites you to compare again. It never automatically runs another comparison.
- **Edits during a comparison:** metadata stamps are checked before and after each comparison and monitored while active; if either selected file changes, moves, or disappears mid-run, the stale reply is discarded rather than rendered as verified.
- **Bounded and lifecycle-scoped:** single-flight, one-shot timer checks (400 ms cadence) run only while the Compare files window is active (not deactivated or minimized) and holding a verified review or running comparison. Activating the window runs one immediate check for edits made in another app. Observation stops on window deactivation/minimize, Windows session lock, window close, Stop/Esc cancel, workflow/file selection change, or once a change is detected. Generation tokens drop stale callbacks from older runs or watch generations.

## Shared Windows process contract

`ParallelReviewRunner` (`pc/features/ParallelReviewRunner.cs`) runs the bundled Python module directly without a shell or `PATH` lookup (CLI contract unchanged):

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

The compiled `JumpMaster.exe` exposes the unchanged public static reflection entry point that always invokes the real bundled `runtime\python.exe` process (never bypassed by the UI offline seam):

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

Example PowerShell demonstration against a staged Windows build with disposable files (verifies the real runner, edits a disposable file, and confirms `ParallelReviewFileStamp` detects the edit and atomic replacement without touching sibling files):

```powershell
$stage = Resolve-Path ".\dist\JumpMaster"
$tmp = Join-Path $env:TEMP ("jm-demo-" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force $tmp | Out-Null
$left = Join-Path $tmp "before.txt"
$right = Join-Path $tmp "after.txt"
[IO.File]::WriteAllText($left, "Budget: 1200`nOwner: Sam`n", (New-Object Text.UTF8Encoding($false)))
[IO.File]::WriteAllText($right, "Budget: 1450`nOwner: Sam`n", (New-Object Text.UTF8Encoding($false)))

$asm = [System.Reflection.Assembly]::LoadFrom("$stage\JumpMaster.exe")
$runner = $asm.GetType("ParallelReviewRunner", $true)
$stampType = $asm.GetType("ParallelReviewFileStamp", $true)
$runReal = $runner.GetMethod("RunReal", [Type[]]@([string], [string], [string], [string], [int]))
$capture = $stampType.GetMethod("Capture", [Type[]]@([string]))

$beforeStamp = $capture.Invoke($null, @($right))
$result = $runReal.Invoke($null, @($stage.Path, "revisions", $left, $right, 30000))
# Check $result.Ok, $result.Parallel, $result.Verified, $result.ExitCode, $result.Review

Start-Sleep -Milliseconds 30
[IO.File]::WriteAllText($right, "Budget: 16250`nOwner: Sam`n", (New-Object Text.UTF8Encoding($false)))
$afterEdit = $capture.Invoke($null, @($right))
$beforeStamp.CompareTo($afterEdit)  # Returns Modified -> Compare files clears old Verified review

Remove-Item -Recurse -Force $tmp
```

## Offline self-test seam

`Desktop.Check_ParallelReview` (`pc/features/ParallelReview.cs`) runs during `JumpMaster.exe --check` without requiring `freefall.parallel_review` to be staged yet by swapping the internal `Desktop.parallelReviewExecutor` delegate in a `try`/`finally` block. It verifies tray registration, single-filled-button layout, path privacy, strict response validation, missing-runtime failure via `ParallelReviewRunner.RunReal`, a single `Verified in parallel` success line, immunity to unrelated sibling file edits, immediate invalidation on disposable file edits, atomic replacements (`File.Replace`), renames, deletes, and edits during comparison (without losing selection or auto-rerunning), pausing when the window deactivates and catching edits on reactivation, stale callback race immunity, preserved selection with relevant guidance on exports amount mismatch, and stopping observation plus cancellation on selection change, Stop, session lock, and window close.

`Desktop.Check_ParallelReviewRuntime` (`pc/features/ParallelReviewRuntimeCheck.cs`) uses no stand-in: `RunReal` and the window both compare temporary files with the packaged worker. It fails when `runtime\python.exe` is missing.

## Privacy and limits

- **Path privacy:** full directory paths are never persisted, logged, or shown in visible UI labels, status notices, or error messages. Labels display the file name only (plus the immediate parent folder name when both files share the same name). Paths travel only over stdin JSON, never on the process command line.
- **Observation scope:** metadata checks target only the two selected paths while the window is active, never enumerate or watch parent directories, and never read file contents. An in-place overwrite with the exact same byte size within a single Windows system clock tick (~15 ms) without replacing the file relies on the OS advancing `LastWriteTime` or `ChangeTime`.
- **Input constraints:** only two distinct, canonical, local `.txt` (revisions) or `.csv` (exports) files are accepted; network shares, relative paths, alternate data streams, directories, symlinks, junctions and online-only files are rejected. Both `ParallelReviewFileStamp.IsLink` and the worker read the reparse tag: a name-surrogate tag or a tag that cannot be read is a link, and a cloud tag is not.
- **No silent success:** malformed JSON, missing/false `parallel` or `verified` flags, nonzero exit codes, missing `runtime\python.exe`, timeouts, or replies over 256 KiB always fail closed with a brief actionable error. Raw errors, tracebacks, and stderr are never rendered.
- **Verification scope:** C# 5 compilation (`net48` reference assemblies), token/word checks, and Linux metadata-monitor/process-contract tests run offline on Linux; live WPF rendering, tray interaction, `OpenFileDialog`, NTFS `FileIndex`/`ChangeTime`, Windows Job Objects, `SessionSwitch`, and `JumpMaster.exe --check` require a Windows runner.
