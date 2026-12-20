using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using Microsoft.Win32;

// Native Windows supplier quote review inside Jump Master (shared contract v1).
// Opens from the tray ("Review supplier quotes") or internally from a watched
// report path. Loads a bounded local JSON report only on explicit selection,
// never performs price arithmetic, never auto-approves, verifies freshness
// against the original report before saving, and exports a new decision JSON
// without overwriting existing files.

sealed class QuoteReportSnapshot {
    public string Path;
    public string FileName;
    public string Identity;
    public string Sha256;
}

static class QuoteReportFiles {
    static readonly UTF8Encoding Utf8NoBom = new UTF8Encoding(false, true);

    // Local fixed-drive .json path only: canonical path, no ADS, no UNC,
    // no reparse points anywhere in the folder chain.
    public static void ValidateJsonPath(string path, bool creating) {
        if (String.IsNullOrEmpty(path) || path.Length < 4 || path[1] != ':' || path[2] != '\\' ||
            path.IndexOf(':', 2) >= 0 || !String.Equals(Path.GetFullPath(path), path, StringComparison.Ordinal) ||
            !String.Equals(Path.GetExtension(path), ".json", StringComparison.OrdinalIgnoreCase) ||
            new DriveInfo(Path.GetPathRoot(path)).DriveType != DriveType.Fixed)
            throw new IOException("Choose a local JSON file on a fixed drive.");
        string start = creating ? Path.GetDirectoryName(path) : path;
        if (String.IsNullOrEmpty(start))
            throw new IOException("Choose a local JSON file on a fixed drive.");
        if (creating && !Directory.Exists(start))
            throw new IOException("Choose an existing local folder on a fixed drive.");
        if (!creating && !File.Exists(path))
            throw new IOException("The selected report file was not found.");
        for (string p = start; p != null; p = Path.GetDirectoryName(p)) {
            if ((File.GetAttributes(p) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("Linked files and folders are not allowed.");
        }
        if (!creating) {
            var attr = File.GetAttributes(path);
            if ((attr & (FileAttributes.Offline | FileAttributes.Directory | FileAttributes.System)) != 0)
                throw new IOException("Choose a readable local JSON file.");
        }
    }

    public static QuoteReport LoadReport(string path, out QuoteReportSnapshot snapshot) {
        ValidateJsonPath(path, false);
        string identity;
        byte[] bytes;
        using (var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read)) {
            identity = LocalText.Identity(stream, path);
            if (!stream.CanSeek || stream.Length > QuoteReviewRules.MaxReportBytes)
                throw new FormatException("The selected report file is larger than 8 MB.");
            bytes = LocalText.Bytes(stream, QuoteReviewRules.MaxReportBytes);
        }
        var report = QuoteReviewRules.ParseReportBytes(bytes, Path.GetFileName(path));
        snapshot = new QuoteReportSnapshot {
            Path = path,
            FileName = report.ReportSource,
            Identity = identity,
            Sha256 = report.Fingerprint
        };
        return report;
    }

    public static bool VerifyFresh(QuoteReportSnapshot snapshot) {
        if (snapshot == null || String.IsNullOrEmpty(snapshot.Path)) return false;
        try {
            ValidateJsonPath(snapshot.Path, false);
            using (var stream = new FileStream(snapshot.Path, FileMode.Open, FileAccess.Read, FileShare.Read)) {
                string currentIdentity = LocalText.Identity(stream, snapshot.Path);
                if (!String.Equals(currentIdentity, snapshot.Identity, StringComparison.Ordinal)) return false;
                if (!stream.CanSeek || stream.Length > QuoteReviewRules.MaxReportBytes) return false;
                byte[] currentBytes = LocalText.Bytes(stream, QuoteReviewRules.MaxReportBytes);
                return QuoteReviewRules.IsFreshBytes(snapshot.Sha256, currentBytes);
            }
        } catch (Exception) {
            return false;
        }
    }

    public static void SaveDecisionRecord(string destPath, QuoteReportSnapshot source, string decisionJson) {
        if (source == null || String.IsNullOrEmpty(source.Path))
            throw new InvalidOperationException("Open a report before exporting.");
        if (String.IsNullOrEmpty(destPath))
            throw new IOException("Choose a new JSON file.");
        ValidateJsonPath(destPath, true);
        if (String.Equals(Path.GetFullPath(destPath), Path.GetFullPath(source.Path), StringComparison.OrdinalIgnoreCase))
            throw new IOException("Choose a new file name different from the source report.");
        if (!VerifyFresh(source))
            throw new InvalidOperationException("The original report changed or could not be verified. Reload it and review again. Nothing was saved.");
        byte[] bytes = Utf8NoBom.GetBytes(decisionJson);
        if (bytes.Length == 0 || bytes.Length > QuoteReviewRules.MaxReportBytes)
            throw new IOException("The decision record could not be encoded within the file size limit.");
        // CreateNew guarantees no existing file can be overwritten.
        using (var file = new FileStream(destPath, FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None)) {
            LocalText.Identity(file, destPath);
            file.Write(bytes, 0, bytes.Length);
            file.Flush(true);
            byte[] readBack = LocalText.Bytes(file, QuoteReviewRules.MaxReportBytes);
            if (!readBack.SequenceEqual(bytes))
                throw new IOException("Could not verify the saved decision file.");
        }
    }
}

partial class Desktop {
    Window quoteReviewWindow;
    Func<string, bool> quoteReviewLoadPath;

    void Init_QuoteReview() {
        AddTrayItem("Review supplier quotes", delegate { OpenQuoteReview(); });
        AppClosing += CloseQuoteReview;
    }

    void CloseQuoteReview() {
        if (quoteReviewWindow != null) quoteReviewWindow.Close();
    }

    // Internal entry point for opening the same native review window from a
    // watched local report path without auto-approving or mutating files.
    internal bool OpenQuoteReview(string reportPath = null, Window owner = null) {
        if (closing || sessionLocked) return false;
        if (quoteReviewWindow == null) {
            var page = BuildQuoteReviewWindow(owner);
            quoteReviewWindow = page;
            page.Show();
        } else {
            if (quoteReviewWindow.WindowState == WindowState.Minimized)
                quoteReviewWindow.WindowState = WindowState.Normal;
            if (!testing) quoteReviewWindow.Activate();
        }
        if (!String.IsNullOrEmpty(reportPath)) {
            return quoteReviewLoadPath != null && quoteReviewLoadPath(reportPath);
        }
        return true;
    }

    Window BuildQuoteReviewWindow(Window owner) {
        Window resolvedOwner = owner != null && owner.IsVisible ? owner
            : (Floating && bubble != null && bubble.IsVisible ? bubble
            : (win != null && win.IsVisible ? win : null));
        var page = new Window {
            Title = "Review supplier quotes",
            Width = Math.Min(Theme.DeskWidth, SystemParameters.WorkArea.Width),
            Height = Math.Min(Theme.DeskHeight, SystemParameters.WorkArea.Height),
            MinWidth = Theme.PageWidth,
            MinHeight = Theme.DialogWidth,
            WindowStartupLocation = WindowStartupLocation.CenterScreen,
            UseLayoutRounding = true,
            ShowInTaskbar = !testing,
            ShowActivated = !testing
        };
        if (resolvedOwner != null) page.Owner = resolvedOwner;
        Ui.Paint(page, Window.BackgroundProperty, Token.Ground);
        Ui.Paint(page, Window.ForegroundProperty, Token.Ink);
        page.SetResourceReference(Window.FontFamilyProperty, "FontSans");
        page.FontSize = Theme.SizeBody;
        page.SourceInitialized += delegate { Chrome(page); };

        QuoteReportSnapshot snapshot = null;
        QuoteReviewState state = null;
        string selectedItem = null;
        bool syncingInputs = false;

        var root = new DockPanel { Margin = Theme.WindowPad };
        page.Content = root;

        // ---- Header
        var header = new Border { BorderThickness = Theme.Rule, Padding = Theme.HeaderPad };
        Ui.Paint(header, Border.BorderBrushProperty, Token.Line);
        DockPanel.SetDock(header, Dock.Top);

        var headerStack = new StackPanel();
        var topBar = new DockPanel();
        var actions = new WrapPanel { VerticalAlignment = VerticalAlignment.Center };
        DockPanel.SetDock(actions, Dock.Right);

        Button openButton = null;
        Button reloadButton = null;
        Button exportButton = null;

        var summaryLine = Ui.FactLine("Choose a local quote report JSON file to review. Nothing is ordered, sent or uploaded.");
        summaryLine.Margin = Theme.NoteGap;
        var notice = Ui.Note("");
        notice.Visibility = Visibility.Collapsed;

        // ---- Footer
        var footer = new Border { BorderThickness = Theme.RuleAbove, Padding = Theme.FootPad, Margin = Theme.Above };
        Ui.Paint(footer, Border.BorderBrushProperty, Token.Line);
        DockPanel.SetDock(footer, Dock.Bottom);
        var footerDock = new DockPanel();
        var closeButton = Ui.Plain("Close", "Close supplier quote review", delegate { page.Close(); });
        DockPanel.SetDock(closeButton, Dock.Right);
        footerDock.Children.Add(closeButton);
        var footerNote = Ui.Note("Local review only. Export checks the original report before saving a new decision JSON. Nothing is ordered, sent or uploaded.");
        footerNote.Margin = Theme.NoBorder;
        footerDock.Children.Add(footerNote);
        footer.Child = footerDock;

        // ---- Empty panel (before a report is chosen)
        var emptyPanel = new StackPanel { Margin = Theme.Above };
        emptyPanel.Children.Add(Ui.Text("No report loaded", Theme.BodyStrong, Token.Ink));
        emptyPanel.Children.Add(Ui.Note("Select a local v1 quote report JSON file to inspect reported totals, disputes and source CSV rows. Every item starts undecided."));

        // ---- Main split workspace (left: items + issues, right: selected item comparison)
        var workspace = new Grid { Margin = Theme.Above, Visibility = Visibility.Collapsed };
        workspace.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(Theme.CardWidth) });
        workspace.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(Theme.S4) });
        workspace.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

        var leftDock = new DockPanel();
        var filterChoice = Ui.Choice("Filter items", new[] {
            "All items",
            "Needs review",
            "Disputes and non-lowest",
            "Undecided",
            "Chosen",
            "Deferred"
        });
        filterChoice.SelectedIndex = 0;
        var filterBox = Ui.Field("Show", filterChoice);
        filterBox.Margin = Theme.Below;
        DockPanel.SetDock(filterBox, Dock.Top);
        leftDock.Children.Add(filterBox);

        var leftStack = new StackPanel();
        var itemListPanel = new StackPanel();
        var issuesSection = new StackPanel { Margin = Theme.Above };
        leftStack.Children.Add(itemListPanel);
        leftStack.Children.Add(issuesSection);
        var leftScroll = new ScrollViewer {
            Content = leftStack,
            VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
            HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled
        };
        leftDock.Children.Add(leftScroll);
        Grid.SetColumn(leftDock, 0);
        workspace.Children.Add(leftDock);

        var detailPanel = new StackPanel();
        var rightScroll = new ScrollViewer {
            Content = detailPanel,
            VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
            HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled
        };
        Grid.SetColumn(rightScroll, 2);
        workspace.Children.Add(rightScroll);

        Action<string> setNotice = message => {
            notice.Text = message ?? "";
            notice.Visibility = Show(!String.IsNullOrEmpty(notice.Text));
        };

        Action refreshSummary = null;
        Action renderItems = null;
        Action renderDetail = null;

        refreshSummary = delegate {
            bool hasReport = state != null && snapshot != null;
            Ui.Role(openButton, hasReport ? Ui.RoleSecondary : Ui.RolePrimary);
            reloadButton.Visibility = Show(hasReport);
            exportButton.Visibility = Show(hasReport);
            Ui.Role(exportButton, hasReport ? Ui.RolePrimary : Ui.RoleSecondary);
            emptyPanel.Visibility = Show(!hasReport);
            workspace.Visibility = Show(hasReport);
            if (!hasReport) {
                summaryLine.Text = "Choose a local quote report JSON file to review. Nothing is ordered, sent or uploaded.";
                return;
            }
            int tg, ch, df, un, fl, iss;
            state.SummaryCounts(out tg, out ch, out df, out un, out fl, out iss);
            summaryLine.Text = Ui.Facts(
                snapshot.FileName,
                tg + (tg == 1 ? " item" : " items"),
                ch + " chosen",
                df + " deferred",
                un + " undecided",
                fl + (fl == 1 ? " flag" : " flags"),
                iss + (iss == 1 ? " report issue" : " report issues"));
        };

        Func<QuoteGroup, bool> matchesFilter = group => {
            if (state == null) return false;
            int modeIndex = filterChoice.SelectedIndex;
            var r = state.ReviewFor(group.Item);
            if (modeIndex == 1) return r.Status == QuoteReviewRules.StatusUndecided || QuoteReviewRules.IsDisputeReason(group.Reason) || r.Flags.Count > 0;
            if (modeIndex == 2) return QuoteReviewRules.IsDisputeReason(group.Reason);
            if (modeIndex == 3) return r.Status == QuoteReviewRules.StatusUndecided;
            if (modeIndex == 4) return r.Status == QuoteReviewRules.StatusChosen;
            if (modeIndex == 5) return r.Status == QuoteReviewRules.StatusDeferred;
            return true;
        };

        renderItems = delegate {
            itemListPanel.Children.Clear();
            issuesSection.Children.Clear();
            if (state == null) return;

            var visibleGroups = state.Report.Groups.Where(matchesFilter).ToArray();
            if (visibleGroups.Length == 0) {
                itemListPanel.Children.Add(Ui.Note("No items match this filter."));
            } else {
                if (selectedItem == null || !visibleGroups.Any(g => g.Item == selectedItem))
                    selectedItem = visibleGroups[0].Item;
                foreach (var g in visibleGroups) {
                    var group = g;
                    var review = state.ReviewFor(group.Item);
                    bool isCurrent = group.Item == selectedItem;

                    var rowContent = new StackPanel();
                    string calcFact = QuoteReviewRules.ReasonLabel(group.Reason);
                    if (group.Reason == "lowest" && group.Winner != null) {
                        var winOffer = state.Report.OffersById[group.Winner];
                        calcFact = Ui.Facts("Lowest", winOffer.Supplier, winOffer.Total + " " + winOffer.Currency);
                    }
                    string reviewFact = review.Status == QuoteReviewRules.StatusChosen
                        ? "Chosen · " + state.Report.OffersById[review.ChosenOfferId].Supplier
                        : (review.Status == QuoteReviewRules.StatusDeferred ? "Deferred" : "Undecided");
                    if (review.Flags.Count > 0)
                        reviewFact = Ui.Facts(reviewFact, review.Flags.Count + (review.Flags.Count == 1 ? " flag" : " flags"));

                    rowContent.Children.Add(Ui.Text(group.Item, isCurrent ? Theme.BodyStrong : Theme.Body, Token.Ink));
                    rowContent.Children.Add(Ui.FactLine(calcFact, reviewFact));

                    var btn = Ui.Secondary("", "Inspect " + group.Item, delegate {
                        selectedItem = group.Item;
                        renderItems();
                        renderDetail();
                    });
                    if (!isCurrent) Ui.Role(btn, Ui.RolePlain);
                    btn.Content = rowContent;
                    btn.HorizontalContentAlignment = HorizontalAlignment.Left;
                    btn.HorizontalAlignment = HorizontalAlignment.Stretch;
                    btn.Padding = Theme.SurfacePad;
                    var wrapper = new Border { Child = btn, BorderThickness = Theme.Rule };
                    Ui.Paint(wrapper, Border.BorderBrushProperty, Token.Line);
                    itemListPanel.Children.Add(wrapper);
                }
            }

            if (state.Report.Issues.Length > 0) {
                var heading = Ui.Text("Report issues (" + state.Report.Issues.Length + ")", Theme.BodyStrong, Token.Ink);
                heading.Margin = Theme.Below;
                issuesSection.Children.Add(heading);
                foreach (var issue in state.Report.Issues) {
                    string loc = issue.Row.HasValue ? Ui.Facts(issue.Source, "Row " + issue.Row.Value) : issue.Source;
                    issuesSection.Children.Add(Ui.Row(loc, issue.Message));
                }
            }
        };

        renderDetail = delegate {
            detailPanel.Children.Clear();
            if (state == null) return;
            if (state.Report.Groups.Length == 0) {
                detailPanel.Children.Add(Ui.Text("No item groups in this report", Theme.SayLarge, Token.Ink));
                detailPanel.Children.Add(Ui.Note("Review any report issues listed on the left before exporting a decision record."));
                return;
            }
            var group = state.Report.Groups.FirstOrDefault(g => g.Item == selectedItem);
            if (group == null) {
                detailPanel.Children.Add(Ui.Note("Select an item on the left to review its reported offers."));
                return;
            }
            var review = state.ReviewFor(group.Item);

            detailPanel.Children.Add(Ui.Text(group.Item, Theme.SayLarge, Token.Ink));
            string calcSummary = QuoteReviewRules.ReasonLabel(group.Reason);
            if (group.Reason == "lowest" && group.Winner != null) {
                var wOffer = state.Report.OffersById[group.Winner];
                calcSummary = Ui.Facts("Calculated lowest", "Offer " + wOffer.Id, wOffer.Supplier, wOffer.Total + " " + wOffer.Currency);
            } else {
                calcSummary = Ui.Facts(calcSummary, "No calculated winner");
            }
            var calcLine = Ui.FactLine(calcSummary, group.Ids.Length + (group.Ids.Length == 1 ? " reported offer" : " reported offers"));
            calcLine.Margin = Theme.NoteGap;
            detailPanel.Children.Add(calcLine);

            if (QuoteReviewRules.IsDisputeReason(group.Reason)) {
                string disputeText = group.Reason == "tie"
                    ? "Multiple comparable offers share the lowest reported total. Choose a supplier with a reason or defer."
                    : group.Reason == "mismatch"
                    ? "Offers differ in currency or quantity, so no lowest total is calculated. Compare reported evidence carefully or defer."
                    : group.Reason == "single"
                    ? "Only one offer was reported for this item, so no lowest comparison is calculated."
                    : "Reported offers for this item could not be compared. Check report issues and defer or document your choice.";
                detailPanel.Children.Add(Ui.Note(disputeText));
            }

            // ---- Offers comparison (verbatim reported strings, zero arithmetic)
            var offersHeading = Ui.Text("Reported offers", Theme.BodyStrong, Token.Ink);
            offersHeading.Margin = Theme.SectionGap;
            detailPanel.Children.Add(offersHeading);

            if (group.Ids.Length == 0) {
                detailPanel.Children.Add(Ui.Note("No valid offers were reported for this item."));
            } else {
                foreach (var oid in group.Ids) {
                    var offer = state.Report.OffersById[oid];
                    bool isWinner = group.Reason == "lowest" && group.Winner == offer.Id;
                    bool isSelected = review.Status == QuoteReviewRules.StatusChosen && review.ChosenOfferId == offer.Id;

                    var grid = new Grid();
                    grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                    grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

                    var left = new StackPanel();
                    string titleFacts = Ui.Facts(
                        offer.Supplier,
                        "Offer " + offer.Id,
                        isWinner ? "Calculated lowest" : null,
                        isSelected ? "Selected" : null);
                    left.Children.Add(Ui.Text(titleFacts, Theme.BodyStrong, Token.Ink));
                    left.Children.Add(Ui.FactLine(
                        "Quantity " + offer.Quantity,
                        "Unit " + offer.UnitPrice,
                        "Shipping " + offer.Shipping,
                        "Tax " + offer.Tax));
                    left.Children.Add(Ui.FactLine("Source " + offer.Source, "Row " + offer.Row));
                    Grid.SetColumn(left, 0);
                    grid.Children.Add(left);

                    var right = new StackPanel { HorizontalAlignment = HorizontalAlignment.Right, Margin = Theme.Before };
                    var totalText = Ui.Text(offer.Total + " " + offer.Currency, Theme.Figure, Token.Ink);
                    totalText.HorizontalAlignment = HorizontalAlignment.Right;
                    right.Children.Add(totalText);

                    var chooseBtn = Ui.Secondary(
                        isSelected ? "Selected" : "Choose supplier",
                        "Choose " + offer.Supplier + " offer " + offer.Id,
                        delegate {
                            setNotice("");
                            state.Choose(group.Item, offer.Id, review.Reason);
                            refreshSummary();
                            renderItems();
                            renderDetail();
                        });
                    chooseBtn.Margin = Theme.NoteGap;
                    right.Children.Add(chooseBtn);
                    Grid.SetColumn(right, 1);
                    grid.Children.Add(right);

                    detailPanel.Children.Add(Ui.Card(grid));
                }
            }

            // ---- Reviewer decision controls
            var decisionHeading = Ui.Text("Your decision", Theme.BodyStrong, Token.Ink);
            decisionHeading.Margin = Theme.SectionGap;
            detailPanel.Children.Add(decisionHeading);

            string statusText;
            if (review.Status == QuoteReviewRules.StatusChosen) {
                var chosen = state.Report.OffersById[review.ChosenOfferId];
                string matchNote = state.MatchesCalculatedWinner(group.Item)
                    ? "Matches calculated lowest"
                    : (group.Winner == null ? "Report has no calculated winner" : "Overrides calculated lowest");
                statusText = Ui.Facts("Chosen", chosen.Supplier, chosen.Total + " " + chosen.Currency, chosen.Source + " row " + chosen.Row, matchNote);
            } else if (review.Status == QuoteReviewRules.StatusDeferred) {
                statusText = "Deferred · no supplier selected";
            } else {
                statusText = "Undecided · choose a supplier above or defer with a reason";
            }
            detailPanel.Children.Add(Ui.Note(statusText));

            var decisionActions = new WrapPanel { Margin = Theme.RowGap };
            var deferBtn = Ui.Secondary("Defer item", "Defer " + group.Item, delegate {
                setNotice("");
                state.Defer(group.Item, review.Reason);
                refreshSummary();
                renderItems();
                renderDetail();
            });
            deferBtn.Margin = Theme.After;
            decisionActions.Children.Add(deferBtn);

            var clearBtn = Ui.Plain("Clear choice", "Reset " + group.Item + " to undecided", delegate {
                setNotice("");
                state.Clear(group.Item);
                refreshSummary();
                renderItems();
                renderDetail();
            });
            decisionActions.Children.Add(clearBtn);
            detailPanel.Children.Add(decisionActions);

            var reasonBox = Ui.TextArea("Decision reason", QuoteReviewRules.MaxReasonChars);
            syncingInputs = true;
            reasonBox.Text = review.Status == QuoteReviewRules.StatusUndecided ? "" : (review.Reason ?? "");
            syncingInputs = false;
            reasonBox.IsEnabled = review.Status != QuoteReviewRules.StatusUndecided;
            reasonBox.TextChanged += delegate {
                if (syncingInputs) return;
                state.SetReason(group.Item, reasonBox.Text);
            };
            var reasonNote = Ui.Note(review.Status == QuoteReviewRules.StatusUndecided
                ? "Choose a supplier or defer this item before entering a written reason."
                : "Required before export. Plain text only, up to 500 characters.");
            var reasonField = Ui.Field("Written reason", reasonBox, reasonNote);
            reasonField.Margin = Theme.RowGap;
            detailPanel.Children.Add(reasonField);

            // ---- Discrepancy flags (item-level or offer-level evidence)
            var flagsHeading = Ui.Text("Discrepancy flags", Theme.BodyStrong, Token.Ink);
            flagsHeading.Margin = Theme.SectionGap;
            detailPanel.Children.Add(flagsHeading);

            if (review.Flags.Count == 0) {
                detailPanel.Children.Add(Ui.Note("No discrepancy flags recorded for this item."));
            } else {
                for (int fi = 0; fi < review.Flags.Count; fi++) {
                    int flagIndex = fi;
                    var flag = review.Flags[fi];
                    var fg = new Grid();
                    fg.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                    fg.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
                    var fText = new StackPanel();
                    string scopeLabel = flag.Scope == "offer"
                        ? Ui.Facts("Offer " + flag.OfferId, flag.Source, "Row " + flag.Row.Value)
                        : "Whole item";
                    fText.Children.Add(Ui.Text(scopeLabel, Theme.Small, Token.InkSoft));
                    var noteBlock = Ui.Text(flag.Note, Theme.Body, Token.Ink);
                    noteBlock.TextWrapping = TextWrapping.Wrap;
                    noteBlock.TextTrimming = TextTrimming.None;
                    fText.Children.Add(noteBlock);
                    Grid.SetColumn(fText, 0);
                    fg.Children.Add(fText);

                    var removeBtn = Ui.Plain("Remove", "Remove discrepancy flag", delegate {
                        state.RemoveFlag(group.Item, flagIndex);
                        refreshSummary();
                        renderItems();
                        renderDetail();
                    });
                    removeBtn.Margin = Theme.Before;
                    Grid.SetColumn(removeBtn, 1);
                    fg.Children.Add(removeBtn);
                    detailPanel.Children.Add(Ui.Card(fg));
                }
            }

            var flagScopeItems = new List<string> { "Whole item" };
            var flagOfferIds = new List<string> { null };
            foreach (var oid in group.Ids) {
                var o = state.Report.OffersById[oid];
                flagScopeItems.Add(Ui.Facts("Offer " + o.Id, o.Supplier, o.Source + " row " + o.Row));
                flagOfferIds.Add(o.Id);
            }
            var flagScope = Ui.Choice("Flag target", flagScopeItems);
            flagScope.SelectedIndex = 0;
            var flagNoteBox = Ui.TextField("Discrepancy flag note", QuoteReviewRules.MaxNoteChars);
            var addFlagBtn = Ui.Secondary("Add flag", "Add discrepancy flag for " + group.Item, delegate {
                int idx = flagScope.SelectedIndex;
                string scope = idx <= 0 ? "item" : "offer";
                string targetOffer = idx <= 0 ? null : flagOfferIds[idx];
                string err = state.AddFlag(group.Item, scope, targetOffer, flagNoteBox.Text);
                if (err != null) {
                    setNotice(err);
                    return;
                }
                setNotice("");
                refreshSummary();
                renderItems();
                renderDetail();
            });
            addFlagBtn.Margin = Theme.RowGap;
            var flagScopeField = Ui.Field("Flag target", flagScope);
            flagScopeField.Margin = Theme.RowGap;
            var flagNoteField = Ui.Field("Flag note", flagNoteBox);
            flagNoteField.Margin = Theme.RowGap;
            detailPanel.Children.Add(flagScopeField);
            detailPanel.Children.Add(flagNoteField);
            detailPanel.Children.Add(addFlagBtn);
        };

        Func<string, bool> loadFromPath = path => {
            try {
                QuoteReportSnapshot loadedSnapshot;
                var loadedReport = QuoteReportFiles.LoadReport(path, out loadedSnapshot);
                // Always start clean on load or reload: never carry prior approvals forward.
                snapshot = loadedSnapshot;
                state = new QuoteReviewState(loadedReport);
                selectedItem = loadedReport.Groups.Length > 0 ? loadedReport.Groups[0].Item : null;
                filterChoice.SelectedIndex = 0;
                setNotice("Loaded " + loadedSnapshot.FileName + ". Review each item and export a new decision JSON when ready.");
                refreshSummary();
                renderItems();
                renderDetail();
                return true;
            } catch (FormatException problem) {
                setNotice(problem.Message);
                return false;
            } catch (IOException problem) {
                string msg = problem.Message ?? "";
                setNotice(msg.IndexOf('\\') >= 0 || msg.IndexOf(':') >= 0 || String.IsNullOrWhiteSpace(msg)
                    ? "Could not read that local report JSON file."
                    : msg);
                return false;
            } catch (UnauthorizedAccessException) {
                setNotice("Jump Master could not read that report file. Check file permissions.");
                return false;
            } catch (Exception) {
                setNotice("Could not load the selected report JSON.");
                return false;
            }
        };
        quoteReviewLoadPath = loadFromPath;

        openButton = Ui.Primary("Open report JSON", "Choose a local quote report JSON file", delegate {
            var picker = new OpenFileDialog {
                Title = "Choose a quote report JSON file",
                Filter = "Quote report JSON (*.json)|*.json",
                CheckFileExists = true,
                DereferenceLinks = false
            };
            if (picker.ShowDialog(page) == true) loadFromPath(picker.FileName);
        });
        openButton.Margin = Theme.After;

        reloadButton = Ui.Secondary("Reload report", "Reload the current quote report and clear choices", delegate {
            if (snapshot == null) return;
            loadFromPath(snapshot.Path);
        });
        reloadButton.Margin = Theme.After;
        reloadButton.Visibility = Visibility.Collapsed;

        exportButton = Ui.Secondary("Export decision JSON", "Save a new quote decision JSON file", delegate {
            if (state == null || snapshot == null) return;
            string validationError = state.ValidateForExport(SensitiveText);
            if (validationError != null) {
                setNotice(validationError);
                return;
            }
            if (!QuoteReportFiles.VerifyFresh(snapshot)) {
                setNotice("The original report changed or could not be verified. Reload it and review again. Nothing was saved.");
                return;
            }
            var save = new SaveFileDialog {
                Title = "Save a new decision JSON file",
                Filter = "Quote decision JSON (*.json)|*.json",
                DefaultExt = ".json",
                AddExtension = true,
                FileName = QuoteReviewRules.SuggestExportFileName(snapshot.FileName),
                OverwritePrompt = false
            };
            try {
                string dir = Path.GetDirectoryName(snapshot.Path);
                if (!String.IsNullOrEmpty(dir) && Directory.Exists(dir)) save.InitialDirectory = dir;
            } catch (Exception) { }
            if (save.ShowDialog(page) != true) return;
            try {
                string exportedJson = state.ExportDecisionJson(DateTime.UtcNow, SensitiveText);
                QuoteReportFiles.SaveDecisionRecord(save.FileName, snapshot, exportedJson);
                setNotice("Saved " + Path.GetFileName(save.FileName) + ". Nothing was ordered, sent or uploaded.");
            } catch (InvalidOperationException problem) {
                setNotice(problem.Message);
            } catch (IOException problem) {
                string msg = problem.Message ?? "";
                setNotice(msg.IndexOf('\\') >= 0 || msg.IndexOf(':') >= 0 || String.IsNullOrWhiteSpace(msg)
                    ? "Choose a new local JSON file. Existing files are never overwritten."
                    : msg);
            } catch (Exception) {
                setNotice("Could not save the decision JSON. Choose a new local file on a fixed drive.");
            }
        });
        exportButton.Visibility = Visibility.Collapsed;

        actions.Children.Add(openButton);
        actions.Children.Add(reloadButton);
        actions.Children.Add(exportButton);

        topBar.Children.Add(actions);
        topBar.Children.Add(Ui.Text("Review supplier quotes", Theme.SayLarge, Token.Ink));
        headerStack.Children.Add(topBar);
        headerStack.Children.Add(summaryLine);
        headerStack.Children.Add(notice);
        header.Child = headerStack;

        filterChoice.SelectionChanged += delegate {
            if (state == null) return;
            renderItems();
            renderDetail();
        };

        root.Children.Add(header);
        root.Children.Add(footer);
        root.Children.Add(emptyPanel);
        root.Children.Add(workspace);

        page.PreviewKeyDown += (s, e) => {
            if (e.Key == Key.Escape) {
                e.Handled = true;
                page.Close();
            }
        };
        page.Closed += delegate {
            if (quoteReviewWindow == page) {
                quoteReviewWindow = null;
                quoteReviewLoadPath = null;
            }
        };

        refreshSummary();
        return page;
    }

    async Task Check_QuoteReview() {
        // 1. Verify tray registration.
        if (!trayItems.Any(t => t.Item1 == "Review supplier quotes"))
            throw new Exception("Quote review tray item missing.");

        // 2. Run pure portable contract, tie, stale-bytes, privacy and invalid-input checks.
        QuoteReviewRules.RunSelfTests(SensitiveText);

        // 2b. Verify path guard rejects UNC paths, ADS and non-JSON extensions.
        foreach (string badPath in new[] { @"\\server\share\report.json", @"C:\temp\report.txt", @"C:\temp\report.json:ads" }) {
            bool rejected = false;
            try {
                QuoteReportFiles.ValidateJsonPath(badPath, true);
            } catch (IOException) {
                rejected = true;
            }
            if (!rejected) throw new Exception("Path guard accepted an unsafe path.");
        }

        // 3. Exercise real local file loading, freshness verification, no-overwrite and stale blocking.
        var root = Directory.CreateDirectory(Path.Combine(Path.GetTempPath(), "JumpQuote-" + Guid.NewGuid().ToString("N")));
        string reportPath = Path.Combine(root.FullName, "synthetic_quotes_report.json");
        string decisionPath = Path.Combine(root.FullName, "synthetic_quotes_report_decisions.json");
        string staleDestPath = Path.Combine(root.FullName, "synthetic_quotes_report_stale.json");
        try {
            string reportJson = QuoteReviewRules.BuildSyntheticExampleReportJson();
            File.WriteAllText(reportPath, reportJson, new UTF8Encoding(false, true));

            QuoteReportSnapshot snapshot;
            var loaded = QuoteReportFiles.LoadReport(reportPath, out snapshot);
            var state = new QuoteReviewState(loaded);
            state.Choose("Keyboard", "2:2", "Lower landed total with shipping included.");
            state.AddFlag("Keyboard", "offer", "1:2", "Shipping raises supplier A total to 35.00.");
            state.Choose("Mouse", "2:3", "Same total as supplier A; bundled with supplier B.");
            string decisionJson = state.ExportDecisionJson(new DateTime(2026, 12, 20, 10, 30, 0, DateTimeKind.Utc), SensitiveText);

            QuoteReportFiles.SaveDecisionRecord(decisionPath, snapshot, decisionJson);
            if (!File.Exists(decisionPath))
                throw new Exception("Decision JSON was not written.");

            // No overwrite: saving again to the existing file must fail.
            bool overwriteBlocked = false;
            try {
                QuoteReportFiles.SaveDecisionRecord(decisionPath, snapshot, decisionJson);
            } catch (IOException) {
                overwriteBlocked = true;
            }
            if (!overwriteBlocked)
                throw new Exception("Existing decision file was overwritten.");

            // Cannot overwrite the source report file.
            bool sourceProtected = false;
            try {
                QuoteReportFiles.SaveDecisionRecord(reportPath, snapshot, decisionJson);
            } catch (IOException) {
                sourceProtected = true;
            }
            if (!sourceProtected)
                throw new Exception("Source report path was accepted as export destination.");

            // Open the native WPF window via the internal entry point and check one filled button.
            if (!OpenQuoteReview(reportPath))
                throw new Exception("Internal quote review entry point failed to load synthetic report.");
            await Settle();
            int filledCount = FindAll<Button>(quoteReviewWindow).Count(b => b.IsVisible && Ui.Filled(b));
            if (filledCount != 1)
                throw new Exception("Quote review window had " + filledCount + " filled buttons, want 1.");
            CloseQuoteReview();

            // Stale report check: editing the source file on disk must block saving.
            File.WriteAllText(reportPath, reportJson.Replace("\"29.00\"", "\"31.00\""), new UTF8Encoding(false, true));
            bool staleBlocked = false;
            try {
                QuoteReportFiles.SaveDecisionRecord(staleDestPath, snapshot, decisionJson);
            } catch (InvalidOperationException) {
                staleBlocked = true;
            }
            if (!staleBlocked || File.Exists(staleDestPath))
                throw new Exception("Stale report save was not blocked.");
        } finally {
            CloseQuoteReview();
            if (File.Exists(decisionPath)) File.Delete(decisionPath);
            if (File.Exists(staleDestPath)) File.Delete(staleDestPath);
            if (File.Exists(reportPath)) File.Delete(reportPath);
            if (Directory.Exists(root.FullName)) root.Delete();
        }
    }
}
