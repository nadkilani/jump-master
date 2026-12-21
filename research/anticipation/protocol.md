# First pass protocol

Primary question for browser study. On a fresh synthetic document, given a visible toolbar control immediately before activation, will a menu, dialog or other floating panel appear? No access to action outcomes, application ID, CSS names, handlers or oracle states for prediction. Collect before geometry, visible pixels and accessibility hints. Use post-click screenshots for human labels. Count persistent floating surfaces at about 400 ms, including popovers, excluding tooltips, full-screen layout changes, inline formatting and browser-native windows. Include no-ops in negatives. Freeze split before collecting.

* Train on TinyMCE, Summernote, Quill, Trumbowyg.
* Test on CKEditor 4 and Jodit, then probe transfer to x-data-spreadsheet. No test-based tuning.
* Baselines include always negative, declared popup/expansion and a semantic rule for common menu and dialog names. Compare small logistic models with geometry, semantics, and visual disclosure cues. Report per-app counts, accuracy, balanced accuracy, calibration loss and precision/coverage. Counts are small and controls share common conventions. Require independent replication to promote.
* Negative outcome still useful if hand rules generalize better. Prediction prepares alternatives only. No extension or runtime code.

Other tracks isolate event classification under hidden state and timing from progress on real computation. Never multiply marginal scores to claim joint performance.
