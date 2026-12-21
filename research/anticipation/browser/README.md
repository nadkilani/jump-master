# Forecast the effect of a toolbar click

The [protocol](../protocol.md) fixes four training editors, two test editors and a transfer probe in a spreadsheet. Each example is one visible, hit-testable toolbar control in one initial state. All are actual open-source implementations operated by Playwright on a disposable offline page with synthetic content. This measures familiarity with recurring controls under an implementation change. The supplied target control is already known. Predicting the user's next target, discovering controls, latency and interpreting the resulting panel are separate problems.

## Reproduce

From this directory run `python evaluate.py` with the research dependencies. This retrains logistic regression on the frozen feature table. For fresh collection on a disposable machine with Chromium on PATH, use

```sh
npm ci --ignore-scripts --no-audit --no-fund
python collect.py
python evaluate.py --extract
```

The npm step downloads pinned third-party packages. These include legacy editors. Keep them confined to the offline fixture. No public server or live browser profile is needed. The harness fulfills page requests from node_modules and blocks other hosts. It uses synthetic documents, fresh navigation per control and ignores downloads. It never reads a real document. The original run used Chromium 156.0.8078.79 on Linux at 1200 × 640, with a fresh context per click for TinyMCE, CKEditor, Jodit and the sheet and a fresh navigation for each control of the other three. Keep the feature snapshot for exact scoring. Font, platform and load differences can change labels or indices. Review runs/*_*.jpg and full screenshots before accepting any replacement labels.

[Labels](labels.json) are manual, single-reader indices of visible floating panels after a 400 ms wait, including CKEditor's floating paste warnings and Jodit's search panel. A native file chooser is outside the page. Tooltips and layout changes are excluded. The pre-action snapshot is shared within each implementation and control geometry and metadata are checked for equality on every reset. App-specific locators enumerate controls. The classifier has no access to locator, app, index, position, post-action pixels or application code. Names use aria-label, title or inner text. This deliberately small extractor misses accessibility names available by other means. The English keyword dictionary was written after scanning control names, including test vocabulary, before scoring. This limits conclusions about lexical transfer.

**Declared** uses aria-haspopup or aria-expanded. **Semantic** adds two English dictionaries. **Meaning** learns over those flags, aria-pressed and missing names. **Shape** uses aspect ratio, a wide-button flag and four crop statistics, including a possible detached arrow. **No-pixels** uses meaning plus geometry. **Combined** uses all features. Regression uses training-only standardization and fixed C=0.5. Calls count positive predictions at probability ≥0.8. Accuracy and balanced accuracy use 0.5. Brier loss uses binary probabilities, with hard rules scored as zero or one.

## Findings

[First run](results.txt) has 90 train controls and 75 held out. The combined model got 22/22 on CKEditor, 18/34 on Jodit and 10/19 on the spreadsheet. It missed every panel in Jodit and predicted a panel every time in the spreadsheet. It scored 50/75 vs the semantic rule's 51/75. All 17 predictions at ≥0.8 were positive hits but this covers only 17/37 panels and zero Jodit controls. Geometry alone with crop statistics got 16/19 on the sheet. A larger model would still need a reliable source of names.

## Follow-up after inspecting failures

Retain every original label. Rescan the same initial pages with an extra field for the enclosing element's label, title and disclosure attributes. Require identical original controls before joining. Fall back to the shape model for unnamed buttons. Compare with the original and an updated rule. Include SunEditor as a new implementation, with no changes to the keyword dictionaries. This is an exploratory repair on known failures. Only SunEditor is a fresh implementation and cannot establish generality across applications.

```sh
SCAN=1 python context.py tiny summer quill trum ck jodit sheet
python context.py sun
python followup.py --extract
```

Run `python followup.py` alone to replay the frozen data. The additional sheet print overlay counts as a dialog. Browser print windows on their own are excluded. Parent labels are inputs to an estimate and never a source of identity or authority.

[Follow-up scores](followup.txt) show all 34 previously missing Jodit names were present on the parent. Parent context moved Jodit from 18 to 25 correct, while the revised rule got 27. Shape fallback moved the spreadsheet from 10 to 16. On the original test implementations the combined repair got 63/75 with one false positive and 11 misses vs 60/75 for the revised rule. SunEditor had no missing names and every method scored 23/31. The repair therefore still needs independent replication in an implementation with missing names. This experiment does not justify training a larger vision model yet.
