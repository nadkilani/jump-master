# Review supplier quotes

Open the Jump Master tray menu and choose **Review supplier quotes**. Select a local v1 quote report JSON file produced by the offline quotes engine (`#299`). Jump Master compares the reported landed totals and source CSV evidence by item, highlights ties, mismatches, single-offer items, invalid groups and report issues, lets you choose a supplier or defer each item with a written reason, guides you through an explicit **Compare and reload** revision flow whenever the report file changes on disk, and exports a new local decision JSON file (carrying `report_sha256`) accepted by the order workbook exporter (`#301`). Existing users can feed the same v1 report and decision files through the offline renewal review UI (`#300`).

## How it works

1. **Explicit selection only.** Opening **Review supplier quotes** starts empty. Jump Master loads a file only after you pick a local `.json` report or open one through the internal entry point. No background file watchers or polling timers are used.
2. **Compare without UI arithmetic.** Each item lists every reported offer verbatim: supplier, offer ID (`ordinal:row`), quantity, unit price, whole-line shipping, whole-line tax, reported landed total, currency, source file name and CSV row. Jump Master never recomputes totals, taxes or rankings in the UI.
3. **Surface disputes and evidence.** Groups with `reason` of `tie`, `mismatch`, `single` or `invalid` have no calculated winner (`winner: null`) and are highlighted alongside `report_issues` (`source`, `row`, `message`). You can attach whole-item or offer-scoped discrepancy flags pointing to a specific offer ID, source file name and CSV row.
4. **Explicit review, never auto-approved.** Every item starts `undecided`. Choosing a supplier or deferring an item requires a written reason before export.
5. **Freshness check, revision workflow and no overwrite.** Before saving, Jump Master re-opens the original report path, checks that its path, handle identity (`LocalText.Identity`) and exact UTF-8 file bytes (`report_sha256`) match the loaded snapshot, refuses to overwrite the source report or any existing file (`FileMode.CreateNew`), and reads back the saved bytes through the same handle.

## Revising and reloading changed quotes

When the source report JSON changes on disk after you loaded it (even a change only to a losing supplier, a formatting/BOM/newline change, or reordered CSV rows):

1. **Stale export is blocked.** Clicking **Export decision JSON** detects the byte mismatch, writes nothing, disables export, and promotes **Compare and reload** as the primary action.
2. **Explicit comparison before reload.** Clicking **Compare and reload** reads and validates the revised file on disk using the same path, size, UTF-8, strict-JSON and v1 contract guards, without modifying your current in-memory review. If reading or validation fails, or if you click **Keep current review** (or press `Esc`), your original snapshot, choices and flags remain completely intact.
3. **Full change inspection.** The comparison view lists previous vs current offers, exact changed field values, missing or added suppliers, source file and row/ID changes, calculated winner or comparison-reason changes, removed or added items, report issue changes, and previous vs current `SHA-256` prefixes.
4. **Strict invalidation, never auto-approved.**
   - Every affected item is invalidated (`undecided`, reason and flags cleared) and marked **Re-review required** — **even when only a losing supplier changed and the calculated winner stayed the same**.
   - Reordered rows or shifted offer IDs are always treated as affected; choices are never carried by offer ID across reordered rows.
   - Report issue changes on a source file used by an item invalidate that item.
   - New items always start `undecided` and require review.
   - For strictly untouched items (exact match on every offer field in order, same reason and winner, no ambiguous duplicate offers, no issue changes on their sources), prior choices are cleared by default unless you explicitly check the confirmation box (**Keep prior choices and flags for N untouched exact-match items**) before clicking **Apply revised report**.
5. **Fresh decision export.** After applying the revision, affected items are highlighted in the item list and detail view as **Re-review required**. Exporting writes a new decision JSON carrying the revised `report_sha256` from the newly loaded snapshot without overwriting earlier decision files.

## Internal entry point

Other Jump Master features can open the same native WPF review window directly on `Desktop`:

```csharp
bool opened = OpenQuoteReview(reportPath, ownerWindow);
```

- Passing `reportPath` validates and loads that local `.json` report with the same path, size, strict-JSON and v1 contract checks as manual selection.
- It never auto-selects a supplier, auto-approves an item or exports a file.
- Passing `reportPath = null` opens the review window in its empty picker state.

## Shared contract v1

### Input report JSON (`#299`)

Generated from UTF-8 CSV files with headers `supplier,item,quantity,unit_price,currency,shipping,tax` (one complete offer per row; `shipping` and `tax` are whole-line amounts, never percentages):

```json
{
  "version": 1,
  "offers": [
    {
      "id": "1:2",
      "supplier": "A",
      "item": "Keyboard",
      "quantity": 2,
      "unit_price": "12.00",
      "currency": "USD",
      "shipping": "9.00",
      "tax": "2.00",
      "total": "35.00",
      "source": "A.csv",
      "row": 2
    },
    {
      "id": "2:2",
      "supplier": "B",
      "item": "Keyboard",
      "quantity": 2,
      "unit_price": "12.50",
      "currency": "USD",
      "shipping": "3.00",
      "tax": "1.00",
      "total": "29.00",
      "source": "B.csv",
      "row": 2
    }
  ],
  "groups": [
    {
      "item": "Keyboard",
      "ids": ["1:2", "2:2"],
      "winner": "2:2",
      "reason": "lowest"
    }
  ],
  "issues": []
}
```

### Exported decision JSON (`#301` compatible)

Decision records keep `"version": 1` and add exactly one top-level field, `"report_sha256"`:

- `report_sha256`: 64 lowercase hexadecimal characters — the SHA-256 digest of the **exact original UTF-8 report file bytes** as loaded from disk, including any UTF-8 BOM and line endings (`\r\n` or `\n`). Jump Master never hashes reserialized JSON.
- **Integrity link only:** `report_sha256` binds a decision record to the exact report bytes that were reviewed so downstream exporters (`#301`) detect stale or edited inputs; it is not cryptographic proof of authenticity or authorship.
- **No paths or raw copies:** `report_source` and every `source` field store file names only (never folder paths), and no raw report or CSV copies are embedded in decisions.

Choosing supplier `B` (`2:2`, `29.00 USD`, `B.csv` row `2`) over supplier `A` (`1:2`, `35.00 USD` with `9.00` shipping, `A.csv` row `2`) with a written reason and offer-scoped flag produces:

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
        "winner": "2:2"
      },
      "review": {
        "status": "chosen",
        "chosen_offer_id": "2:2",
        "chosen_supplier": "B",
        "chosen_total": "29.00",
        "chosen_currency": "USD",
        "chosen_source": "B.csv",
        "chosen_row": 2,
        "matches_calculated_winner": true,
        "reason": "Lower landed total (29.00 vs 35.00 after shipping)."
      },
      "discrepancy_flags": [
        {
          "scope": "offer",
          "offer_id": "1:2",
          "source": "A.csv",
          "row": 2,
          "note": "Shipping of 9.00 raises total to 35.00."
        }
      ]
    }
  ],
  "report_issues": []
}
```

- `matches_calculated_winner` is `true` only when `status` is `"chosen"`, `calculated.reason` is `"lowest"`, and `chosen_offer_id == calculated.winner`; it is `false` for any other chosen offer (including `tie`, `single`, `mismatch`, `invalid` or overrides), and `null` for `deferred` or `undecided`.

## Running the synthetic Windows demo

### 1. Automated Windows self-test (`Check_QuoteReview`)

On Windows (PowerShell 7), build and run Jump Master's self-test suite, which exercises the full native WPF revision workflow automatically (load demo `report.json`, pick `B` `29.00 USD`, export with `report_sha256`, revise losing `A` `+1`, block stale export, inspect **Compare and reload**, verify cancel and corrupt-file failure keep original state intact, confirm untouched item, apply revision, verify `Keyboard` choice is invalidated, re-choose `B` and export a fresh decision JSON with the new `report_sha256`):

```powershell
./pc/ui.ps1
./pc/out/JumpMaster.exe --check
```

### 2. Hands-on Windows revision walkthrough

1. Create a local fixed-drive folder (for example `C:\temp\quote-demo`) and save the input `report.json` above (Keyboard: supplier `A` `35.00 USD` with `9.00` shipping vs supplier `B` `29.00 USD` with `3.00` shipping).
2. Open the Jump Master tray menu -> **Review supplier quotes** -> **Open report JSON** -> select `C:\temp\quote-demo\report.json`.
3. On **Keyboard**, click **Choose supplier** for supplier `B` (`2:2`, `29.00 USD`), enter a written reason, and click **Export decision JSON** to save `report_decisions.json`. Verify `report_decisions.json` has `"version": 1`, `"report_sha256"` equal to `(Get-FileHash C:\temp\quote-demo\report.json -Algorithm SHA256).Hash.ToLower()`, and `chosen_supplier: "B"`, `chosen_total: "29.00"`, `chosen_currency: "USD"`. Feeding `report.json` + `report_decisions.json` to the `#301` exporter yields `B 29.00 USD`.
4. With the Jump Master review window still open, edit `C:\temp\quote-demo\report.json` so **only losing supplier `A` changes**: `"shipping": "9.00"` -> `"10.00"` and `"total": "35.00"` -> `"36.00"` (leaving supplier `B` at `"29.00"` and `"winner": "2:2"` unchanged).
5. Back in Jump Master, click **Export decision JSON**: export is blocked (`Nothing was saved`), **Export decision JSON** disables, and **Compare and reload** becomes the primary action.
6. Click **Compare and reload**: inspect supplier `A`'s previous (`9.00` / `35.00`) vs current (`10.00` / `36.00`) offer values and the notice that `Keyboard`'s prior choice of `B` will be cleared even though the winner did not change.
   - Clicking **Keep current review** (or pressing `Esc`) cancels cleanly with the original snapshot and choice intact.
   - Clicking **Apply revised report** loads the new snapshot and resets `Keyboard` to `undecided` (**Re-review required**).
7. Re-select supplier `B` (`2:2`) explicitly with a fresh written reason and click **Export decision JSON** to save a new file `report_decisions_v2.json`. Verify its `report_sha256` matches the updated `report.json` bytes and differs from `report_decisions.json`.

### 3. Linux / macOS portable verification

Run the repository C# 5 compile, token and wording checks:

```bash
pc/check.sh
```

`pc/features/QuoteReviewRules.cs` has zero WPF/Win32 dependencies and can also be compiled and executed directly under `.NET 8` on Linux/macOS to run `QuoteReviewRules.RunSelfTests()`.

## Bounds, safety and privacy

- **File bounds:** up to 8 MB, 10,000 offers, 5,000 groups, 10,000 issues, 1,000-character fields, 4,000-character issue messages, 500-character reasons and flag notes, 20 flags per item, JSON depth 32.
- **Strict parsing:** UTF-8 only (BOM optional; exact raw bytes hashed including BOM and line endings), duplicate keys rejected, `NaN`/`Infinity`/comments/trailing tokens rejected, floating-point numbers rejected where whole numbers are required.
- **Path guards:** fixed local drive only, canonical `.json` path, no UNC paths, no alternate data streams, no symbolic links or junctions (`FileAttributes.ReparsePoint`), handle identity verified via `LocalText.Identity`.
- **Privacy and execution boundaries:** `SensitiveText` blocks exporting reasons or discrepancy notes that look like provider keys or passwords. Quote review never reads provider keys, never starts a worker, never starts file watchers, never injects input, never sends network traffic, and never places orders or uploads files.

## Limitations

- The UI intentionally performs zero price arithmetic; arithmetic verification of `quantity * unit_price + shipping + tax == total` is enforced by `#299` on generation and `#301` on workbook export.
- `report_sha256` is an integrity link to the exact loaded report bytes only, not cryptographic proof of authenticity.
- Downstream verification of `report_sha256` in the order workbook exporter (`#301`) is being upgraded separately.
- Interactive Windows 11 WPF layout, DPI scaling (100% / 150%), light/dark visual snapshots, and native `OpenFileDialog`/`SaveFileDialog` flows require a Windows runner or PC to verify visually (`Check_QuoteReview` runs end-to-end on Windows via `JumpMaster.exe --check`).
