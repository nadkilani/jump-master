using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using Microsoft.Win32;

// Compare files: native Windows WPF window launched from the Jump Master tray menu.
// Explicit Compare action authorizes reading only the two chosen local files via the
// bundled runtime (ParallelReviewRunner). No files are written, no external actions
// are taken, and results are never executed as commands.
partial class Desktop {
    // Offline test seam for Check_ParallelReview (bypasses bundled module only when set by tests).
    Func<string, string, string, CancellationToken, Task<ParallelReviewResult>> parallelReviewExecutor;

    Window parallelReviewWindow;
    ParallelReviewPanel parallelReviewPanel;

    void Init_ParallelReview() {
        AddTrayItem("Compare files", delegate { OpenParallelReview(); });
        AppClosing += delegate { CloseParallelReview(); };
        if (!testing) {
            SystemEvents.SessionSwitch += OnParallelReviewSessionSwitch;
            AppClosing += delegate { SystemEvents.SessionSwitch -= OnParallelReviewSessionSwitch; };
        }
    }

    void OnParallelReviewSessionSwitch(object sender, SessionSwitchEventArgs e) {
        if (e == null) return;
        SessionSwitchReason reason = e.Reason;
        win.Dispatcher.BeginInvoke(new Action(delegate {
            HandleParallelReviewSessionSwitch(reason);
        }));
    }

    void HandleParallelReviewSessionSwitch(SessionSwitchReason reason) {
        if (reason == SessionSwitchReason.SessionLock ||
            reason == SessionSwitchReason.RemoteDisconnect ||
            reason == SessionSwitchReason.ConsoleDisconnect ||
            reason == SessionSwitchReason.SessionLogoff) {
            if (parallelReviewPanel != null) parallelReviewPanel.CancelForSessionLock();
            return;
        }
        if (reason == SessionSwitchReason.SessionUnlock ||
            reason == SessionSwitchReason.ConsoleConnect ||
            reason == SessionSwitchReason.RemoteConnect) {
            if (parallelReviewPanel != null) parallelReviewPanel.ResumeAfterSessionUnlock();
        }
    }

    void CloseParallelReview() {
        if (parallelReviewPanel != null) parallelReviewPanel.CancelForClose();
        if (parallelReviewWindow != null) {
            var w = parallelReviewWindow;
            parallelReviewWindow = null;
            parallelReviewPanel = null;
            w.Close();
        }
    }

    void OpenParallelReview() {
        if (parallelReviewWindow != null) {
            if (parallelReviewWindow.WindowState == WindowState.Minimized)
                parallelReviewWindow.WindowState = WindowState.Normal;
            if (!testing) parallelReviewWindow.Activate();
            return;
        }
        var view = new Window {
            Title = "Compare files",
            Width = Theme.PageWidth,
            Height = Math.Min(Theme.PageWidth, SystemParameters.WorkArea.Height),
            MinWidth = Theme.DialogWidth,
            MinHeight = Theme.DialogWidth,
            ResizeMode = ResizeMode.CanResize,
            WindowStartupLocation = WindowStartupLocation.CenterScreen,
            UseLayoutRounding = true
        };
        if (testing) {
            view.ShowInTaskbar = false;
            view.ShowActivated = false;
        }
        Ui.Paint(view, Window.BackgroundProperty, Token.Ground);
        Ui.Paint(view, Window.ForegroundProperty, Token.Ink);
        view.SetResourceReference(Window.FontFamilyProperty, "FontSans");
        view.FontSize = Theme.SizeBody;
        view.SourceInitialized += delegate {
            Chrome(view);
            // The two files are for the person, not for a task that shares the display.
            if (!Demo) SetWindowDisplayAffinity(new WindowInteropHelper(view).Handle, 0x11);
        };

        var panel = new ParallelReviewPanel(this, view);
        view.Content = panel;
        view.AllowDrop = true;
        view.PreviewDragEnter += (s, e) => { panel.HandleDragOver(e); };
        view.PreviewDragOver += (s, e) => { panel.HandleDragOver(e); };
        view.PreviewDragLeave += (s, e) => { panel.HandleDragLeave(); };
        view.PreviewDrop += (s, e) => { panel.HandleDrop(e); };
        view.Activated += delegate { panel.HandleWindowActivated(); };
        view.Deactivated += delegate { panel.HandleWindowDeactivated(); };
        view.StateChanged += delegate { panel.HandleWindowStateChanged(view.WindowState); };
        view.PreviewKeyDown += (s, e) => {
            if (e.Key == Key.Escape) {
                var combo = Keyboard.FocusedElement as ComboBox;
                if (combo != null && combo.IsDropDownOpen) {
                    combo.IsDropDownOpen = false;
                    e.Handled = true;
                    return;
                }
                e.Handled = true;
                if (panel.IsRunning) panel.StopComparison();
                else view.Close();
            } else if (e.Key == Key.Enter && Keyboard.Modifiers == ModifierKeys.Control) {
                if (!panel.IsRunning && panel.CanStart) {
                    e.Handled = true;
                    panel.TriggerCompare();
                }
            }
        };
        view.Closing += delegate { panel.CancelForClose(); };
        view.Closed += delegate {
            panel.CancelForClose();
            if (parallelReviewWindow == view) {
                parallelReviewWindow = null;
                parallelReviewPanel = null;
            }
        };

        parallelReviewWindow = view;
        parallelReviewPanel = panel;
        view.Show();
        if (!testing && view.IsActive && view.WindowState != WindowState.Minimized) {
            panel.HandleWindowActivated();
        }
    }

    sealed class ParallelReviewPanel : Grid {
        readonly Desktop host;
        readonly Window owner;
        readonly ParallelReviewPairMonitor pairMonitor;
        // Says what the worker's check of an export accepts (_accounts in parallel_review.py).
        const string ExportsFormat =
            "First line of the ledger: account,entry,amount_cents. First line of the summary: account,amount_cents. " +
            "Use whole cents (1250 for 12.50). Last line: TOTAL,,1250 in the ledger, TOTAL,1250 in the summary.";

        readonly ComboBox workflowChoice;
        readonly TextBlock formatNote;
        readonly Border dropCueBorder;
        readonly TextBlock leftSlotLabel, rightSlotLabel;
        readonly TextBlock leftFileText, rightFileText;
        readonly Button leftPickButton, rightPickButton;
        readonly Button swapButton;
        readonly Button actionButton;
        readonly TextBlock statusText;
        readonly StackPanel problemHost;
        readonly TextBlock reviewFacts;
        readonly TextBox reviewBox;
        readonly TextBlock emptyNote;

        string workflow = ParallelReviewRunner.WorkflowRevisions;
        string leftPath = "";
        string rightPath = "";
        CancellationTokenSource activeRun;
        Task activeTask;
        int runEpoch;
        int activeMonitorGeneration;
        bool hasVerifiedResult;
        bool windowActive;
        bool sessionLocked;
        bool closed;
        bool suppressWorkflowReset;
        bool dropHighlightActive;
        ParallelReviewFileStamp verifiedLeftStamp;
        ParallelReviewFileStamp verifiedRightStamp;
        string verifiedLeftDisplay = "";
        string verifiedRightDisplay = "";

        public bool IsRunning { get { return activeRun != null; } }
        public bool CanStart { get { return !IsRunning && !sessionLocked && !closed && !String.IsNullOrEmpty(leftPath) && !String.IsNullOrEmpty(rightPath); } }
        public bool CanSwap { get { return !IsRunning && !sessionLocked && !closed && (!String.IsNullOrEmpty(leftPath) || !String.IsNullOrEmpty(rightPath)); } }
        public Task ActiveTask { get { return activeTask ?? Task.FromResult(0); } }
        public string Workflow { get { return workflow; } }
        public string StatusSummary { get { return statusText.Text ?? ""; } }
        public string ReviewText { get { return reviewBox.Visibility == Visibility.Visible ? (reviewBox.Text ?? "") : ""; } }
        public string ReviewFactsText { get { return reviewFacts.Visibility == Visibility.Visible ? (reviewFacts.Text ?? "") : ""; } }
        public string NoticeText { get { return emptyNote.Visibility == Visibility.Visible ? (emptyNote.Text ?? "") : ""; } }
        public string FormatText { get { return formatNote.Visibility == Visibility.Visible ? (formatNote.Text ?? "") : ""; } }
        public string LeftShown { get { return leftFileText.Text ?? ""; } }
        public string RightShown { get { return rightFileText.Text ?? ""; } }
        public string LeftPathSelected { get { return leftPath; } }
        public string RightPathSelected { get { return rightPath; } }
        public Button ActionButton { get { return actionButton; } }
        public Button SwapButton { get { return swapButton; } }
        public Button LeftPickButton { get { return leftPickButton; } }
        public Button RightPickButton { get { return rightPickButton; } }
        public bool HasProblem { get { return problemHost.Visibility == Visibility.Visible; } }
        public string ProblemText {
            get {
                if (problemHost.Visibility != Visibility.Visible) return "";
                return String.Join(" ", FindAll<TextBlock>(problemHost).Select(t => t.Text ?? "").Where(t => !String.IsNullOrWhiteSpace(t)));
            }
        }
        public bool HasVerifiedResult { get { return hasVerifiedResult; } }
        public bool IsObserving { get { return pairMonitor.IsObserving; } }
        public bool IsPollingActive { get { return pairMonitor.IsPollingActive; } }
        public bool IsSessionLocked { get { return sessionLocked; } }
        public bool IsDropHighlightActive { get { return dropHighlightActive; } }
        public int MonitorCheckCount { get { return pairMonitor.CheckCount; } }
        public int ActiveMonitorGeneration { get { return activeMonitorGeneration; } }

        public ParallelReviewPanel(Desktop parent, Window window) {
            host = parent;
            owner = window;
            int pollMs = host.testing ? 60 : ParallelReviewPairMonitor.DefaultPollIntervalMs;
            pairMonitor = new ParallelReviewPairMonitor(OnMonitorPairChanged, pollMs);
            AllowDrop = true;
            Margin = Theme.WindowPad;

            AddRow(Ui.Text("Compare files", Theme.SayLarge, Token.Ink), Theme.NoBorder, GridLength.Auto);
            AddRow(Ui.FactLine("Reads only the two files you pick on this PC", "Nothing is changed or sent"), Theme.NoteGap, GridLength.Auto);

            workflowChoice = Ui.Choice("What to compare", new[] {
                "Revisions (before and after .txt)",
                "Exports (ledger and summary .csv)"
            });
            workflowChoice.SelectedIndex = 0;
            workflowChoice.SelectionChanged += delegate {
                if (suppressWorkflowReset) return;
                string next = workflowChoice.SelectedIndex == 1
                    ? ParallelReviewRunner.WorkflowExports
                    : ParallelReviewRunner.WorkflowRevisions;
                SelectWorkflow(next);
            };
            AddRow(Ui.Field("What to compare", workflowChoice), Theme.Above, GridLength.Auto);
            formatNote = Ui.Note(ExportsFormat);
            AddRow(formatNote, Theme.NoteGap, GridLength.Auto);

            leftSlotLabel = Ui.Text("Before", Theme.BodyStrong, Token.Ink);
            leftFileText = Ui.Text("No file chosen", Theme.Body, Token.InkSoft);
            leftPickButton = Ui.Secondary("Choose file", "Choose before file", delegate { PickFile(true); });

            rightSlotLabel = Ui.Text("After", Theme.BodyStrong, Token.Ink);
            rightFileText = Ui.Text("No file chosen", Theme.Body, Token.InkSoft);
            rightPickButton = Ui.Secondary("Choose file", "Choose after file", delegate { PickFile(false); });

            var fileRows = new StackPanel();
            fileRows.Children.Add(BuildFileRow(leftSlotLabel, leftFileText, leftPickButton));
            fileRows.Children.Add(BuildFileRow(rightSlotLabel, rightFileText, rightPickButton));
            dropCueBorder = new Border {
                Child = fileRows,
                BorderThickness = Theme.Hairline,
                BorderBrush = Brushes.Transparent
            };
            AddRow(dropCueBorder, Theme.Above, GridLength.Auto);

            actionButton = Ui.Primary("Compare files", "Compare the two selected files", delegate {
                if (IsRunning) StopComparison();
                else TriggerCompare();
            });
            swapButton = Ui.Secondary("Swap files", "Swap before and after files", delegate { SwapFiles(); });
            swapButton.Margin = Theme.Before;
            statusText = Ui.FactLine("");
            statusText.Margin = Theme.Before;
            statusText.VerticalAlignment = VerticalAlignment.Center;
            var actionBar = new DockPanel();
            DockPanel.SetDock(actionButton, Dock.Left);
            DockPanel.SetDock(swapButton, Dock.Left);
            actionBar.Children.Add(actionButton);
            actionBar.Children.Add(swapButton);
            actionBar.Children.Add(statusText);
            AddRow(actionBar, Theme.Above, GridLength.Auto);

            problemHost = new StackPanel { Visibility = Visibility.Collapsed };
            AddRow(problemHost, Theme.RowGap, GridLength.Auto);

            var reviewPane = new DockPanel();
            reviewFacts = Ui.FactLine("");
            reviewFacts.Margin = Theme.Below;
            reviewFacts.Visibility = Visibility.Collapsed;
            DockPanel.SetDock(reviewFacts, Dock.Top);
            reviewPane.Children.Add(reviewFacts);

            emptyNote = Ui.Note("Drop two local .txt or .csv files here, or choose each file above.");
            DockPanel.SetDock(emptyNote, Dock.Top);
            reviewPane.Children.Add(emptyNote);

            reviewBox = Ui.TextArea("Comparison review", 0);
            reviewBox.IsReadOnly = true;
            reviewBox.IsReadOnlyCaretVisible = true;
            reviewBox.Height = Double.NaN;
            reviewBox.VerticalAlignment = VerticalAlignment.Stretch;
            reviewBox.HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled;
            reviewBox.VerticalScrollBarVisibility = ScrollBarVisibility.Auto;
            reviewBox.Visibility = Visibility.Collapsed;
            reviewPane.Children.Add(reviewBox);
            AddRow(reviewPane, Theme.Above, new GridLength(1, GridUnitType.Star));

            UpdateLabels();
            UpdateActionState();
        }

        void AddRow(FrameworkElement element, Thickness margin, GridLength height) {
            RowDefinitions.Add(new RowDefinition { Height = height });
            element.Margin = margin;
            Grid.SetRow(element, RowDefinitions.Count - 1);
            Children.Add(element);
        }

        static FrameworkElement BuildFileRow(TextBlock slot, TextBlock file, Button pick) {
            var g = new Grid();
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(Theme.RowLabelWidth) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            slot.Margin = Theme.After;
            file.Margin = Theme.After;
            Grid.SetColumn(slot, 0);
            Grid.SetColumn(file, 1);
            Grid.SetColumn(pick, 2);
            g.Children.Add(slot);
            g.Children.Add(file);
            g.Children.Add(pick);
            return Ui.Card(g);
        }

        bool CanObserveNow() {
            return !closed && !host.closing && windowActive && !sessionLocked && owner.WindowState != WindowState.Minimized;
        }

        void StopMonitoring() {
            activeMonitorGeneration = 0;
            pairMonitor.Stop();
        }

        void StartMonitoring(string left, string right, ParallelReviewFileStamp leftStamp, ParallelReviewFileStamp rightStamp) {
            if (closed || host.closing || sessionLocked) {
                StopMonitoring();
                return;
            }
            activeMonitorGeneration = pairMonitor.Start(left, right, leftStamp, rightStamp, CanObserveNow());
        }

        public void HandleWindowActivated() {
            if (closed || host.closing) return;
            if (owner.WindowState == WindowState.Minimized) return;
            windowActive = true;
            if (sessionLocked) return;
            if (pairMonitor.IsObserving) {
                pairMonitor.SetActive(true);
            } else if (hasVerifiedResult && verifiedLeftStamp != null && verifiedRightStamp != null &&
                       !String.IsNullOrEmpty(leftPath) && !String.IsNullOrEmpty(rightPath)) {
                StartMonitoring(leftPath, rightPath, verifiedLeftStamp, verifiedRightStamp);
                pairMonitor.CheckNow();
            }
        }

        public void HandleWindowDeactivated() {
            windowActive = false;
            SetDropHighlight(false);
            pairMonitor.SetActive(false);
        }

        public void HandleWindowStateChanged(WindowState state) {
            if (state == WindowState.Minimized) {
                windowActive = false;
                SetDropHighlight(false);
                pairMonitor.SetActive(false);
            } else if (owner.IsActive) {
                HandleWindowActivated();
            }
        }

        void SetDropHighlight(bool active) {
            if (dropHighlightActive == active) return;
            dropHighlightActive = active;
            if (active) {
                Ui.Paint(dropCueBorder, Border.BorderBrushProperty, Token.Edge);
            } else {
                dropCueBorder.ClearValue(Border.BorderBrushProperty);
                dropCueBorder.BorderBrush = Brushes.Transparent;
            }
        }

        static string[] ExtractFileDropPaths(IDataObject data) {
            if (data == null) return null;
            try {
                if (!data.GetDataPresent(DataFormats.FileDrop, false)) return null;
                return data.GetData(DataFormats.FileDrop, false) as string[];
            } catch (Exception) {
                return null;
            }
        }

        public void HandleDragOver(DragEventArgs e) {
            if (e == null) return;
            e.Handled = true;
            e.Effects = EvaluateDragData(e.Data);
        }

        public void HandleDragLeave() {
            SetDropHighlight(false);
        }

        public void HandleDrop(DragEventArgs e) {
            SetDropHighlight(false);
            if (e == null) return;
            e.Handled = true;
            HandleDropData(e.Data);
        }

        internal DragDropEffects EvaluateDragData(IDataObject data) {
            string[] paths = ExtractFileDropPaths(data);
            ParallelReviewIntakeDecision decision = ParallelReviewIntake.EvaluateDrop(
                paths,
                IsRunning,
                sessionLocked || closed || host.closing);
            if (decision.Accepted) {
                SetDropHighlight(true);
                return DragDropEffects.Copy;
            }
            SetDropHighlight(false);
            return DragDropEffects.None;
        }

        internal ParallelReviewIntakeDecision HandleDropData(IDataObject data) {
            return TryApplyDroppedPaths(ExtractFileDropPaths(data));
        }

        public ParallelReviewIntakeDecision TryApplyDroppedPaths(string[] paths) {
            SetDropHighlight(false);
            ParallelReviewIntakeDecision decision = ParallelReviewIntake.EvaluateDrop(
                paths,
                IsRunning,
                sessionLocked || closed || host.closing);

            if (closed || host.closing) return decision;

            if (!decision.Accepted) {
                // While busy or session-locked, reject without interrupting the active run or mutating state.
                if (decision.Reason == ParallelReviewIntakeRejectReason.Busy ||
                    decision.Reason == ParallelReviewIntakeRejectReason.SessionLocked) {
                    return decision;
                }
                // Idle & unlocked rejected drop: clear any prior pair and stale result so an accidental
                // Compare or Ctrl+Enter cannot run the wrong pair.
                leftPath = "";
                rightPath = "";
                UpdateLabels();
                ShowProblem(decision.Error);
                statusText.Text = "";
                UpdateActionState();
                return decision;
            }

            workflow = decision.Workflow;
            int idx = workflow == ParallelReviewRunner.WorkflowExports ? 1 : 0;
            if (workflowChoice.SelectedIndex != idx) {
                suppressWorkflowReset = true;
                try { workflowChoice.SelectedIndex = idx; }
                finally { suppressWorkflowReset = false; }
            }
            leftPath = decision.LeftPath;
            rightPath = decision.RightPath;
            ClearStaleOutput();
            UpdateLabels();
            statusText.Text = "Pair ready";
            UpdateActionState();
            return decision;
        }

        public bool SwapFiles() {
            if (IsRunning || sessionLocked || closed || host.closing) return false;
            if (String.IsNullOrEmpty(leftPath) && String.IsNullOrEmpty(rightPath)) return false;

            string previousLeft = leftPath;
            leftPath = rightPath;
            rightPath = previousLeft;
            ClearStaleOutput();
            UpdateLabels();
            if (!String.IsNullOrEmpty(leftPath) && !String.IsNullOrEmpty(rightPath)) {
                statusText.Text = "Order swapped";
            }
            UpdateActionState();
            return true;
        }

        public void SelectWorkflow(string nextWorkflow) {
            if (!ParallelReviewRunner.IsValidWorkflow(nextWorkflow)) return;
            if (sessionLocked || closed || host.closing) return;
            if (IsRunning) StopComparison();
            if (workflow == nextWorkflow) return;
            workflow = nextWorkflow;
            int idx = workflow == ParallelReviewRunner.WorkflowExports ? 1 : 0;
            if (workflowChoice.SelectedIndex != idx) {
                suppressWorkflowReset = true;
                try { workflowChoice.SelectedIndex = idx; }
                finally { suppressWorkflowReset = false; }
            }
            leftPath = "";
            rightPath = "";
            ClearStaleOutput();
            UpdateLabels();
            UpdateActionState();
        }

        public void SetFilesForCheck(string left, string right) {
            if (IsRunning) StopComparison();
            leftPath = left ?? "";
            rightPath = right ?? "";
            ClearStaleOutput();
            UpdateLabels();
            UpdateActionState();
        }

        public void SetSingleFile(bool isLeft, string path) {
            if (IsRunning) StopComparison();
            if (isLeft) leftPath = path ?? "";
            else rightPath = path ?? "";
            ClearStaleOutput();
            UpdateLabels();
            UpdateActionState();
        }

        void PickFile(bool isLeft) {
            if (IsRunning || sessionLocked || closed || host.closing) return;
            bool revisions = workflow == ParallelReviewRunner.WorkflowRevisions;
            string slotTitle = isLeft
                ? (revisions ? "Choose before file" : "Choose ledger file")
                : (revisions ? "Choose after file" : "Choose summary file");
            var dialog = new OpenFileDialog {
                Title = slotTitle,
                Filter = revisions ? "Text files (*.txt)|*.txt" : "CSV files (*.csv)|*.csv",
                CheckFileExists = true,
                DereferenceLinks = false,
                Multiselect = false
            };
            if (dialog.ShowDialog(owner) != true) return;
            SetSingleFile(isLeft, dialog.FileName);
        }

        void UpdateLabels() {
            bool revisions = workflow == ParallelReviewRunner.WorkflowRevisions;
            string leftTitle = revisions ? "Before" : "Ledger";
            string rightTitle = revisions ? "After" : "Summary";
            leftSlotLabel.Text = leftTitle;
            rightSlotLabel.Text = rightTitle;
            formatNote.Visibility = revisions ? Visibility.Collapsed : Visibility.Visible;
            AutomationProperties.SetName(leftPickButton, revisions ? "Choose before file" : "Choose ledger file");
            AutomationProperties.SetName(rightPickButton, revisions ? "Choose after file" : "Choose summary file");
            string swapName = revisions ? "Swap before and after files" : "Swap ledger and summary files";
            AutomationProperties.SetName(swapButton, swapName);
            swapButton.ToolTip = swapName;

            string leftDisplay = ParallelReviewRunner.DisplayName(leftPath, rightPath);
            string rightDisplay = ParallelReviewRunner.DisplayName(rightPath, leftPath);
            leftFileText.Text = String.IsNullOrEmpty(leftDisplay) ? "No file chosen" : leftDisplay;
            rightFileText.Text = String.IsNullOrEmpty(rightDisplay) ? "No file chosen" : rightDisplay;
            Ui.Paint(leftFileText, TextBlock.ForegroundProperty, String.IsNullOrEmpty(leftDisplay) ? Token.InkSoft : Token.Ink);
            Ui.Paint(rightFileText, TextBlock.ForegroundProperty, String.IsNullOrEmpty(rightDisplay) ? Token.InkSoft : Token.Ink);
        }

        void ShowNotice(string text, bool prominent) {
            emptyNote.Text = text ?? "";
            Ui.Paint(emptyNote, TextBlock.ForegroundProperty, prominent ? Token.Ink : Token.InkSoft);
            emptyNote.Visibility = String.IsNullOrEmpty(emptyNote.Text) ? Visibility.Collapsed : Visibility.Visible;
        }

        string BuildIdleNotice() {
            if (!String.IsNullOrEmpty(leftPath) && !String.IsNullOrEmpty(rightPath)) {
                return "Both files are selected. Compare files when you are ready.";
            }
            return "Drop two local .txt or .csv files here, or choose each file above.";
        }

        string BuildProblemGuidance(string message) {
            bool bothSelected = !String.IsNullOrEmpty(leftPath) && !String.IsNullOrEmpty(rightPath);
            if (!bothSelected) return "Drop two local .txt or .csv files here, or choose each file above.";

            string lower = (message ?? "").ToLowerInvariant();
            // Only the worker's own mismatch message says this. A bad header or total row also names amounts.
            if (workflow == ParallelReviewRunner.WorkflowExports && lower.Contains("do not match")) {
                return "Both files stay selected. Fix the mismatch in the ledger or summary, or choose a different file, then compare again.";
            }
            if (lower.Contains("missing") || lower.Contains("moved") || lower.Contains("deleted")) {
                return "Both files stay selected. Restore the missing file or choose a replacement, then compare again.";
            }
            return "Both files stay selected. Update either file or choose a different one, then compare again.";
        }

        static string BuildChangeStatus(bool leftChanged, bool rightChanged, bool anyMissing) {
            if (anyMissing) return (leftChanged && rightChanged) ? "Selected files missing" : "Selected file missing";
            return (leftChanged && rightChanged) ? "Files changed" : "File changed";
        }

        string BuildChangeGuidance(ParallelReviewPairChange change, bool wasRunning) {
            bool revisions = workflow == ParallelReviewRunner.WorkflowRevisions;
            string leftSlot = revisions ? "Before" : "Ledger";
            string rightSlot = revisions ? "After" : "Summary";
            string leftDisplay = !String.IsNullOrEmpty(verifiedLeftDisplay)
                ? verifiedLeftDisplay
                : ParallelReviewRunner.DisplayName(leftPath, rightPath);
            string rightDisplay = !String.IsNullOrEmpty(verifiedRightDisplay)
                ? verifiedRightDisplay
                : ParallelReviewRunner.DisplayName(rightPath, leftPath);

            bool leftChanged = change.LeftChange != ParallelReviewChangeKind.None;
            bool rightChanged = change.RightChange != ParallelReviewChangeKind.None;
            bool anyMissing = change.LeftChange == ParallelReviewChangeKind.Missing ||
                              change.RightChange == ParallelReviewChangeKind.Missing;

            if (leftChanged && rightChanged) {
                if (anyMissing) {
                    return wasRunning
                        ? "The selected files were moved or deleted during the comparison. Restore them or choose new files, then compare again."
                        : "The selected files were moved or deleted. Restore them or choose new files, then compare again.";
                }
                return wasRunning
                    ? "The selected files changed during the comparison. Compare files again to review the latest files."
                    : "Both selected files changed after the last review. Compare files again to refresh the result.";
            }

            string slot = leftChanged ? leftSlot : rightSlot;
            string display = leftChanged ? leftDisplay : rightDisplay;
            string target = String.IsNullOrEmpty(display) ? slot : (slot + " (" + display + ")");
            ParallelReviewChangeKind kind = leftChanged ? change.LeftChange : change.RightChange;

            if (kind == ParallelReviewChangeKind.Missing) {
                return wasRunning
                    ? target + " was moved or deleted during the comparison. Restore it or choose another file, then compare again."
                    : target + " was moved or deleted. Restore it or choose another file, then compare again.";
            }
            return wasRunning
                ? target + " changed during the comparison. Compare files again to review the latest files."
                : target + " changed after the last review. Compare files again to refresh the result.";
        }

        void ClearStaleOutput() {
            StopMonitoring();
            hasVerifiedResult = false;
            verifiedLeftStamp = null;
            verifiedRightStamp = null;
            verifiedLeftDisplay = "";
            verifiedRightDisplay = "";
            problemHost.Children.Clear();
            problemHost.Visibility = Visibility.Collapsed;
            reviewFacts.Text = "";
            reviewFacts.Visibility = Visibility.Collapsed;
            reviewBox.Text = "";
            reviewBox.Visibility = Visibility.Collapsed;
            if (IsRunning) {
                ShowNotice("", false);
            } else {
                ShowNotice(BuildIdleNotice(), false);
                statusText.Text = "";
            }
        }

        void ShowProblem(string message) {
            StopMonitoring();
            hasVerifiedResult = false;
            verifiedLeftStamp = null;
            verifiedRightStamp = null;
            problemHost.Children.Clear();
            problemHost.Children.Add(Ui.Row("Problem", message));
            problemHost.Visibility = Visibility.Visible;
            reviewFacts.Text = "";
            reviewFacts.Visibility = Visibility.Collapsed;
            reviewBox.Text = "";
            reviewBox.Visibility = Visibility.Collapsed;
            ShowNotice(BuildProblemGuidance(message), false);
        }

        void ShowVerifiedReview(
            string text,
            string leftDisplay,
            string rightDisplay,
            ParallelReviewFileStamp leftStamp,
            ParallelReviewFileStamp rightStamp) {
            problemHost.Children.Clear();
            problemHost.Visibility = Visibility.Collapsed;
            reviewFacts.Text = Ui.Facts("Compared on this PC", leftDisplay, rightDisplay);
            reviewFacts.Visibility = Visibility.Visible;
            reviewBox.Text = text;
            reviewBox.ScrollToHome();
            reviewBox.Visibility = Visibility.Visible;
            ShowNotice("", false);
            statusText.Text = "";
            hasVerifiedResult = true;
            verifiedLeftStamp = leftStamp;
            verifiedRightStamp = rightStamp;
            verifiedLeftDisplay = leftDisplay;
            verifiedRightDisplay = rightDisplay;
            StartMonitoring(leftPath, rightPath, leftStamp, rightStamp);
        }

        void OnMonitorPairChanged(ParallelReviewPairChange change) {
            if (change == null || closed || host.closing) return;
            try {
                owner.Dispatcher.BeginInvoke(new Action(delegate {
                    ApplyObservedPairChange(change);
                }));
            } catch (Exception) { }
        }

        internal void ApplyObservedPairChange(ParallelReviewPairChange change) {
            if (change == null || !change.HasChange || closed || host.closing) return;
            if (activeMonitorGeneration == 0 || change.Generation != activeMonitorGeneration) return;
            if (!IsRunning && !hasVerifiedResult) return;

            bool wasRunning = IsRunning;
            HandleObservedFileChange(change, wasRunning);
        }

        void HandleObservedFileChange(ParallelReviewPairChange change, bool wasRunning) {
            runEpoch++;
            StopMonitoring();
            hasVerifiedResult = false;
            verifiedLeftStamp = null;
            verifiedRightStamp = null;

            var cts = activeRun;
            activeRun = null;
            if (cts != null) {
                try { cts.Cancel(); } catch (ObjectDisposedException) { }
            }

            problemHost.Children.Clear();
            problemHost.Visibility = Visibility.Collapsed;
            reviewFacts.Text = "";
            reviewFacts.Visibility = Visibility.Collapsed;
            reviewBox.Text = "";
            reviewBox.Visibility = Visibility.Collapsed;

            bool leftChanged = change.LeftChange != ParallelReviewChangeKind.None;
            bool rightChanged = change.RightChange != ParallelReviewChangeKind.None;
            bool anyMissing = change.LeftChange == ParallelReviewChangeKind.Missing ||
                              change.RightChange == ParallelReviewChangeKind.Missing;

            statusText.Text = BuildChangeStatus(leftChanged, rightChanged, anyMissing);
            ShowNotice(BuildChangeGuidance(change, wasRunning), true);
            UpdateActionState();
        }

        void UpdateActionState() {
            bool running = IsRunning;
            bool interactive = !running && !sessionLocked && !closed;
            workflowChoice.IsEnabled = interactive;
            leftPickButton.IsEnabled = interactive;
            rightPickButton.IsEnabled = interactive;
            swapButton.IsEnabled = interactive && (!String.IsNullOrEmpty(leftPath) || !String.IsNullOrEmpty(rightPath));
            if (running) {
                Ui.Role(actionButton, Ui.RoleLive);
                actionButton.Content = "Stop";
                AutomationProperties.SetName(actionButton, "Stop comparison");
                actionButton.IsEnabled = !closed;
            } else {
                Ui.Role(actionButton, Ui.RolePrimary);
                actionButton.Content = "Compare files";
                AutomationProperties.SetName(actionButton, "Compare the two selected files");
                actionButton.IsEnabled = interactive && !String.IsNullOrEmpty(leftPath) && !String.IsNullOrEmpty(rightPath);
            }
        }

        public void TriggerCompare() {
            activeTask = RunComparisonAsync();
        }

        public async Task RunComparisonAsync() {
            if (IsRunning || sessionLocked || closed || host.closing) return;
            ClearStaleOutput();

            string currentWorkflow = workflow;
            string currentLeft = leftPath;
            string currentRight = rightPath;
            string validationError = ParallelReviewRunner.ValidatePair(currentWorkflow, currentLeft, currentRight);
            if (validationError != null) {
                ShowProblem(validationError);
                statusText.Text = "";
                return;
            }

            string leftDisplay = ParallelReviewRunner.DisplayName(currentLeft, currentRight);
            string rightDisplay = ParallelReviewRunner.DisplayName(currentRight, currentLeft);
            ParallelReviewFileStamp startLeftStamp = ParallelReviewFileStamp.Capture(currentLeft);
            ParallelReviewFileStamp startRightStamp = ParallelReviewFileStamp.Capture(currentRight);
            if (!startLeftStamp.Exists || !startRightStamp.Exists) {
                string missingSlot = !startLeftStamp.Exists
                    ? (currentWorkflow == ParallelReviewRunner.WorkflowRevisions ? "Before" : "Ledger")
                    : (currentWorkflow == ParallelReviewRunner.WorkflowRevisions ? "After" : "Summary");
                ShowProblem(missingSlot + ": the selected file is missing. Choose it again.");
                statusText.Text = "";
                return;
            }

            var cts = new CancellationTokenSource();
            activeRun = cts;
            int myEpoch = ++runEpoch;
            verifiedLeftDisplay = leftDisplay;
            verifiedRightDisplay = rightDisplay;
            statusText.Text = "Comparing files on this PC";
            ShowNotice("", false);
            UpdateActionState();
            StartMonitoring(currentLeft, currentRight, startLeftStamp, startRightStamp);

            ParallelReviewResult result = null;
            try {
                var seam = host.parallelReviewExecutor;
                if (seam != null) {
                    result = await seam(currentWorkflow, currentLeft, currentRight, cts.Token);
                } else {
                    result = await ParallelReviewRunner.RunAsync(Root, currentWorkflow, currentLeft, currentRight, cts.Token, ParallelReviewRunner.DefaultTimeoutMs);
                }
            } catch (OperationCanceledException) {
                result = new ParallelReviewResult { Ok = false, Cancelled = true, Error = "Comparison stopped.", ExitCode = -1 };
            } catch (Exception) {
                result = new ParallelReviewResult { Ok = false, Error = "Could not compare these files. Try again.", ExitCode = -1 };
            } finally {
                if (activeRun == cts) activeRun = null;
                cts.Dispose();
                if (!closed && !host.closing) UpdateActionState();
            }

            // Drop late completions if stopped, closed, locked, invalidated by file change, or superseded by new selections.
            if (myEpoch != runEpoch || closed || host.closing) return;

            if (result == null) {
                ShowProblem("The comparison ended without a reply. Try again.");
                statusText.Text = "";
                return;
            }
            if (result.Cancelled) {
                ClearStaleOutput();
                statusText.Text = "Comparison stopped";
                return;
            }
            if (result.Ok && result.Parallel && result.Verified && result.ExitCode == 0 && !String.IsNullOrWhiteSpace(result.Review)) {
                ParallelReviewFileStamp endLeftStamp = ParallelReviewFileStamp.Capture(currentLeft);
                ParallelReviewFileStamp endRightStamp = ParallelReviewFileStamp.Capture(currentRight);
                ParallelReviewPairChange duringChange = ParallelReviewPairMonitor.CompareStamps(
                    startLeftStamp, startRightStamp, endLeftStamp, endRightStamp, activeMonitorGeneration);
                if (duringChange.HasChange) {
                    HandleObservedFileChange(duringChange, true);
                    return;
                }
                ShowVerifiedReview(result.Review, leftDisplay, rightDisplay, endLeftStamp, endRightStamp);
                return;
            }

            string safeError = ParallelReviewRunner.SanitizeSafeError(result.Error);
            ShowProblem(safeError);
            statusText.Text = result.TimedOut ? "Comparison timed out" : "";
        }

        public void StopComparison() {
            CancelInternal("Comparison stopped");
        }

        public void CancelForSessionLock() {
            sessionLocked = true;
            SetDropHighlight(false);
            StopMonitoring();
            if (IsRunning) {
                CancelInternal("Comparison stopped because this PC locked.");
            } else if (!closed && !host.closing) {
                UpdateActionState();
            }
        }

        public void ResumeAfterSessionUnlock() {
            sessionLocked = false;
            if (closed || host.closing) return;
            UpdateActionState();
            if (!windowActive || owner.WindowState == WindowState.Minimized) return;
            if (hasVerifiedResult && verifiedLeftStamp != null && verifiedRightStamp != null &&
                !String.IsNullOrEmpty(leftPath) && !String.IsNullOrEmpty(rightPath)) {
                StartMonitoring(leftPath, rightPath, verifiedLeftStamp, verifiedRightStamp);
                pairMonitor.CheckNow();
            }
        }

        public void CancelForClose() {
            closed = true;
            runEpoch++;
            SetDropHighlight(false);
            StopMonitoring();
            pairMonitor.Dispose();
            hasVerifiedResult = false;
            verifiedLeftStamp = null;
            verifiedRightStamp = null;
            var cts = activeRun;
            activeRun = null;
            if (cts != null) {
                try { cts.Cancel(); } catch (ObjectDisposedException) { }
            }
            leftPath = "";
            rightPath = "";
        }

        void CancelInternal(string statusMessage) {
            runEpoch++;
            var cts = activeRun;
            activeRun = null;
            if (cts != null) {
                try { cts.Cancel(); } catch (ObjectDisposedException) { }
            }
            ClearStaleOutput();
            statusText.Text = statusMessage;
            UpdateActionState();
        }
    }

    async Task<bool> WaitForParallelReviewCondition(Func<bool> predicate, int timeoutMs) {
        int elapsed = 0;
        while (elapsed < timeoutMs) {
            if (predicate()) return true;
            await Task.Delay(25);
            await Settle();
            elapsed += 25;
        }
        return predicate();
    }

    const int CompareWords = 60;   // the visible words in any state of the window; the review itself is not counted

    // Pictures of the window before a start, comparing, and with findings: made-up files, and a
    // comparison that answers when it is told to.
    async Task LookCompareFiles(string folder) {
        await LookBoth("compare", parallelReviewWindow, CompareWords, true, null);
        string left = Path.Combine(folder, "fair plan may.txt"), right = Path.Combine(folder, "fair plan june.txt");
        File.WriteAllText(left, "Hall: 120\nSnacks: 45\nLeader: Sam\nDoors open: 10:00\n");
        File.WriteAllText(right, "Hall: 120\nSnacks: 60\nLeader: Sam\nDoors open: 9:30\n");
        var reply = new TaskCompletionSource<ParallelReviewResult>();
        parallelReviewExecutor = delegate { return reply.Task; };
        parallelReviewPanel.SetFilesForCheck(left, right);
        parallelReviewPanel.TriggerCompare();
        if (!parallelReviewPanel.IsRunning) throw new Exception("The comparison to picture did not start: " + parallelReviewPanel.ProblemText);
        await LookBoth("compare-running", parallelReviewWindow, CompareWords, false, new FrameworkElement[] { parallelReviewPanel.ActionButton });
        // The words are the worker's own form (src/freefall/parallel_review.py).
        reply.SetResult(new ParallelReviewResult {
            Ok = true,
            Parallel = true,
            Verified = true,
            Review = "2 changed sections\n\nBefore \u00B7 line 2\nSnacks: 45\n\nAfter \u00B7 line 2\nSnacks: 60\n\n" +
                "Before \u00B7 line 4\nDoors open: 10:00\n\nAfter \u00B7 line 4\nDoors open: 9:30"
        });
        await parallelReviewPanel.ActiveTask;
        if (!parallelReviewPanel.HasVerifiedResult) throw new Exception("The comparison to picture has no findings");
        await LookBoth("compare-done", parallelReviewWindow, CompareWords, true, null);
    }

    // ---- Self-test (JumpMaster.exe --check)
    async Task Check_ParallelReview() {
        if (!trayItems.Any(item => item.Item1 == "Compare files"))
            throw new Exception("Compare files tray item is missing");

        string tempRoot = Path.GetFullPath(Path.Combine(Path.GetTempPath(), "jm-pr-" + Guid.NewGuid().ToString("N")));
        string dirA = Path.Combine(tempRoot, "v1");
        string dirB = Path.Combine(tempRoot, "v2");
        Directory.CreateDirectory(dirA);
        Directory.CreateDirectory(dirB);
        string beforeFile = Path.Combine(dirA, "notes.txt");
        string afterFile = Path.Combine(dirB, "notes.txt");
        string siblingFile = Path.Combine(dirB, "sibling.txt");
        string renamedAfterFile = Path.Combine(dirB, "notes-moved.txt");
        string replaceTmpFile = Path.Combine(dirB, "notes-next.tmp");
        string ledgerFile = Path.Combine(tempRoot, "ledger.csv");
        string summaryFile = Path.Combine(tempRoot, "summary.csv");
        var utf8 = new UTF8Encoding(false);
        string beforeText = "Budget: 1200\nOwner: Sam\n";
        string afterText = "Budget: 1450\nOwner: Sam\n";
        File.WriteAllText(beforeFile, beforeText, utf8);
        File.WriteAllText(afterFile, afterText, utf8);
        File.WriteAllText(ledgerFile, "item,amount\nrent,1200\n", utf8);
        File.WriteAllText(summaryFile, "total\n1200\n", utf8);

        var savedSeam = parallelReviewExecutor;
        try {
            // 1. Pure contract checks: request JSON, strict parsing, path privacy, error sanitization.
            string reqJson = ParallelReviewRunner.BuildRequestJson("revisions", beforeFile, afterFile);
            if (reqJson.IndexOf('\n') >= 0 || !reqJson.Contains("\"version\":1") || !reqJson.Contains("\"workflow\":\"revisions\""))
                throw new Exception("Comparison request line does not match contract");

            if (ParallelReviewRunner.DisplayName(beforeFile, afterFile) != "v1 / notes.txt" ||
                ParallelReviewRunner.DisplayName(ledgerFile, summaryFile) != "ledger.csv")
                throw new Exception("Path privacy display exposed full path or failed to disambiguate");

            var badMalformed = ParallelReviewRunner.ParseResponse(Encoding.UTF8.GetBytes("not json"), false, 0);
            var badNoParallel = ParallelReviewRunner.ParseResponse(Encoding.UTF8.GetBytes("{\"version\":1,\"ok\":true,\"review\":\"ok\",\"parallel\":false,\"verified\":true}"), false, 0);
            var badNoVerified = ParallelReviewRunner.ParseResponse(Encoding.UTF8.GetBytes("{\"version\":1,\"ok\":true,\"review\":\"ok\",\"parallel\":true,\"verified\":false}"), false, 0);
            var badExit = ParallelReviewRunner.ParseResponse(Encoding.UTF8.GetBytes("{\"version\":1,\"ok\":true,\"review\":\"ok\",\"parallel\":true,\"verified\":true}"), false, 1);
            var badOverflow = ParallelReviewRunner.ParseResponse(null, true, 0);
            var badRawError = ParallelReviewRunner.ParseResponse(Encoding.UTF8.GetBytes("{\"version\":1,\"ok\":false,\"error\":\"Traceback (most recent call last): C:\\\\secret\\\\a.txt\"}"), false, 1);
            if (badMalformed.Ok || badNoParallel.Ok || badNoVerified.Ok || badExit.Ok || badOverflow.Ok || badRawError.Ok)
                throw new Exception("Comparison parser accepted an invalid or unverified reply");
            if (badRawError.Error.Contains("Traceback") || badRawError.Error.Contains("secret"))
                throw new Exception("Comparison error sanitizer leaked raw traceback or path");

            if (ParallelReviewRunner.ValidatePair("revisions", beforeFile, beforeFile) == null ||
                ParallelReviewRunner.ValidatePair("revisions", ledgerFile, summaryFile) == null ||
                ParallelReviewRunner.ValidatePair("revisions", @"\\server\share\a.txt", afterFile) == null)
                throw new Exception("Comparison path validation accepted an unsafe or mismatched pair");

            // Reflection contract check: verify exact method Codex invokes on synthetic data.
            MethodInfo runReal = typeof(ParallelReviewRunner).GetMethod(
                "RunReal",
                BindingFlags.Public | BindingFlags.Static,
                null,
                new[] { typeof(string), typeof(string), typeof(string), typeof(string), typeof(int) },
                null);
            if (runReal == null) throw new Exception("Real runner reflection method is missing");
            var missingRes = (ParallelReviewResult)runReal.Invoke(null, new object[] { Path.Combine(tempRoot, "missing-root"), "revisions", beforeFile, afterFile, 5000 });
            if (missingRes == null || missingRes.Ok || String.IsNullOrEmpty(missingRes.Error))
                throw new Exception("Real runner did not fail safely when runtime is missing");

            // 2. Acceptance #1: compare two saved revisions and show a single clear verified line.
            OpenParallelReview();
            await Settle();
            if (parallelReviewWindow == null || parallelReviewPanel == null)
                throw new Exception("Compare files window did not open");
            parallelReviewPanel.HandleWindowActivated();

            int idleFilled = FindAll<Button>(parallelReviewWindow).Count(b => b.IsVisible && Ui.Filled(b));
            if (idleFilled != 1) throw new Exception("Compare files window has " + idleFilled + " filled buttons, want 1");
            await LookCompareFiles(tempRoot);

            parallelReviewPanel.SetFilesForCheck(beforeFile, afterFile);
            if (parallelReviewPanel.LeftShown.Contains(tempRoot) || parallelReviewPanel.RightShown.Contains(tempRoot))
                throw new Exception("Compare files window leaked full directory path");

            int executorCalls = 0;
            parallelReviewExecutor = delegate(string wf, string l, string r, CancellationToken ct) {
                executorCalls++;
                if (wf != "revisions" || l != beforeFile || r != afterFile)
                    throw new Exception("Unexpected comparison inputs");
                string latestAfter = File.ReadAllText(afterFile, utf8);
                return Task.FromResult(new ParallelReviewResult {
                    Ok = true,
                    Parallel = true,
                    Verified = true,
                    ExitCode = 0,
                    Review = "1 change found\n- Budget: 1200\n+ " + latestAfter.Split('\n')[0]
                });
            };
            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await parallelReviewPanel.ActiveTask;
            await Settle();

            if (!parallelReviewPanel.HasVerifiedResult ||
                !parallelReviewPanel.ReviewText.Contains("Budget: 1450") ||
                !parallelReviewPanel.ReviewFactsText.Contains("Compared on this PC") ||
                !parallelReviewPanel.ReviewFactsText.Contains("v1 / notes.txt") ||
                !parallelReviewPanel.ReviewFactsText.Contains("v2 / notes.txt") ||
                !String.IsNullOrEmpty(parallelReviewPanel.StatusSummary))
                throw new Exception("Verified revision comparison did not render a single clear success line");

            var visibleText = FindAll<TextBlock>(parallelReviewWindow).Where(t => t.IsVisible).Select(t => t.Text ?? "").ToList();
            if (visibleText.Any(t => t.Contains(tempRoot)))
                throw new Exception("Compare files window displayed a raw directory path");
            int verifiedMentions = visibleText.Count(t => t.IndexOf("Compared on this PC", StringComparison.OrdinalIgnoreCase) >= 0);
            if (verifiedMentions != 1)
                throw new Exception("Compare files window showed its success line " + verifiedMentions + " times, want 1");
            if (!parallelReviewPanel.IsObserving || !parallelReviewPanel.IsPollingActive)
                throw new Exception("Active verified comparison did not start exact-path monitoring");

            // 3. Editing an unrelated sibling file in the same folder must never clear the verified result.
            File.WriteAllText(siblingFile, "unrelated change\n", utf8);
            await Task.Delay(150);
            await Settle();
            File.Delete(siblingFile);
            await Task.Delay(100);
            await Settle();
            if (!parallelReviewPanel.HasVerifiedResult || !parallelReviewPanel.ReviewText.Contains("Budget: 1450"))
                throw new Exception("Unrelated sibling file edit cleared the verified result");

            // 4. Actual disposable file edit clears verified result immediately without losing selection or auto-rerunning.
            int callsBeforeEdit = executorCalls;
            await Task.Delay(30);
            File.WriteAllText(afterFile, "Budget: 16250\nOwner: Sam\n", utf8);
            bool editCleared = await WaitForParallelReviewCondition(delegate { return !parallelReviewPanel.HasVerifiedResult; }, 2000);
            if (!editCleared || !String.IsNullOrEmpty(parallelReviewPanel.ReviewText) || !String.IsNullOrEmpty(parallelReviewPanel.ReviewFactsText))
                throw new Exception("Disposable file edit did not clear the stale verified result");
            if (parallelReviewPanel.LeftPathSelected != beforeFile || parallelReviewPanel.RightPathSelected != afterFile ||
                !parallelReviewPanel.CanStart || !parallelReviewPanel.ActionButton.IsEnabled)
                throw new Exception("Disposable file edit lost the selected pair");
            if (!parallelReviewPanel.NoticeText.Contains("Compare files again") ||
                !parallelReviewPanel.NoticeText.Contains("v2 / notes.txt") ||
                parallelReviewPanel.NoticeText.Contains(tempRoot))
                throw new Exception("Disposable file edit did not invite a fresh comparison safely");
            if (parallelReviewPanel.IsObserving || executorCalls != callsBeforeEdit)
                throw new Exception("File edit either kept observing or triggered an automatic comparison");

            // Re-compare manually to confirm updated file compares cleanly.
            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await parallelReviewPanel.ActiveTask;
            await Settle();
            if (!parallelReviewPanel.HasVerifiedResult || !parallelReviewPanel.ReviewText.Contains("Budget: 16250"))
                throw new Exception("Manual re-comparison after edit did not show the updated result");

            // 5. Actual disposable atomic replacement clears verified result immediately without losing selection.
            int callsBeforeReplace = executorCalls;
            await Task.Delay(30);
            File.WriteAllText(replaceTmpFile, "Budget: 18900\nOwner: Sam\n", utf8);
            File.Replace(replaceTmpFile, afterFile, null);
            bool replaceCleared = await WaitForParallelReviewCondition(delegate { return !parallelReviewPanel.HasVerifiedResult; }, 2000);
            if (!replaceCleared || !String.IsNullOrEmpty(parallelReviewPanel.ReviewText) ||
                parallelReviewPanel.LeftPathSelected != beforeFile || parallelReviewPanel.RightPathSelected != afterFile ||
                parallelReviewPanel.IsObserving || executorCalls != callsBeforeReplace)
                throw new Exception("Atomic file replacement did not clear the stale verified result cleanly");

            // 6. Rename and delete clear verified result and keep the selected pair intact.
            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await parallelReviewPanel.ActiveTask;
            await Settle();
            if (!parallelReviewPanel.HasVerifiedResult)
                throw new Exception("Re-comparison before rename check did not succeed");
            File.Move(afterFile, renamedAfterFile);
            bool renameCleared = await WaitForParallelReviewCondition(delegate { return !parallelReviewPanel.HasVerifiedResult; }, 2000);
            if (!renameCleared || !parallelReviewPanel.NoticeText.Contains("moved or deleted") ||
                parallelReviewPanel.LeftPathSelected != beforeFile || parallelReviewPanel.RightPathSelected != afterFile ||
                parallelReviewPanel.IsObserving)
                throw new Exception("Renaming a selected file did not clear verified result and keep the pair");
            File.Move(renamedAfterFile, afterFile);

            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await parallelReviewPanel.ActiveTask;
            await Settle();
            File.Delete(afterFile);
            bool deleteCleared = await WaitForParallelReviewCondition(delegate { return !parallelReviewPanel.HasVerifiedResult; }, 2000);
            if (!deleteCleared || !parallelReviewPanel.NoticeText.Contains("moved or deleted") ||
                parallelReviewPanel.LeftPathSelected != beforeFile || parallelReviewPanel.RightPathSelected != afterFile ||
                parallelReviewPanel.IsObserving)
                throw new Exception("Deleting a selected file did not clear verified result and keep the pair");
            File.WriteAllText(afterFile, afterText, utf8);

            // 7. Edit during an in-flight comparison must never display a stale verified result.
            var savedMainExecutor = parallelReviewExecutor;
            parallelReviewExecutor = async delegate(string wf, string l, string r, CancellationToken ct) {
                await Task.Delay(30, ct);
                File.WriteAllText(afterFile, "Budget: 21000\nOwner: Sam\n", utf8);
                return new ParallelReviewResult {
                    Ok = true,
                    Parallel = true,
                    Verified = true,
                    ExitCode = 0,
                    Review = "stale result from before edit"
                };
            };
            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await parallelReviewPanel.ActiveTask;
            await Settle();
            if (parallelReviewPanel.HasVerifiedResult || !String.IsNullOrEmpty(parallelReviewPanel.ReviewText) ||
                !parallelReviewPanel.NoticeText.Contains("during the comparison") ||
                parallelReviewPanel.LeftPathSelected != beforeFile || parallelReviewPanel.RightPathSelected != afterFile ||
                parallelReviewPanel.IsObserving)
                throw new Exception("File edit during comparison displayed a stale verified result");

            // 8. Inactive window pauses metadata checks; reactivating catches edits immediately.
            parallelReviewExecutor = savedMainExecutor;
            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await parallelReviewPanel.ActiveTask;
            await Settle();
            if (!parallelReviewPanel.HasVerifiedResult || !parallelReviewPanel.IsPollingActive)
                throw new Exception("Comparison before window deactivation check did not succeed");
            parallelReviewPanel.HandleWindowDeactivated();
            await Task.Delay(100);
            int checksWhenInactive = parallelReviewPanel.MonitorCheckCount;
            await Task.Delay(150);
            File.WriteAllText(afterFile, "Budget: 225000\nOwner: Sam\n", utf8);
            await Task.Delay(120);
            if (parallelReviewPanel.MonitorCheckCount != checksWhenInactive || parallelReviewPanel.IsPollingActive)
                throw new Exception("Inactive window continued polling selected files");
            parallelReviewPanel.HandleWindowActivated();
            bool reactivateCleared = await WaitForParallelReviewCondition(delegate { return !parallelReviewPanel.HasVerifiedResult; }, 2000);
            if (!reactivateCleared || parallelReviewPanel.IsObserving)
                throw new Exception("Reactivating window did not clear stale verified result");

            // 9. Stale callback from an older watch generation cannot clear a newer verified result.
            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await parallelReviewPanel.ActiveTask;
            await Settle();
            int staleGeneration = parallelReviewPanel.ActiveMonitorGeneration;
            parallelReviewPanel.SetSingleFile(false, afterFile);
            if (!String.IsNullOrEmpty(parallelReviewPanel.ReviewText) || parallelReviewPanel.IsObserving)
                throw new Exception("New file selection did not clear output and stop observing");
            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await parallelReviewPanel.ActiveTask;
            await Settle();
            if (!parallelReviewPanel.HasVerifiedResult || parallelReviewPanel.ActiveMonitorGeneration == staleGeneration)
                throw new Exception("Second verified run did not advance monitor generation");
            parallelReviewPanel.ApplyObservedPairChange(new ParallelReviewPairChange(staleGeneration, ParallelReviewChangeKind.None, ParallelReviewChangeKind.Modified));
            if (!parallelReviewPanel.HasVerifiedResult || String.IsNullOrEmpty(parallelReviewPanel.ReviewText))
                throw new Exception("Stale monitor callback cleared a newer verified result");

            // 10. Session lock stops observing and rejects drops, swap, and compare while locked.
            HandleParallelReviewSessionSwitch(SessionSwitchReason.SessionLock);
            if (parallelReviewPanel.IsObserving || parallelReviewPanel.CanStart || parallelReviewPanel.CanSwap ||
                parallelReviewPanel.ActionButton.IsEnabled || parallelReviewPanel.SwapButton.IsEnabled)
                throw new Exception("Session lock did not stop observation and disable controls");
            var lockedDrop = parallelReviewPanel.TryApplyDroppedPaths(new[] { beforeFile, afterFile });
            if (lockedDrop.Accepted || lockedDrop.Reason != ParallelReviewIntakeRejectReason.SessionLocked ||
                parallelReviewPanel.SwapFiles() ||
                parallelReviewPanel.EvaluateDragData(new DataObject(DataFormats.FileDrop, new[] { beforeFile, afterFile })) != DragDropEffects.None)
                throw new Exception("Session lock did not reject file drop and swap");
            HandleParallelReviewSessionSwitch(SessionSwitchReason.SessionUnlock);
            if (!parallelReviewPanel.CanStart || !parallelReviewPanel.CanSwap)
                throw new Exception("Resuming after lock did not re-enable controls");

            // 11. Unverified reply or raw error must never claim success or render raw details.
            parallelReviewExecutor = delegate(string wf, string l, string r, CancellationToken ct) {
                return Task.FromResult(new ParallelReviewResult {
                    Ok = true,
                    Parallel = false,
                    Verified = true,
                    ExitCode = 0,
                    Review = "should not display",
                    Error = "Traceback (most recent call last): C:\\secret\\file.txt"
                });
            };
            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await parallelReviewPanel.ActiveTask;
            await Settle();
            if (!parallelReviewPanel.HasProblem || !String.IsNullOrEmpty(parallelReviewPanel.ReviewText) || parallelReviewPanel.IsObserving)
                throw new Exception("Unverified comparison result was shown as success");
            var problemTexts = FindAll<TextBlock>(parallelReviewWindow).Where(t => t.IsVisible).Select(t => t.Text ?? "").ToList();
            if (problemTexts.Any(t => t.Contains("Traceback") || t.Contains("secret") || t.Contains("should not display")))
                throw new Exception("Compare files window rendered raw error or unverified text");

            // 12. Exports amount mismatch keeps both files selected and shows relevant guidance.
            parallelReviewPanel.SelectWorkflow("exports");
            parallelReviewPanel.SetFilesForCheck(ledgerFile, summaryFile);
            if (parallelReviewPanel.LeftShown != "ledger.csv" || parallelReviewPanel.RightShown != "summary.csv")
                throw new Exception("Exports workflow did not update selected file labels");
            parallelReviewExecutor = delegate(string wf, string l, string r, CancellationToken ct) {
                return Task.FromResult(new ParallelReviewResult {
                    Ok = false,
                    Parallel = false,
                    Verified = false,
                    ExitCode = 1,
                    Error = "The amounts by account do not match. Check the ledger and summary."
                });
            };
            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await parallelReviewPanel.ActiveTask;
            await Settle();
            if (!parallelReviewPanel.HasProblem ||
                parallelReviewPanel.LeftPathSelected != ledgerFile ||
                parallelReviewPanel.RightPathSelected != summaryFile ||
                !parallelReviewPanel.CanStart ||
                !parallelReviewPanel.ActionButton.IsEnabled ||
                parallelReviewPanel.NoticeText.Contains("Drop two local") ||
                !parallelReviewPanel.NoticeText.Contains("Both files stay selected") ||
                !parallelReviewPanel.NoticeText.Contains("mismatch") ||
                parallelReviewPanel.IsObserving)
                throw new Exception("Exports amount mismatch did not keep both files selected with relevant guidance");

            // 12b. Pair drop ordering, preserved pickers, stale badge invalidation, keyboard swap, and invalid-pair rejection.
            string draftTwoFile = Path.Combine(tempRoot, "draft_2.txt");
            string draftTenFile = Path.Combine(tempRoot, "draft_10.txt");
            string disallowedFile = Path.Combine(tempRoot, "notes.tmp");
            File.WriteAllText(draftTwoFile, "v2\n", utf8);
            File.WriteAllText(draftTenFile, "v10\n", utf8);
            File.WriteAllText(disallowedFile, "tmp\n", utf8);

            // Deterministic order independent of drag array order (revisions v1/v2, natural numbers, exports ledger/summary).
            var revOrderDrop = ParallelReviewIntake.EvaluateDrop(new[] { afterFile, beforeFile }, false, false);
            if (!revOrderDrop.Accepted || revOrderDrop.Workflow != ParallelReviewRunner.WorkflowRevisions ||
                revOrderDrop.LeftPath != beforeFile || revOrderDrop.RightPath != afterFile)
                throw new Exception("Pair drop did not order revision files into before and after");
            var natOrderDrop = ParallelReviewIntake.EvaluateDrop(new[] { draftTenFile, draftTwoFile }, false, false);
            if (!natOrderDrop.Accepted || natOrderDrop.LeftPath != draftTwoFile || natOrderDrop.RightPath != draftTenFile)
                throw new Exception("Pair drop did not apply natural numeric ordering");
            var expOrderDrop = ParallelReviewIntake.EvaluateDrop(new[] { summaryFile, ledgerFile }, false, false);
            if (!expOrderDrop.Accepted || expOrderDrop.Workflow != ParallelReviewRunner.WorkflowExports ||
                expOrderDrop.LeftPath != ledgerFile || expOrderDrop.RightPath != summaryFile || !expOrderDrop.OrderInferred)
                throw new Exception("Pair drop did not order export files into ledger and summary");

            // Non-file drag data and invalid drops are rejected cleanly on drag-over.
            if (parallelReviewPanel.EvaluateDragData(new DataObject(DataFormats.Text, "plain text")) != DragDropEffects.None ||
                parallelReviewPanel.IsDropHighlightActive)
                throw new Exception("Non-file drag data was accepted on drag-over");
            var validRevData = new DataObject(DataFormats.FileDrop, new[] { afterFile, beforeFile });
            if (parallelReviewPanel.EvaluateDragData(validRevData) != DragDropEffects.Copy ||
                !parallelReviewPanel.IsDropHighlightActive)
                throw new Exception("Valid file pair was not accepted on drag-over");
            parallelReviewPanel.HandleDragLeave();
            if (parallelReviewPanel.IsDropHighlightActive)
                throw new Exception("Drag leave did not clear drop highlight");

            // Dropping a reversed .txt pair switches workflow, sets before/after order, preserves pickers/labels, and does not auto-run.
            int intakeCalls = 0;
            string lastRunWorkflow = "";
            string lastRunLeft = "";
            string lastRunRight = "";
            parallelReviewExecutor = delegate(string wf, string l, string r, CancellationToken ct) {
                intakeCalls++;
                lastRunWorkflow = wf;
                lastRunLeft = l;
                lastRunRight = r;
                return Task.FromResult(new ParallelReviewResult {
                    Ok = true,
                    Parallel = true,
                    Verified = true,
                    ExitCode = 0,
                    Review = "Compared " + ParallelReviewRunner.DisplayName(l, r) + " to " + ParallelReviewRunner.DisplayName(r, l)
                });
            };
            var appliedRev = parallelReviewPanel.HandleDropData(validRevData);
            if (!appliedRev.Accepted || parallelReviewPanel.Workflow != ParallelReviewRunner.WorkflowRevisions ||
                parallelReviewPanel.LeftPathSelected != beforeFile || parallelReviewPanel.RightPathSelected != afterFile ||
                parallelReviewPanel.LeftShown != "v1 / notes.txt" || parallelReviewPanel.RightShown != "v2 / notes.txt" ||
                AutomationProperties.GetName(parallelReviewPanel.LeftPickButton) != "Choose before file" ||
                AutomationProperties.GetName(parallelReviewPanel.RightPickButton) != "Choose after file" ||
                AutomationProperties.GetName(parallelReviewPanel.SwapButton) != "Swap before and after files" ||
                intakeCalls != 0)
                throw new Exception("Valid revision pair drop did not populate ordered slots cleanly without auto-running");

            // Explicit Compare produces a verified badge; dropping a valid exports pair clears the stale badge without auto-running.
            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await parallelReviewPanel.ActiveTask;
            await Settle();
            if (!parallelReviewPanel.HasVerifiedResult || !parallelReviewPanel.ReviewFactsText.Contains("Compared on this PC") || intakeCalls != 1)
                throw new Exception("Explicit comparison after pair drop did not produce a verified badge");

            var appliedExp = parallelReviewPanel.HandleDropData(new DataObject(DataFormats.FileDrop, new[] { summaryFile, ledgerFile }));
            if (!appliedExp.Accepted || parallelReviewPanel.Workflow != ParallelReviewRunner.WorkflowExports ||
                parallelReviewPanel.LeftPathSelected != ledgerFile || parallelReviewPanel.RightPathSelected != summaryFile ||
                AutomationProperties.GetName(parallelReviewPanel.LeftPickButton) != "Choose ledger file" ||
                AutomationProperties.GetName(parallelReviewPanel.RightPickButton) != "Choose summary file" ||
                AutomationProperties.GetName(parallelReviewPanel.SwapButton) != "Swap ledger and summary files" ||
                parallelReviewPanel.HasVerifiedResult || !String.IsNullOrEmpty(parallelReviewPanel.ReviewFactsText) ||
                !String.IsNullOrEmpty(parallelReviewPanel.ReviewText) || parallelReviewPanel.IsObserving || intakeCalls != 1)
                throw new Exception("Valid exports pair drop did not clear stale verified badge and switch workflow without auto-running");

            // Explicit Compare produces verified exports badge; keyboard Swap flips slots, clears stale badge, and runs swapped order on explicit Compare.
            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await parallelReviewPanel.ActiveTask;
            await Settle();
            if (!parallelReviewPanel.HasVerifiedResult || !parallelReviewPanel.ReviewFactsText.Contains("Compared on this PC") || intakeCalls != 2 ||
                lastRunWorkflow != ParallelReviewRunner.WorkflowExports || lastRunLeft != ledgerFile || lastRunRight != summaryFile)
                throw new Exception("Explicit exports comparison did not verify dropped order");

            if (!parallelReviewPanel.SwapButton.IsVisible || !parallelReviewPanel.SwapButton.IsEnabled ||
                !parallelReviewPanel.SwapButton.Focusable || !parallelReviewPanel.SwapButton.IsTabStop)
                throw new Exception("Swap button is not visible and keyboard focusable");
            int swapFilled = FindAll<Button>(parallelReviewWindow).Count(b => b.IsVisible && Ui.Filled(b));
            if (swapFilled != 1)
                throw new Exception("Compare files window changed filled button count to " + swapFilled);

            FocusManager.SetFocusedElement(parallelReviewWindow, parallelReviewPanel.SwapButton);
            parallelReviewPanel.SwapButton.Focus();
            var swapSource = PresentationSource.FromVisual(parallelReviewWindow);
            parallelReviewPanel.SwapButton.RaiseEvent(new KeyEventArgs(Keyboard.PrimaryDevice, swapSource, 0, Key.Enter) {
                RoutedEvent = UIElement.KeyDownEvent
            });
            await Settle();
            if (parallelReviewPanel.LeftPathSelected != summaryFile || parallelReviewPanel.RightPathSelected != ledgerFile ||
                parallelReviewPanel.LeftShown != "summary.csv" || parallelReviewPanel.RightShown != "ledger.csv" ||
                parallelReviewPanel.HasVerifiedResult || !String.IsNullOrEmpty(parallelReviewPanel.ReviewFactsText) ||
                !String.IsNullOrEmpty(parallelReviewPanel.ReviewText) || parallelReviewPanel.IsObserving || intakeCalls != 2)
                throw new Exception("Keyboard swap did not flip slots and clear stale verified badge without auto-running");

            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await parallelReviewPanel.ActiveTask;
            await Settle();
            if (!parallelReviewPanel.HasVerifiedResult || intakeCalls != 3 ||
                lastRunLeft != summaryFile || lastRunRight != ledgerFile)
                throw new Exception("Explicit comparison after keyboard swap did not use swapped file order");

            // Invalid drops clear stale verified badge and prevent accidental wrong-pair runs.
            var invalidDrops = new[] {
                new[] { beforeFile },
                new[] { beforeFile, afterFile, draftTwoFile },
                new[] { dirA, beforeFile },
                new[] { @"\\server\share\a.txt", beforeFile },
                new[] { beforeFile, ledgerFile },
                new[] { beforeFile, disallowedFile },
                new[] { beforeFile, beforeFile }
            };
            for (int i = 0; i < invalidDrops.Length; i++) {
                parallelReviewPanel.HandleDropData(new DataObject(DataFormats.FileDrop, new[] { beforeFile, afterFile }));
                parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                await parallelReviewPanel.ActiveTask;
                await Settle();
                int callsBeforeBad = intakeCalls;

                var badDecision = parallelReviewPanel.TryApplyDroppedPaths(invalidDrops[i]);
                if (badDecision.Accepted || parallelReviewPanel.HasVerifiedResult ||
                    !String.IsNullOrEmpty(parallelReviewPanel.ReviewFactsText) ||
                    !String.IsNullOrEmpty(parallelReviewPanel.ReviewText) ||
                    !parallelReviewPanel.HasProblem ||
                    parallelReviewPanel.ProblemText.Contains(tempRoot) ||
                    !String.IsNullOrEmpty(parallelReviewPanel.LeftPathSelected) ||
                    !String.IsNullOrEmpty(parallelReviewPanel.RightPathSelected) ||
                    parallelReviewPanel.CanStart || parallelReviewPanel.ActionButton.IsEnabled ||
                    parallelReviewPanel.SwapButton.IsEnabled || parallelReviewPanel.IsObserving)
                    throw new Exception("Invalid drop case " + i + " did not clear stale state and block accidental runs");

                await parallelReviewPanel.RunComparisonAsync();
                if (intakeCalls != callsBeforeBad)
                    throw new Exception("Rejected drop case " + i + " allowed an accidental comparison run");
            }

            parallelReviewPanel.SelectWorkflow("revisions");

            // 13. Acceptance #2: cancel a second comparison cleanly, reject drop/swap while busy, and stop observing.
            parallelReviewPanel.SetFilesForCheck(beforeFile, afterFile);
            bool cancelObserved = false;
            var started = new TaskCompletionSource<bool>();
            parallelReviewExecutor = async delegate(string wf, string l, string r, CancellationToken ct) {
                started.TrySetResult(true);
                try { await Task.Delay(30000, ct); }
                catch (OperationCanceledException) { cancelObserved = true; throw; }
                return new ParallelReviewResult { Ok = true, Parallel = true, Verified = true, Review = "late", ExitCode = 0 };
            };
            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await started.Task;
            if (!parallelReviewPanel.IsRunning || (parallelReviewPanel.ActionButton.Tag as string) != Ui.RoleLive ||
                parallelReviewPanel.SwapButton.IsEnabled || parallelReviewPanel.SwapFiles())
                throw new Exception("Running comparison did not switch primary button to Stop and disable swap");
            var busyDrop = parallelReviewPanel.TryApplyDroppedPaths(new[] { ledgerFile, summaryFile });
            if (busyDrop.Accepted || busyDrop.Reason != ParallelReviewIntakeRejectReason.Busy ||
                parallelReviewPanel.EvaluateDragData(new DataObject(DataFormats.FileDrop, new[] { ledgerFile, summaryFile })) != DragDropEffects.None ||
                parallelReviewPanel.LeftPathSelected != beforeFile || parallelReviewPanel.RightPathSelected != afterFile)
                throw new Exception("Busy comparison did not reject dropped pair cleanly without interrupting the run");
            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await parallelReviewPanel.ActiveTask;
            await Settle();

            if (!cancelObserved || parallelReviewPanel.IsRunning || parallelReviewPanel.IsObserving ||
                !String.IsNullOrEmpty(parallelReviewPanel.ReviewText) ||
                !parallelReviewPanel.StatusSummary.Contains("stopped"))
                throw new Exception("Second comparison did not cancel cleanly");

            // 14. Session lock cancels an in-flight comparison and stops observing.
            bool lockCancelObserved = false;
            var startedLock = new TaskCompletionSource<bool>();
            parallelReviewExecutor = async delegate(string wf, string l, string r, CancellationToken ct) {
                startedLock.TrySetResult(true);
                try { await Task.Delay(30000, ct); }
                catch (OperationCanceledException) { lockCancelObserved = true; throw; }
                return new ParallelReviewResult { Ok = true, Parallel = true, Verified = true, Review = "late", ExitCode = 0 };
            };
            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await startedLock.Task;
            HandleParallelReviewSessionSwitch(SessionSwitchReason.SessionLock);
            await parallelReviewPanel.ActiveTask;
            await Settle();
            if (!lockCancelObserved || parallelReviewPanel.IsRunning || parallelReviewPanel.IsObserving ||
                !String.IsNullOrEmpty(parallelReviewPanel.ReviewText))
                throw new Exception("Session lock did not cancel active comparison");
            HandleParallelReviewSessionSwitch(SessionSwitchReason.SessionUnlock);

            // 15. Window close cancels an in-flight comparison, stops observing, and leaves untouched file intact.
            bool closeCancelObserved = false;
            var startedClose = new TaskCompletionSource<bool>();
            parallelReviewExecutor = async delegate(string wf, string l, string r, CancellationToken ct) {
                startedClose.TrySetResult(true);
                try { await Task.Delay(30000, ct); }
                catch (OperationCanceledException) { closeCancelObserved = true; throw; }
                return new ParallelReviewResult { Ok = true, Parallel = true, Verified = true, Review = "late", ExitCode = 0 };
            };
            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await startedClose.Task;
            var closingPanel = parallelReviewPanel;
            var pendingClose = closingPanel.ActiveTask;
            CloseParallelReview();
            await pendingClose;
            if (!closeCancelObserved || parallelReviewWindow != null || closingPanel.IsObserving)
                throw new Exception("Closing window did not cancel active comparison and stop observing");

            if (File.ReadAllText(beforeFile, utf8) != beforeText)
                throw new Exception("Comparison modified an untouched source file");
        } finally {
            parallelReviewExecutor = savedSeam;
            CloseParallelReview();
            try { if (Directory.Exists(tempRoot)) Directory.Delete(tempRoot, true); } catch (Exception) { }
        }
    }
}
