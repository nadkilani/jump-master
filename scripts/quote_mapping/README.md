# Quote import mapping

Standalone, offline single-file HTML on-ramp for mapping supplier CSV exports into canonical Quote Import Contract v1 CSV files for the quote comparison engine (`#299`) and review screens (`#298`, `#300`).

## Quick start (runnable example)

1. Open `scripts/quote_mapping/index.html` directly in Microsoft Edge, Chrome, or Firefox (no local server or internet access required).
2. Click **Open supplier CSV** and select `scripts/quote_mapping/acceptance_supplier.csv` (or click **Load example**).
3. Either map each of the seven canonical columns (`supplier`, `item`, `quantity`, `unit_price`, `currency`, `shipping`, `tax`) using the keyboard-friendly dropdowns, or click **Open mapping JSON** and select `scripts/quote_mapping/example_profile.json`.
4. Confirm there are no validation problems, optionally click **Save mapping JSON** to reuse the profile on future or column-reordered exports, and click **Export canonical CSV** to confirm and download `acceptance_supplier_canonical.csv`.
5. Run the canonical CSV through the quote comparison engine (`#299`):

```bash
python -m freefall.quotes acceptance_supplier_canonical.csv
# Keyboard: B wins (29.00 vs 35.00 despite a higher unit price)
```

## Contract v1 summary

- **Profile JSON**:

```json
{
  "version": 1,
  "kind": "quote_column_mapping",
  "columns": {
    "supplier": "Vendor",
    "item": "Part",
    "quantity": "Count",
    "unit_price": "Each",
    "currency": "Currency",
    "shipping": "Freight",
    "tax": "Tax"
  }
}
```

- Keys are the seven canonical CSV headers in output order; values are distinct exact source header strings (case sensitive, ASCII spaces and tabs trimmed on both ends).
- Extra unmapped source columns are allowed and excluded from the exported CSV.
- Missing, duplicate, ambiguous (case or spacing collision, or non-ASCII edge whitespace), or empty source headers, and any source column mapped twice, are rejected and block export.
- Profiles save only `version`, `kind`, and `columns` (no rows, file paths, or default prices).
- Input CSV must be UTF-8 (optional BOM), comma-delimited, RFC-style double quotes, with headers on line 1.
- Output CSV is UTF-8 with headers `supplier,item,quantity,unit_price,currency,shipping,tax` and rows preserving exact decimal text.
- `shipping` and `tax` are whole-line amounts, never percentages. Blank shipping or tax blocks export.
- No persistent browser storage, no network calls, no silent mapping guesses, no formula values, no cross-currency math, no winner recommendations, and no writes over existing files.

## Tests

Run the static and real-browser Playwright test suite:

```bash
python3 -B -m unittest -v scripts/quote_mapping/test_quote_mapping.py
```

## Boundaries and limitations

- Browser downloads always create a new file in the browser's downloads folder; the page cannot overwrite existing files on disk.
- Files larger than 10 MB, 50,000 data rows, or 200 columns are rejected to keep the offline browser responsive.
- Validation enforces `#299`'s field format rules (plain non-negative decimals up to 12 integer digits and 6 decimal places, `unit_price > 0`, integer `quantity` 1..999999999, 3-letter uppercase `currency`, no spreadsheet formula starts, no control or bidi characters), while cross-row grouping and landed-cost comparison remain strictly `#299`'s responsibility.
- Native Windows 11 Microsoft Edge rendering, 150% DPI scaling, and screen readers should be spot-checked on Windows.
