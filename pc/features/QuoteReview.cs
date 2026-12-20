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
// Opens from the tray ("Review supplier quotes") or internally from a local
// report path. Loads a bounded local JSON report only on explicit selection,
// never performs price arithmetic, never auto-approves, verifies freshness
// against the original report before saving, offers an explicit Compare and
// reload revision workflow when stale, and exports a new decision JSON carrying
// report_sha256 without overwriting existing files.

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
        if (!QuoteReviewRules.IsValidSha256Hex(source.Sha256))
            throw new InvalidOperationException("The loaded report SHA-256 hash is missing or invalid.");
        if (String.IsNullOrEmpty(destPath))
            throw new IOException("Choose a new JSON file.");
        ValidateJsonPath(destPath, true);
        if (String.Equals(Path.GetFullPath(destPath), Path.GetFullPath(source.Path), StringComparison.OrdinalIgnoreCase))
            throw new IOException("Choose a new file name different from the source report.");
        if (!VerifyFresh(source))
            throw new QuoteReportStaleException("The report file changed on disk since it was loaded. Export is blocked. Choose compare and reload to inspect changes. Nothing was saved.");
        var parsedDecision = QuoteJsonParser.Parse(decisionJson, QuoteReviewRules.MaxJsonDepth) as Dictionary<string, object>;
        object exportedHashObj;
        if (parsedDecision == null || !parsedDecision.TryGetValue("report_sha256", out exportedHashObj) ||
            !String.Equals(exportedHashObj as string, source.Sha256, StringComparison.Ordinal))
            throw new InvalidOperationException("The exported decision hash did not match the loaded report snapshot.");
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

sealed class QuoteReportStaleException : InvalidOperationException {
    public QuoteReportStaleException(string message) : base(message) { }
}

sealed class PendingQuoteRevision {
    public QuoteReportSnapshot Snapshot;
    public QuoteRevisionComparison Comparison;
}

partial class Desktop {
    Window quoteReviewWindow;
    Func<string, bool> quoteReviewLoadPath;
    Func<string, bool> quoteReviewExportPath;
    Func<QuoteReviewState> quoteReviewGetState;
    Func<QuoteReportSnapshot> quoteReviewGetSnapshot;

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
        PendingQuoteRevision pendingRevision = null;
        bool staleDetected = false;
        CheckBox preserveUntouchedBox = null;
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
        Button compareReloadButton = null;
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

        // ---- Revision comparison panel (shown explicitly during compare and reload)
        var revisionPanel = new StackPanel();
        var revisionScroll = new ScrollViewer {
            Content = revisionPanel,
            Margin = Theme.Above,
            Visibility = Visibility.Collapsed,
            VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
            HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled
        };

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
        Action renderRevision = null;

        refreshSummary = delegate {
            bool hasReport = state != null && snapshot != null;
            bool comparing = hasReport && pendingRevision != null;
            Ui.Role(openButton, hasReport ? Ui.RoleSecondary : Ui.RolePrimary);
            openButton.IsEnabled = !comparing;
            compareReloadButton.Visibility = Show(hasReport && !comparing);
            Ui.Role(compareReloadButton, hasReport && staleDetected ? Ui.RolePrimary : Ui.RoleSecondary);
            exportButton.Visibility = Show(hasReport && !comparing);
            exportButton.IsEnabled = hasReport && !staleDetected && !comparing;
            Ui.Role(exportButton, hasReport && !staleDetected && !comparing ? Ui.RolePrimary : Ui.RoleSecondary);
            emptyPanel.Visibility = Show(!hasReport);
            workspace.Visibility = Show(hasReport && !comparing);
            revisionScroll.Visibility = Show(comparing);
            if (!hasReport) {
                summaryLine.Text = "Choose a local quote report JSON file to review. Nothing is ordered, sent or uploaded.";
                return;
            }
            int tg, ch, df, un, fl, iss;
            state.SummaryCounts(out tg, out ch, out df, out un, out fl, out iss);
            int reReview = state.NeedsReReviewCount();
            summaryLine.Text = Ui.Facts(
                snapshot.FileName,
                "SHA-256 " + QuoteReviewRules.ShortHash(snapshot.Sha256),
                staleDetected ? "Stale · export blocked" : null,
                tg + (tg == 1 ? " item" : " items"),
                ch + " chosen",
                df + " deferred",
                un + " undecided",
                reReview > 0 ? reReview + " to re-review" : null,
                fl + (fl == 1 ? " flag" : " flags"),
                iss + (iss == 1 ? " report issue" : " report issues"));
        };

        Func<QuoteGroup, bool> matchesFilter = group => {
            if (state == null) return false;
            int modeIndex = filterChoice.SelectedIndex;
            var r = state.ReviewFor(group.Item);
            if (modeIndex == 1) return r.NeedsReReview || r.Status == QuoteReviewRules.StatusUndecided || QuoteReviewRules.IsDisputeReason(group.Reason) || r.Flags.Count > 0;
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
                    if (review.NeedsReReview)
                        reviewFact = Ui.Facts(reviewFact, "Re-review required");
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

            if (!String.IsNullOrEmpty(review.RevisionSummary)) {
                var revRow = Ui.Row(review.NeedsReReview ? "Re-review" : "Revision", review.RevisionSummary);
                revRow.Margin = Theme.RowGap;
                detailPanel.Children.Add(revRow);
            }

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

        Func<QuoteOffer, string> formatOfferSummary = offer => Ui.Facts(
            offer.Total + " " + offer.Currency,
            "Quantity " + offer.Quantity,
            "Unit " + offer.UnitPrice,
            "Shipping " + offer.Shipping,
            "Tax " + offer.Tax,
            "Source " + offer.Source,
            "Row " + offer.Row);

        Func<QuoteGroup, QuoteOffer, string> formatCalcSummary = (grp, winOffer) => {
            if (grp == null) return "Not in previous report";
            if (grp.Reason == "lowest" && winOffer != null)
                return Ui.Facts("Calculated lowest", winOffer.Supplier, winOffer.Total + " " + winOffer.Currency, "Offer " + winOffer.Id);
            return Ui.Facts(QuoteReviewRules.ReasonLabel(grp.Reason), "No calculated winner");
        };

        renderRevision = delegate {
            revisionPanel.Children.Clear();
            preserveUntouchedBox = null;
            if (pendingRevision == null || state == null || snapshot == null) return;
            var cmp = pendingRevision.Comparison;

            revisionPanel.Children.Add(Ui.Text("Compare revised report", Theme.SayLarge, Token.Ink));
            var hashFacts = Ui.FactLine(
                pendingRevision.Snapshot.FileName,
                "Previous hash " + QuoteReviewRules.ShortHash(cmp.PreviousReport.Fingerprint),
                "Current hash " + QuoteReviewRules.ShortHash(cmp.CurrentReport.Fingerprint),
                cmp.ChangedItemCount > 0 ? cmp.ChangedItemCount + (cmp.ChangedItemCount == 1 ? " changed item" : " changed items") : null,
                cmp.AddedItemCount > 0 ? cmp.AddedItemCount + (cmp.AddedItemCount == 1 ? " added item" : " added items") : null,
                cmp.RemovedItemCount > 0 ? cmp.RemovedItemCount + (cmp.RemovedItemCount == 1 ? " removed item" : " removed items") : null,
                cmp.UntouchedItemCount > 0 ? cmp.UntouchedItemCount + (cmp.UntouchedItemCount == 1 ? " untouched item" : " untouched items") : null,
                cmp.InvalidatedChoiceCount > 0 ? cmp.InvalidatedChoiceCount + (cmp.InvalidatedChoiceCount == 1 ? " prior choice cleared" : " prior choices cleared") : null,
                cmp.IssueDiffs.Length > 0 ? cmp.IssueDiffs.Length + (cmp.IssueDiffs.Length == 1 ? " issue change" : " issue changes") : null);
            hashFacts.Margin = Theme.NoteGap;
            revisionPanel.Children.Add(hashFacts);
            revisionPanel.Children.Add(Ui.Note("Affected choices are cleared even when only a losing supplier changed. New items always start undecided. Keep current review cancels without changing your current session."));

            if (cmp.ChangedItemCount == 0 && cmp.AddedItemCount == 0 && cmp.RemovedItemCount == 0 && cmp.IssueDiffs.Length == 0) {
                revisionPanel.Children.Add(Ui.Note("The report file bytes changed, so the SHA-256 hash updated, while all reported offers, groups and issues are identical."));
            }

            var reviewItems = cmp.Items.Where(d => d.MustReReview || d.Kind == "changed" || d.Kind == "added").ToArray();
            if (reviewItems.Length > 0) {
                var heading = Ui.Text("Items that must be re-reviewed (" + reviewItems.Length + ")", Theme.BodyStrong, Token.Ink);
                heading.Margin = Theme.SectionGap;
                revisionPanel.Children.Add(heading);
                foreach (var itemDiff in reviewItems) {
                    var block = new StackPanel();
                    string statusTag = itemDiff.Kind == "added"
                        ? "Added · must re-review"
                        : (itemDiff.Kind == "changed" ? "Changed · must re-review" : "Must re-review");
                    block.Children.Add(Ui.Text(Ui.Facts(itemDiff.Item, statusTag), Theme.BodyStrong, Token.Ink));

                    if (itemDiff.PriorChoiceInvalidated) {
                        string priorLine;
                        if (itemDiff.PriorStatus == QuoteReviewRules.StatusChosen && itemDiff.PriorChosenSupplier != null) {
                            priorLine = "Prior choice cleared on reload: supplier " + itemDiff.PriorChosenSupplier +
                                " (" + itemDiff.PriorChosenTotal + " " + itemDiff.PriorChosenCurrency + ", offer " + itemDiff.PriorChosenOfferId + ").";
                        } else if (itemDiff.PriorStatus == QuoteReviewRules.StatusDeferred) {
                            priorLine = "Prior deferred decision cleared on reload.";
                        } else {
                            priorLine = "Prior flags cleared on reload.";
                        }
                        block.Children.Add(Ui.Note(priorLine));
                    }

                    if (itemDiff.WinnerChanged || itemDiff.ReasonChanged) {
                        block.Children.Add(Ui.FactLine(
                            "Calculated result changed",
                            "Previous: " + formatCalcSummary(itemDiff.PreviousGroup, itemDiff.PreviousWinner),
                            "Current: " + formatCalcSummary(itemDiff.CurrentGroup, itemDiff.CurrentWinner)));
                    } else if (itemDiff.Kind == "changed") {
                        block.Children.Add(Ui.FactLine(
                            "Calculated result unchanged",
                            formatCalcSummary(itemDiff.CurrentGroup, itemDiff.CurrentWinner)));
                    }

                    if (itemDiff.ChangeNotes != null && itemDiff.ChangeNotes.Length > 0)
                        block.Children.Add(Ui.Note(String.Join(" ", itemDiff.ChangeNotes)));

                    foreach (var od in itemDiff.OfferDiffs) {
                        var offerStack = new StackPanel { Margin = Theme.NoteGap };
                        if (od.Kind == "changed") {
                            string idNote = String.Equals(od.Previous.Id, od.Current.Id, StringComparison.Ordinal)
                                ? "Offer " + od.Current.Id
                                : "Offer " + od.Previous.Id + " -> " + od.Current.Id;
                            offerStack.Children.Add(Ui.Text(Ui.Facts(od.Current.Supplier, "Changed", idNote), Theme.BodyStrong, Token.Ink));
                            offerStack.Children.Add(Ui.FactLine("Previous: " + formatOfferSummary(od.Previous)));
                            offerStack.Children.Add(Ui.FactLine("Current: " + formatOfferSummary(od.Current)));
                            if (od.ChangedFields != null && od.ChangedFields.Length > 0)
                                offerStack.Children.Add(Ui.Note("Changes: " + String.Join(", ", od.ChangedFields)));
                        } else if (od.Kind == "removed") {
                            offerStack.Children.Add(Ui.Text(Ui.Facts(od.Previous.Supplier, "Missing supplier", "Previous offer " + od.Previous.Id), Theme.BodyStrong, Token.Ink));
                            offerStack.Children.Add(Ui.FactLine("Previous: " + formatOfferSummary(od.Previous)));
                        } else if (od.Kind == "added") {
                            offerStack.Children.Add(Ui.Text(Ui.Facts(od.Current.Supplier, "Added supplier", "Current offer " + od.Current.Id), Theme.BodyStrong, Token.Ink));
                            offerStack.Children.Add(Ui.FactLine("Current: " + formatOfferSummary(od.Current)));
                        } else {
                            offerStack.Children.Add(Ui.Text(Ui.Facts(od.Current.Supplier, "Unchanged", "Offer " + od.Current.Id), Theme.Body, Token.InkSoft));
                            offerStack.Children.Add(Ui.FactLine(formatOfferSummary(od.Current)));
                        }
                        block.Children.Add(offerStack);
                    }
                    revisionPanel.Children.Add(Ui.Card(block));
                }
            }

            var removedItems = cmp.Items.Where(d => d.Kind == "removed").ToArray();
            if (removedItems.Length > 0) {
                var heading = Ui.Text("Removed items (" + removedItems.Length + ")", Theme.BodyStrong, Token.Ink);
                heading.Margin = Theme.SectionGap;
                revisionPanel.Children.Add(heading);
                foreach (var rem in removedItems) {
                    var block = new StackPanel();
                    block.Children.Add(Ui.Text(Ui.Facts(rem.Item, "Removed"), Theme.BodyStrong, Token.Ink));
                    block.Children.Add(Ui.Note(String.Join(" ", rem.ChangeNotes)));
                    foreach (var od in rem.OfferDiffs) {
                        block.Children.Add(Ui.FactLine(od.Previous.Supplier, "Previous offer " + od.Previous.Id, formatOfferSummary(od.Previous)));
                    }
                    revisionPanel.Children.Add(Ui.Card(block));
                }
            }

            if (cmp.IssueDiffs.Length > 0) {
                var heading = Ui.Text("Report issue changes (" + cmp.IssueDiffs.Length + ")", Theme.BodyStrong, Token.Ink);
                heading.Margin = Theme.SectionGap;
                revisionPanel.Children.Add(heading);
                foreach (var issDiff in cmp.IssueDiffs) {
                    string loc = issDiff.Issue.Row.HasValue
                        ? Ui.Facts(issDiff.Kind == "added" ? "Added issue" : "Removed issue", issDiff.Issue.Source, "Row " + issDiff.Issue.Row.Value)
                        : Ui.Facts(issDiff.Kind == "added" ? "Added issue" : "Removed issue", issDiff.Issue.Source);
                    revisionPanel.Children.Add(Ui.Row(loc, issDiff.Issue.Message));
                }
            }

            var untouchedItems = cmp.Items.Where(d => d.Kind == "unchanged" && !d.MustReReview).ToArray();
            if (untouchedItems.Length > 0) {
                var heading = Ui.Text("Untouched items (" + untouchedItems.Length + ")", Theme.BodyStrong, Token.Ink);
                heading.Margin = Theme.SectionGap;
                revisionPanel.Children.Add(heading);
                foreach (var u in untouchedItems) {
                    string priorDesc = u.PriorStatus == QuoteReviewRules.StatusChosen && u.PriorChosenSupplier != null
                        ? Ui.Facts("Prior choice", u.PriorChosenSupplier, u.PriorChosenTotal + " " + u.PriorChosenCurrency)
                        : (u.PriorStatus == QuoteReviewRules.StatusDeferred ? "Prior deferred decision" : "Undecided");
                    revisionPanel.Children.Add(Ui.Row(u.Item, Ui.Facts("Exact match", priorDesc)));
                }
                if (cmp.PreservableItemCount > 0) {
                    string toggleLabel = "Keep prior choices and flags for " + cmp.PreservableItemCount +
                        (cmp.PreservableItemCount == 1 ? " untouched exact-match item" : " untouched exact-match items");
                    preserveUntouchedBox = Ui.Toggle(toggleLabel);
                    preserveUntouchedBox.IsChecked = false;
                    preserveUntouchedBox.Margin = Theme.RowGap;
                    revisionPanel.Children.Add(preserveUntouchedBox);
                    revisionPanel.Children.Add(Ui.Note("Leave unchecked to review every item again. Affected items are always cleared."));
                }
            }

            var revActions = new WrapPanel { Margin = Theme.ActionsRow };
            var applyBtn = Ui.Primary("Apply revised report", "Apply the revised report and clear affected choices", delegate {
                if (pendingRevision == null || state == null) return;
                if (!QuoteReportFiles.VerifyFresh(pendingRevision.Snapshot)) {
                    pendingRevision = null;
                    staleDetected = true;
                    setNotice("The report file changed again while you were comparing. Choose compare and reload to inspect the latest file.");
                    refreshSummary();
                    renderItems();
                    renderDetail();
                    return;
                }
                bool keepUntouched = preserveUntouchedBox != null && preserveUntouchedBox.IsChecked == true;
                var nextState = QuoteReviewRules.ApplyRevision(state, pendingRevision.Comparison, keepUntouched);
                int keptCount = keepUntouched ? pendingRevision.Comparison.PreservableItemCount : 0;
                snapshot = pendingRevision.Snapshot;
                state = nextState;
                staleDetected = false;
                pendingRevision = null;
                var firstToReReview = state.Report.Groups.FirstOrDefault(g => state.ReviewFor(g.Item).NeedsReReview);
                if (firstToReReview != null) selectedItem = firstToReReview.Item;
                else if (selectedItem == null || !state.Report.Groups.Any(g => g.Item == selectedItem))
                    selectedItem = state.Report.Groups.Length > 0 ? state.Report.Groups[0].Item : null;
                filterChoice.SelectedIndex = 0;
                int reReviewCount = state.NeedsReReviewCount();
                string applyMsg = "Applied revised report " + snapshot.FileName + ".";
                if (reReviewCount > 0)
                    applyMsg += " " + reReviewCount + (reReviewCount == 1 ? " item must be re-reviewed." : " items must be re-reviewed.");
                if (keptCount > 0)
                    applyMsg += " Kept " + keptCount + (keptCount == 1 ? " confirmed untouched item." : " confirmed untouched items.");
                setNotice(applyMsg);
                refreshSummary();
                renderItems();
                renderDetail();
            });
            applyBtn.Margin = Theme.After;
            var cancelBtn = Ui.Secondary("Keep current review", "Cancel reload and keep the current review unchanged", delegate {
                pendingRevision = null;
                setNotice("Reload canceled. Your current review was kept unchanged.");
                refreshSummary();
                renderItems();
                renderDetail();
            });
            revActions.Children.Add(applyBtn);
            revActions.Children.Add(cancelBtn);
            revisionPanel.Children.Add(revActions);
        };

        Func<string, bool> loadFromPath = path => {
            try {
                QuoteReportSnapshot loadedSnapshot;
                var loadedReport = QuoteReportFiles.LoadReport(path, out loadedSnapshot);
                // Always start clean on initial load or opening a new report file.
                snapshot = loadedSnapshot;
                state = new QuoteReviewState(loadedReport);
                pendingRevision = null;
                staleDetected = false;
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

        Action startCompareAndReload = delegate {
            if (snapshot == null || state == null) return;
            try {
                QuoteReportSnapshot revisedSnapshot;
                var revisedReport = QuoteReportFiles.LoadReport(snapshot.Path, out revisedSnapshot);
                if (String.Equals(revisedSnapshot.Sha256, snapshot.Sha256, StringComparison.Ordinal) &&
                    String.Equals(revisedSnapshot.Identity, snapshot.Identity, StringComparison.Ordinal)) {
                    staleDetected = false;
                    pendingRevision = null;
                    setNotice("The report file has not changed since it was loaded. Your current review is up to date.");
                    refreshSummary();
                    return;
                }
                var comparison = QuoteReviewRules.CompareRevision(state, revisedReport);
                pendingRevision = new PendingQuoteRevision {
                    Snapshot = revisedSnapshot,
                    Comparison = comparison
                };
                setNotice("");
                renderRevision();
                refreshSummary();
            } catch (FormatException problem) {
                setNotice(problem.Message + " Your current review was kept unchanged.");
            } catch (IOException problem) {
                string msg = problem.Message ?? "";
                setNotice(msg.IndexOf('\\') >= 0 || msg.IndexOf(':') >= 0 || String.IsNullOrWhiteSpace(msg)
                    ? "Could not reload that local report JSON file. Your current review was kept unchanged."
                    : msg + " Your current review was kept unchanged.");
            } catch (UnauthorizedAccessException) {
                setNotice("Jump Master could not read that revised report file. Check file permissions. Your current review was kept unchanged.");
            } catch (Exception) {
                setNotice("Could not load the revised report JSON. Your current review was kept unchanged.");
            }
        };

        Func<string, bool> exportDecision = directDestPath => {
            if (state == null || snapshot == null || pendingRevision != null) return false;
            if (!QuoteReportFiles.VerifyFresh(snapshot)) {
                staleDetected = true;
                refreshSummary();
                setNotice("The report file changed on disk since it was loaded. Export is blocked. Choose compare and reload to inspect changes. Nothing was saved.");
                return false;
            }
            string validationError = state.ValidateForExport(SensitiveText);
            if (validationError != null) {
                setNotice(validationError);
                return false;
            }
            string destPath = directDestPath;
            if (destPath == null) {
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
                if (save.ShowDialog(page) != true) return false;
                destPath = save.FileName;
            }
            try {
                string exportedJson = state.ExportDecisionJson(DateTime.UtcNow, SensitiveText);
                QuoteReportFiles.SaveDecisionRecord(destPath, snapshot, exportedJson);
                staleDetected = false;
                refreshSummary();
                setNotice("Saved " + Path.GetFileName(destPath) + ". Nothing was ordered, sent or uploaded.");
                return true;
            } catch (QuoteReportStaleException problem) {
                staleDetected = true;
                refreshSummary();
                setNotice(problem.Message);
                return false;
            } catch (InvalidOperationException problem) {
                setNotice(problem.Message);
                return false;
            } catch (IOException problem) {
                string msg = problem.Message ?? "";
                setNotice(msg.IndexOf('\\') >= 0 || msg.IndexOf(':') >= 0 || String.IsNullOrWhiteSpace(msg)
                    ? "Choose a new local JSON file. Existing files are never overwritten."
                    : msg);
                return false;
            } catch (Exception) {
                setNotice("Could not save the decision JSON. Choose a new local file on a fixed drive.");
                return false;
            }
        };

        quoteReviewLoadPath = loadFromPath;
        quoteReviewExportPath = exportDecision;
        quoteReviewGetState = delegate { return state; };
        quoteReviewGetSnapshot = delegate { return snapshot; };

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

        compareReloadButton = Ui.Secondary("Compare and reload", "Compare and reload the current quote report from disk", delegate {
            startCompareAndReload();
        });
        compareReloadButton.Margin = Theme.After;
        compareReloadButton.Visibility = Visibility.Collapsed;

        exportButton = Ui.Secondary("Export decision JSON", "Save a new quote decision JSON file", delegate {
            exportDecision(null);
        });
        exportButton.Visibility = Visibility.Collapsed;

        actions.Children.Add(openButton);
        actions.Children.Add(compareReloadButton);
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
        root.Children.Add(revisionScroll);
        root.Children.Add(workspace);

        page.PreviewKeyDown += (s, e) => {
            if (e.Key == Key.Escape) {
                e.Handled = true;
                if (pendingRevision != null) {
                    pendingRevision = null;
                    setNotice("Reload canceled. Your current review was kept unchanged.");
                    refreshSummary();
                    renderItems();
                    renderDetail();
                } else {
                    page.Close();
                }
            }
        };
        page.Closed += delegate {
            if (quoteReviewWindow == page) {
                quoteReviewWindow = null;
                quoteReviewLoadPath = null;
                quoteReviewExportPath = null;
                quoteReviewGetState = null;
                quoteReviewGetSnapshot = null;
            }
        };

        refreshSummary();
        return page;
    }

    async Task Check_QuoteReview() {
        // 1. Verify tray registration.
        if (!trayItems.Any(t => t.Item1 == "Review supplier quotes"))
            throw new Exception("Quote review tray item missing.");

        // 2. Run pure portable contract, revision, tie, stale-bytes, privacy and invalid-input checks.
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

        // 3. Exercise real local file loading, native revision workflow, report_sha256 export, no-overwrite and stale blocking.
        var root = Directory.CreateDirectory(Path.Combine(Path.GetTempPath(), "JumpQuote-" + Guid.NewGuid().ToString("N")));
        string reportPath = Path.Combine(root.FullName, "synthetic_quotes_report.json");
        string decisionPath = Path.Combine(root.FullName, "synthetic_quotes_report_decisions.json");
        string staleDestPath = Path.Combine(root.FullName, "synthetic_quotes_report_stale.json");
        string revisedDecisionPath = Path.Combine(root.FullName, "synthetic_quotes_report_decisions_v2.json");
        var utf8NoBom = new UTF8Encoding(false, true);
        try {
            string reportJson = QuoteReviewRules.BuildSyntheticExampleReportJson();
            File.WriteAllText(reportPath, reportJson, utf8NoBom);
            string initialHash = QuoteReviewRules.Sha256Hex(File.ReadAllBytes(reportPath));

            // 3a. Open the native WPF window on the demo report (A 35.00 vs B 29.00, plus Mouse tie).
            if (!OpenQuoteReview(reportPath))
                throw new Exception("Internal quote review entry point failed to load synthetic report.");
            await Settle();
            if (FindAll<Button>(quoteReviewWindow).Count(b => b.IsVisible && Ui.Filled(b)) != 1)
                throw new Exception("Quote review window did not have strictly one filled button on load.");

            // Pick supplier B (2:2) explicitly on Keyboard and enter a written reason.
            var chooseB = FindAll<Button>(quoteReviewWindow).FirstOrDefault(b => b.IsVisible && (AutomationProperties.GetName(b) ?? "").Contains("2:2"));
            if (chooseB == null) throw new Exception("Supplier B choose button not found.");
            chooseB.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await Settle();
            var reasonBox = FindAll<TextBox>(quoteReviewWindow).FirstOrDefault(t => t.IsVisible && AutomationProperties.GetName(t) == "Decision reason");
            if (reasonBox == null) throw new Exception("Decision reason box not found.");
            reasonBox.Text = "Lower landed total (29.00 vs 35.00 after shipping).";

            // Switch to Mouse (untouched item in revision) and pick supplier B (2:3) with a written reason.
            var inspectMouse = FindAll<Button>(quoteReviewWindow).FirstOrDefault(b => b.IsVisible && (AutomationProperties.GetName(b) ?? "").EndsWith("Mouse"));
            if (inspectMouse == null) throw new Exception("Second item button not found.");
            inspectMouse.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await Settle();
            var chooseMouseB = FindAll<Button>(quoteReviewWindow).FirstOrDefault(b => b.IsVisible && (AutomationProperties.GetName(b) ?? "").Contains("2:3"));
            if (chooseMouseB == null) throw new Exception("Tie offer choose button not found.");
            chooseMouseB.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await Settle();
            var mouseReasonBox = FindAll<TextBox>(quoteReviewWindow).FirstOrDefault(t => t.IsVisible && AutomationProperties.GetName(t) == "Decision reason");
            if (mouseReasonBox == null) throw new Exception("Tie reason box not found.");
            mouseReasonBox.Text = "Ships together with supplier B order.";

            // Export decision #1 through the native window export flow.
            if (!quoteReviewExportPath(decisionPath) || !File.Exists(decisionPath))
                throw new Exception("Native quote review export did not write decision JSON.");
            string firstDecisionText = File.ReadAllText(decisionPath, utf8NoBom);
            var firstDecisionObj = (Dictionary<string, object>)QuoteJsonParser.Parse(firstDecisionText, QuoteReviewRules.MaxJsonDepth);
            if ((long)firstDecisionObj["version"] != 1 ||
                (string)firstDecisionObj["report_sha256"] != initialHash ||
                firstDecisionText.IndexOf(root.FullName, StringComparison.OrdinalIgnoreCase) >= 0)
                throw new Exception("Initial exported decision JSON failed contract or privacy check.");

            // No overwrite: saving again to the existing file or overwriting the source report must fail.
            var initialSnapshot = quoteReviewGetSnapshot();
            bool overwriteBlocked = false;
            try {
                QuoteReportFiles.SaveDecisionRecord(decisionPath, initialSnapshot, firstDecisionText);
            } catch (IOException) {
                overwriteBlocked = true;
            }
            if (!overwriteBlocked) throw new Exception("Existing decision file was overwritten.");
            bool sourceProtected = false;
            try {
                QuoteReportFiles.SaveDecisionRecord(reportPath, initialSnapshot, firstDecisionText);
            } catch (IOException) {
                sourceProtected = true;
            }
            if (!sourceProtected) throw new Exception("Source report path was accepted as export destination.");

            // 3b. Revise ONLY losing supplier A on Keyboard (shipping 9.00 -> 10.00, total 35.00 -> 36.00).
            // Supplier B (29.00) and calculated winner (2:2) do not change.
            string revisedJson = QuoteReviewRules.BuildSyntheticRevisedLosingSupplierReportJson();
            File.WriteAllText(reportPath, revisedJson, utf8NoBom);
            string revisedHash = QuoteReviewRules.Sha256Hex(File.ReadAllBytes(reportPath));

            // Attempting to export when stale must block saving and promote Compare and reload.
            if (quoteReviewExportPath(staleDestPath) || File.Exists(staleDestPath))
                throw new Exception("Stale native export was not blocked.");
            bool directStaleBlocked = false;
            try {
                QuoteReportFiles.SaveDecisionRecord(staleDestPath, initialSnapshot, firstDecisionText);
            } catch (QuoteReportStaleException) {
                directStaleBlocked = true;
            }
            if (!directStaleBlocked || File.Exists(staleDestPath))
                throw new Exception("Direct stale decision save was not blocked.");
            await Settle();
            var exportBtn = FindAll<Button>(quoteReviewWindow).FirstOrDefault(b => b.IsVisible && (b.Content as string) == "Export decision JSON");
            var compareBtn = FindAll<Button>(quoteReviewWindow).FirstOrDefault(b => b.IsVisible && (b.Content as string) == "Compare and reload");
            if (exportBtn == null || exportBtn.IsEnabled || compareBtn == null || !Ui.Filled(compareBtn))
                throw new Exception("Stale state did not disable export and promote compare and reload.");
            if (FindAll<Button>(quoteReviewWindow).Count(b => b.IsVisible && Ui.Filled(b)) != 1)
                throw new Exception("Stale quote review window did not have strictly one filled button.");

            // 3c. Open Compare and reload, inspect diff, then cancel and verify original state stays intact.
            compareBtn.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await Settle();
            if (FindAll<Button>(quoteReviewWindow).Count(b => b.IsVisible && Ui.Filled(b)) != 1)
                throw new Exception("Revision comparison view did not have strictly one filled button.");
            var revTexts = FindAll<TextBlock>(quoteReviewWindow).Where(t => t.IsVisible).Select(t => t.Text ?? "").ToList();
            if (!revTexts.Any(t => t.Contains("Compare revised report")) ||
                !revTexts.Any(t => t.Contains("35.00")) ||
                !revTexts.Any(t => t.Contains("36.00")) ||
                !revTexts.Any(t => t.Contains("10.00")))
                throw new Exception("Revision comparison view missed expected previous and current offer changes.");
            var keepToggle = FindAll<CheckBox>(quoteReviewWindow).FirstOrDefault(c => c.IsVisible);
            if (keepToggle == null || keepToggle.IsChecked == true)
                throw new Exception("Untouched preservation confirmation toggle must start unchecked.");

            var cancelBtn = FindAll<Button>(quoteReviewWindow).FirstOrDefault(b => b.IsVisible && (b.Content as string) == "Keep current review");
            if (cancelBtn == null) throw new Exception("Cancel revision button not found.");
            cancelBtn.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await Settle();
            if (quoteReviewGetSnapshot().Sha256 != initialHash ||
                quoteReviewGetState().ReviewFor("Keyboard").ChosenOfferId != "2:2")
                throw new Exception("Canceling revision did not keep original state intact.");

            // 3d. Corrupt revised report on disk: failure must keep original state intact.
            File.WriteAllText(reportPath, "{invalid json", utf8NoBom);
            compareBtn = FindAll<Button>(quoteReviewWindow).FirstOrDefault(b => b.IsVisible && (b.Content as string) == "Compare and reload");
            compareBtn.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await Settle();
            if (quoteReviewGetSnapshot().Sha256 != initialHash ||
                quoteReviewGetState().ReviewFor("Keyboard").ChosenOfferId != "2:2")
                throw new Exception("Failed reload mutated original review state.");

            // 3e. Restore valid revised report, open Compare and reload, confirm untouched item, apply revision.
            File.WriteAllText(reportPath, revisedJson, utf8NoBom);
            compareBtn = FindAll<Button>(quoteReviewWindow).FirstOrDefault(b => b.IsVisible && (b.Content as string) == "Compare and reload");
            compareBtn.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await Settle();
            keepToggle = FindAll<CheckBox>(quoteReviewWindow).FirstOrDefault(c => c.IsVisible);
            if (keepToggle == null) throw new Exception("Untouched confirmation toggle missing on second compare.");
            keepToggle.IsChecked = true;
            var applyBtn = FindAll<Button>(quoteReviewWindow).FirstOrDefault(b => b.IsVisible && (b.Content as string) == "Apply revised report");
            if (applyBtn == null) throw new Exception("Apply revised report button not found.");
            applyBtn.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await Settle();

            // Affected Keyboard choice MUST be invalidated even though B and winner did not change; untouched Mouse preserved.
            var postState = quoteReviewGetState();
            if (quoteReviewGetSnapshot().Sha256 != revisedHash ||
                postState.ReviewFor("Keyboard").Status != QuoteReviewRules.StatusUndecided ||
                !postState.ReviewFor("Keyboard").NeedsReReview ||
                postState.ReviewFor("Mouse").Status != QuoteReviewRules.StatusChosen ||
                postState.ReviewFor("Mouse").ChosenOfferId != "2:3")
                throw new Exception("Applying revision failed to invalidate affected choice or keep confirmed untouched item.");
            if (FindAll<Button>(quoteReviewWindow).Count(b => b.IsVisible && Ui.Filled(b)) != 1)
                throw new Exception("Post-revision quote review window did not have strictly one filled button.");

            // 3f. Re-select supplier B (2:2) explicitly with a fresh reason and export new decision JSON with updated report_sha256.
            var reChooseB = FindAll<Button>(quoteReviewWindow).FirstOrDefault(b => b.IsVisible && (AutomationProperties.GetName(b) ?? "").Contains("2:2"));
            if (reChooseB == null) throw new Exception("Supplier B button missing after revision reload.");
            reChooseB.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await Settle();
            var freshReasonBox = FindAll<TextBox>(quoteReviewWindow).FirstOrDefault(t => t.IsVisible && AutomationProperties.GetName(t) == "Decision reason");
            if (freshReasonBox == null) throw new Exception("Fresh reason box missing after revision reload.");
            freshReasonBox.Text = "Re-reviewed after supplier A shipping rose to 10.00 (total 36.00); supplier B stays 29.00.";
            if (!quoteReviewExportPath(revisedDecisionPath) || !File.Exists(revisedDecisionPath))
                throw new Exception("Post-revision export did not write new decision JSON.");
            string revisedDecisionText = File.ReadAllText(revisedDecisionPath, utf8NoBom);
            var revisedDecisionObj = (Dictionary<string, object>)QuoteJsonParser.Parse(revisedDecisionText, QuoteReviewRules.MaxJsonDepth);
            if ((long)revisedDecisionObj["version"] != 1 ||
                (string)revisedDecisionObj["report_sha256"] != revisedHash ||
                (string)revisedDecisionObj["report_sha256"] == initialHash)
                throw new Exception("Revised decision JSON did not record updated report_sha256.");
        } finally {
            CloseQuoteReview();
            if (File.Exists(decisionPath)) File.Delete(decisionPath);
            if (File.Exists(staleDestPath)) File.Delete(staleDestPath);
            if (File.Exists(revisedDecisionPath)) File.Delete(revisedDecisionPath);
            if (File.Exists(reportPath)) File.Delete(reportPath);
            if (Directory.Exists(root.FullName)) root.Delete();
        }
    }
}
