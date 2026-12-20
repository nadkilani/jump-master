# Offline quote decision review

Standalone, offline supplier quote review page for Shared Contract v1 JSON reports, supporting both single-report review and yesterday-vs-today renewal comparison in the same tab.

## Files

- `index.html`: Single self-contained HTML page with inline CSS and JavaScript, strict Content Security Policy, no network requests, no external dependencies, and no browser storage.
- `example_report.json`: Runnable single-file v1 report covering `lowest`, `tie`, `single`, `mismatch`, `invalid`, and report `issues`.
- `renewal_yesterday.json` and `renewal_today.json`: Paired v1 reports for the end-to-end renewal review example (shipping reverses the apparent winner on `USB-C Dock`, supplier `B` disappears on `27-inch Monitor`, quantity/currency/new-supplier changes appear on `Ergonomic Chair`, duplicate supplier rows create ambiguity on `Desk Lamp`, and reordered `Keyboard` rows stay unchanged).
- `test_quote_review.py`: Browser interaction, renewal comparison, prior-choice invalidation, hostile-input, bad-file validation, keyboard, layout, and design-token tests using Playwright.

## Run it

Open `scripts/quote_review/index.html` directly in Microsoft Edge, Chrome, or Firefox (for example, double-click the file on Windows 11):

### Single-file review

1. Click **Open report JSON** and pick `scripts/quote_review/example_report.json` (or click **Load example**).
2. Compare landed cost rows (`quantity`, `unit_price`, whole-line `shipping`, whole-line `tax`, and reported `total`).
3. Filter items by **All**, **Unresolved**, **Disputed**, **Flagged**, or **Decided**, or search by item, supplier, offer ID, or file name.
4. Click any `source : row` link or **Report issues** to inspect original file name, CSV starting line, and same-file issues (`Esc` closes the inspector).
5. Flag discrepancies on an item or specific offer, then choose one reviewed offer per item or **Defer item** with a written reason.
6. Click **Export decision JSON** to download a local UTF-8 decision record with separated `calculated` and `review` fields, reasons, discrepancy flags, and report issues.

### Renewal comparison (yesterday vs today)

1. Click **Load renewal example** for a one-click walkthrough, or run the full two-file flow:
   - Open `scripts/quote_review/renewal_yesterday.json` and choose Supplier `B` on `USB-C Dock` with a reason.
   - Click **Load update** and open `scripts/quote_review/renewal_today.json` (or open today's report first and click **Compare prior** with yesterday's file).
2. Review **Needs revisit** items immediately:
   - Yesterday's choice on `USB-C Dock` is invalidated and never carried forward; Supplier `B`'s shipping increase reverses the calculated winner to `C` even though `B`'s unit price dropped.
   - `27-inch Monitor` surfaces missing Supplier `B` and the new `single` dispute.
   - `Ergonomic Chair` surfaces quantity (`4 to 6`), currency (`USD to EUR`), and new Supplier `D`.
   - `Desk Lamp` surfaces duplicate Supplier `A` rows as ambiguous instead of pairing automatically.
   - `Keyboard` matches by `(item, supplier)` across reordered rows, new offer IDs, and renamed files with no false changes.
3. Inspect prior or current source links side by side, record fresh choices or deferrals with reasons, and click **Export decision JSON** (preserving the v1 decision record schema with an optional `renewal` summary block).

## Run the tests

```bash
python3 -m unittest -v scripts/quote_review/test_quote_review.py
```

## Boundaries and limitations

- **No arithmetic in the UI**: All prices, shipping, tax, and totals are validated as strings and displayed verbatim from the report JSON. Old and new landed totals are compared and displayed side by side without recomputing or subtracting prices.
- **File names only**: Report `source` values containing folder paths, drive letters, or traversal segments are rejected; uploaded report file names are reduced to bare file names.
- **No silent carry-forward or persistence**: Replacing a report invalidates all active choices and never carries an approval forward. Closing or reloading the tab clears unsaved work; export the decision JSON before closing.
- **Matching boundary**: Renewal matching pairs offers strictly by exact `(item, supplier)`. Duplicate rows for the same `(item, supplier)` and case/spacing label collisions are surfaced as ambiguous rather than guessed.
- **Tested on Linux Chromium**: Browser tests run in headless Chromium on Linux; native Windows 11 Edge rendering, 150% DPI scaling, and Windows Narrator were not run directly in this environment.
