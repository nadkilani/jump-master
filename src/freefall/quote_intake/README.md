# Supplier intake

One offline step from a supplier's own CSV export or Excel sheet to a quote
report that the Windows quote review (#303) opens. It reads the file with the
saved column mapping (quote import, #304), compares the offers with the quotes
engine (#299) in memory, and writes one new report in which every offer, group,
winner and issue points at the supplier file's own row. Standard library only.
Nothing runs from the file and nothing goes over the network.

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

On Windows put the command on one line, or end lines with a backtick in
PowerShell. `py -m` works the same.

The report then goes to the quote review (#303) and, with the decision record
it exports (which carries `report_sha256` of these exact bytes), to the order
workbook: `python -m freefall.order_workbook --report report.json --decisions
bound.json --out new.xlsx` (#305).

## Command

```
python -m freefall.quote_intake --profile MAPPING.json --input SUPPLIER.csv|SUPPLIER.xlsx
    [--sheet "EXACT SHEET"] --out NEW_REPORT.json [--yes]
```

- Exit 0: one complete new UTF-8 report v1 was written at `--out`.
- Exit 1: no new report (a problem, the prompt was not answered `yes`, or
  Ctrl+C). The message says why, naming rows and columns, never prices.
- Exit 2: usage error.

Without `--yes` the command shows what it found and waits for a typed `yes`.
Anything else, an empty line or the end of input is a no. Arguments are used as
file paths only; nothing is passed to a shell.

From Python:

```python
from freefall.quote_intake import make_report, publish

intake = make_report("profile.json", "supplier.xlsx", sheet="Quotes")  # writes nothing
publish(intake, "report.json", "profile.json", "supplier.xlsx")  # new file only
```

## What it guarantees

- **Report v1, exactly.** `{"version":1,"offers":[...],"groups":[...],"issues":[...]}`
  with the engine's fields and nothing added, rendered the way the engine's own
  command renders it. The same input gives the same bytes.
- **Original rows everywhere.** Offer `id` (`1:ROW`) and `row`, group `ids`,
  `winner` and issue `row` are the CSV line on which the record starts, or the
  sheet row. `source` is the file's base name, never a folder.
- **Ambiguous evidence is refused.** The report is written only if every line
  the engine names maps to exactly one imported row, each offer holds that row's
  values, every imported row came back as one offer in one group, and each
  winner is one of its group's offers. Otherwise exit 1.
- **No canonical CSV on disk.** It goes to the engine as bytes in memory.
- **New file only, or nothing.** `--out` must be a `.json` name that does not
  exist, in an existing folder, and not one of the inputs. The report is written
  to a hidden `.NAME.json.<random>.partial` file beside it (exclusive create),
  flushed and read back. The profile and the supplier file are then read again
  and must be the bytes that were checked. Only then does the file get its name,
  by an operation that fails if the name is taken (a rename on Windows, a hard
  link elsewhere). A failure or Ctrl+C before that removes only this run's
  temporary file. If a file appears at `--out` meanwhile, it is left alone.
- **The supplier file and the profile are only read.**

Inputs follow the quote import contract (#304): the profile is
`quote_column_mapping` version 1; CSV is UTF-8 with RFC 4180 quoting; `.xlsx` is
read from one exactly named sheet, and macros, embedded objects, external links,
formulas, merged cells, encryption, `.xlsm`, `.xlsb` and `.xls` are refused. See
`src/freefall/quote_import/README.md`.

## Limits

- One supplier file per report. Offers from several suppliers in one file are
  compared; several files are not merged into one report.
- The report has no field for the sheet name, so a sheet row is shown as
  `"source": "book.xlsx", "row": 3`. The command prints the sheet; keep the
  workbook's sheets apart or note which one was used.
- Excel numbers arrive as Excel stores them (`12.5` for a cell showing `12.50`),
  as in #304. Type amounts as text to keep the zeros.
- If Ctrl+C lands in the instant after the report got its name, the report may
  remain although the command reports a cancel.
- On a volume without hard links (some USB drives formatted FAT or exFAT on
  Linux or macOS) the command refuses to write; on Windows a rename is used.
