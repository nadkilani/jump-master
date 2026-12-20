# Review supplier quotes

Open the Jump Master tray menu and choose **Review supplier quotes**. Select a local v1 quote report JSON file produced by the offline quotes engine (`#299`). Jump Master compares the reported landed totals and source CSV evidence by item, highlights ties, mismatches, single-offer items, invalid groups and report issues, lets you choose a supplier or defer each item with a written reason, and exports a new local decision JSON file accepted by the order workbook exporter (`#301`). Existing users can feed the same v1 report and decision files through the offline renewal review UI (`#300`).

## How it works

1. **Explicit selection only.** Opening **Review supplier quotes** starts empty. Jump Master loads a file only after you pick a local `.json` report or open one through the internal watched-report entry point.
2. **Compare without UI arithmetic.** Each item lists every reported offer verbatim: supplier, offer ID (`ordinal:row`), quantity, unit price, whole-line shipping, whole-line tax, reported landed total, currency, source file name and CSV row. Jump Master never recomputes totals, taxes or rankings in the UI.
3. **Surface disputes and evidence.** Groups with `reason` of `tie`, `mismatch`, `single` or `invalid` have no calculated winner (`winner: null`) and are highlighted alongside `report_issues` (`source`, `row`, `message`). You can attach whole-item or offer-scoped discrepancy flags pointing to a specific offer ID, source file name and CSV row.
4. **Explicit review, never auto-approved.** Every item starts `undecided`. Choosing a supplier or deferring an item requires a written reason before export. Reloading a report or opening a new one clears all prior choices so approvals are never carried forward.
5. **Freshness check and no overwrite.** Before saving, Jump Master re-opens the original report path, checks that its path, handle identity (`LocalText.Identity`) and SHA-256 bytes match what you reviewed, refuses stale or changed reports, refuses to overwrite the source report or any existing file (`FileMode.CreateNew`), and reads back the saved bytes through the same handle.

## Internal entry point for watched reports

Other Jump Master features (such as a watched-report flow) can open the same native WPF review window directly on `Desktop`:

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

Choosing Supplier `B` (`2:2`, `29.00 USD`, `B.csv` row `2`) over Supplier `A` (`1:2`, `35.00 USD` with `9.00` shipping, `A.csv` row `2`) with a written reason and offer-scoped flag produces:

```json
{
  "version": 1,
  "record_type": "quote_decision_record",
  "exported_at": "2026-12-20T10:30:00.000Z",
  "report_source": "synthetic_quotes_report.json",
  "report_version": 1,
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
- `report_source` and every `source` field carry file names only (never folder paths).

## Bounds, safety and privacy

- **File bounds:** up to 8 MB, 10,000 offers, 5,000 groups, 10,000 issues, 1,000-character fields, 4,000-character issue messages, 500-character reasons and flag notes, 20 flags per item, JSON depth 32.
- **Strict parsing:** UTF-8 only (BOM optional), duplicate keys rejected, `NaN`/`Infinity`/comments/trailing tokens rejected, floating-point numbers rejected where whole numbers are required.
- **Path guards:** fixed local drive only, canonical `.json` path, no UNC paths, no alternate data streams, no symbolic links or junctions (`FileAttributes.ReparsePoint`), handle identity verified via `LocalText.Identity`.
- **Privacy and execution boundaries:** `SensitiveText` blocks exporting reasons or discrepancy notes that look like provider keys or passwords. Quote review never reads provider keys, never starts a worker, never injects input, never sends network traffic, and never places orders or uploads files.

## Checks and limitations

- **Windows self-test:** `JumpMaster.exe --check` runs `Check_QuoteReview`, verifying tray registration, `QuoteReviewRules.RunSelfTests`, real temp-file load/save/no-overwrite/stale-block flows, and opening the native WPF review window with strictly one filled button.
- **Linux/macOS checks:** `pc/check.sh` verifies C# 5 compilation against `.NET Framework 4.8` reference assemblies plus `pc/tests/test_tokens.py` and `pc/tests/test_words.py`. `pc/features/QuoteReviewRules.cs` has zero WPF/Win32 dependencies and can also be compiled and executed directly under `.NET 8` on Linux/macOS to run `QuoteReviewRules.RunSelfTests()`.
- **Limitations:**
  - The UI intentionally performs zero price arithmetic; arithmetic verification of `quantity * unit_price + shipping + tax == total` is enforced by `#299` on generation and `#301` on workbook export.
  - This native window handles single-report review; side-by-side yesterday-vs-today renewal comparison stays in `#300` using the same v1 report JSON files.
  - Interactive Windows 11 WPF layout, DPI scaling and native `OpenFileDialog`/`SaveFileDialog` flows require a Windows runner or PC to verify visually.
