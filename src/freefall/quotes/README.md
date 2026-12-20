# Quotes engine

Offline price comparison for supplier CSV exports. Standard library only, exact
`Decimal` sums, no network, no currency conversion.

```bash
python -m freefall.quotes src/freefall/quotes/examples/*.csv > report.json
```

Give one or more CSV files as arguments (up to 100). The UTF-8 JSON report goes
to stdout. Exit code 0 means a report was written, even when it lists issues;
2 means a usage error. File names in the report are names only, never folders.

## Input, contract v1

UTF-8 CSV (a byte order mark and CRLF line endings are fine) with exactly this
header, in this order:

```
supplier,item,quantity,unit_price,currency,shipping,tax
```

One row is one complete offer for one item. `shipping` and `tax` are amounts for
the whole line, never percentages, and must be written even when they are `0`.

```
total = quantity * unit_price + shipping + tax
A,Keyboard,2,12.50,USD,3.00,1.00  ->  29.00
```

| Field | Accepted |
| --- | --- |
| `supplier`, `item` | 1 to 200 characters; no control characters; must not start with `=`, `+`, `-` or `@` |
| `quantity` | whole number, 1 to 999999999 |
| `unit_price` | plain decimal above 0, up to 12 digits and 6 decimals; no sign, symbol, separator or exponent |
| `shipping`, `tax` | plain decimal, 0 or more, same format |
| `currency` | three capital letters, such as `USD` |

Spaces around a value are trimmed. Blank lines are skipped. Limits: 10 MB and
50,000 rows per file, 1,000 characters per field.

## Output

```json
{"version":1,
 "offers":[{"id":"1:2","supplier":"A","item":"Keyboard","quantity":2,"unit_price":"12.50",
            "currency":"USD","shipping":"3.00","tax":"1.00","total":"29.00","source":"A.csv","row":2}],
 "groups":[{"item":"Keyboard","ids":["1:2"],"winner":null,"reason":"single"}],
 "issues":[{"source":"B.csv","row":2,"message":"Missing tax"}]}
```

- `id` is `file ordinal:CSV line`, both 1-based, where the line is the first line
  of the record (the header is line 1).
- Money is a string, exactly as written; `total` is computed here so no reader
  has to do arithmetic.
- `issues[].row` is `null` only when a whole file could not be opened.

Rows are grouped by item, ignoring case and runs of spaces. Each group gets one
`reason`:

| `reason` | `winner` | When |
| --- | --- | --- |
| `lowest` | the cheapest offer's id | every offer is comparable and one total is strictly lowest |
| `tie` | `null` | two or more offers share the lowest total |
| `single` | `null` | only one offer |
| `mismatch` | `null` | quantities or currencies differ, the item is spelled differently, or one supplier has more than one offer; each offer in the group gets an issue saying why |
| `invalid` | `null` | a row for this item is invalid, or some row or file could not be read in full, so a competing offer may be missing |

Valid offers always stay in `offers`, whatever else went wrong. A row whose item
cannot be read (wrong field count, bad item text) and a file that cannot be read
in full (not UTF-8, malformed quoting, header wrong, too big, missing) mean
nobody can say which items it would have competed for, so no group gets a
winner; the issue says so.

## Limits

- No currency conversion and no unit conversion: `2` keyboards and a box of `2`
  are the same to this engine. Put the pack size in the item name.
- Grouping is by item text. Two names for the same product are two groups.
- No discounts, price breaks or percentages. A supplier must send one row per
  item with the line's shipping and tax already worked out.
- One CSV line ending inside a quoted field is fine, but item and supplier text
  may not contain line breaks.
