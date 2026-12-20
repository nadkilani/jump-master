# Supplier intake

One offline step from suppliers' own CSV exports and Excel sheets to one quote
report that the Windows quote review (#303) opens. It reads each file with its
own saved column mapping (quote import, #304), compares all the offers in one
run of the quotes engine (#299) in memory, and writes one new report in which
every offer, group, winner and issue points at a supplier file's own row.
Standard library only. Nothing runs from the files and nothing goes over the
network.

## Needs the quotes engine (#299)

The comparison is `freefall.quotes.compare_sources`, which is pull request #299
and not merged yet. Without it the command stops before reading anything, exits
1 and writes nothing:

```
Cannot make a report from keyboard_quotes.csv. No report was written.
  - The quotes engine (freefall.quotes, pull request #299) is not installed, so no report can be made.
  - Install a Jump Master build that includes it, then run this again.
```

## Try it

From the repository root, with the project installed (`.venv`, see CONTRIBUTING.md)
and #299 present:

```bash
E=src/freefall/quote_intake/examples
python -m freefall.quote_intake --profile $E/profile.json \
    --input $E/keyboard_quotes.csv --out report.json
# Checked keyboard_quotes.csv: 2 quote rows, compared by the quotes engine.
#   Keyboard: B is lowest at 29.00 USD (keyboard_quotes.csv line 3, offer 1:3)
# Will create report.json (774 bytes, sha256 8473cb6e...).
# Type yes to write this new report: yes
# Wrote report.json: report v1, sha256 8473cb6e98b1bb99a3da592746ba379aed276112e8e18f255fa155d7f79f52ab.
```

A is 2 x 10.00 + 15.00 + 0.00 = 35.00 after shipping; B is
2 x 12.50 + 3.00 + 1.00 = 29.00. B wins as offer `1:3`, `"source":
"keyboard_quotes.csv"`, `"row": 3`.

The same quotes as a named sheet of a workbook (the first sheet is a note, so the
sheet must be named):

```bash
python -m freefall.quote_intake --profile $E/profile.json \
    --input $E/keyboard_quotes.xlsx --sheet "Supplier quotes" --out report.json --yes
#   Keyboard: B is lowest at 29.00 USD (keyboard_quotes.xlsx sheet row 3, offer 1:3)
```

In `multiline_notes.csv` A's note, in a column the mapping does not use, runs
over two lines, so B starts on line 4 of the file. The report says `1:4` and
`"row": 4`, not the line B had in the in-memory canonical CSV (3).

### Two suppliers, two templates, one report

Supplier A sent a CSV with its own headers (`Vendor name`, `Unit cost`,
`Delivery`, ...); supplier B sent a workbook whose quotes are on the sheet
`Quotes`, after a cover sheet, under other headers (`Product`, `Price`,
`Shipping`, ...). Each file has its own mapping. One command compares them:

```bash
python -m freefall.quote_intake \
    --profile $E/supplier_a_mapping.json --input $E/supplier_a.csv \
    --profile $E/supplier_b_mapping.json --input $E/supplier_b.xlsx --sheet Quotes \
    --out report.json --yes
# Checked 2 supplier files, compared together by the quotes engine:
#   1. supplier_a.csv: 1 quote rows
#   2. sheet "Quotes" of supplier_b.xlsx: 1 quote rows
#   Keyboard: B is lowest at 29.00 USD (supplier_b.xlsx sheet row 2, offer 2:2)
# Will create report.json (765 bytes, sha256 7ce944df...).
# Wrote report.json: report v1, sha256 7ce944df7480912ebf4b19407960d7c960d1087680703c4f23a8f21adc113ca4.
```

A is 2 x 10.00 + 15.00 + 0.00 = 35.00 (`1:2`, `supplier_a.csv` row 2); B is
2 x 12.50 + 3.00 + 1.00 = 29.00 (`2:2`, `supplier_b.xlsx` row 2). B wins as `2:2`.
The exact bytes are committed as `examples/two_suppliers_report.json`, so the
Windows review (#303, #307) and the order workbook (#305) can test against them
without #299 installed. In PowerShell, from the repository root:

```powershell
$E = "src\freefall\quote_intake\examples"
py -m freefall.quote_intake --profile $E\supplier_a_mapping.json --input $E\supplier_a.csv --profile $E\supplier_b_mapping.json --input $E\supplier_b.xlsx --sheet Quotes --out $env:TEMP\two_suppliers.json --yes
(Get-FileHash $env:TEMP\two_suppliers.json -Algorithm SHA256).Hash   # 7CE944DF...113CA4
```

On Windows put the command on one line, or end lines with a backtick in
PowerShell. `py -m` works the same.

The report then goes to the quote review (#303) and, with the decision record
it exports (which carries `report_sha256` of these exact bytes), to the order
workbook: `python -m freefall.order_workbook --report report.json --decisions
bound.json --out new.xlsx` (#305).

## Command

```
python -m freefall.quote_intake --profile MAPPING.json --input SUPPLIER.csv|SUPPLIER.xlsx [--sheet "EXACT SHEET"]
    [--profile MAPPING.json --input SUPPLIER.csv|SUPPLIER.xlsx [--sheet "EXACT SHEET"] ...]
    --out NEW_REPORT.json [--yes]
```

Each supplier file is one block: `--profile`, then `--input`, then for `.xlsx`
`--sheet`, with nothing in between, so a mapping and a sheet always belong to
the file in their own block. Blocks are numbered 1, 2, ... in the order given,
and that number starts every offer id: `2:5` is row 5 of the second file. With a
single file the three options may come in any order, as before. Anything that
leaves a mapping or a sheet without one clear file (a `--profile` with no
`--input` right after it, a `--sheet` that does not directly follow its
`--input`, two `--out`) is a usage error, exit 2. `--opt=VALUE` also works, and
is how to pass a value that starts with `-`.

- Exit 0: one complete new UTF-8 report v1 was written at `--out`.
- Exit 1: no new report (a problem with any file, the prompt was not answered
  `yes`, or Ctrl+C). The message says why, naming rows and columns, never
  prices; with several files each line starts `Input N (FILE.xlsx):`, and the
  problems of every file are listed together.
- Exit 2: usage error.

Without `--yes` the command shows what it found and waits for a typed `yes`.
Anything else, an empty line or the end of input is a no. Arguments are used as
file paths only; nothing is passed to a shell.

From Python:

```python
from freefall.quote_intake import Block, make_report, make_reports, publish

intake = make_reports([Block("a_map.json", "A.csv"), Block("b_map.json", "B.xlsx", "Quotes")])  # writes nothing
intake = make_report("profile.json", "supplier.xlsx", sheet="Quotes")  # the same, for one file
publish(intake, "report.json")  # new file only; re-reads every file first
```

## What it guarantees

- **Report v1, exactly.** `{"version":1,"offers":[...],"groups":[...],"issues":[...]}`
  with the engine's fields and nothing added, rendered the way the engine's own
  command renders it. The same input gives the same bytes.
- **One engine run.** All files go to `compare_sources` together, one source
  each, in the order given, so offers from different files are compared with
  each other (and checked for clashing currencies, quantities and repeated
  suppliers) exactly as the engine does for its own command.
- **Original rows everywhere.** Offer `id` (`INPUT:ROW`) and `row`, group
  `ids`, `winner` and issue `row` are the CSV line on which the record starts,
  or the sheet row, of the file named by `source`. `source` is the file's base
  name, never a folder. Two files with the same base name (case ignored) are
  refused before any is read, because the report could not tell them apart.
- **Ambiguous evidence is refused.** The report is written only if every line
  the engine names maps to exactly one imported row of the file it names, the
  offer id's input number is that file's, offers come back in file and row
  order, each offer holds that row's values, every imported row came back as
  one offer in one group, and each winner is one of its group's offers.
  Otherwise exit 1.
- **Bounded.** At most 20 files and 40 MB of files (checked by size before any
  is read) and 50,000 quote rows in one report, on top of each file's own
  limits (10 MB, 50,000 rows).
- **No canonical CSV on disk.** It goes to the engine as bytes in memory.
- **New file only, or nothing.** `--out` must be a `.json` name that does not
  exist, in an existing folder, and not one of the inputs or mappings. The report is written
  to a hidden `.NAME.json.<random>.partial` file beside it (exclusive create),
  flushed and read back. Every profile and every supplier file is then read
  again and must be the bytes that were checked; if any one changed, nothing is
  written. Only then does the file get its name,
  by an operation that fails if the name is taken (a rename on Windows, a hard
  link elsewhere). A failure or Ctrl+C before that removes only this run's
  temporary file. If a file appears at `--out` meanwhile, it is left alone.
- **The supplier files and the profiles are only read.**

Inputs follow the quote import contract (#304): the profile is
`quote_column_mapping` version 1; CSV is UTF-8 with RFC 4180 quoting; `.xlsx` is
read from one exactly named sheet, and macros, embedded objects, external links,
formulas, merged cells, encryption, `.xlsm`, `.xlsb` and `.xls` are refused. See
`src/freefall/quote_import/README.md`.

## Limits

- The report has no field for the sheet name, so a sheet row is shown as
  `"source": "book.xlsx", "row": 3`. The command prints the sheet; keep the
  workbook's sheets apart or note which one was used. For the same reason two
  sheets of one workbook cannot go in one report (same base name); save one
  sheet as its own file with another name.
- Issues in report v1 have no input number, only `source` and `row`; since
  base names are unique within a report, `source` identifies the file.
- The same inputs in another order give another report (other ids, other bytes).
- Excel numbers arrive as Excel stores them (`12.5` for a cell showing `12.50`),
  as in #304. Type amounts as text to keep the zeros.
- If Ctrl+C lands in the instant after the report got its name, the report may
  remain although the command reports a cancel.
- On a volume without hard links (some USB drives formatted FAT or exFAT on
  Linux or macOS) the command refuses to write; on Windows a rename is used.
