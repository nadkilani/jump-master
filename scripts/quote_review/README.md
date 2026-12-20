# Offline quote decision review

Standalone, offline supplier quote review page for Shared Contract v1 JSON reports.

## Files

- `index.html`: Single self-contained HTML page with inline CSS and JavaScript, strict Content Security Policy, no network requests, no external dependencies, and no browser storage.
- `example_report.json`: Runnable v1 report covering `lowest`, `tie`, `single`, `mismatch`, `invalid`, and report `issues`.
- `test_quote_review.py`: Browser interaction, hostile-input, bad-file validation, keyboard, layout, and design-token tests using Playwright.

## Run it

Open `scripts/quote_review/index.html` directly in Microsoft Edge, Chrome, or Firefox (for example, double-click the file on Windows 11):

1. Click **Open report JSON** and pick `scripts/quote_review/example_report.json` (or click **Load example**).
2. Compare landed cost rows (`quantity`, `unit_price`, whole-line `shipping`, whole-line `tax`, and reported `total`).
3. Filter items by **All**, **Unresolved**, **Disputed**, **Flagged**, or **Decided**, or search by item, supplier, offer ID, or file name.
4. Click any `source : row` link or **Report issues** to inspect original file name, CSV starting line, and same-file issues (`Esc` closes the inspector).
5. Flag discrepancies on an item or specific offer, then choose one reviewed offer per item or **Defer item** with a written reason.
6. Click **Export decision JSON** to download a local UTF-8 decision record with separated `calculated` and `review` fields, reasons, discrepancy flags, and report issues.

## Run the tests

```bash
python3 -m unittest -v scripts/quote_review/test_quote_review.py
```

## Boundaries and limitations

- **No arithmetic in the UI**: All prices, shipping, tax, and totals are validated as strings and displayed verbatim from the report JSON. Totals are never recomputed or compared numerically in the browser.
- **File names only**: Report `source` values containing folder paths, drive letters, or traversal segments are rejected; uploaded report file names are reduced to bare file names.
- **No persistence or network**: Closing or reloading the tab clears unsaved review work. Export the decision JSON before closing the tab.
- **No CSV parsing or purchasing**: The UI consumes v1 report JSON produced upstream and never parses CSV directly, places orders, or uploads files.
- **Tested on Linux Chromium**: Browser tests run in headless Chromium on Linux; native Windows 11 Edge rendering and Windows Narrator were not run directly in this environment.
