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
        if (reason != SessionSwitchReason.SessionLock &&
            reason != SessionSwitchReason.RemoteDisconnect &&
            reason != SessionSwitchReason.ConsoleDisconnect &&
            reason != SessionSwitchReason.SessionLogoff) return;
        if (parallelReviewPanel != null) parallelReviewPanel.CancelForSessionLock();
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
        view.SourceInitialized += delegate { Chrome(view); };

        var panel = new ParallelReviewPanel(this, view);
        view.Content = panel;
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
    }

    sealed class ParallelReviewPanel : Grid {
        readonly Desktop host;
        readonly Window owner;
        readonly ComboBox workflowChoice;
        readonly TextBlock leftSlotLabel, rightSlotLabel;
        readonly TextBlock leftFileText, rightFileText;
        readonly Button leftPickButton, rightPickButton;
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

        public bool IsRunning { get { return activeRun != null; } }
        public bool CanStart { get { return !IsRunning && !String.IsNullOrEmpty(leftPath) && !String.IsNullOrEmpty(rightPath); } }
        public Task ActiveTask { get { return activeTask ?? Task.FromResult(0); } }
        public string Workflow { get { return workflow; } }
        public string StatusSummary { get { return statusText.Text ?? ""; } }
        public string ReviewText { get { return reviewBox.Visibility == Visibility.Visible ? (reviewBox.Text ?? "") : ""; } }
        public string ReviewFactsText { get { return reviewFacts.Visibility == Visibility.Visible ? (reviewFacts.Text ?? "") : ""; } }
        public string LeftShown { get { return leftFileText.Text ?? ""; } }
        public string RightShown { get { return rightFileText.Text ?? ""; } }
        public Button ActionButton { get { return actionButton; } }
        public bool HasProblem { get { return problemHost.Visibility == Visibility.Visible; } }

        public ParallelReviewPanel(Desktop parent, Window window) {
            host = parent;
            owner = window;
            Margin = Theme.WindowPad;

            AddRow(Ui.Text("Compare files", Theme.SayLarge, Token.Ink), Theme.NoBorder, GridLength.Auto);
            AddRow(Ui.FactLine("Reads only the two files you pick on this PC", "Nothing is changed or sent"), Theme.NoteGap, GridLength.Auto);

            workflowChoice = Ui.Choice("What to compare", new[] {
                "Revisions (before and after .txt)",
                "Exports (ledger and summary .csv)"
            });
            workflowChoice.SelectedIndex = 0;
            workflowChoice.SelectionChanged += delegate {
                string next = workflowChoice.SelectedIndex == 1
                    ? ParallelReviewRunner.WorkflowExports
                    : ParallelReviewRunner.WorkflowRevisions;
                SelectWorkflow(next);
            };
            AddRow(Ui.Field("What to compare", workflowChoice), Theme.Above, GridLength.Auto);

            leftSlotLabel = Ui.Text("Before", Theme.BodyStrong, Token.Ink);
            leftFileText = Ui.Text("No file chosen", Theme.Body, Token.InkSoft);
            leftPickButton = Ui.Secondary("Choose file", "Choose before file", delegate { PickFile(true); });
            AddRow(BuildFileRow(leftSlotLabel, leftFileText, leftPickButton), Theme.Above, GridLength.Auto);

            rightSlotLabel = Ui.Text("After", Theme.BodyStrong, Token.Ink);
            rightFileText = Ui.Text("No file chosen", Theme.Body, Token.InkSoft);
            rightPickButton = Ui.Secondary("Choose file", "Choose after file", delegate { PickFile(false); });
            AddRow(BuildFileRow(rightSlotLabel, rightFileText, rightPickButton), Theme.NoBorder, GridLength.Auto);

            actionButton = Ui.Primary("Compare files", "Compare the two selected files", delegate {
                if (IsRunning) StopComparison();
                else TriggerCompare();
            });
            statusText = Ui.FactLine("");
            statusText.Margin = Theme.Before;
            statusText.VerticalAlignment = VerticalAlignment.Center;
            var actionBar = new DockPanel();
            DockPanel.SetDock(actionButton, Dock.Left);
            actionBar.Children.Add(actionButton);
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

            emptyNote = Ui.Note("Select two local files to review the changes.");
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

        public void SelectWorkflow(string nextWorkflow) {
            if (!ParallelReviewRunner.IsValidWorkflow(nextWorkflow)) return;
            if (IsRunning) StopComparison();
            if (workflow == nextWorkflow) return;
            workflow = nextWorkflow;
            int idx = workflow == ParallelReviewRunner.WorkflowExports ? 1 : 0;
            if (workflowChoice.SelectedIndex != idx) workflowChoice.SelectedIndex = idx;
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
            if (IsRunning) return;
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
            AutomationProperties.SetName(leftPickButton, revisions ? "Choose before file" : "Choose ledger file");
            AutomationProperties.SetName(rightPickButton, revisions ? "Choose after file" : "Choose summary file");

            string leftDisplay = ParallelReviewRunner.DisplayName(leftPath, rightPath);
            string rightDisplay = ParallelReviewRunner.DisplayName(rightPath, leftPath);
            leftFileText.Text = String.IsNullOrEmpty(leftDisplay) ? "No file chosen" : leftDisplay;
            rightFileText.Text = String.IsNullOrEmpty(rightDisplay) ? "No file chosen" : rightDisplay;
            Ui.Paint(leftFileText, TextBlock.ForegroundProperty, String.IsNullOrEmpty(leftDisplay) ? Token.InkSoft : Token.Ink);
            Ui.Paint(rightFileText, TextBlock.ForegroundProperty, String.IsNullOrEmpty(rightDisplay) ? Token.InkSoft : Token.Ink);
        }

        void ClearStaleOutput() {
            problemHost.Children.Clear();
            problemHost.Visibility = Visibility.Collapsed;
            reviewFacts.Text = "";
            reviewFacts.Visibility = Visibility.Collapsed;
            reviewBox.Text = "";
            reviewBox.Visibility = Visibility.Collapsed;
            emptyNote.Visibility = Visibility.Visible;
            if (!IsRunning) statusText.Text = "";
        }

        void ShowProblem(string message) {
            problemHost.Children.Clear();
            problemHost.Children.Add(Ui.Row("Problem", message));
            problemHost.Visibility = Visibility.Visible;
            reviewFacts.Text = "";
            reviewFacts.Visibility = Visibility.Collapsed;
            reviewBox.Text = "";
            reviewBox.Visibility = Visibility.Collapsed;
            emptyNote.Visibility = Visibility.Visible;
        }

        void ShowVerifiedReview(string text, string leftDisplay, string rightDisplay) {
            problemHost.Children.Clear();
            problemHost.Visibility = Visibility.Collapsed;
            reviewFacts.Text = Ui.Facts("Verified", "Parallel", leftDisplay, rightDisplay);
            reviewFacts.Visibility = Visibility.Visible;
            reviewBox.Text = text;
            reviewBox.ScrollToHome();
            reviewBox.Visibility = Visibility.Visible;
            emptyNote.Visibility = Visibility.Collapsed;
            statusText.Text = Ui.Facts("Parallel", "Verified");
        }

        void UpdateActionState() {
            bool running = IsRunning;
            workflowChoice.IsEnabled = !running;
            leftPickButton.IsEnabled = !running;
            rightPickButton.IsEnabled = !running;
            if (running) {
                Ui.Role(actionButton, Ui.RoleLive);
                actionButton.Content = "Stop";
                AutomationProperties.SetName(actionButton, "Stop comparison");
                actionButton.IsEnabled = true;
            } else {
                Ui.Role(actionButton, Ui.RolePrimary);
                actionButton.Content = "Compare files";
                AutomationProperties.SetName(actionButton, "Compare the two selected files");
                actionButton.IsEnabled = !String.IsNullOrEmpty(leftPath) && !String.IsNullOrEmpty(rightPath);
            }
        }

        public void TriggerCompare() {
            activeTask = RunComparisonAsync();
        }

        public async Task RunComparisonAsync() {
            if (IsRunning) return;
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

            var cts = new CancellationTokenSource();
            activeRun = cts;
            int myEpoch = ++runEpoch;
            statusText.Text = "Comparing files on this PC";
            UpdateActionState();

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
                UpdateActionState();
            }

            // Drop late completions if stopped, closed, locked, or superseded by new selections.
            if (myEpoch != runEpoch || host.closing) return;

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
                ShowVerifiedReview(result.Review, leftDisplay, rightDisplay);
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
            if (!IsRunning) return;
            CancelInternal("Comparison stopped because this PC locked.");
        }

        public void CancelForClose() {
            runEpoch++;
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
        string ledgerFile = Path.Combine(tempRoot, "ledger.csv");
        string summaryFile = Path.Combine(tempRoot, "summary.csv");
        string beforeText = "Budget: 1200\nOwner: Sam\n";
        string afterText = "Budget: 1450\nOwner: Sam\n";
        File.WriteAllText(beforeFile, beforeText, new UTF8Encoding(false));
        File.WriteAllText(afterFile, afterText, new UTF8Encoding(false));
        File.WriteAllText(ledgerFile, "item,amount\nrent,1200\n", new UTF8Encoding(false));
        File.WriteAllText(summaryFile, "total\n1200\n", new UTF8Encoding(false));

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

            // 2. Acceptance #1: compare two saved revisions with one change and show it verified.
            OpenParallelReview();
            await Settle();
            if (parallelReviewWindow == null || parallelReviewPanel == null)
                throw new Exception("Compare files window did not open");

            int idleFilled = FindAll<Button>(parallelReviewWindow).Count(b => b.IsVisible && Ui.Filled(b));
            if (idleFilled != 1) throw new Exception("Compare files window has " + idleFilled + " filled buttons, want 1");

            parallelReviewPanel.SetFilesForCheck(beforeFile, afterFile);
            if (parallelReviewPanel.LeftShown.Contains(tempRoot) || parallelReviewPanel.RightShown.Contains(tempRoot))
                throw new Exception("Compare files window leaked full directory path");

            parallelReviewExecutor = delegate(string wf, string l, string r, CancellationToken ct) {
                if (wf != "revisions" || l != beforeFile || r != afterFile)
                    throw new Exception("Unexpected comparison inputs");
                return Task.FromResult(new ParallelReviewResult {
                    Ok = true,
                    Parallel = true,
                    Verified = true,
                    ExitCode = 0,
                    Review = "1 change found\n- Budget: 1200\n+ Budget: 1450"
                });
            };
            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await parallelReviewPanel.ActiveTask;
            await Settle();

            if (!parallelReviewPanel.ReviewText.Contains("Budget: 1450") ||
                !parallelReviewPanel.ReviewFactsText.Contains("Verified") ||
                !parallelReviewPanel.ReviewFactsText.Contains("Parallel"))
                throw new Exception("Verified revision comparison did not render expected change");

            var visibleText = FindAll<TextBlock>(parallelReviewWindow).Where(t => t.IsVisible).Select(t => t.Text ?? "").ToList();
            if (visibleText.Any(t => t.Contains(tempRoot)))
                throw new Exception("Compare files window displayed a raw directory path");

            // 3. Stale results clear immediately on new selection or workflow change.
            parallelReviewPanel.SetSingleFile(false, afterFile);
            if (!String.IsNullOrEmpty(parallelReviewPanel.ReviewText) || !String.IsNullOrEmpty(parallelReviewPanel.ReviewFactsText))
                throw new Exception("Stale comparison result survived a new file selection");

            // Unverified reply or raw error must never claim success or render raw details.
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
            if (!parallelReviewPanel.HasProblem || !String.IsNullOrEmpty(parallelReviewPanel.ReviewText))
                throw new Exception("Unverified comparison result was shown as success");
            var problemTexts = FindAll<TextBlock>(parallelReviewWindow).Where(t => t.IsVisible).Select(t => t.Text ?? "").ToList();
            if (problemTexts.Any(t => t.Contains("Traceback") || t.Contains("secret") || t.Contains("should not display")))
                throw new Exception("Compare files window rendered raw error or unverified text");

            parallelReviewPanel.SelectWorkflow("exports");
            parallelReviewPanel.SetFilesForCheck(ledgerFile, summaryFile);
            if (parallelReviewPanel.LeftShown != "ledger.csv" || parallelReviewPanel.RightShown != "summary.csv")
                throw new Exception("Exports workflow did not update selected file labels");
            parallelReviewPanel.SelectWorkflow("revisions");

            // 4. Acceptance #2: cancel a second comparison cleanly.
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
            if (!parallelReviewPanel.IsRunning || (parallelReviewPanel.ActionButton.Tag as string) != Ui.RoleLive)
                throw new Exception("Running comparison did not switch primary button to Stop");
            parallelReviewPanel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await parallelReviewPanel.ActiveTask;
            await Settle();

            if (!cancelObserved || parallelReviewPanel.IsRunning || !String.IsNullOrEmpty(parallelReviewPanel.ReviewText) ||
                !parallelReviewPanel.StatusSummary.Contains("stopped"))
                throw new Exception("Second comparison did not cancel cleanly");

            // 5. Session lock cancels an in-flight comparison.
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
            if (!lockCancelObserved || parallelReviewPanel.IsRunning || !String.IsNullOrEmpty(parallelReviewPanel.ReviewText))
                throw new Exception("Session lock did not cancel active comparison");

            // 6. Window close cancels an in-flight comparison and leaves source files untouched.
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
            var pendingClose = parallelReviewPanel.ActiveTask;
            CloseParallelReview();
            await pendingClose;
            if (!closeCancelObserved || parallelReviewWindow != null)
                throw new Exception("Closing window did not cancel active comparison");

            if (File.ReadAllText(beforeFile, new UTF8Encoding(false)) != beforeText ||
                File.ReadAllText(afterFile, new UTF8Encoding(false)) != afterText)
                throw new Exception("Comparison modified source files");
        } finally {
            parallelReviewExecutor = savedSeam;
            CloseParallelReview();
            try { if (Directory.Exists(tempRoot)) Directory.Delete(tempRoot, true); } catch (Exception) { }
        }
    }
}
