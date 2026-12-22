# Watch a report

Open the app menu on the companion and choose **Watch a report**. Select a local
Excel workbook or UTF-8 CSV file. If the export hasn't started, enter the exact
file name with its extension in an existing folder. Keep the review window open
while you work in other apps.

Jump Master reads that path every two seconds. It waits for two matching reads,
reviews the file, then checks the bytes again. The first readable version becomes
the baseline. A sound marks each new review. The window shows up to 25 changes
since the last review, including changes after another app replaces the file.

- For XLSX, compare visible cells by sheet and address. Check stored values and
  formula patterns for problems such as repeated rows or missing references.
  Long values and formulas can be shortened. Hidden sheets and rows are skipped.
  Formulas are never executed.
- For CSV, compare physical lines, including the header. An inserted line can
  shift subsequent lines. Quoted fields can span multiple lines.

The review describes the bytes at that path. It cannot tell which app wrote them
or guarantee that an export has finished. The limit is 8 MB and 50,000 lines or
visible cells. Linked files and folders are excluded. No snapshots are saved
to disk or sent to a model.

Choose **Stop watching** or press Esc in the review window. Watching also stops
after 15 minutes, on a scope change, when you save settings, start a task, lock
the PC or close Jump Master.

# Watch for a button

Choose Local commands, select a single app, then open the app menu again and choose **Watch for a button**. Enter an exact button name, then start the watch. Keep the watch open while using the other app. Esc or Stop closes it. Watching ends after two minutes.

This reads Windows accessibility information locally. It reports an enabled, visible button, including one already present. Multiple matches stop the watch. Review the result in the app yourself. No click is queued. Apps that draw controls without accessibility labels, minimized windows and buttons owned by another process can be missed. This is separate from Live voice.
