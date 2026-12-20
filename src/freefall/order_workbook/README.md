# Order workbook

Offline exporter that turns a quote report and the reviewer's decision record
into a checked Excel shortlist. Standard library only. It does not order, buy
or send anything, and it does not use the network.

```bash
cd src/freefall/order_workbook/examples/verified
python -m freefall.order_workbook --report report.json \
  --decisions report_decisions.json --out shortlist.xlsx
# Wrote shortlist.xlsx: 1 chosen, 0 deferred, 0 undecided, 0 flags.
# Totals by currency: 29.00 USD (1). Report binding: verified (report_sha256 matches). ...

python -m freefall.order_workbook --report changed/report.json \
  --decisions report_decisions.json --out changed.xlsx
# Refused; no workbook was written: ... report_sha256 does not match the bytes of
# "report.json": the report file changed after this review (any change counts, even
# to an offer that did not win). Review again: ...   (exit 1, no file created)
```

On Windows (PowerShell) use a backtick instead of `\` to continue a line, or
put the command on one line. The same commands work with `py -m`.

```bash
cd src/freefall/order_workbook/examples
python -m freefall.order_workbook --report quotes_report.json \
  --decisions quotes_report_decisions.json --out shortlist.xlsx
# Wrote shortlist.xlsx: 3 chosen, 1 deferred, 1 undecided, 1 flag.
# Totals by currency: 58.00 EUR (1), 39.50 USD (2). Nothing was ordered or sent.

python -m freefall.order_workbook --report quotes_report.json \
  --decisions quotes_report_decisions_stale.json --out stale.xlsx
# Refused; no workbook was written: ... chosen_total is "26.00" but offer 2:2
# in the report has "32.00" (stale) ...   (exit 1, no file created)
```

Exit 0 means the workbook was written and checked, 1 means refused (nothing is
written, or a file another program put at `--out` was left alone), 2 means a
usage error. `--out` must be a new `.xlsx` file; an existing file is never
replaced.

## Inputs

- `--report`: the quote report JSON, shared contract v1
  (`{"version":1,"offers":[...],"groups":[...],"issues":[...]}`), as made by
  the quotes engine from supplier CSVs with header
  `supplier,item,quantity,unit_price,currency,shipping,tax`.
- `--decisions`: the decision record JSON the quote review page exports
  (`record_type` `quote_decision_record`, version 1), with `report_sha256`.
- `--allow-unbound-legacy` (optional): accept an older record that has no
  `report_sha256`. See below; off by default.

## Report binding: `report_sha256`

The shared contract between the review page (or any native producer) and this
exporter keeps decision record version 1 and adds exactly one top-level field:

```json
"report_sha256": "bdf063e75667f2e1b906db3c66dffae9c207e751980697ac6b8651f001252406"
```

- 64 lowercase hex characters: SHA-256 of the report file's exact bytes as
  read from disk, including any UTF-8 byte order mark, line endings and final
  newline. Never hash parsed or reserialized JSON.
- It links a record to one exact report file. It is not a signature and does
  not prove who made either file.
- The record still carries no folder paths and no copy of the report.

The exporter hashes the same bytes it parses and checks them against the record
before it builds anything, then reads both files again just before
publishing. Any change to the report, even to an offer that lost, is refused
with "Review again". A wrong value, an uppercase or short one, `null`, a number,
a prefix such as `sha256:`, or a repeated key is refused as malformed. All
other checks still run, so a stale record still says which fields moved.

A record without `report_sha256` (made before the field existed) is refused by
default. The fix is to open the report in the review page again, confirm each
choice and export a new record. Only if that cannot be done yet,
`--allow-unbound-legacy` exports it with a warning on the command line, "UNVERIFIED"
on every Shortlist line, and the same in About. The option never accepts a
record whose `report_sha256` is present but wrong.

## What is checked

Any failed check refuses the whole workbook. Nothing is repaired or guessed.

- Report: exact fields; ids are `input number:CSV line` and match `row`; one
  file name per input number; file names only; plain decimal strings; every
  `total` equals `quantity x unit_price + shipping + tax` exactly; every
  offer in exactly one group of its item; `lowest` names the one strictly
  lowest of offers sharing currency and quantity; `tie` really is a tie;
  `winner` is null for every other reason.
- Record: exact fields; `report_source` is the report's file name; one entry
  per report item; `calculated` equals the report's reason and winner; a
  chosen offer belongs to that item and its supplier, total, currency, source
  file and row equal the report's; `matches_calculated_winner` is right;
  chosen and deferred items have a written reason, undecided ones have none
  and no selection; flags point at that item's offers with matching file and
  row; summary counts and `report_issues` match.
- Binding: `report_sha256` as above.
- Workbook: built in memory and read back cell for cell; written to a new
  temporary file (exclusive create) in the destination folder, flushed and read
  back from disk. Both inputs are then read again and must be byte for byte
  the ones checked. Only then is the file published under `--out`, with an
  operation that fails if the name exists: a rename on Windows (it never
  replaces a file), a hard link elsewhere. If anything fails before that, only
  this run's temporary file is removed. After publishing, the file is read back
  once more. If another program replaced it, the run fails and the file is
  left in place, never deleted.

A record exported from an older or edited report, an edited total, a changed
file or row, or an offer id that moved, is refused as stale.

## The workbook

| Sheet | Holds |
| --- | --- |
| Shortlist | chosen items only: offer, amounts as written, source file and row, the report's calculation, the reviewer's reason, flag count, and why it needs attention (no calculated winner, chosen over the calculated lowest, flags) |
| Totals by currency | exact sum of chosen totals per currency; currencies are never converted or added together |
| Not ordered | deferred and undecided items, with no supplier picked |
| Flags | every discrepancy flag, item or offer |
| Report issues | the report's issues, by file and row |
| About | file names, counts, what was checked, and what the record does not hold |

Amounts are text, copied exactly, so 18 significant digits survive; quantities
and rows are whole numbers. There are no formulas. Text that starts like a
formula (`= + - @`, tab, line break, or their full-width forms) is stored with
a leading apostrophe. Only file names appear, never folders.

## What the decision record does not hold

No reviewer name, approval or signature, and no time per decision.
`exported_at` is the reviewer's own clock. The link between record and report
is `report_sha256`, plus the file name and every copied field matching. A
report rebuilt from the same CSVs is accepted only if its bytes are identical.

## Examples

`examples/verified/` is the binding demo. `A.csv` and `B.csv` are synthetic,
and `report.json` is the quotes engine's report for them (the #299 engine at
`1f32fd0`). Keyboard: A's unit price is lower (12.50 against 13.00), but its
9.00 shipping makes the line 35.00 against B's 29.00. `report_decisions.json`
chooses B with `report_sha256` of `report.json`, so the export is B, 29.00 USD.
`changed/report.json` is the engine's report after A's shipping went to 10.00
(total 36.00). A still loses, and B and the winner are unchanged, but the record
is refused and needs a fresh review. `report_decisions_legacy.json` is the same
record without `report_sha256`.

`examples/.gitattributes` turns off line-ending conversion for the examples, so
a Windows checkout keeps the bytes that the hashes name.

`examples/A.csv`, `B.csv`, `C.csv` are the supplier exports.
`quotes_report.json` is the quotes engine's report for them, and
`quotes_report_decisions.json` was exported from the review page for that
report. Keyboard: B's unit price is lower (11.00 against 12.50) but its 9.00
shipping makes the line 32.00 against A's 29.00, so A is the calculated lowest
and the chosen offer. `report_sha256` was added to both example records by hand,
because the page does not write it yet. `quotes_report_decisions_stale.json` is the same record
with the Keyboard choice made before B's shipping changed. Its `report_sha256`
is that of the earlier report (B shipping 3.00, total 26.00), and it is refused.

## Compatibility

- Records from the #298/#300 review page at their current heads have no
  `report_sha256`. They are refused by default. Have the page add the field
  as specified above, then export again. Until then, `--allow-unbound-legacy`
  exports them marked UNVERIFIED.
- #300's renewal mode adds a top-level `renewal` block. It is still refused
  as an unknown field, as in the first version of this exporter. Export from
  single-report mode.
- A producer must hash the report file's bytes exactly as the user picked it.
  It must not hash a copy whose encoding, BOM or line endings were changed.
  Opening and saving the report in an editor changes the hash.
- Python API: `records.check()` now requires the report's SHA-256, and
  `records.check_files()` / `check_bytes()` take `allow_unbound`.
