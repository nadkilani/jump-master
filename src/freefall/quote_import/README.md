# Quote import

Reads a supplier's CSV export or one sheet of an `.xlsx` workbook and writes
canonical quote CSV for the quote comparison engine (#299), using the column
mapping profile saved by the mapping page (#302). Offline, standard library
only, nothing executed.

## Try it

From the repository root, with the project installed (`.venv`, see CONTRIBUTING.md):

```bash
E=src/freefall/quote_import/examples
python -m freefall.quote_import --profile $E/profile.json \
    --input $E/reordered_supplier.csv --out quotes.csv --provenance quotes.provenance.json
# Checked reordered_supplier.csv: 2 quote rows, all 7 columns mapped.
# ...
# Type yes to write these two new files: yes
# Wrote 2 quote rows to quotes.csv and provenance to quotes.provenance.json.

cat quotes.csv
# supplier,item,quantity,unit_price,currency,shipping,tax
# A,Keyboard,2,10.00,USD,15.00,0.00
# B,Keyboard,2,12.50,USD,3.00,1.00
```

The comparison engine then prefers B: 2 x 12.50 + 3.00 + 1.00 = 29.00 against
2 x 10.00 + 15.00 + 0.00 = 35.00. The input has its columns in a different
order, a byte order mark, CRLF line ends, padded headers and two extra columns;
the output is the same as for `acceptance_supplier.csv`.

A file without the `Freight` column is refused and nothing is written:

```bash
python -m freefall.quote_import --profile $E/profile.json \
    --input $E/missing_freight.csv --out new.csv --provenance new.json
# Cannot import missing_freight.csv. Nothing was written.
#   - Column "Freight" (mapped to shipping) is not in the header of missing_freight.csv.
#   - Headers found: "Vendor", "Part", "Count", "Each", "Currency", "Tax". Fix the file or the profile; nothing is guessed.
```

For Excel, save the same rows as an `.xlsx` workbook and name the sheet:

```bash
python -m freefall.quote_import --profile $E/profile.json \
    --input supplier.xlsx --sheet Quotes --out quotes.csv --provenance quotes.provenance.json
```

`--yes` confirms up front instead of the typed prompt. Exit codes: 0 written,
1 not written (a problem, or not confirmed), 2 usage error.

From Python:

```python
from freefall.quote_import import QuoteImportError, import_quotes, write_outputs

try:
    conversion = import_quotes("profile.json", "supplier.xlsx", sheet="Quotes")  # writes nothing
    write_outputs(conversion, "quotes.csv", "quotes.provenance.json")  # new files only
except QuoteImportError as exc:
    print(exc.summary())  # rows, columns and headers named; values never shown
```

`load_profile`, `read_source` and `convert` are the steps `import_quotes` runs,
for a caller that wants them apart.

## Contract v1

**Profile.** Exactly the #302 file:

```json
{"version":1,"kind":"quote_column_mapping","columns":{"supplier":"Vendor","item":"Part","quantity":"Count",
 "unit_price":"Each","currency":"Currency","shipping":"Freight","tax":"Tax"}}
```

All seven keys, nothing else at any level. Values are distinct source header
names, case sensitive, with ASCII spaces and tabs at either end ignored. A
source column mapped twice, an empty name, or two names that differ only by case
or spacing is refused. The profile holds no rows, file paths or default prices.

**Input.** The first row is the header. Extra unmapped columns are allowed.
Every header must be non-empty, unique, and not differ from another only by
case or spacing.

- CSV: UTF-8 with or without a byte order mark, commas, RFC 4180 double quotes,
  CRLF or LF. A stray quote inside a field is an error, not a guess.
- `.xlsx`: the sheet named by `--sheet`, exactly; headers in row 1. Refused:
  macros (`vbaProject.bin`, macro-enabled types), embedded objects, external
  links, data connections, any formula on the sheet, merged cells, encryption,
  Strict Open XML. `.xlsm`, `.xlsb` and `.xls` are not read.

**Rows.** Every mapped value must pass the #299 rules: supplier and item 1 to
200 characters, not starting with `=`, `+`, `-` or `@`; quantity a whole number
from 1 to 999999999; unit price a plain decimal above 0; shipping and tax plain
decimals, 0 or more, for the whole line and never percentages; currency three
capital letters. No control, line-break or text-direction characters. A blank
is an error: nothing is filled in. An empty row between quote rows is an error;
trailing empty rows are ignored.

**Output.** Two new files, both or neither. An existing file is never replaced.

- Quote CSV: UTF-8, LF, header `supplier,item,quantity,unit_price,currency,shipping,tax`,
  values as written in the source with ASCII spaces and tabs trimmed. Byte for
  byte what the mapping page exports.
- Provenance JSON, kept apart from the quotes:

```json
{"version": 1, "kind": "quote_import_provenance",
 "source": {"file": "supplier.xlsx", "sheet": "Quotes", "sha256": "..."},
 "columns": {"supplier": "Vendor", "...": "..."},
 "rows": [{"output_line": 2, "source_row": 2}, {"output_line": 3, "source_row": 3}]}
```

`file` is the base name only. `source_row` is the sheet row, or the CSV line on
which the record starts. `output_line` counts the header as line 1.

## Limits

- Excel numbers come through as Excel stores them: a price shown as `10.00`
  arrives as `10`, and `12.50` as `12.5`. The amount is the same; type the
  values as text in Excel to keep the trailing zeros. A number Excel stored with
  binary noise (`0.30000000000000004`) or an exponent is refused, not rounded.
- Cells formatted as dates, times or percentages, TRUE/FALSE cells and error
  cells are refused in mapped columns.
- 10 MB per file, 50,000 rows, 200 columns, 1,000 characters per field.
- No currency conversion, no totals, no recommendation: that is #299's job.
