# Order workbook

Offline exporter that turns a quote report and the reviewer's decision record
into a checked Excel shortlist. Standard library only. It does not order, buy
or send anything, and it does not use the network.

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
written), 2 means a usage error. `--out` must be a new `.xlsx` file; an
existing file is never replaced.

## Inputs

- `--report`: the quote report JSON, shared contract v1
  (`{"version":1,"offers":[...],"groups":[...],"issues":[...]}`), as made by
  the quotes engine from supplier CSVs with header
  `supplier,item,quantity,unit_price,currency,shipping,tax`.
- `--decisions`: the decision record JSON the quote review page exports
  (`record_type` `quote_decision_record`, version 1).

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
- Workbook: built in memory, read back and compared cell for cell, created
  with exclusive create, then read back again from disk. A mismatch removes
  the file.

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

No reviewer name, approval or signature, no time per decision, and no
fingerprint of the report file. `exported_at` is the reviewer's own clock. The
link between record and report is the file name plus every copied field
matching, so a report rebuilt from the same CSVs under the same name is
accepted.

## Examples

`examples/A.csv`, `B.csv`, `C.csv` are the supplier exports.
`quotes_report.json` is the quotes engine's report for them, and
`quotes_report_decisions.json` was exported from the review page for that
report. Keyboard: B's unit price is lower (11.00 against 12.50) but its 9.00
shipping makes the line 32.00 against A's 29.00, so A is the calculated lowest
and the chosen offer. `quotes_report_decisions_stale.json` is the same record
with the Keyboard choice made before B's shipping changed; it is refused.
