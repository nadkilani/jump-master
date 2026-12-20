# Review supplier quotes

Open the Jump Master tray menu and choose **Review supplier quotes**. Select a local v1 quote report JSON file produced by the offline quotes engine (`#299`). Jump Master compares the reported landed totals and source evidence by item, highlights ties, mismatches, single-offer items, invalid groups and report issues, lets you choose a supplier or defer each item with a written reason, guides you through an explicit **Compare and reload** revision flow whenever the report file changes on disk, saves a new local decision JSON file (carrying `report_sha256`), and then lets you explicitly export a new verified Excel shortlist (`.xlsx`) through Jump Master's bundled offline runtime (`#305`) without opening a terminal. Existing users can feed the same v1 report and decision files through the offline renewal review UI (`#300`).

## How it works

1. **Explicit selection only.** Opening **Review supplier quotes** starts empty. Jump Master loads a file only after you pick a local `.json` report or open one through the internal entry point. No background file watchers or polling timers are used.
2. **Compare without UI arithmetic.** Each item lists every reported offer verbatim: supplier, offer ID (`ordinal:row`), quantity, unit price, whole-line shipping, whole-line tax, reported landed total, currency, original source file name and row number. Jump Master never recomputes totals, taxes or rankings in the UI.
3. **Surface disputes and evidence.** Groups with `reason` of `tie`, `mismatch`, `single` or `invalid` have no calculated winner (`winner: null`) and are highlighted alongside `report_issues` (`source`, `row`, `message`). You can attach whole-item or offer-scoped discrepancy flags pointing to a specific offer ID, source file name and row.
4. **Explicit review, never auto-approved.** Every item starts `undecided`. Choosing a supplier or deferring an item requires a written reason before export.
5. **Freshness check, revision workflow and no overwrite.** Before saving a decision JSON, Jump Master re-opens the original report path, checks that its path, handle identity (`LocalText.Identity`) and exact UTF-8 file bytes (`report_sha256`) match the loaded snapshot, refuses to overwrite the source report or any existing file (`FileMode.CreateNew`), and reads back the saved bytes through the same handle.
6. **Verified Excel workbook export (`#305`).** Once a decision JSON has been saved from the current review, **Export Excel workbook** becomes the single primary action. Choosing a new local `.xlsx` path runs Jump Master's bundled `runtime\python.exe -I -B -m freefall.order_workbook` directly with safely quoted absolute paths, verifies the generated workbook on disk, and never auto-opens Excel or any external app.

## Exporting a verified Excel workbook

After saving a decision JSON from your current review:

1. **Pre-export freshness and consistency checks.** Before opening the save dialog and again immediately before starting the bundled runtime, Jump Master verifies:
   - The loaded report JSON still has the exact same path, handle identity (`LocalText.Identity`) and raw UTF-8 bytes (`report_sha256`). If it changed, export is blocked and **Compare and reload** becomes the primary action.
   - Your in-memory choices, reasons and discrepancy flags still match the exact review fingerprint saved into the decision JSON. Any edit (even editing a written reason) immediately disables **Export Excel workbook** and promotes **Export decision JSON** until a fresh decision JSON is saved.
   - The saved decision JSON still exists at its saved path with the exact handle identity and SHA-256 bytes written by Jump Master.
2. **Explicit local new `.xlsx` only.** The destination must be a canonical fixed-drive `.xlsx` path with no UNC paths, alternate data streams, control bytes or reparse points. Existing files are never overwritten.
3. **Bundled offline invocation (no shell, no `PATH`, no credentials).** Jump Master invokes:

   ```text
   <Root>\runtime\python.exe -I -B -m freefall.order_workbook --report <abs report.json> --decisions <abs decisions.json> --out <abs new.xlsx>
   ```

   - Uses `QuotePythonRunner` (`pc/features/QuoteReviewProcess.cs`), designed to be reused for upcoming quote intake (`freefall.quote_intake`).
   - Quotes arguments with `FullAccessRules.Join` (`CommandLineToArgvW` rules), sets `UseShellExecute = false` and `CreateNoWindow = true`, scrubs `EnvironmentVariables` down to `SystemRoot`, `WINDIR`, `TEMP` and `TMP`, closes stdin immediately, and never passes `--allow-unbound-legacy`.
   - Never looks up `python` on `PATH`, never calls a model or network service, never reads provider keys, and never opens Excel or Explorer after export.
4. **Async, bounded, cancelable and standalone-safe.**
   - While export runs, review controls and other header actions are disabled and **Cancel export** becomes the single primary action (`Esc` or closing the window also cancels and kills the child process cleanly).
   - Output streams are capped at 64 KB each and execution is bounded by a 30-second timeout.
   - Untrusted error output is sanitized before display: Python tracebacks, full folder paths and secret-like strings are never shown in the UI.
   - If `freefall.order_workbook` is not packaged in the current standalone build (`No module named freefall.order_workbook`), Jump Master fails gracefully, leaves the saved decision JSON untouched, and writes no `.xlsx`.

## Revising and reloading changed quotes

When the source report JSON changes on disk after you loaded it (even a change only to a losing supplier, a formatting/BOM/newline change, or reordered rows):

1. **Stale export is blocked.** Clicking **Export decision JSON** or **Export Excel workbook** detects the byte mismatch, writes nothing, disables both exports, and promotes **Compare and reload** as the primary action.
2. **Explicit comparison before reload.** Clicking **Compare and reload** reads and validates the revised file on disk using the same path, size, UTF-8, strict-JSON and v1 contract guards, without modifying your current in-memory review. If reading or validation fails, or if you click **Keep current review** (or press `Esc`), your original snapshot, choices and flags remain completely intact.
3. **Full change inspection.** The comparison view lists previous vs current offers, exact changed field values, missing or added suppliers, source file and row/ID changes, calculated winner or comparison-reason changes, removed or added items, report issue changes, and previous vs current `SHA-256` prefixes.
4. **Strict invalidation, never auto-approved.**
   - Every affected item is invalidated (`undecided`, reason and flags cleared) and marked **Re-review required** — **even when only a losing supplier changed and the calculated winner stayed the same**.
   - Reordered rows or shifted offer IDs are always treated as affected; choices are never carried by offer ID across reordered rows.
   - Report issue changes on a source file used by an item invalidate that item.
   - New items always start `undecided` and require review.
   - For strictly untouched items (exact match on every offer field in order, same reason and winner, no ambiguous duplicate offers, no issue changes on their sources), prior choices are cleared by default unless you explicitly check the confirmation box (**Keep prior choices and flags for N untouched exact-match items**) before clicking **Apply revised report**.
5. **Fresh decision and workbook export.** After applying the revision, affected items are highlighted in the item list and detail view as **Re-review required** and any earlier saved decision snapshot is cleared. Save a fresh decision JSON carrying the revised `report_sha256` before exporting a new verified Excel workbook.

## Internal entry point

Other Jump Master features can open the same native WPF review window directly on `Desktop`:

```csharp
bool opened = OpenQuoteReview(reportPath, ownerWindow);
```

- Passing `reportPath` validates and loads that local `.json` report with the same path, size, strict-JSON and v1 contract checks as manual selection.
- It never auto-selects a supplier, auto-approves an item or exports a file.
- Passing `reportPath = null` opens the review window in its empty picker state.

## Shared contract v1

### Input report JSON (`#299` / intake)

Generated from supplier files (`supplier,item,quantity,unit_price,currency,shipping,tax`; one complete offer per row; `shipping` and `tax` are whole-line amounts, never percentages). Example where supplier `A` totals `35.00 USD` after shipping and supplier `B` totals `29.00 USD`, with original supplier basenames and original row `3`:

```json
{
  "version": 1,
  "offers": [
    {
      "id": "1:3",
      "supplier": "A",
      "item": "Keyboard",
      "quantity": 2,
      "unit_price": "12.50",
      "currency": "USD",
      "shipping": "9.00",
      "tax": "1.00",
      "total": "35.00",
      "source": "supplier_a.csv",
      "row": 3
    },
    {
      "id": "2:3",
      "supplier": "B",
      "item": "Keyboard",
      "quantity": 2,
      "unit_price": "13.00",
      "currency": "USD",
      "shipping": "2.00",
      "tax": "1.00",
      "total": "29.00",
      "source": "supplier_b.xlsx",
      "row": 3
    }
  ],
  "groups": [
    {
      "item": "Keyboard",
      "ids": ["1:3", "2:3"],
      "winner": "2:3",
      "reason": "lowest"
    }
  ],
  "issues": []
}
```

### Exported decision JSON (`#305` compatible)

Decision records keep `"version": 1` and add exactly one top-level field, `"report_sha256"`:

- `report_sha256`: 64 lowercase hexadecimal characters — the SHA-256 digest of the **exact original UTF-8 report file bytes** as loaded from disk, including any UTF-8 BOM and line endings (`\r\n` or `\n`). Jump Master never hashes reserialized JSON.
- **Integrity link only:** `report_sha256` binds a decision record to the exact report bytes that were reviewed so `#305` detects stale or edited inputs; it is not cryptographic proof of authenticity or authorship.
- **No paths or raw copies:** `report_source` and every `source` field store file names only (never folder paths), and no raw report or supplier file copies are embedded in decisions.

Choosing supplier `B` (`2:3`, `29.00 USD`, `supplier_b.xlsx` row `3`) over supplier `A` (`1:3`, `35.00 USD` with `9.00` shipping, `supplier_a.csv` row `3`) with a written reason and offer-scoped flag produces:

```json
{
  "version": 1,
  "record_type": "quote_decision_record",
  "exported_at": "2026-12-20T10:30:00.000Z",
  "report_source": "report.json",
  "report_version": 1,
  "report_sha256": "<64 lowercase hex SHA-256 of exact original report.json bytes>",
  "summary": {
    "total_groups": 1,
    "chosen_count": 1,
    "deferred_count": 0,
    "undecided_count": 0,
    "discrepancy_flag_count": 1,
    "report_issue_count": 0
  },
  "decisions": [
    {
      "item": "Keyboard",
      "calculated": {
        "reason": "lowest",
        "winner": "2:3"
      },
      "review": {
        "status": "chosen",
        "chosen_offer_id": "2:3",
        "chosen_supplier": "B",
        "chosen_total": "29.00",
        "chosen_currency": "USD",
        "chosen_source": "supplier_b.xlsx",
        "chosen_row": 3,
        "matches_calculated_winner": true,
        "reason": "Lower landed total (29.00 vs 35.00 after shipping)."
      },
      "discrepancy_flags": [
        {
          "scope": "offer",
          "offer_id": "1:3",
          "source": "supplier_a.csv",
          "row": 3,
          "note": "Shipping of 9.00 raises total to 35.00."
        }
      ]
    }
  ],
  "report_issues": []
}
```

- `matches_calculated_winner` is `true` only when `status` is `"chosen"`, `calculated.reason` is `"lowest"`, and `chosen_offer_id == calculated.winner`; it is `false` for any other chosen offer (including `tie`, `single`, `mismatch`, `invalid` or overrides), and `null` for `deferred` or `undecided`.

## Running the synthetic Windows acceptance

### 1. Automated offline Windows self-test (`Check_QuoteReview`)

Runs without `#305` installed (uses the offline runner seam plus real process quoting and missing-runtime checks):

```powershell
./pc/ui.ps1
./dist/JumpMaster/JumpMaster.exe --check
```

`Check_QuoteReview` verifies:

- Tray registration and strictly one filled primary button in every state (initial load, saved decision, busy export, stale report, revision comparison, post-revision).
- Process quoting (`FullAccessRules.Join`) with spaces, ampersands, embedded quotes, trailing backslashes, no `--allow-unbound-legacy`, scrubbed environment and missing bundled runtime with zero `PATH` fallback.
- Workbook export disabled before saving decision JSON, promoted to primary after saving decision JSON, no-overwrite on `.xlsx`, graceful missing-module handling, sanitized refusal errors (no tracebacks or folder paths), busy guard with **Cancel export**, close-while-busy cancellation, stale in-memory edit detection, tampered saved decision file detection, and stale report detection.

### 2. Runnable synthetic Windows acceptance with `#305` (end-to-end)

Use this walkthrough on Windows once `#305` (`src/freefall/order_workbook`) is checked out alongside this branch so `pc/engine.ps1` packages `freefall.order_workbook` into `dist\JumpMaster\runtime\Lib\site-packages\freefall`:

```powershell
# 1. Build the bundled runtime (including src/freefall/order_workbook from #305) and JumpMaster.exe
./pc/engine.ps1
./pc/ui.ps1

# 2. Prepare synthetic local fixed-drive inputs (Keyboard: A 35.00 after shipping vs B 29.00, row 3)
$demo = "C:\temp\quote-workbook-demo"
$outDir = Join-Path $demo "Sub Folder"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$reportPath = Join-Path $demo "report.json"
@'
{
  "version": 1,
  "offers": [
    {"id":"1:3","supplier":"A","item":"Keyboard","quantity":2,"unit_price":"12.50","currency":"USD","shipping":"9.00","tax":"1.00","total":"35.00","source":"supplier_a.csv","row":3},
    {"id":"2:3","supplier":"B","item":"Keyboard","quantity":2,"unit_price":"13.00","currency":"USD","shipping":"2.00","tax":"1.00","total":"29.00","source":"supplier_b.xlsx","row":3}
  ],
  "groups": [
    {"item":"Keyboard","ids":["1:3","2:3"],"winner":"2:3","reason":"lowest"}
  ],
  "issues": []
}
'@ | Set-Content -LiteralPath $reportPath -Encoding utf8NoBOM -NoNewline
(Get-FileHash -LiteralPath $reportPath -Algorithm SHA256).Hash.ToLower()

# 3. Launch Jump Master
Start-Process .\dist\JumpMaster\JumpMaster.exe
```

Then verify in the native UI:

1. Tray -> **Review supplier quotes** -> **Open report JSON** -> choose `C:\temp\quote-workbook-demo\report.json`. Confirm **Export Excel workbook** is visible and disabled, and **Export decision JSON** is the one filled button.
2. On **Keyboard**, confirm `A` (`35.00 USD`, `supplier_a.csv` row `3`) and `B` (`29.00 USD`, `supplier_b.xlsx` row `3`) appear verbatim. Click **Choose supplier** for `B` (`2:3`), enter a written reason (`Lower landed total (29.00 vs 35.00 after shipping).`), and click **Export decision JSON** to save `C:\temp\quote-workbook-demo\report_decisions.json`.
3. Confirm **Export Excel workbook** becomes enabled and is the single filled primary button.
4. Click **Export Excel workbook** and save `C:\temp\quote-workbook-demo\Sub Folder\keyboard_shortlist.xlsx` (verifies spaces in path). Confirm:
   - Notice reports `Saved verified Excel workbook keyboard_shortlist.xlsx. Nothing was opened, ordered, sent or uploaded.`
   - Excel does not auto-open.
   - Exporting again to `keyboard_shortlist.xlsx` is refused without overwriting it.
5. Verify the generated `.xlsx` contents offline using the bundled runtime:

```powershell
$py = ".\dist\JumpMaster\runtime\python.exe"
$xlsx = "C:\temp\quote-workbook-demo\Sub Folder\keyboard_shortlist.xlsx"
& $py -I -B -c "import pathlib, freefall.order_workbook.xlsx as x; s = dict(x.read(pathlib.Path(r'$xlsx').read_bytes())); print([(k, s[k][:3]) for k in ('Shortlist','Totals by currency','About')])"
```

Confirm `Shortlist` lists `Keyboard`, supplier `B`, `29.00`, `USD`, source `supplier_b.xlsx`, row `3`; `Totals by currency` lists `29.00 USD`; and `About` records `Report binding: verified` with the exact `report.json` SHA-256.

6. Confirm stale guards:
   - Edit the written reason box: **Export Excel workbook** disables immediately and **Export decision JSON** becomes primary again.
   - Save a new decision JSON (`report_decisions_v2.json`), then modify `report.json` so losing supplier `A` shipping changes from `9.00` to `10.00` (`total` `36.00`). Clicking **Export Excel workbook** is blocked with no file written and promotes **Compare and reload** as the primary action.

### 3. Linux / macOS portable verification

Run the repository C# 5 compile, token and wording checks:

```bash
pc/check.sh
```

`pc/features/QuoteReviewRules.cs`, `pc/features/QuoteReviewProcess.cs` and `pc/features/FullAccessRules.cs` have zero WPF/Win32 dependencies and can also be compiled and executed directly under `.NET 8` on Linux/macOS to run `QuoteReviewRules.RunSelfTests()` and `QuotePythonRunner.RunProcessSelfTests()`.

## Bounds, safety and privacy

- **File bounds:** up to 8 MB, 10,000 offers, 5,000 groups, 10,000 issues, 1,000-character fields, 4,000-character issue messages, 500-character reasons and flag notes, 20 flags per item, JSON depth 32.
- **Process bounds:** 30-second default timeout (clamped to 100 ms–120 s), 64 KB cap per stdout/stderr stream, max 64 arguments (4,096 chars each), strict Python module name validation, scrubbed environment (`SystemRoot`, `WINDIR`, `TEMP`, `TMP` only), `UseShellExecute = false`, `CreateNoWindow = true`, stdin closed immediately, clean kill on cancel/timeout/window close.
- **Strict parsing:** UTF-8 only (BOM optional; exact raw bytes hashed including BOM and line endings), duplicate keys rejected, `NaN`/`Infinity`/comments/trailing tokens rejected, floating-point numbers rejected where whole numbers are required.
- **Path guards:** fixed local drive only, canonical `.json` or `.xlsx` path, no UNC paths, no alternate data streams, no control bytes, no symbolic links or junctions (`FileAttributes.ReparsePoint`), handle identity verified via `LocalText.Identity`, no overwrite (`FileMode.CreateNew` for JSON; pre-check plus `#305` exclusive create + no-replace rename for `.xlsx`).
- **Privacy and execution boundaries:** `SensitiveText` blocks exporting reasons or discrepancy notes that look like provider keys or passwords and filters child process error messages. Quote review never reads provider keys, never passes `--allow-unbound-legacy`, never looks up `python` on `PATH`, never starts a worker or file watcher, never injects input, never sends network traffic, never opens Excel or another external app, and never places orders or uploads files.

## Limitations

- The UI intentionally performs zero price arithmetic; arithmetic verification of `quantity * unit_price + shipping + tax == total` is enforced by `#299` on generation and `#305` on workbook export.
- `report_sha256` is an integrity link to the exact loaded report bytes only, not cryptographic proof of authenticity.
- In a standalone build without `#305` merged into `src/freefall/order_workbook`, **Export Excel workbook** fails gracefully with a missing-module notice while leaving the saved decision JSON intact.
- Only workbook export is wired in this step; supplier CSV/Excel intake (`freefall.quote_intake`) is not wired into the UI yet (though `QuotePythonRunner` is structured to be reused by intake).
- Interactive Windows 11 WPF layout, DPI scaling (100% / 150%), light/dark visual snapshots, native `OpenFileDialog`/`SaveFileDialog`, and live `#305` execution through bundled `runtime\python.exe` require a Windows runner or PC to verify end-to-end (`Check_QuoteReview` runs offline on Windows via `JumpMaster.exe --check`).
