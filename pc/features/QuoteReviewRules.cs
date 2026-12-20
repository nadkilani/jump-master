using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

// Pure, portable C# 5 rules for local supplier quote review (shared contract v1).
// No WPF, Win32 or network dependencies: runs in Jump Master (.NET 4.8) and
// portable .NET checks. Never performs price arithmetic or auto-approves offers.

sealed class QuoteOffer {
    public string Id, Supplier, Item, UnitPrice, Currency, Shipping, Tax, Total, Source;
    public int Quantity, Row;
}

sealed class QuoteGroup {
    public string Item, Winner, Reason;
    public string[] Ids;
}

sealed class QuoteIssue {
    public string Source, Message;
    public int? Row;
}

sealed class QuoteReport {
    public int Version;
    public string ReportSource;
    public string Fingerprint;
    public QuoteOffer[] Offers;
    public QuoteGroup[] Groups;
    public QuoteIssue[] Issues;
    public Dictionary<string, QuoteOffer> OffersById;
}

sealed class QuoteFlag {
    public string Scope;
    public string OfferId;
    public string Source;
    public int? Row;
    public string Note;
}

sealed class QuoteItemReview {
    public string Status;
    public string ChosenOfferId;
    public string Reason;
    public bool NeedsReReview;
    public string RevisionSummary;
    public readonly List<QuoteFlag> Flags = new List<QuoteFlag>();
}

sealed class QuoteReviewState {
    public readonly QuoteReport Report;
    readonly Dictionary<string, QuoteGroup> groupsByItem = new Dictionary<string, QuoteGroup>(StringComparer.Ordinal);
    readonly Dictionary<string, QuoteItemReview> reviews = new Dictionary<string, QuoteItemReview>(StringComparer.Ordinal);

    public QuoteReviewState(QuoteReport report) {
        if (report == null) throw new ArgumentNullException("report");
        Report = report;
        foreach (var g in report.Groups) {
            groupsByItem[g.Item] = g;
            reviews[g.Item] = new QuoteItemReview {
                Status = QuoteReviewRules.StatusUndecided,
                ChosenOfferId = null,
                Reason = "",
                NeedsReReview = false,
                RevisionSummary = null
            };
        }
    }

    public QuoteItemReview ReviewFor(string item) {
        QuoteItemReview r;
        if (item == null || !reviews.TryGetValue(item, out r))
            throw new ArgumentException("Unknown item.");
        return r;
    }

    public QuoteOffer ChosenOfferFor(string item) {
        var r = ReviewFor(item);
        if (r.Status != QuoteReviewRules.StatusChosen || r.ChosenOfferId == null) return null;
        QuoteOffer o;
        return Report.OffersById.TryGetValue(r.ChosenOfferId, out o) ? o : null;
    }

    public bool MatchesCalculatedWinner(string item) {
        var g = groupsByItem[item];
        var r = ReviewFor(item);
        return r.Status == QuoteReviewRules.StatusChosen &&
            g.Reason == "lowest" &&
            g.Winner != null &&
            String.Equals(r.ChosenOfferId, g.Winner, StringComparison.Ordinal);
    }

    public int NeedsReReviewCount() {
        int count = 0;
        foreach (var g in Report.Groups) {
            if (reviews[g.Item].NeedsReReview) count++;
        }
        return count;
    }

    public string Choose(string item, string offerId, string reason) {
        QuoteGroup g;
        if (item == null || !groupsByItem.TryGetValue(item, out g)) return "Choose a valid item.";
        if (String.IsNullOrEmpty(offerId) || !g.Ids.Contains(offerId, StringComparer.Ordinal))
            return "Choose an offer belonging to this item.";
        var r = reviews[item];
        r.Status = QuoteReviewRules.StatusChosen;
        r.ChosenOfferId = offerId;
        r.Reason = reason ?? "";
        r.NeedsReReview = false;
        return null;
    }

    public string Defer(string item, string reason) {
        if (item == null || !groupsByItem.ContainsKey(item)) return "Choose a valid item.";
        var r = reviews[item];
        r.Status = QuoteReviewRules.StatusDeferred;
        r.ChosenOfferId = null;
        r.Reason = reason ?? "";
        r.NeedsReReview = false;
        return null;
    }

    public void Clear(string item) {
        QuoteItemReview r;
        if (item == null || !reviews.TryGetValue(item, out r)) return;
        r.Status = QuoteReviewRules.StatusUndecided;
        r.ChosenOfferId = null;
        r.Reason = "";
    }

    public void SetReason(string item, string reason) {
        QuoteItemReview r;
        if (item == null || !reviews.TryGetValue(item, out r)) return;
        r.Reason = r.Status == QuoteReviewRules.StatusUndecided ? "" : (reason ?? "");
    }

    public string AddFlag(string item, string scope, string offerId, string note) {
        QuoteGroup g;
        if (item == null || !groupsByItem.TryGetValue(item, out g)) return "Choose a valid item.";
        var r = reviews[item];
        if (r.Flags.Count >= QuoteReviewRules.MaxFlagsPerItem)
            return "An item can have at most " + QuoteReviewRules.MaxFlagsPerItem + " discrepancy flags.";
        string trimmed = (note ?? "").Trim();
        if (!QuoteReviewRules.IsSafeNoteText(trimmed, QuoteReviewRules.MaxNoteChars))
            return "Enter a plain note of up to " + QuoteReviewRules.MaxNoteChars + " characters.";
        if (scope == "item") {
            r.Flags.Add(new QuoteFlag { Scope = "item", OfferId = null, Source = null, Row = null, Note = trimmed });
            return null;
        }
        if (scope == "offer") {
            if (String.IsNullOrEmpty(offerId) || !g.Ids.Contains(offerId, StringComparer.Ordinal))
                return "Choose an offer belonging to this item.";
            var offer = Report.OffersById[offerId];
            r.Flags.Add(new QuoteFlag {
                Scope = "offer",
                OfferId = offer.Id,
                Source = offer.Source,
                Row = offer.Row,
                Note = trimmed
            });
            return null;
        }
        return "Choose item or offer scope for the flag.";
    }

    public void RemoveFlag(string item, int index) {
        QuoteItemReview r;
        if (item == null || !reviews.TryGetValue(item, out r)) return;
        if (index >= 0 && index < r.Flags.Count) r.Flags.RemoveAt(index);
    }

    public void SummaryCounts(out int totalGroups, out int chosen, out int deferred, out int undecided, out int flags, out int issues) {
        totalGroups = Report.Groups.Length;
        chosen = 0;
        deferred = 0;
        undecided = 0;
        flags = 0;
        issues = Report.Issues.Length;
        foreach (var g in Report.Groups) {
            var r = reviews[g.Item];
            if (r.Status == QuoteReviewRules.StatusChosen) chosen++;
            else if (r.Status == QuoteReviewRules.StatusDeferred) deferred++;
            else undecided++;
            flags += r.Flags.Count;
        }
    }

    // Deterministic SHA-256 fingerprint of the loaded report hash plus every
    // current item status, chosen offer, trimmed reason and discrepancy flag.
    public string ComputeReviewFingerprint() {
        var w = new QuoteJsonWriter();
        w.BeginObject();
        w.Key("report_source"); w.StringOrNull(Report.ReportSource);
        w.Key("report_version"); w.IntValue(Report.Version);
        w.Key("report_sha256"); w.StringOrNull(Report.Fingerprint);
        w.Key("items");
        w.BeginArray();
        foreach (var g in Report.Groups) {
            var r = reviews[g.Item];
            w.BeginObject();
            w.Key("item"); w.StringValue(g.Item);
            w.Key("status"); w.StringOrNull(r.Status);
            w.Key("chosen_offer_id"); w.StringOrNull(r.ChosenOfferId);
            w.Key("reason"); w.StringValue(r.Status == QuoteReviewRules.StatusUndecided ? "" : (r.Reason ?? "").Trim());
            w.Key("flags");
            w.BeginArray();
            foreach (var f in r.Flags) {
                w.BeginObject();
                w.Key("scope"); w.StringOrNull(f.Scope);
                w.Key("offer_id"); w.StringOrNull(f.OfferId);
                w.Key("source"); w.StringOrNull(f.Source);
                w.Key("row"); if (f.Row.HasValue) w.IntValue(f.Row.Value); else w.NullValue();
                w.Key("note"); w.StringOrNull(f.Note);
                w.EndObject();
            }
            w.EndArray();
            w.EndObject();
        }
        w.EndArray();
        w.EndObject();
        return QuoteReviewRules.Sha256Hex(Encoding.UTF8.GetBytes(w.ToString()));
    }

    public string ValidateForExport(Func<string, bool> sensitiveCheck) {
        if (!QuoteReviewRules.IsSafeFileName(Report.ReportSource))
            return "The report file name is not valid.";
        if (!QuoteReviewRules.IsValidSha256Hex(Report.Fingerprint))
            return "The loaded report SHA-256 hash is missing or invalid.";
        foreach (var g in Report.Groups) {
            var r = reviews[g.Item];
            if (r.Status == QuoteReviewRules.StatusChosen) {
                if (String.IsNullOrEmpty(r.ChosenOfferId) || !g.Ids.Contains(r.ChosenOfferId, StringComparer.Ordinal))
                    return "A chosen offer no longer matches item " + g.Item + ".";
                string reason = (r.Reason ?? "").Trim();
                if (!QuoteReviewRules.IsSafeNoteText(reason, QuoteReviewRules.MaxReasonChars))
                    return "Enter a plain written reason for " + g.Item + " before exporting.";
                if (sensitiveCheck != null && sensitiveCheck(reason))
                    return "The reason for " + g.Item + " looks like it holds a key or password. Remove it before saving.";
            } else if (r.Status == QuoteReviewRules.StatusDeferred) {
                string reason = (r.Reason ?? "").Trim();
                if (!QuoteReviewRules.IsSafeNoteText(reason, QuoteReviewRules.MaxReasonChars))
                    return "Enter a plain written reason for deferring " + g.Item + " before exporting.";
                if (sensitiveCheck != null && sensitiveCheck(reason))
                    return "The reason for " + g.Item + " looks like it holds a key or password. Remove it before saving.";
            } else if (r.Status == QuoteReviewRules.StatusUndecided) {
                if (!String.IsNullOrEmpty(r.Reason))
                    return "An undecided item must not carry a reason.";
            } else {
                return "Invalid review status on " + g.Item + ".";
            }
            foreach (var f in r.Flags) {
                if (!QuoteReviewRules.IsSafeNoteText(f.Note, QuoteReviewRules.MaxNoteChars))
                    return "A discrepancy flag note on " + g.Item + " is not valid.";
                if (sensitiveCheck != null && sensitiveCheck(f.Note))
                    return "A discrepancy flag note on " + g.Item + " looks like it holds a key or password. Remove it before saving.";
                if (f.Scope == "offer") {
                    if (String.IsNullOrEmpty(f.OfferId) || !g.Ids.Contains(f.OfferId, StringComparer.Ordinal))
                        return "A discrepancy flag references an unknown offer on " + g.Item + ".";
                } else if (f.Scope != "item") {
                    return "A discrepancy flag has an unknown scope.";
                }
            }
        }
        return null;
    }

    public string ExportDecisionJson(DateTime utcNow, Func<string, bool> sensitiveCheck) {
        string problem = ValidateForExport(sensitiveCheck);
        if (problem != null) throw new InvalidOperationException(problem);
        int totalGroups, chosen, deferred, undecided, flags, issues;
        SummaryCounts(out totalGroups, out chosen, out deferred, out undecided, out flags, out issues);

        var w = new QuoteJsonWriter();
        w.BeginObject();
        w.Key("version"); w.IntValue(1);
        w.Key("record_type"); w.StringValue("quote_decision_record");
        w.Key("exported_at"); w.StringValue(utcNow.ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ss.fffZ", CultureInfo.InvariantCulture));
        w.Key("report_source"); w.StringValue(Report.ReportSource);
        w.Key("report_version"); w.IntValue(Report.Version);
        w.Key("report_sha256"); w.StringValue(Report.Fingerprint);

        w.Key("summary");
        w.BeginObject();
        w.Key("total_groups"); w.IntValue(totalGroups);
        w.Key("chosen_count"); w.IntValue(chosen);
        w.Key("deferred_count"); w.IntValue(deferred);
        w.Key("undecided_count"); w.IntValue(undecided);
        w.Key("discrepancy_flag_count"); w.IntValue(flags);
        w.Key("report_issue_count"); w.IntValue(issues);
        w.EndObject();

        w.Key("decisions");
        w.BeginArray();
        foreach (var g in Report.Groups) {
            var r = reviews[g.Item];
            bool isChosen = r.Status == QuoteReviewRules.StatusChosen;
            var offer = isChosen ? Report.OffersById[r.ChosenOfferId] : null;
            string reason = r.Status == QuoteReviewRules.StatusUndecided ? "" : (r.Reason ?? "").Trim();
            bool matchesCalc = isChosen && g.Reason == "lowest" && g.Winner != null &&
                String.Equals(offer.Id, g.Winner, StringComparison.Ordinal);

            w.BeginObject();
            w.Key("item"); w.StringValue(g.Item);

            w.Key("calculated");
            w.BeginObject();
            w.Key("reason"); w.StringValue(g.Reason);
            w.Key("winner"); w.StringOrNull(g.Winner);
            w.EndObject();

            w.Key("review");
            w.BeginObject();
            w.Key("status"); w.StringValue(r.Status);
            w.Key("chosen_offer_id"); w.StringOrNull(isChosen ? offer.Id : null);
            w.Key("chosen_supplier"); w.StringOrNull(isChosen ? offer.Supplier : null);
            w.Key("chosen_total"); w.StringOrNull(isChosen ? offer.Total : null);
            w.Key("chosen_currency"); w.StringOrNull(isChosen ? offer.Currency : null);
            w.Key("chosen_source"); w.StringOrNull(isChosen ? offer.Source : null);
            w.Key("chosen_row"); if (isChosen) w.IntValue(offer.Row); else w.NullValue();
            w.Key("matches_calculated_winner"); if (isChosen) w.BoolValue(matchesCalc); else w.NullValue();
            w.Key("reason"); w.StringValue(reason);
            w.EndObject();

            w.Key("discrepancy_flags");
            w.BeginArray();
            foreach (var f in r.Flags) {
                w.BeginObject();
                w.Key("scope"); w.StringValue(f.Scope);
                if (f.Scope == "offer") {
                    var fo = Report.OffersById[f.OfferId];
                    w.Key("offer_id"); w.StringValue(fo.Id);
                    w.Key("source"); w.StringValue(fo.Source);
                    w.Key("row"); w.IntValue(fo.Row);
                } else {
                    w.Key("offer_id"); w.NullValue();
                    w.Key("source"); w.NullValue();
                    w.Key("row"); w.NullValue();
                }
                w.Key("note"); w.StringValue(f.Note);
                w.EndObject();
            }
            w.EndArray();

            w.EndObject();
        }
        w.EndArray();

        w.Key("report_issues");
        w.BeginArray();
        foreach (var issue in Report.Issues) {
            w.BeginObject();
            w.Key("source"); w.StringValue(issue.Source);
            w.Key("row"); if (issue.Row.HasValue) w.IntValue(issue.Row.Value); else w.NullValue();
            w.Key("message"); w.StringValue(issue.Message);
            w.EndObject();
        }
        w.EndArray();

        w.EndObject();
        return w.ToString() + "\n";
    }
}

sealed class QuoteOfferDiff {
    public string Kind; // "unchanged", "changed", "added", "removed"
    public QuoteOffer Previous;
    public QuoteOffer Current;
    public string[] ChangedFields;
}

sealed class QuoteItemDiff {
    public string Kind; // "unchanged", "changed", "added", "removed"
    public string Item;
    public string PreviousItem;
    public QuoteGroup PreviousGroup;
    public QuoteGroup CurrentGroup;
    public QuoteOffer PreviousWinner;
    public QuoteOffer CurrentWinner;
    public bool WinnerChanged;
    public bool ReasonChanged;
    public bool OrderOrIdChanged;
    public bool IssueSourceChanged;
    public bool AmbiguousOffers;
    public QuoteOfferDiff[] OfferDiffs;
    public string[] ChangeNotes;
    public string PriorStatus;
    public string PriorChosenSupplier;
    public string PriorChosenOfferId;
    public string PriorChosenTotal;
    public string PriorChosenCurrency;
    public int PriorFlagCount;
    public bool PriorChoiceInvalidated;
    public bool CanPreservePriorReview;
    public bool MustReReview;
}

sealed class QuoteIssueDiff {
    public string Kind; // "added", "removed"
    public QuoteIssue Issue;
}

sealed class QuoteRevisionComparison {
    public QuoteReport PreviousReport;
    public QuoteReport CurrentReport;
    public bool HashChanged;
    public QuoteItemDiff[] Items;
    public QuoteIssueDiff[] IssueDiffs;
    public int ChangedItemCount;
    public int AddedItemCount;
    public int RemovedItemCount;
    public int UntouchedItemCount;
    public int MustReReviewCount;
    public int InvalidatedChoiceCount;
    public int PreservableItemCount;
}

static class QuoteReviewRules {
    public const int MaxReportBytes = 8 * 1024 * 1024;
    public const int MaxOffers = 10000;
    public const int MaxGroups = 5000;
    public const int MaxIssues = 10000;
    public const int MaxTextChars = 1000;
    public const int MaxMessageChars = 4000;
    public const int MaxReasonChars = 500;
    public const int MaxNoteChars = 500;
    public const int MaxFlagsPerItem = 20;
    public const int MaxJsonDepth = 32;
    public const int MaxProcessArgs = 64;
    public const int MaxProcessArgChars = 4096;
    public const int MaxSafeProcessMessageChars = 260;

    public const string StatusChosen = "chosen";
    public const string StatusDeferred = "deferred";
    public const string StatusUndecided = "undecided";
    public const string OrderWorkbookModule = "freefall.order_workbook";

    static readonly string[] ValidReasons = { "lowest", "tie", "single", "mismatch", "invalid" };
    static readonly string[] ReportKeys = { "version", "offers", "groups", "issues" };
    static readonly string[] OfferKeys = { "id", "supplier", "item", "quantity", "unit_price", "currency", "shipping", "tax", "total", "source", "row" };
    static readonly string[] GroupKeys = { "item", "ids", "winner", "reason" };
    static readonly string[] IssueKeys = { "source", "row", "message" };

    static readonly Regex IdPattern = new Regex(@"\A([1-9][0-9]{0,8}):([1-9][0-9]{0,9})\z", RegexOptions.CultureInvariant);
    static readonly Regex AmountPattern = new Regex(@"\A(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?\z", RegexOptions.CultureInvariant);
    static readonly Regex TotalPattern = new Regex(@"\A(?:0|[1-9][0-9]{0,39})(?:\.[0-9]{1,12})?\z", RegexOptions.CultureInvariant);
    static readonly Regex CurrencyPattern = new Regex(@"\A[A-Z]{3}\z", RegexOptions.CultureInvariant);
    static readonly Regex NonZeroDigit = new Regex(@"[1-9]", RegexOptions.CultureInvariant);
    static readonly Regex SpacesPattern = new Regex(@"\s+", RegexOptions.CultureInvariant);
    static readonly Regex StemBadChars = new Regex(@"[^A-Za-z0-9._-]+", RegexOptions.CultureInvariant);
    static readonly Regex PythonModulePattern = new Regex(@"\A[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*\z", RegexOptions.CultureInvariant);
    static readonly Regex WindowsPathPattern = new Regex(@"(?:[A-Za-z]:\\|\\\\)[^\s""'<>|]+", RegexOptions.CultureInvariant);
    static readonly UTF8Encoding StrictUtf8 = new UTF8Encoding(false, true);

    public static string Sha256Hex(byte[] bytes) {
        if (bytes == null) throw new ArgumentNullException("bytes");
        using (var sha = SHA256.Create()) {
            var hash = sha.ComputeHash(bytes);
            var sb = new StringBuilder(hash.Length * 2);
            for (int i = 0; i < hash.Length; i++) sb.Append(hash[i].ToString("x2", CultureInfo.InvariantCulture));
            return sb.ToString();
        }
    }

    public static bool IsValidSha256Hex(string value) {
        if (value == null || value.Length != 64) return false;
        for (int i = 0; i < value.Length; i++) {
            char c = value[i];
            if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
        }
        return true;
    }

    public static string ShortHash(string sha256) {
        if (String.IsNullOrEmpty(sha256)) return "";
        return sha256.Length > 12 ? sha256.Substring(0, 12) : sha256;
    }

    public static bool IsFreshBytes(string expectedSha256, byte[] currentBytes) {
        if (!IsValidSha256Hex(expectedSha256) || currentBytes == null) return false;
        return String.Equals(expectedSha256, Sha256Hex(currentBytes), StringComparison.Ordinal);
    }

    public static bool IsSafeFieldText(string value, int maxChars) {
        if (String.IsNullOrWhiteSpace(value) || value.Length > maxChars) return false;
        return !HasUnsafeChars(value, false);
    }

    public static bool IsSafeNoteText(string value, int maxChars) {
        if (String.IsNullOrWhiteSpace(value) || value.Length > maxChars) return false;
        return !HasUnsafeChars(value, true);
    }

    static bool HasUnsafeChars(string value, bool allowLineBreaks) {
        for (int i = 0; i < value.Length; i++) {
            char c = value[i];
            if (Char.IsHighSurrogate(c)) {
                if (i + 1 >= value.Length || !Char.IsLowSurrogate(value[i + 1])) return true;
                i++;
                continue;
            }
            if (Char.IsLowSurrogate(c)) return true;
            if (c <= 0x1F) {
                if (allowLineBreaks && (c == '\t' || c == '\n' || c == '\r')) continue;
                return true;
            }
            if ((c >= 0x7F && c <= 0x9F) || c == '\u2028' || c == '\u2029' ||
                (c >= '\u202A' && c <= '\u202E') || (c >= '\u2066' && c <= '\u2069') ||
                c == '\uFFFE' || c == '\uFFFF')
                return true;
        }
        return false;
    }

    public static bool IsSafeFileName(string value) {
        if (!IsSafeFieldText(value, 255)) return false;
        if (value == "." || value == ".." || value != value.Trim()) return false;
        return value.IndexOf('/') < 0 && value.IndexOf('\\') < 0 && value.IndexOf(':') < 0;
    }

    public static string SafeFileNameOnly(string pathOrName) {
        if (String.IsNullOrWhiteSpace(pathOrName)) throw new FormatException("Report file name is missing.");
        string trimmed = pathOrName.TrimEnd('\\', '/');
        int slash = Math.Max(trimmed.LastIndexOf('\\'), trimmed.LastIndexOf('/'));
        string name = slash >= 0 ? trimmed.Substring(slash + 1) : trimmed;
        if (!IsSafeFileName(name)) throw new FormatException("Report file name is not valid.");
        return name;
    }

    static string SanitizeFileStem(string reportFileName) {
        string baseName = "quote_report";
        if (!String.IsNullOrWhiteSpace(reportFileName)) {
            string name = reportFileName;
            if (name.EndsWith(".json", StringComparison.OrdinalIgnoreCase))
                name = name.Substring(0, name.Length - 5);
            name = StemBadChars.Replace(name, "_").Trim('.', '_', '-');
            if (name.Length > 64) name = name.Substring(0, 64);
            if (!String.IsNullOrEmpty(name)) baseName = name;
        }
        return baseName;
    }

    public static string SuggestExportFileName(string reportFileName) {
        string baseName = SanitizeFileStem(reportFileName);
        string candidate = baseName + "_decisions.json";
        if (String.Equals(candidate, reportFileName, StringComparison.OrdinalIgnoreCase))
            candidate = baseName + "_review.json";
        return candidate;
    }

    public static string SuggestWorkbookFileName(string reportFileName) {
        return SanitizeFileStem(reportFileName) + "_shortlist.xlsx";
    }

    public static bool IsValidPythonModuleName(string moduleName) {
        return !String.IsNullOrEmpty(moduleName) && moduleName.Length <= 128 &&
            PythonModulePattern.IsMatch(moduleName);
    }

    public static bool IsSafeProcessArgument(string value) {
        if (value == null || value.Length > MaxProcessArgChars) return false;
        for (int i = 0; i < value.Length; i++) {
            char c = value[i];
            if (c == '\0' || c == '\r' || c == '\n') return false;
        }
        return true;
    }

    // Builds CLI arguments for #305: --report <report> --decisions <decisions> --out <out>.
    // Never passes --allow-unbound-legacy.
    public static string[] BuildOrderWorkbookModuleArgs(string reportPath, string decisionsPath, string outPath) {
        if (String.IsNullOrWhiteSpace(reportPath) || !IsSafeProcessArgument(reportPath))
            throw new ArgumentException("Invalid report path argument.");
        if (String.IsNullOrWhiteSpace(decisionsPath) || !IsSafeProcessArgument(decisionsPath))
            throw new ArgumentException("Invalid decision path argument.");
        if (String.IsNullOrWhiteSpace(outPath) || !IsSafeProcessArgument(outPath))
            throw new ArgumentException("Invalid workbook output path argument.");
        return new[] {
            "--report", reportPath,
            "--decisions", decisionsPath,
            "--out", outPath
        };
    }

    public static bool IsModuleMissingStderr(string stderr, string moduleName) {
        if (String.IsNullOrWhiteSpace(stderr) || String.IsNullOrWhiteSpace(moduleName)) return false;
        if (stderr.IndexOf("No module named", StringComparison.OrdinalIgnoreCase) < 0) return false;
        if (stderr.IndexOf(moduleName, StringComparison.OrdinalIgnoreCase) >= 0) return true;
        int dot = moduleName.IndexOf('.');
        if (dot > 0) {
            string top = moduleName.Substring(0, dot);
            if (stderr.IndexOf("No module named '" + top + "'", StringComparison.OrdinalIgnoreCase) >= 0 ||
                stderr.IndexOf("No module named " + top, StringComparison.OrdinalIgnoreCase) >= 0)
                return true;
        }
        return false;
    }

    public static bool HasUnverifiedMarker(string stdout, string stderr) {
        if (!String.IsNullOrEmpty(stdout) && stdout.IndexOf("UNVERIFIED", StringComparison.OrdinalIgnoreCase) >= 0)
            return true;
        if (!String.IsNullOrEmpty(stderr) && stderr.IndexOf("UNVERIFIED", StringComparison.OrdinalIgnoreCase) >= 0)
            return true;
        return false;
    }

    // Converts untrusted child stderr/stdout into a short, safe single-line UI message.
    // Never exposes tracebacks, full folder paths, control characters or secrets.
    public static string SanitizeProcessMessage(string raw, Func<string, bool> sensitiveCheck, string fallback) {
        if (String.IsNullOrWhiteSpace(raw)) return fallback;
        if (raw.IndexOf("Traceback (most recent call last)", StringComparison.OrdinalIgnoreCase) >= 0 ||
            raw.IndexOf("  File \"", StringComparison.Ordinal) >= 0)
            return fallback;
        var lines = raw.Replace("\r\n", "\n").Replace('\r', '\n').Split('\n');
        var kept = new List<string>();
        foreach (string rawLine in lines) {
            string line = rawLine.Trim();
            if (line.Length == 0) continue;
            if (String.Equals(line, "Refused; no workbook was written:", StringComparison.OrdinalIgnoreCase) ||
                String.Equals(line, "Refused:", StringComparison.OrdinalIgnoreCase))
                continue;
            if (line.StartsWith("- ", StringComparison.Ordinal))
                line = line.Substring(2).Trim();
            if (line.Length == 0) continue;
            kept.Add(line);
        }
        if (kept.Count == 0) return fallback;
        string joined = String.Join(" ", kept);
        var clean = new StringBuilder(joined.Length);
        for (int i = 0; i < joined.Length; i++) {
            char c = joined[i];
            if (c < 0x20 || (c >= 0x7F && c <= 0x9F) || c == '\u2028' || c == '\u2029' ||
                (c >= '\u202A' && c <= '\u202E') || (c >= '\u2066' && c <= '\u2069') ||
                c == '\uFFFE' || c == '\uFFFF' || Char.IsSurrogate(c)) {
                clean.Append(' ');
            } else {
                clean.Append(c);
            }
        }
        string redacted = WindowsPathPattern.Replace(clean.ToString(), "local file");
        redacted = SpacesPattern.Replace(redacted, " ").Trim();
        if (redacted.Length == 0) return fallback;
        if (sensitiveCheck != null && sensitiveCheck(redacted)) return fallback;
        if (redacted.Length > MaxSafeProcessMessageChars) {
            int cut = redacted.LastIndexOf(' ', MaxSafeProcessMessageChars - 1);
            if (cut < MaxSafeProcessMessageChars / 2) cut = MaxSafeProcessMessageChars - 1;
            redacted = redacted.Substring(0, cut).TrimEnd('.', ',', ';', ':') + ".";
        }
        return redacted;
    }

    public static string ItemKey(string item) {
        return SpacesPattern.Replace(item.Trim(), " ").ToLowerInvariant();
    }

    public static string ReasonLabel(string reason) {
        if (reason == "lowest") return "Calculated lowest";
        if (reason == "tie") return "Tie";
        if (reason == "single") return "Single offer";
        if (reason == "mismatch") return "Currency or quantity mismatch";
        if (reason == "invalid") return "Invalid offers";
        return reason ?? "";
    }

    public static bool IsDisputeReason(string reason) {
        return reason != "lowest";
    }

    public static QuoteReport ParseReportBytes(byte[] bytes, string reportFileName) {
        if (bytes == null || bytes.Length == 0)
            throw new FormatException("The selected report file is empty.");
        if (bytes.Length > MaxReportBytes)
            throw new FormatException("The selected report file is larger than 8 MB.");
        string fileName = SafeFileNameOnly(reportFileName);
        int start = bytes.Length >= 3 && bytes[0] == 0xEF && bytes[1] == 0xBB && bytes[2] == 0xBF ? 3 : 0;
        string text;
        try {
            text = StrictUtf8.GetString(bytes, start, bytes.Length - start);
        } catch (DecoderFallbackException) {
            throw new FormatException("The selected report file is not valid UTF-8.");
        }
        if (text.IndexOf('\0') >= 0)
            throw new FormatException("The selected report file contains invalid control bytes.");

        object rootObj = QuoteJsonParser.Parse(text, MaxJsonDepth);
        var root = RequireObject(rootObj, ReportKeys, "report");
        int version = RequireInt(root["version"], "version", 1, 1);
        var rawOffers = RequireArray(root["offers"], "offers", MaxOffers);
        var rawGroups = RequireArray(root["groups"], "groups", MaxGroups);
        var rawIssues = RequireArray(root["issues"], "issues", MaxIssues);

        var offers = new List<QuoteOffer>(rawOffers.Count);
        var offersById = new Dictionary<string, QuoteOffer>(StringComparer.Ordinal);
        var sourceByOrdinal = new Dictionary<string, string>(StringComparer.Ordinal);

        for (int i = 0; i < rawOffers.Count; i++) {
            string p = "offer " + (i + 1);
            var obj = RequireObject(rawOffers[i], OfferKeys, p);
            string id = RequireString(obj["id"], p + " id");
            var m = IdPattern.Match(id);
            if (!m.Success) throw new FormatException("Offer id must look like 1:2.");
            if (offersById.ContainsKey(id)) throw new FormatException("Duplicate offer id " + id + ".");

            string supplier = RequireFieldText(obj["supplier"], p + " supplier");
            string item = RequireFieldText(obj["item"], p + " item");
            int quantity = RequireInt(obj["quantity"], p + " quantity", 1, 999999999);
            string unitPrice = RequireString(obj["unit_price"], p + " unit price");
            string shipping = RequireString(obj["shipping"], p + " shipping");
            string tax = RequireString(obj["tax"], p + " tax");
            string currency = RequireString(obj["currency"], p + " currency");
            string total = RequireString(obj["total"], p + " total");
            string source = RequireString(obj["source"], p + " source");
            int row = RequireInt(obj["row"], p + " row", 1, Int32.MaxValue);

            if (!IsSafeFileName(source)) throw new FormatException("Offer source must be a file name only.");
            if (!AmountPattern.IsMatch(unitPrice) || !NonZeroDigit.IsMatch(unitPrice))
                throw new FormatException("Offer unit price must be a decimal string above zero.");
            if (!AmountPattern.IsMatch(shipping))
                throw new FormatException("Offer shipping must be a plain decimal string.");
            if (!AmountPattern.IsMatch(tax))
                throw new FormatException("Offer tax must be a plain decimal string.");
            if (!CurrencyPattern.IsMatch(currency))
                throw new FormatException("Offer currency must be three capital letters.");
            if (!TotalPattern.IsMatch(total))
                throw new FormatException("Offer total must be a plain decimal string.");
            if (row.ToString(CultureInfo.InvariantCulture) != m.Groups[2].Value)
                throw new FormatException("Offer row does not match offer id " + id + ".");

            string ordinal = m.Groups[1].Value;
            string existingSource;
            if (sourceByOrdinal.TryGetValue(ordinal, out existingSource)) {
                if (!String.Equals(existingSource, source, StringComparison.Ordinal))
                    throw new FormatException("Input ordinal " + ordinal + " names more than one source file.");
            } else {
                sourceByOrdinal[ordinal] = source;
            }

            var offer = new QuoteOffer {
                Id = id,
                Supplier = supplier,
                Item = item,
                Quantity = quantity,
                UnitPrice = unitPrice,
                Currency = currency,
                Shipping = shipping,
                Tax = tax,
                Total = total,
                Source = source,
                Row = row
            };
            offers.Add(offer);
            offersById[id] = offer;
        }

        var groups = new List<QuoteGroup>(rawGroups.Count);
        var seenItems = new HashSet<string>(StringComparer.Ordinal);
        var offerAssigned = new HashSet<string>(StringComparer.Ordinal);

        for (int g = 0; g < rawGroups.Count; g++) {
            string p = "group " + (g + 1);
            var obj = RequireObject(rawGroups[g], GroupKeys, p);
            string item = RequireFieldText(obj["item"], p + " item");
            string key = ItemKey(item);
            if (!seenItems.Add(key))
                throw new FormatException("Item appears in more than one group.");

            string reason = RequireString(obj["reason"], p + " reason");
            if (!ValidReasons.Contains(reason, StringComparer.Ordinal))
                throw new FormatException("Group reason is not supported.");

            var rawIds = RequireArray(obj["ids"], p + " ids", MaxOffers);
            var ids = new List<string>(rawIds.Count);
            var localIds = new HashSet<string>(StringComparer.Ordinal);
            string firstCurrency = null;
            int firstQty = 0;
            bool comparable = true;

            for (int k = 0; k < rawIds.Count; k++) {
                string oid = RequireString(rawIds[k], p + " offer id");
                if (!localIds.Add(oid))
                    throw new FormatException("Group lists an offer twice.");
                QuoteOffer offer;
                if (!offersById.TryGetValue(oid, out offer))
                    throw new FormatException("Group references an unknown offer.");
                if (ItemKey(offer.Item) != key)
                    throw new FormatException("Offer item does not match its group.");
                if (!offerAssigned.Add(oid))
                    throw new FormatException("Offer appears in more than one group.");
                if (k == 0) {
                    firstCurrency = offer.Currency;
                    firstQty = offer.Quantity;
                } else if (offer.Currency != firstCurrency || offer.Quantity != firstQty) {
                    comparable = false;
                }
                ids.Add(oid);
            }

            string winner = null;
            if (obj["winner"] != null) {
                winner = RequireString(obj["winner"], p + " winner");
            }

            if (reason == "lowest") {
                if (ids.Count < 2 || winner == null || !localIds.Contains(winner))
                    throw new FormatException("Lowest group requires at least two offers and a winner from its offers.");
                if (!comparable)
                    throw new FormatException("Lowest group cannot mix currencies or quantities.");
            } else {
                if (winner != null)
                    throw new FormatException("Winner must be null unless reason is lowest.");
                if (reason == "tie" && (ids.Count < 2 || !comparable))
                    throw new FormatException("Tie group requires at least two comparable offers.");
                if (reason == "single" && ids.Count != 1)
                    throw new FormatException("Single group requires exactly one offer.");
                if (reason == "mismatch" && ids.Count < 1)
                    throw new FormatException("Mismatch group requires at least one offer.");
            }

            groups.Add(new QuoteGroup {
                Item = item,
                Ids = ids.ToArray(),
                Winner = winner,
                Reason = reason
            });
        }

        if (offerAssigned.Count != offers.Count)
            throw new FormatException("Every offer must belong to a group.");

        var issues = new List<QuoteIssue>(rawIssues.Count);
        for (int j = 0; j < rawIssues.Count; j++) {
            string p = "issue " + (j + 1);
            var obj = RequireObject(rawIssues[j], IssueKeys, p);
            string source = RequireString(obj["source"], p + " source");
            if (!IsSafeFileName(source))
                throw new FormatException("Issue source must be a file name only.");
            int? row = null;
            if (obj["row"] != null)
                row = RequireInt(obj["row"], p + " row", 1, Int32.MaxValue);
            string message = RequireString(obj["message"], p + " message");
            if (!IsSafeNoteText(message, MaxMessageChars))
                throw new FormatException("Issue message is missing or contains invalid characters.");
            issues.Add(new QuoteIssue { Source = source, Row = row, Message = message });
        }

        return new QuoteReport {
            Version = version,
            ReportSource = fileName,
            Fingerprint = Sha256Hex(bytes),
            Offers = offers.ToArray(),
            Groups = groups.ToArray(),
            Issues = issues.ToArray(),
            OffersById = offersById
        };
    }

    static Dictionary<string, object> RequireObject(object value, string[] exactKeys, string label) {
        var obj = value as Dictionary<string, object>;
        if (obj == null) throw new FormatException("Expected a JSON object for " + label + ".");
        if (obj.Count != exactKeys.Length)
            throw new FormatException("Unexpected fields in " + label + ".");
        for (int i = 0; i < exactKeys.Length; i++) {
            if (!obj.ContainsKey(exactKeys[i]))
                throw new FormatException("Missing required field in " + label + ".");
        }
        return obj;
    }

    static List<object> RequireArray(object value, string label, int maxCount) {
        var list = value as List<object>;
        if (list == null) throw new FormatException("Expected a JSON list for " + label + ".");
        if (list.Count > maxCount) throw new FormatException("Too many entries in " + label + ".");
        return list;
    }

    static string RequireString(object value, string label) {
        var s = value as string;
        if (s == null) throw new FormatException("Expected text for " + label + ".");
        return s;
    }

    static string RequireFieldText(object value, string label) {
        string s = RequireString(value, label);
        if (!IsSafeFieldText(s, MaxTextChars))
            throw new FormatException("Invalid text in " + label + ".");
        return s;
    }

    static int RequireInt(object value, string label, int min, int max) {
        if (!(value is long)) throw new FormatException("Expected a whole number for " + label + ".");
        long n = (long)value;
        if (n < min || n > max) throw new FormatException("Number out of range for " + label + ".");
        return (int)n;
    }

    public static bool OffersExactEqual(QuoteOffer a, QuoteOffer b) {
        if (ReferenceEquals(a, b)) return true;
        if (a == null || b == null) return false;
        return String.Equals(a.Id, b.Id, StringComparison.Ordinal) &&
            String.Equals(a.Supplier, b.Supplier, StringComparison.Ordinal) &&
            String.Equals(a.Item, b.Item, StringComparison.Ordinal) &&
            a.Quantity == b.Quantity &&
            String.Equals(a.UnitPrice, b.UnitPrice, StringComparison.Ordinal) &&
            String.Equals(a.Currency, b.Currency, StringComparison.Ordinal) &&
            String.Equals(a.Shipping, b.Shipping, StringComparison.Ordinal) &&
            String.Equals(a.Tax, b.Tax, StringComparison.Ordinal) &&
            String.Equals(a.Total, b.Total, StringComparison.Ordinal) &&
            String.Equals(a.Source, b.Source, StringComparison.Ordinal) &&
            a.Row == b.Row;
    }

    static string OfferContentSignature(QuoteOffer o) {
        return o.Supplier + "\0" + o.Item + "\0" + o.Quantity.ToString(CultureInfo.InvariantCulture) + "\0" +
            o.UnitPrice + "\0" + o.Currency + "\0" + o.Shipping + "\0" + o.Tax + "\0" + o.Total + "\0" + o.Source;
    }

    static bool HasAmbiguousOffers(QuoteOffer[] offers) {
        var seen = new HashSet<string>(StringComparer.Ordinal);
        for (int i = 0; i < offers.Length; i++) {
            if (!seen.Add(OfferContentSignature(offers[i]))) return true;
        }
        return false;
    }

    static string IssueSignature(QuoteIssue issue) {
        string rowPart = issue.Row.HasValue ? issue.Row.Value.ToString(CultureInfo.InvariantCulture) : "";
        return issue.Source + "\0" + rowPart + "\0" + issue.Message;
    }

    static string[] DescribeOfferFieldChanges(QuoteOffer prev, QuoteOffer curr) {
        var changes = new List<string>();
        if (!String.Equals(prev.Id, curr.Id, StringComparison.Ordinal))
            changes.Add("Offer ID " + prev.Id + " -> " + curr.Id);
        if (!String.Equals(prev.Source, curr.Source, StringComparison.Ordinal))
            changes.Add("Source " + prev.Source + " -> " + curr.Source);
        if (prev.Row != curr.Row)
            changes.Add("Row " + prev.Row.ToString(CultureInfo.InvariantCulture) + " -> " + curr.Row.ToString(CultureInfo.InvariantCulture));
        if (!String.Equals(prev.Item, curr.Item, StringComparison.Ordinal))
            changes.Add("Item label " + prev.Item + " -> " + curr.Item);
        if (prev.Quantity != curr.Quantity)
            changes.Add("Quantity " + prev.Quantity.ToString(CultureInfo.InvariantCulture) + " -> " + curr.Quantity.ToString(CultureInfo.InvariantCulture));
        if (!String.Equals(prev.UnitPrice, curr.UnitPrice, StringComparison.Ordinal))
            changes.Add("Unit price " + prev.UnitPrice + " -> " + curr.UnitPrice);
        if (!String.Equals(prev.Currency, curr.Currency, StringComparison.Ordinal))
            changes.Add("Currency " + prev.Currency + " -> " + curr.Currency);
        if (!String.Equals(prev.Shipping, curr.Shipping, StringComparison.Ordinal))
            changes.Add("Shipping " + prev.Shipping + " -> " + curr.Shipping);
        if (!String.Equals(prev.Tax, curr.Tax, StringComparison.Ordinal))
            changes.Add("Tax " + prev.Tax + " -> " + curr.Tax);
        if (!String.Equals(prev.Total, curr.Total, StringComparison.Ordinal))
            changes.Add("Total " + prev.Total + " -> " + curr.Total);
        return changes.ToArray();
    }

    static QuoteOfferDiff[] BuildOfferDiffs(QuoteOffer[] prevOffers, QuoteOffer[] currOffers, out bool anyRowOrIdChanged, out bool anyIdReusedByDifferentSupplier) {
        bool[] prevUsed = new bool[prevOffers.Length];
        bool[] currUsed = new bool[currOffers.Length];
        var diffs = new List<QuoteOfferDiff>();
        anyRowOrIdChanged = false;
        anyIdReusedByDifferentSupplier = false;

        // Pass 1: exact match on every field.
        for (int ci = 0; ci < currOffers.Length; ci++) {
            for (int pi = 0; pi < prevOffers.Length; pi++) {
                if (prevUsed[pi]) continue;
                if (OffersExactEqual(prevOffers[pi], currOffers[ci])) {
                    prevUsed[pi] = true;
                    currUsed[ci] = true;
                    diffs.Add(new QuoteOfferDiff {
                        Kind = "unchanged",
                        Previous = prevOffers[pi],
                        Current = currOffers[ci],
                        ChangedFields = new string[0]
                    });
                    break;
                }
            }
        }

        // Pass 2: same supplier, source, row and offer ID (values changed).
        for (int ci = 0; ci < currOffers.Length; ci++) {
            if (currUsed[ci]) continue;
            var co = currOffers[ci];
            for (int pi = 0; pi < prevOffers.Length; pi++) {
                if (prevUsed[pi]) continue;
                var po = prevOffers[pi];
                if (String.Equals(po.Id, co.Id, StringComparison.Ordinal) &&
                    String.Equals(po.Supplier, co.Supplier, StringComparison.Ordinal) &&
                    String.Equals(po.Source, co.Source, StringComparison.Ordinal) &&
                    po.Row == co.Row) {
                    prevUsed[pi] = true;
                    currUsed[ci] = true;
                    diffs.Add(new QuoteOfferDiff {
                        Kind = "changed",
                        Previous = po,
                        Current = co,
                        ChangedFields = DescribeOfferFieldChanges(po, co)
                    });
                    break;
                }
            }
        }

        // Pass 3: unique remaining match on same supplier and source (reordered row).
        for (int ci = 0; ci < currOffers.Length; ci++) {
            if (currUsed[ci]) continue;
            var co = currOffers[ci];
            int currMatches = 0;
            for (int cj = 0; cj < currOffers.Length; cj++) {
                if (!currUsed[cj] &&
                    String.Equals(currOffers[cj].Supplier, co.Supplier, StringComparison.Ordinal) &&
                    String.Equals(currOffers[cj].Source, co.Source, StringComparison.Ordinal))
                    currMatches++;
            }
            if (currMatches != 1) continue;
            int prevMatchIndex = -1;
            int prevMatches = 0;
            for (int pi = 0; pi < prevOffers.Length; pi++) {
                if (!prevUsed[pi] &&
                    String.Equals(prevOffers[pi].Supplier, co.Supplier, StringComparison.Ordinal) &&
                    String.Equals(prevOffers[pi].Source, co.Source, StringComparison.Ordinal)) {
                    prevMatchIndex = pi;
                    prevMatches++;
                }
            }
            if (prevMatches == 1 && prevMatchIndex >= 0) {
                var po = prevOffers[prevMatchIndex];
                prevUsed[prevMatchIndex] = true;
                currUsed[ci] = true;
                anyRowOrIdChanged = true;
                diffs.Add(new QuoteOfferDiff {
                    Kind = "changed",
                    Previous = po,
                    Current = co,
                    ChangedFields = DescribeOfferFieldChanges(po, co)
                });
            }
        }

        // Pass 4: unique remaining match on same supplier (moved source file).
        for (int ci = 0; ci < currOffers.Length; ci++) {
            if (currUsed[ci]) continue;
            var co = currOffers[ci];
            int currMatches = 0;
            for (int cj = 0; cj < currOffers.Length; cj++) {
                if (!currUsed[cj] && String.Equals(currOffers[cj].Supplier, co.Supplier, StringComparison.Ordinal))
                    currMatches++;
            }
            if (currMatches != 1) continue;
            int prevMatchIndex = -1;
            int prevMatches = 0;
            for (int pi = 0; pi < prevOffers.Length; pi++) {
                if (!prevUsed[pi] && String.Equals(prevOffers[pi].Supplier, co.Supplier, StringComparison.Ordinal)) {
                    prevMatchIndex = pi;
                    prevMatches++;
                }
            }
            if (prevMatches == 1 && prevMatchIndex >= 0) {
                var po = prevOffers[prevMatchIndex];
                prevUsed[prevMatchIndex] = true;
                currUsed[ci] = true;
                if (!String.Equals(po.Id, co.Id, StringComparison.Ordinal) || po.Row != co.Row)
                    anyRowOrIdChanged = true;
                diffs.Add(new QuoteOfferDiff {
                    Kind = "changed",
                    Previous = po,
                    Current = co,
                    ChangedFields = DescribeOfferFieldChanges(po, co)
                });
            }
        }

        // Remaining unmatched offers: removed (missing) and added suppliers/offers.
        for (int pi = 0; pi < prevOffers.Length; pi++) {
            if (prevUsed[pi]) continue;
            diffs.Add(new QuoteOfferDiff {
                Kind = "removed",
                Previous = prevOffers[pi],
                Current = null,
                ChangedFields = new string[0]
            });
        }
        for (int ci = 0; ci < currOffers.Length; ci++) {
            if (currUsed[ci]) continue;
            diffs.Add(new QuoteOfferDiff {
                Kind = "added",
                Previous = null,
                Current = currOffers[ci],
                ChangedFields = new string[0]
            });
        }

        // Detect offer ID reuse across different suppliers (reordered rows).
        var prevSupplierById = new Dictionary<string, string>(StringComparer.Ordinal);
        for (int pi = 0; pi < prevOffers.Length; pi++) prevSupplierById[prevOffers[pi].Id] = prevOffers[pi].Supplier;
        for (int ci = 0; ci < currOffers.Length; ci++) {
            string oldSupplier;
            if (prevSupplierById.TryGetValue(currOffers[ci].Id, out oldSupplier) &&
                !String.Equals(oldSupplier, currOffers[ci].Supplier, StringComparison.Ordinal)) {
                anyIdReusedByDifferentSupplier = true;
                anyRowOrIdChanged = true;
                break;
            }
        }

        return diffs.ToArray();
    }

    public static QuoteRevisionComparison CompareRevision(QuoteReviewState previousState, QuoteReport currentReport) {
        if (previousState == null) throw new ArgumentNullException("previousState");
        if (currentReport == null) throw new ArgumentNullException("currentReport");

        var prevReport = previousState.Report;
        bool hashChanged = !String.Equals(prevReport.Fingerprint, currentReport.Fingerprint, StringComparison.Ordinal);

        // Compare report issues using 1-to-1 multiset matching.
        var issueDiffs = new List<QuoteIssueDiff>();
        var changedIssueSources = new HashSet<string>(StringComparer.Ordinal);
        var currIssueUsed = new bool[currentReport.Issues.Length];
        for (int pi = 0; pi < prevReport.Issues.Length; pi++) {
            string pSig = IssueSignature(prevReport.Issues[pi]);
            bool matched = false;
            for (int ci = 0; ci < currentReport.Issues.Length; ci++) {
                if (!currIssueUsed[ci] && String.Equals(pSig, IssueSignature(currentReport.Issues[ci]), StringComparison.Ordinal)) {
                    currIssueUsed[ci] = true;
                    matched = true;
                    break;
                }
            }
            if (!matched) {
                issueDiffs.Add(new QuoteIssueDiff { Kind = "removed", Issue = prevReport.Issues[pi] });
                changedIssueSources.Add(prevReport.Issues[pi].Source);
            }
        }
        for (int ci = 0; ci < currentReport.Issues.Length; ci++) {
            if (!currIssueUsed[ci]) {
                issueDiffs.Add(new QuoteIssueDiff { Kind = "added", Issue = currentReport.Issues[ci] });
                changedIssueSources.Add(currentReport.Issues[ci].Source);
            }
        }

        var prevGroupsByKey = new Dictionary<string, QuoteGroup>(StringComparer.Ordinal);
        foreach (var g in prevReport.Groups) prevGroupsByKey[ItemKey(g.Item)] = g;
        var currGroupsByKey = new Dictionary<string, QuoteGroup>(StringComparer.Ordinal);
        foreach (var g in currentReport.Groups) currGroupsByKey[ItemKey(g.Item)] = g;

        var itemDiffs = new List<QuoteItemDiff>();
        int changedCount = 0;
        int addedCount = 0;
        int removedCount = 0;
        int untouchedCount = 0;
        int mustReReviewCount = 0;
        int invalidatedCount = 0;
        int preservableCount = 0;

        foreach (var currGroup in currentReport.Groups) {
            string key = ItemKey(currGroup.Item);
            QuoteGroup prevGroup;
            var currOffers = currGroup.Ids.Select(id => currentReport.OffersById[id]).ToArray();
            QuoteOffer currWinner = currGroup.Winner != null ? currentReport.OffersById[currGroup.Winner] : null;

            if (!prevGroupsByKey.TryGetValue(key, out prevGroup)) {
                var addedOfferDiffs = currOffers.Select(o => new QuoteOfferDiff {
                    Kind = "added",
                    Previous = null,
                    Current = o,
                    ChangedFields = new string[0]
                }).ToArray();
                itemDiffs.Add(new QuoteItemDiff {
                    Kind = "added",
                    Item = currGroup.Item,
                    PreviousItem = null,
                    PreviousGroup = null,
                    CurrentGroup = currGroup,
                    PreviousWinner = null,
                    CurrentWinner = currWinner,
                    WinnerChanged = currWinner != null,
                    ReasonChanged = true,
                    OrderOrIdChanged = false,
                    IssueSourceChanged = currOffers.Any(o => changedIssueSources.Contains(o.Source)),
                    AmbiguousOffers = HasAmbiguousOffers(currOffers),
                    OfferDiffs = addedOfferDiffs,
                    ChangeNotes = new[] { "New item added in revised report." },
                    PriorStatus = StatusUndecided,
                    PriorChosenSupplier = null,
                    PriorChosenOfferId = null,
                    PriorChosenTotal = null,
                    PriorChosenCurrency = null,
                    PriorFlagCount = 0,
                    PriorChoiceInvalidated = false,
                    CanPreservePriorReview = false,
                    MustReReview = true
                });
                addedCount++;
                mustReReviewCount++;
                continue;
            }

            var prevOffers = prevGroup.Ids.Select(id => prevReport.OffersById[id]).ToArray();
            QuoteOffer prevWinner = prevGroup.Winner != null ? prevReport.OffersById[prevGroup.Winner] : null;
            var priorReview = previousState.ReviewFor(prevGroup.Item);
            var priorChosen = previousState.ChosenOfferFor(prevGroup.Item);
            bool hadPriorWork = priorReview.Status != StatusUndecided || priorReview.Flags.Count > 0;

            bool sameItemText = String.Equals(prevGroup.Item, currGroup.Item, StringComparison.Ordinal);
            bool sameReason = String.Equals(prevGroup.Reason, currGroup.Reason, StringComparison.Ordinal);
            bool sameWinnerId = String.Equals(prevGroup.Winner, currGroup.Winner, StringComparison.Ordinal);
            bool exactOffersInOrder = prevOffers.Length == currOffers.Length;
            if (exactOffersInOrder) {
                for (int k = 0; k < prevOffers.Length; k++) {
                    if (!OffersExactEqual(prevOffers[k], currOffers[k])) {
                        exactOffersInOrder = false;
                        break;
                    }
                }
            }

            bool issueSourceChanged = prevOffers.Any(o => changedIssueSources.Contains(o.Source)) ||
                currOffers.Any(o => changedIssueSources.Contains(o.Source));
            bool ambiguousOffers = HasAmbiguousOffers(prevOffers) || HasAmbiguousOffers(currOffers);

            bool anyRowOrIdChanged;
            bool anyIdReusedByDifferentSupplier;
            var offerDiffs = BuildOfferDiffs(prevOffers, currOffers, out anyRowOrIdChanged, out anyIdReusedByDifferentSupplier);

            bool allOffersUnchangedOutOfOrder = !exactOffersInOrder &&
                prevOffers.Length == currOffers.Length &&
                offerDiffs.Length == currOffers.Length &&
                offerDiffs.All(d => d.Kind == "unchanged");
            bool orderOrIdChanged = anyRowOrIdChanged || allOffersUnchangedOutOfOrder;
            bool winnerChanged = (prevWinner == null) != (currWinner == null) ||
                (prevWinner != null && !OffersExactEqual(prevWinner, currWinner));
            bool reasonChanged = !sameReason;
            bool isAffected = !sameItemText || reasonChanged || !sameWinnerId || !exactOffersInOrder || issueSourceChanged;

            var notes = new List<string>();
            if (!sameItemText)
                notes.Add("Item label changed from " + prevGroup.Item + " to " + currGroup.Item + ".");
            if (reasonChanged)
                notes.Add("Calculated comparison status changed.");
            if (winnerChanged)
                notes.Add("Calculated winner changed.");
            if (anyIdReusedByDifferentSupplier)
                notes.Add("Offer ID values shifted to different suppliers or rows; choices are never carried by ID.");
            else if (orderOrIdChanged)
                notes.Add("Offer rows or ID values changed; choices are never carried across reordered rows.");

            int changedOffers = offerDiffs.Count(d => d.Kind == "changed");
            int addedOffers = offerDiffs.Count(d => d.Kind == "added");
            int removedOffers = offerDiffs.Count(d => d.Kind == "removed");
            if (changedOffers > 0)
                notes.Add(changedOffers + (changedOffers == 1 ? " offer changed." : " offers changed."));
            if (addedOffers > 0)
                notes.Add(addedOffers + (addedOffers == 1 ? " supplier offer added." : " supplier offers added."));
            if (removedOffers > 0)
                notes.Add(removedOffers + (removedOffers == 1 ? " supplier offer missing." : " supplier offers missing."));
            if (issueSourceChanged)
                notes.Add("Report issues changed for a source file used by this item.");
            if (isAffected && !winnerChanged && !reasonChanged && currWinner != null)
                notes.Add("Calculated winner is unchanged, but another offer or source changed; fresh review is required.");
            if (ambiguousOffers && !isAffected)
                notes.Add("Multiple identical offers exist; fresh review is required.");

            bool canPreserve = !isAffected && !ambiguousOffers && hadPriorWork;
            bool invalidated = hadPriorWork && !canPreserve;
            bool mustReReview = isAffected || (ambiguousOffers && hadPriorWork);

            itemDiffs.Add(new QuoteItemDiff {
                Kind = isAffected ? "changed" : "unchanged",
                Item = currGroup.Item,
                PreviousItem = prevGroup.Item,
                PreviousGroup = prevGroup,
                CurrentGroup = currGroup,
                PreviousWinner = prevWinner,
                CurrentWinner = currWinner,
                WinnerChanged = winnerChanged,
                ReasonChanged = reasonChanged,
                OrderOrIdChanged = orderOrIdChanged,
                IssueSourceChanged = issueSourceChanged,
                AmbiguousOffers = ambiguousOffers,
                OfferDiffs = offerDiffs,
                ChangeNotes = notes.ToArray(),
                PriorStatus = priorReview.Status,
                PriorChosenSupplier = priorChosen != null ? priorChosen.Supplier : null,
                PriorChosenOfferId = priorChosen != null ? priorChosen.Id : null,
                PriorChosenTotal = priorChosen != null ? priorChosen.Total : null,
                PriorChosenCurrency = priorChosen != null ? priorChosen.Currency : null,
                PriorFlagCount = priorReview.Flags.Count,
                PriorChoiceInvalidated = invalidated,
                CanPreservePriorReview = canPreserve,
                MustReReview = mustReReview
            });

            if (isAffected) changedCount++;
            else untouchedCount++;
            if (mustReReview) mustReReviewCount++;
            if (invalidated) invalidatedCount++;
            if (canPreserve) preservableCount++;
        }

        foreach (var prevGroup in prevReport.Groups) {
            string key = ItemKey(prevGroup.Item);
            if (currGroupsByKey.ContainsKey(key)) continue;
            var prevOffers = prevGroup.Ids.Select(id => prevReport.OffersById[id]).ToArray();
            QuoteOffer prevWinner = prevGroup.Winner != null ? prevReport.OffersById[prevGroup.Winner] : null;
            var priorReview = previousState.ReviewFor(prevGroup.Item);
            var priorChosen = previousState.ChosenOfferFor(prevGroup.Item);
            bool hadPriorWork = priorReview.Status != StatusUndecided || priorReview.Flags.Count > 0;
            var notes = new List<string> { "Item removed in revised report." };
            if (hadPriorWork) notes.Add("Prior decision cleared.");

            itemDiffs.Add(new QuoteItemDiff {
                Kind = "removed",
                Item = prevGroup.Item,
                PreviousItem = prevGroup.Item,
                PreviousGroup = prevGroup,
                CurrentGroup = null,
                PreviousWinner = prevWinner,
                CurrentWinner = null,
                WinnerChanged = prevWinner != null,
                ReasonChanged = true,
                OrderOrIdChanged = false,
                IssueSourceChanged = false,
                AmbiguousOffers = false,
                OfferDiffs = prevOffers.Select(o => new QuoteOfferDiff {
                    Kind = "removed",
                    Previous = o,
                    Current = null,
                    ChangedFields = new string[0]
                }).ToArray(),
                ChangeNotes = notes.ToArray(),
                PriorStatus = priorReview.Status,
                PriorChosenSupplier = priorChosen != null ? priorChosen.Supplier : null,
                PriorChosenOfferId = priorChosen != null ? priorChosen.Id : null,
                PriorChosenTotal = priorChosen != null ? priorChosen.Total : null,
                PriorChosenCurrency = priorChosen != null ? priorChosen.Currency : null,
                PriorFlagCount = priorReview.Flags.Count,
                PriorChoiceInvalidated = hadPriorWork,
                CanPreservePriorReview = false,
                MustReReview = false
            });
            removedCount++;
            if (hadPriorWork) invalidatedCount++;
        }

        return new QuoteRevisionComparison {
            PreviousReport = prevReport,
            CurrentReport = currentReport,
            HashChanged = hashChanged,
            Items = itemDiffs.ToArray(),
            IssueDiffs = issueDiffs.ToArray(),
            ChangedItemCount = changedCount,
            AddedItemCount = addedCount,
            RemovedItemCount = removedCount,
            UntouchedItemCount = untouchedCount,
            MustReReviewCount = mustReReviewCount,
            InvalidatedChoiceCount = invalidatedCount,
            PreservableItemCount = preservableCount
        };
    }

    static string BuildItemReReviewNote(QuoteItemDiff diff) {
        if (diff.Kind == "added") return "Added in revised report; review before exporting.";
        string baseNote = diff.ChangeNotes != null && diff.ChangeNotes.Length > 0
            ? String.Join(" ", diff.ChangeNotes)
            : "Revised report changed this item; review again before exporting.";
        if (diff.PriorChoiceInvalidated)
            return baseNote + " Prior choice cleared.";
        return baseNote;
    }

    // Builds a fresh QuoteReviewState for comparison.CurrentReport without mutating previousState.
    // Affected, reordered, ambiguous and added items are always reset to undecided.
    // Untouched unambiguous exact matches are kept only when preserveConfirmedUntouched is true.
    public static QuoteReviewState ApplyRevision(QuoteReviewState previousState, QuoteRevisionComparison comparison, bool preserveConfirmedUntouched) {
        if (previousState == null) throw new ArgumentNullException("previousState");
        if (comparison == null) throw new ArgumentNullException("comparison");
        if (!ReferenceEquals(previousState.Report, comparison.PreviousReport))
            throw new InvalidOperationException("Revision comparison does not match the current review state.");

        var nextState = new QuoteReviewState(comparison.CurrentReport);
        foreach (var itemDiff in comparison.Items) {
            if (itemDiff.Kind == "removed") continue;
            var target = nextState.ReviewFor(itemDiff.Item);

            if (preserveConfirmedUntouched &&
                itemDiff.CanPreservePriorReview &&
                itemDiff.Kind == "unchanged" &&
                !itemDiff.AmbiguousOffers &&
                !itemDiff.IssueSourceChanged &&
                itemDiff.PreviousGroup != null &&
                itemDiff.CurrentGroup != null) {
                var prior = previousState.ReviewFor(itemDiff.PreviousItem);
                bool preserved = true;
                if (prior.Status == StatusChosen) {
                    QuoteOffer oldOffer;
                    QuoteOffer newOffer;
                    if (prior.ChosenOfferId != null &&
                        previousState.Report.OffersById.TryGetValue(prior.ChosenOfferId, out oldOffer) &&
                        comparison.CurrentReport.OffersById.TryGetValue(prior.ChosenOfferId, out newOffer) &&
                        OffersExactEqual(oldOffer, newOffer) &&
                        nextState.Choose(itemDiff.Item, prior.ChosenOfferId, prior.Reason) == null) {
                        // Preserved exact match.
                    } else {
                        preserved = false;
                    }
                } else if (prior.Status == StatusDeferred) {
                    if (nextState.Defer(itemDiff.Item, prior.Reason) != null) preserved = false;
                }

                if (preserved) {
                    foreach (var flag in prior.Flags) {
                        if (flag.Scope == "offer") {
                            QuoteOffer oldFlagOffer;
                            QuoteOffer newFlagOffer;
                            if (flag.OfferId == null ||
                                !previousState.Report.OffersById.TryGetValue(flag.OfferId, out oldFlagOffer) ||
                                !comparison.CurrentReport.OffersById.TryGetValue(flag.OfferId, out newFlagOffer) ||
                                !OffersExactEqual(oldFlagOffer, newFlagOffer)) {
                                preserved = false;
                                break;
                            }
                            if (nextState.AddFlag(itemDiff.Item, "offer", flag.OfferId, flag.Note) != null) {
                                preserved = false;
                                break;
                            }
                        } else if (flag.Scope == "item") {
                            if (nextState.AddFlag(itemDiff.Item, "item", null, flag.Note) != null) {
                                preserved = false;
                                break;
                            }
                        }
                    }
                }

                if (preserved) {
                    target.NeedsReReview = false;
                    target.RevisionSummary = "Unchanged in revised report; prior review kept by confirmation.";
                    continue;
                }
                nextState.Clear(itemDiff.Item);
                target.Flags.Clear();
            }

            if (itemDiff.MustReReview) {
                target.NeedsReReview = true;
                target.RevisionSummary = BuildItemReReviewNote(itemDiff);
            } else if (itemDiff.CanPreservePriorReview && !preserveConfirmedUntouched) {
                target.NeedsReReview = true;
                target.RevisionSummary = "Prior choice cleared on reload; review again before exporting.";
            }
        }
        return nextState;
    }

    // Synthetic example: A totals 35.00 with shipping (2 * 12.00 + 9.00 + 2.00),
    // B totals 29.00 (2 * 12.50 + 3.00 + 1.00), plus a tie item and a report issue.
    public static string BuildSyntheticExampleReportJson() {
        return "{\n" +
            "  \"version\": 1,\n" +
            "  \"offers\": [\n" +
            "    {\"id\":\"1:2\",\"supplier\":\"A\",\"item\":\"Keyboard\",\"quantity\":2,\"unit_price\":\"12.00\",\"currency\":\"USD\",\"shipping\":\"9.00\",\"tax\":\"2.00\",\"total\":\"35.00\",\"source\":\"A.csv\",\"row\":2},\n" +
            "    {\"id\":\"2:2\",\"supplier\":\"B\",\"item\":\"Keyboard\",\"quantity\":2,\"unit_price\":\"12.50\",\"currency\":\"USD\",\"shipping\":\"3.00\",\"tax\":\"1.00\",\"total\":\"29.00\",\"source\":\"B.csv\",\"row\":2},\n" +
            "    {\"id\":\"1:3\",\"supplier\":\"A\",\"item\":\"Mouse\",\"quantity\":1,\"unit_price\":\"9.00\",\"currency\":\"USD\",\"shipping\":\"1.00\",\"tax\":\"0.50\",\"total\":\"10.50\",\"source\":\"A.csv\",\"row\":3},\n" +
            "    {\"id\":\"2:3\",\"supplier\":\"B\",\"item\":\"Mouse\",\"quantity\":1,\"unit_price\":\"9.50\",\"currency\":\"USD\",\"shipping\":\"0.50\",\"tax\":\"0.50\",\"total\":\"10.50\",\"source\":\"B.csv\",\"row\":3}\n" +
            "  ],\n" +
            "  \"groups\": [\n" +
            "    {\"item\":\"Keyboard\",\"ids\":[\"1:2\",\"2:2\"],\"winner\":\"2:2\",\"reason\":\"lowest\"},\n" +
            "    {\"item\":\"Mouse\",\"ids\":[\"1:3\",\"2:3\"],\"winner\":null,\"reason\":\"tie\"}\n" +
            "  ],\n" +
            "  \"issues\": [\n" +
            "    {\"source\":\"B.csv\",\"row\":4,\"message\":\"Missing tax\"}\n" +
            "  ]\n" +
            "}\n";
    }

    // Revised synthetic example: only losing supplier A changes (shipping 9.00 -> 10.00,
    // total 35.00 -> 36.00); supplier B (29.00) and the calculated winner (2:2) do not change.
    public static string BuildSyntheticRevisedLosingSupplierReportJson() {
        return BuildSyntheticExampleReportJson()
            .Replace("\"shipping\":\"9.00\"", "\"shipping\":\"10.00\"")
            .Replace("\"total\":\"35.00\"", "\"total\":\"36.00\"");
    }

    // Portable self-tests called by Check_QuoteReview and Linux .NET verification.
    public static void RunSelfTests(Func<string, bool> sensitiveCheck = null) {
        // 1. Synthetic case: A is 35.00 with shipping, B is 29.00; explicit B selection, reason, evidence and accepted decision record.
        byte[] sampleBytes = StrictUtf8.GetBytes(BuildSyntheticExampleReportJson());
        var report = ParseReportBytes(sampleBytes, "synthetic_quotes_report.json");
        if (report.Groups.Length != 2 || report.Offers.Length != 4 || report.Issues.Length != 1)
            throw new Exception("Synthetic report counts failed.");
        if (!IsValidSha256Hex(report.Fingerprint) || report.Fingerprint != Sha256Hex(sampleBytes))
            throw new Exception("Report SHA-256 did not match exact loaded bytes.");
        var state = new QuoteReviewState(report);

        // Must never auto-approve or auto-select on load.
        int tg, ch, df, un, fl, iss;
        state.SummaryCounts(out tg, out ch, out df, out un, out fl, out iss);
        if (tg != 2 || ch != 0 || df != 0 || un != 2 || fl != 0 || iss != 1)
            throw new Exception("Initial review state auto-approved an item.");

        // Choosing without a reason must be refused at export.
        if (state.Choose("Keyboard", "2:2", "   ") != null)
            throw new Exception("Valid offer selection failed.");
        if (state.ValidateForExport(sensitiveCheck) == null)
            throw new Exception("Export accepted a blank reason.");

        // Explicit B selection with written reason and offer-scoped flag.
        state.SetReason("Keyboard", "Lower landed total (29.00 vs 35.00 after shipping).");
        if (state.AddFlag("Keyboard", "offer", "1:2", "Shipping of 9.00 raises total to 35.00.") != null)
            throw new Exception("Valid offer flag failed.");
        if (!state.MatchesCalculatedWinner("Keyboard"))
            throw new Exception("Supplier B did not match calculated winner.");

        // 2. Tie case: choosing an offer on a tie requires a reason and sets matches_calculated_winner=false.
        if (state.Choose("Mouse", "2:3", "Ships together with supplier B order.") != null)
            throw new Exception("Tie offer selection failed.");
        if (state.MatchesCalculatedWinner("Mouse"))
            throw new Exception("Tie selection must not match calculated winner.");

        var fixedUtc = new DateTime(2026, 12, 20, 10, 30, 0, DateTimeKind.Utc);
        string exported = state.ExportDecisionJson(fixedUtc, sensitiveCheck);
        var parsedExport = (Dictionary<string, object>)QuoteJsonParser.Parse(exported, MaxJsonDepth);
        if (parsedExport.Count != 9)
            throw new Exception("Decision record must have exactly 9 top-level fields including report_sha256.");
        if ((long)parsedExport["version"] != 1 || (string)parsedExport["record_type"] != "quote_decision_record" ||
            (string)parsedExport["report_source"] != "synthetic_quotes_report.json" ||
            (long)parsedExport["report_version"] != 1 ||
            (string)parsedExport["report_sha256"] != report.Fingerprint ||
            !IsValidSha256Hex((string)parsedExport["report_sha256"]) ||
            (string)parsedExport["exported_at"] != "2026-12-20T10:30:00.000Z")
            throw new Exception("Decision header mismatch.");
        var summary = (Dictionary<string, object>)parsedExport["summary"];
        if ((long)summary["total_groups"] != 2 || (long)summary["chosen_count"] != 2 ||
            (long)summary["deferred_count"] != 0 || (long)summary["undecided_count"] != 0 ||
            (long)summary["discrepancy_flag_count"] != 1 || (long)summary["report_issue_count"] != 1)
            throw new Exception("Decision summary mismatch.");
        var decisions = (List<object>)parsedExport["decisions"];
        var kbReview = (Dictionary<string, object>)((Dictionary<string, object>)decisions[0])["review"];
        if ((string)kbReview["chosen_offer_id"] != "2:2" || (string)kbReview["chosen_supplier"] != "B" ||
            (string)kbReview["chosen_total"] != "29.00" || (string)kbReview["chosen_currency"] != "USD" ||
            (string)kbReview["chosen_source"] != "B.csv" || (long)kbReview["chosen_row"] != 2 ||
            !(bool)kbReview["matches_calculated_winner"])
            throw new Exception("Keyboard decision fields mismatch.");
        var mouseReview = (Dictionary<string, object>)((Dictionary<string, object>)decisions[1])["review"];
        if ((string)mouseReview["chosen_offer_id"] != "2:3" || (bool)mouseReview["matches_calculated_winner"])
            throw new Exception("Tie decision matches_calculated_winner must be false.");

        // 2b. Exact-byte SHA-256 contract: UTF-8 BOM and CRLF must hash exact original bytes, never reserialized JSON.
        string crlfJson = BuildSyntheticExampleReportJson().Replace("\n", "\r\n");
        byte[] crlfBody = StrictUtf8.GetBytes(crlfJson);
        byte[] bomCrlfBytes = new byte[3 + crlfBody.Length];
        bomCrlfBytes[0] = 0xEF; bomCrlfBytes[1] = 0xBB; bomCrlfBytes[2] = 0xBF;
        Buffer.BlockCopy(crlfBody, 0, bomCrlfBytes, 3, crlfBody.Length);
        var bomReport = ParseReportBytes(bomCrlfBytes, "synthetic_quotes_report.json");
        if (bomReport.Fingerprint != Sha256Hex(bomCrlfBytes) || bomReport.Fingerprint == report.Fingerprint)
            throw new Exception("BOM and CRLF report bytes did not hash exact raw bytes.");
        var bomState = new QuoteReviewState(bomReport);
        string bomExport = bomState.ExportDecisionJson(fixedUtc, sensitiveCheck);
        var bomParsed = (Dictionary<string, object>)QuoteJsonParser.Parse(bomExport, MaxJsonDepth);
        if ((string)bomParsed["report_sha256"] != Sha256Hex(bomCrlfBytes))
            throw new Exception("Exported report_sha256 did not preserve exact BOM and CRLF hash.");
        if (IsFreshBytes(report.Fingerprint, bomCrlfBytes))
            throw new Exception("BOM and CRLF change passed freshness check.");

        // 2c. Losing-supplier-only revision: A shipping +1 and total +1, B (29.00) and winner (2:2) unchanged.
        byte[] revisedBytes = StrictUtf8.GetBytes(BuildSyntheticRevisedLosingSupplierReportJson());
        if (IsFreshBytes(report.Fingerprint, revisedBytes))
            throw new Exception("Losing supplier revision passed freshness check.");
        var revisedReport = ParseReportBytes(revisedBytes, "synthetic_quotes_report.json");
        var losingCmp = CompareRevision(state, revisedReport);
        if (!losingCmp.HashChanged || losingCmp.ChangedItemCount != 1 || losingCmp.UntouchedItemCount != 1 ||
            losingCmp.MustReReviewCount != 1 || losingCmp.InvalidatedChoiceCount != 1 || losingCmp.PreservableItemCount != 1)
            throw new Exception("Losing supplier revision summary counts failed.");
        var kbDiff = losingCmp.Items.First(d => d.Item == "Keyboard");
        var mouseDiff = losingCmp.Items.First(d => d.Item == "Mouse");
        if (kbDiff.Kind != "changed" || kbDiff.WinnerChanged || kbDiff.ReasonChanged ||
            !kbDiff.PriorChoiceInvalidated || kbDiff.CanPreservePriorReview || !kbDiff.MustReReview)
            throw new Exception("Keyboard diff must invalidate choice even when winner did not change.");
        var offerADiff = kbDiff.OfferDiffs.First(o => o.Current != null && o.Current.Supplier == "A");
        if (offerADiff.Kind != "changed" || offerADiff.Previous.Shipping != "9.00" || offerADiff.Current.Shipping != "10.00" ||
            offerADiff.Previous.Total != "35.00" || offerADiff.Current.Total != "36.00")
            throw new Exception("Supplier A offer diff did not capture previous and current amounts.");
        if (mouseDiff.Kind != "unchanged" || !mouseDiff.CanPreservePriorReview || mouseDiff.MustReReview)
            throw new Exception("Untouched tie item was not classified as preservable exact match.");

        // Comparing must never mutate original state (cancel/failure safety).
        if (state.ReviewFor("Keyboard").Status != StatusChosen || state.ReviewFor("Keyboard").ChosenOfferId != "2:2")
            throw new Exception("CompareRevision mutated original state.");

        // Default apply (preserveConfirmedUntouched=false): clears both items safely.
        var appliedFreshAll = ApplyRevision(state, losingCmp, false);
        if (appliedFreshAll.ReviewFor("Keyboard").Status != StatusUndecided ||
            !appliedFreshAll.ReviewFor("Keyboard").NeedsReReview ||
            appliedFreshAll.ReviewFor("Keyboard").Flags.Count != 0 ||
            appliedFreshAll.ReviewFor("Mouse").Status != StatusUndecided ||
            !appliedFreshAll.ReviewFor("Mouse").NeedsReReview)
            throw new Exception("ApplyRevision without confirmation must clear all prior choices.");

        // Confirmed untouched apply (preserveConfirmedUntouched=true): still invalidates Keyboard, preserves untouched Mouse.
        var appliedKeepUntouched = ApplyRevision(state, losingCmp, true);
        if (appliedKeepUntouched.ReviewFor("Keyboard").Status != StatusUndecided ||
            appliedKeepUntouched.ReviewFor("Keyboard").ChosenOfferId != null ||
            !appliedKeepUntouched.ReviewFor("Keyboard").NeedsReReview ||
            appliedKeepUntouched.ReviewFor("Keyboard").Flags.Count != 0)
            throw new Exception("Affected item choice survived revision apply.");
        if (appliedKeepUntouched.ReviewFor("Mouse").Status != StatusChosen ||
            appliedKeepUntouched.ReviewFor("Mouse").ChosenOfferId != "2:3" ||
            appliedKeepUntouched.ReviewFor("Mouse").NeedsReReview)
            throw new Exception("Confirmed untouched exact-match item was not preserved.");
        if (appliedKeepUntouched.Choose("Keyboard", "2:2", "Re-verified supplier B 29.00 vs revised supplier A 36.00.") != null)
            throw new Exception("Fresh choice after revision failed.");
        if (appliedKeepUntouched.ReviewFor("Keyboard").NeedsReReview)
            throw new Exception("Fresh choice did not clear re-review marker.");
        string revisedExport = appliedKeepUntouched.ExportDecisionJson(fixedUtc, sensitiveCheck);
        var revisedExportObj = (Dictionary<string, object>)QuoteJsonParser.Parse(revisedExport, MaxJsonDepth);
        if ((string)revisedExportObj["report_sha256"] != revisedReport.Fingerprint)
            throw new Exception("Revised export did not carry updated report_sha256.");

        // 2d. Reordered rows / ID reuse: never carry choices by ID across reordered rows.
        string reorderedJson = "{\n" +
            "  \"version\": 1,\n" +
            "  \"offers\": [\n" +
            "    {\"id\":\"1:2\",\"supplier\":\"A\",\"item\":\"Mouse\",\"quantity\":1,\"unit_price\":\"9.00\",\"currency\":\"USD\",\"shipping\":\"1.00\",\"tax\":\"0.50\",\"total\":\"10.50\",\"source\":\"A.csv\",\"row\":2},\n" +
            "    {\"id\":\"2:2\",\"supplier\":\"B\",\"item\":\"Mouse\",\"quantity\":1,\"unit_price\":\"9.50\",\"currency\":\"USD\",\"shipping\":\"0.50\",\"tax\":\"0.50\",\"total\":\"10.50\",\"source\":\"B.csv\",\"row\":2},\n" +
            "    {\"id\":\"1:3\",\"supplier\":\"A\",\"item\":\"Keyboard\",\"quantity\":2,\"unit_price\":\"12.00\",\"currency\":\"USD\",\"shipping\":\"9.00\",\"tax\":\"2.00\",\"total\":\"35.00\",\"source\":\"A.csv\",\"row\":3},\n" +
            "    {\"id\":\"2:3\",\"supplier\":\"B\",\"item\":\"Keyboard\",\"quantity\":2,\"unit_price\":\"12.50\",\"currency\":\"USD\",\"shipping\":\"3.00\",\"tax\":\"1.00\",\"total\":\"29.00\",\"source\":\"B.csv\",\"row\":3}\n" +
            "  ],\n" +
            "  \"groups\": [\n" +
            "    {\"item\":\"Keyboard\",\"ids\":[\"1:3\",\"2:3\"],\"winner\":\"2:3\",\"reason\":\"lowest\"},\n" +
            "    {\"item\":\"Mouse\",\"ids\":[\"1:2\",\"2:2\"],\"winner\":null,\"reason\":\"tie\"}\n" +
            "  ],\n" +
            "  \"issues\": [\n" +
            "    {\"source\":\"B.csv\",\"row\":4,\"message\":\"Missing tax\"}\n" +
            "  ]\n" +
            "}\n";
        var reorderedReport = ParseReportBytes(StrictUtf8.GetBytes(reorderedJson), "synthetic_quotes_report.json");
        var reorderedCmp = CompareRevision(state, reorderedReport);
        if (reorderedCmp.ChangedItemCount != 2 || reorderedCmp.PreservableItemCount != 0 || reorderedCmp.InvalidatedChoiceCount != 2)
            throw new Exception("Reordered rows must invalidate every affected item.");
        var appliedReordered = ApplyRevision(state, reorderedCmp, true);
        if (appliedReordered.ReviewFor("Keyboard").Status != StatusUndecided ||
            appliedReordered.ReviewFor("Mouse").Status != StatusUndecided)
            throw new Exception("Reordered rows carried choices across changed ID values.");

        // 2e. Missing supplier, added supplier, source change, winner change, added/removed items and issue change.
        string structuralJson = "{\n" +
            "  \"version\": 1,\n" +
            "  \"offers\": [\n" +
            "    {\"id\":\"1:2\",\"supplier\":\"A\",\"item\":\"Keyboard\",\"quantity\":2,\"unit_price\":\"12.00\",\"currency\":\"USD\",\"shipping\":\"9.00\",\"tax\":\"2.00\",\"total\":\"35.00\",\"source\":\"A_v2.csv\",\"row\":2},\n" +
            "    {\"id\":\"3:2\",\"supplier\":\"C\",\"item\":\"Keyboard\",\"quantity\":2,\"unit_price\":\"11.00\",\"currency\":\"USD\",\"shipping\":\"2.00\",\"tax\":\"1.00\",\"total\":\"25.00\",\"source\":\"C.csv\",\"row\":2},\n" +
            "    {\"id\":\"3:3\",\"supplier\":\"C\",\"item\":\"Monitor\",\"quantity\":1,\"unit_price\":\"120.00\",\"currency\":\"USD\",\"shipping\":\"0.00\",\"tax\":\"10.00\",\"total\":\"130.00\",\"source\":\"C.csv\",\"row\":3}\n" +
            "  ],\n" +
            "  \"groups\": [\n" +
            "    {\"item\":\"Keyboard\",\"ids\":[\"1:2\",\"3:2\"],\"winner\":\"3:2\",\"reason\":\"lowest\"},\n" +
            "    {\"item\":\"Monitor\",\"ids\":[\"3:3\"],\"winner\":null,\"reason\":\"single\"}\n" +
            "  ],\n" +
            "  \"issues\": [\n" +
            "    {\"source\":\"C.csv\",\"row\":5,\"message\":\"Missing currency\"}\n" +
            "  ]\n" +
            "}\n";
        var structuralReport = ParseReportBytes(StrictUtf8.GetBytes(structuralJson), "synthetic_quotes_report.json");
        var structCmp = CompareRevision(state, structuralReport);
        if (structCmp.ChangedItemCount != 1 || structCmp.AddedItemCount != 1 || structCmp.RemovedItemCount != 1 ||
            structCmp.IssueDiffs.Length != 2)
            throw new Exception("Structural revision counts failed.");
        var structKb = structCmp.Items.First(d => d.Item == "Keyboard");
        if (!structKb.WinnerChanged ||
            !structKb.OfferDiffs.Any(d => d.Kind == "removed" && d.Previous.Supplier == "B") ||
            !structKb.OfferDiffs.Any(d => d.Kind == "added" && d.Current.Supplier == "C") ||
            !structKb.OfferDiffs.Any(d => d.Kind == "changed" && d.Current.Supplier == "A" && d.Previous.Source == "A.csv" && d.Current.Source == "A_v2.csv"))
            throw new Exception("Structural diff missed missing supplier, added supplier, source or winner change.");
        var appliedStruct = ApplyRevision(state, structCmp, true);
        if (appliedStruct.ReviewFor("Keyboard").Status != StatusUndecided ||
            appliedStruct.ReviewFor("Monitor").Status != StatusUndecided ||
            !appliedStruct.ReviewFor("Monitor").NeedsReReview)
            throw new Exception("Added or changed item was auto-approved on revision apply.");

        // 2f. Report issue change on a source file used by an otherwise unchanged item invalidates it.
        string issueChangedJson = BuildSyntheticExampleReportJson()
            .Replace("\"Missing tax\"", "\"Missing shipping\"");
        var issueChangedReport = ParseReportBytes(StrictUtf8.GetBytes(issueChangedJson), "synthetic_quotes_report.json");
        var issueCmp = CompareRevision(state, issueChangedReport);
        if (issueCmp.PreservableItemCount != 0 || issueCmp.MustReReviewCount != 2)
            throw new Exception("Changed report issue on shared source did not require fresh review.");

        // 2g. Ambiguous identical offers cannot be preserved automatically even if untouched.
        string dupJson = "{\n" +
            "  \"version\": 1,\n" +
            "  \"offers\": [\n" +
            "    {\"id\":\"1:2\",\"supplier\":\"A\",\"item\":\"Cable\",\"quantity\":1,\"unit_price\":\"5.00\",\"currency\":\"USD\",\"shipping\":\"0.00\",\"tax\":\"0.00\",\"total\":\"5.00\",\"source\":\"A.csv\",\"row\":2},\n" +
            "    {\"id\":\"1:3\",\"supplier\":\"A\",\"item\":\"Cable\",\"quantity\":1,\"unit_price\":\"5.00\",\"currency\":\"USD\",\"shipping\":\"0.00\",\"tax\":\"0.00\",\"total\":\"5.00\",\"source\":\"A.csv\",\"row\":3}\n" +
            "  ],\n" +
            "  \"groups\": [{\"item\":\"Cable\",\"ids\":[\"1:2\",\"1:3\"],\"winner\":null,\"reason\":\"tie\"}],\n" +
            "  \"issues\": []\n" +
            "}\n";
        var dupReport1 = ParseReportBytes(StrictUtf8.GetBytes(dupJson), "dup.json");
        var dupState1 = new QuoteReviewState(dupReport1);
        dupState1.Choose("Cable", "1:2", "Duplicate row test.");
        var dupReport2 = ParseReportBytes(StrictUtf8.GetBytes(dupJson + "\n"), "dup.json");
        var dupCmp = CompareRevision(dupState1, dupReport2);
        if (dupCmp.PreservableItemCount != 0 || !dupCmp.Items[0].AmbiguousOffers || !dupCmp.Items[0].MustReReview)
            throw new Exception("Ambiguous duplicate offers must require fresh review.");
        var dupApplied = ApplyRevision(dupState1, dupCmp, true);
        if (dupApplied.ReviewFor("Cable").Status != StatusUndecided)
            throw new Exception("Ambiguous duplicate offer choice was carried over.");

        // 2h. Byte-only BOM/CRLF change updates hash while preserving confirmed exact matches.
        var bomCmp = CompareRevision(state, bomReport);
        if (!bomCmp.HashChanged || bomCmp.ChangedItemCount != 0 || bomCmp.PreservableItemCount != 2)
            throw new Exception("Byte-only revision comparison counts failed.");
        var bomApplied = ApplyRevision(state, bomCmp, true);
        if (bomApplied.ReviewFor("Keyboard").Status != StatusChosen || bomApplied.Report.Fingerprint != bomReport.Fingerprint)
            throw new Exception("Byte-only revision did not preserve confirmed exact match with updated hash.");

        // Defer and clear behavior on tie item.
        if (state.Defer("Mouse", "Need confirmation on lead time.") != null)
            throw new Exception("Defer failed.");
        string deferredExport = state.ExportDecisionJson(fixedUtc, sensitiveCheck);
        var deferredObj = (Dictionary<string, object>)QuoteJsonParser.Parse(deferredExport, MaxJsonDepth);
        var deferredMouse = (Dictionary<string, object>)((Dictionary<string, object>)((List<object>)deferredObj["decisions"])[1])["review"];
        if ((string)deferredMouse["status"] != "deferred" || deferredMouse["chosen_offer_id"] != null ||
            deferredMouse["matches_calculated_winner"] != null)
            throw new Exception("Deferred review fields must be null.");

        state.Clear("Mouse");
        string undecidedExport = state.ExportDecisionJson(fixedUtc, sensitiveCheck);
        var undecidedObj = (Dictionary<string, object>)QuoteJsonParser.Parse(undecidedExport, MaxJsonDepth);
        var undecidedMouse = (Dictionary<string, object>)((Dictionary<string, object>)((List<object>)undecidedObj["decisions"])[1])["review"];
        if ((string)undecidedMouse["status"] != "undecided" || (string)undecidedMouse["reason"] != "" ||
            undecidedMouse["chosen_offer_id"] != null)
            throw new Exception("Undecided review must clear reason and offer.");

        // 3. Stale source detection.
        if (!IsFreshBytes(report.Fingerprint, sampleBytes))
            throw new Exception("Identical report bytes failed freshness check.");
        if (IsFreshBytes(report.Fingerprint.ToUpperInvariant(), sampleBytes))
            throw new Exception("Uppercase SHA-256 must be rejected by strict lowercase check.");
        byte[] staleBytes = StrictUtf8.GetBytes(BuildSyntheticExampleReportJson().Replace("\"29.00\"", "\"31.00\""));
        if (IsFreshBytes(report.Fingerprint, staleBytes))
            throw new Exception("Stale report bytes passed freshness check.");

        // 4. Privacy check blocks key-like text when provided.
        if (sensitiveCheck != null) {
            state.SetReason("Keyboard", "Use password = secret-sample");
            if (state.ValidateForExport(sensitiveCheck) == null)
                throw new Exception("Privacy guard missed secret text in reason.");
            state.SetReason("Keyboard", "Lower landed total (29.00 vs 35.00 after shipping).");
        }

        // 5. Invalid inputs must be rejected.
        string[] invalidJsons = {
            "",
            "[]",
            "{\"version\":2,\"offers\":[],\"groups\":[],\"issues\":[]}",
            "{\"version\":1,\"version\":1,\"offers\":[],\"groups\":[],\"issues\":[]}",
            "{\"version\":1.0,\"offers\":[],\"groups\":[],\"issues\":[]}",
            "{\"version\":1,\"offers\":[],\"groups\":[],\"issues\":[],\"extra\":true}",
            "{\"version\":1,\"offers\":[{\"id\":\"1:2\",\"supplier\":\"A\",\"item\":\"Keyboard\",\"quantity\":2,\"unit_price\":\"12.50\",\"currency\":\"USD\",\"shipping\":\"3.00\",\"tax\":\"1.00\",\"total\":\"29.00\",\"source\":\"sub/A.csv\",\"row\":2}],\"groups\":[{\"item\":\"Keyboard\",\"ids\":[\"1:2\"],\"winner\":null,\"reason\":\"single\"}],\"issues\":[]}",
            "{\"version\":1,\"offers\":[{\"id\":\"1:2\",\"supplier\":\"A\",\"item\":\"Keyboard\",\"quantity\":2,\"unit_price\":\"12.50\",\"currency\":\"USD\",\"shipping\":\"3.00\",\"tax\":\"1.00\",\"total\":\"29.00\",\"source\":\"A.csv\",\"row\":3}],\"groups\":[{\"item\":\"Keyboard\",\"ids\":[\"1:2\"],\"winner\":null,\"reason\":\"single\"}],\"issues\":[]}",
            "{\"version\":1,\"offers\":[{\"id\":\"1:2\",\"supplier\":\"A\",\"item\":\"Keyboard\",\"quantity\":2,\"unit_price\":\"0.00\",\"currency\":\"USD\",\"shipping\":\"3.00\",\"tax\":\"1.00\",\"total\":\"4.00\",\"source\":\"A.csv\",\"row\":2}],\"groups\":[{\"item\":\"Keyboard\",\"ids\":[\"1:2\"],\"winner\":null,\"reason\":\"single\"}],\"issues\":[]}",
            "{\"version\":1,\"offers\":[{\"id\":\"1:2\",\"supplier\":\"A\",\"item\":\"Keyboard\",\"quantity\":2,\"unit_price\":\"12.50\",\"currency\":\"USD\",\"shipping\":\"3.00\",\"tax\":\"1.00\",\"total\":\"29.00\",\"source\":\"A.csv\",\"row\":2}],\"groups\":[{\"item\":\"Keyboard\",\"ids\":[\"1:2\"],\"winner\":\"1:2\",\"reason\":\"single\"}],\"issues\":[]}",
            "{\"version\":1,\"offers\":[{\"id\":\"1:2\",\"supplier\":\"A\",\"item\":\"Keyboard\",\"quantity\":2,\"unit_price\":\"12.50\",\"currency\":\"USD\",\"shipping\":\"3.00\",\"tax\":\"1.00\",\"total\":\"29.00\",\"source\":\"A.csv\",\"row\":2},{\"id\":\"2:2\",\"supplier\":\"B\",\"item\":\"Keyboard\",\"quantity\":2,\"unit_price\":\"12.50\",\"currency\":\"EUR\",\"shipping\":\"3.00\",\"tax\":\"1.00\",\"total\":\"29.00\",\"source\":\"B.csv\",\"row\":2}],\"groups\":[{\"item\":\"Keyboard\",\"ids\":[\"1:2\",\"2:2\"],\"winner\":\"1:2\",\"reason\":\"lowest\"}],\"issues\":[]}",
            "{\"version\":1,\"offers\":[{\"id\":\"1:2\",\"supplier\":\"A\",\"item\":\"Keyboard\",\"quantity\":2,\"unit_price\":\"12.50\",\"currency\":\"USD\",\"shipping\":\"3.00\",\"tax\":\"1.00\",\"total\":\"29.00\",\"source\":\"A.csv\",\"row\":2}],\"groups\":[],\"issues\":[]}"
        };
        foreach (string bad in invalidJsons) {
            bool rejected = false;
            try {
                ParseReportBytes(StrictUtf8.GetBytes(bad), "bad.json");
            } catch (FormatException) {
                rejected = true;
            }
            if (!rejected) throw new Exception("Invalid report was accepted.");
        }

        // Invalid UTF-8 bytes must be rejected.
        bool badUtf8Rejected = false;
        try {
            ParseReportBytes(new byte[] { 0xFF, 0xFE, 0x7B, 0x7D }, "bad.json");
        } catch (FormatException) {
            badUtf8Rejected = true;
        }
        if (!badUtf8Rejected) throw new Exception("Invalid UTF-8 bytes were accepted.");

        // Suggested export name must never overwrite the source report name.
        string suggested = SuggestExportFileName("quotes_report.json");
        if (suggested != "quotes_report_decisions.json")
            throw new Exception("Unexpected suggested export name.");
        if (SuggestWorkbookFileName("quotes_report.json") != "quotes_report_shortlist.xlsx")
            throw new Exception("Unexpected suggested workbook name.");

        // 6. Review state fingerprint detects any choice, reason or flag edit after decision save.
        string fpBefore = state.ComputeReviewFingerprint();
        if (!IsValidSha256Hex(fpBefore) || fpBefore != state.ComputeReviewFingerprint())
            throw new Exception("Review fingerprint was not stable.");
        state.SetReason("Keyboard", "Updated written reason after saving.");
        if (state.ComputeReviewFingerprint() == fpBefore)
            throw new Exception("Review fingerprint missed a reason edit.");
        state.SetReason("Keyboard", "Lower landed total (29.00 vs 35.00 after shipping).");
        if (state.ComputeReviewFingerprint() != fpBefore)
            throw new Exception("Review fingerprint did not restore on identical state.");
        state.Choose("Keyboard", "1:2", "Override test.");
        if (state.ComputeReviewFingerprint() == fpBefore)
            throw new Exception("Review fingerprint missed a supplier change.");
        state.Choose("Keyboard", "2:2", "Lower landed total (29.00 vs 35.00 after shipping).");
        state.AddFlag("Keyboard", "item", null, "Extra note after decision save.");
        if (state.ComputeReviewFingerprint() == fpBefore)
            throw new Exception("Review fingerprint missed an added flag.");

        // 7. Workbook module CLI contract, missing-module detection and safe message sanitization.
        if (!IsValidPythonModuleName(OrderWorkbookModule) || !IsValidPythonModuleName("freefall.quote_intake"))
            throw new Exception("Valid module name was rejected.");
        foreach (string badMod in new[] { "", "-m", "freefall/order_workbook", "freefall.order_workbook --yes", "freefall..order", "1bad" }) {
            if (IsValidPythonModuleName(badMod))
                throw new Exception("Invalid module name was accepted.");
        }
        var wbArgs = BuildOrderWorkbookModuleArgs(@"C:\temp\report.json", @"C:\temp\decisions.json", @"C:\temp\shortlist.xlsx");
        if (wbArgs.Length != 6 || wbArgs[0] != "--report" || wbArgs[2] != "--decisions" || wbArgs[4] != "--out" ||
            wbArgs.Any(a => a.IndexOf("allow-unbound-legacy", StringComparison.OrdinalIgnoreCase) >= 0))
            throw new Exception("Order workbook CLI arguments did not match contract.");
        bool badArgRejected = false;
        try {
            BuildOrderWorkbookModuleArgs("C:\\temp\\r.json\n--evil", @"C:\temp\d.json", @"C:\temp\o.xlsx");
        } catch (ArgumentException) {
            badArgRejected = true;
        }
        if (!badArgRejected) throw new Exception("Control character in workbook argument was accepted.");

        if (!IsModuleMissingStderr("python.exe: No module named freefall.order_workbook", OrderWorkbookModule) ||
            !IsModuleMissingStderr("ModuleNotFoundError: No module named 'freefall'", OrderWorkbookModule) ||
            IsModuleMissingStderr("Refused; no workbook was written:\n- stale", OrderWorkbookModule))
            throw new Exception("Missing-module detection failed.");
        if (!HasUnverifiedMarker("Report binding: UNVERIFIED.", "") || HasUnverifiedMarker("Report binding: verified.", ""))
            throw new Exception("Unverified marker detection failed.");

        string safeRefusal = SanitizeProcessMessage(
            "Refused; no workbook was written:\r\n- report_decisions.json: report_sha256 does not match report.json\r\n",
            sensitiveCheck, "Fallback.");
        if (!safeRefusal.Contains("report_sha256") || safeRefusal.Contains("\n"))
            throw new Exception("Clean refusal message was not preserved.");
        string safeTrace = SanitizeProcessMessage(
            "Traceback (most recent call last):\n  File \"C:\\secret\\cli.py\", line 1\nRuntimeError: boom",
            sensitiveCheck, "Fallback.");
        if (safeTrace != "Fallback.")
            throw new Exception("Traceback leaked through message sanitizer.");
        string safePath = SanitizeProcessMessage(@"Failed opening C:\temp\private\report.json", sensitiveCheck, "Fallback.");
        if (safePath.IndexOf(@"C:\temp", StringComparison.OrdinalIgnoreCase) >= 0)
            throw new Exception("Folder path leaked through message sanitizer.");
        if (sensitiveCheck != null &&
            SanitizeProcessMessage("Error password = secret-sample", sensitiveCheck, "Fallback.") != "Fallback.")
            throw new Exception("Sensitive text leaked through message sanitizer.");
    }
}

// Strict RFC 8259 JSON parser: rejects duplicate keys, NaN/Infinity, comments,
// trailing garbage, excess depth and floats where whole numbers are required.
sealed class QuoteJsonParser {
    sealed class FloatToken { }
    static readonly FloatToken FloatMarker = new FloatToken();

    readonly string text;
    readonly int maxDepth;
    int pos;

    QuoteJsonParser(string text, int maxDepth) {
        this.text = text;
        this.maxDepth = maxDepth;
    }

    public static object Parse(string text, int maxDepth) {
        var p = new QuoteJsonParser(text, maxDepth);
        p.SkipWhitespace();
        object result = p.ReadValue(0);
        p.SkipWhitespace();
        if (p.pos != p.text.Length) throw new FormatException("Unexpected trailing text in JSON.");
        return result;
    }

    void SkipWhitespace() {
        while (pos < text.Length) {
            char c = text[pos];
            if (c == ' ' || c == '\t' || c == '\r' || c == '\n') pos++;
            else break;
        }
    }

    object ReadValue(int depth) {
        if (depth > maxDepth) throw new FormatException("JSON nesting is too deep.");
        if (pos >= text.Length) throw new FormatException("Unexpected end of JSON.");
        char c = text[pos];
        if (c == '{') return ReadObject(depth + 1);
        if (c == '[') return ReadArray(depth + 1);
        if (c == '"') return ReadString();
        if (c == 't') return ReadLiteral("true", true);
        if (c == 'f') return ReadLiteral("false", false);
        if (c == 'n') return ReadLiteral("null", null);
        if (c == '-' || (c >= '0' && c <= '9')) return ReadNumber();
        throw new FormatException("Unexpected character in JSON.");
    }

    object ReadLiteral(string literal, object value) {
        if (pos + literal.Length > text.Length || String.CompareOrdinal(text, pos, literal, 0, literal.Length) != 0)
            throw new FormatException("Invalid JSON literal.");
        pos += literal.Length;
        return value;
    }

    Dictionary<string, object> ReadObject(int depth) {
        pos++; // '{'
        var map = new Dictionary<string, object>(StringComparer.Ordinal);
        SkipWhitespace();
        if (pos < text.Length && text[pos] == '}') { pos++; return map; }
        while (true) {
            SkipWhitespace();
            if (pos >= text.Length || text[pos] != '"') throw new FormatException("Expected a JSON field name.");
            string key = ReadString();
            if (map.ContainsKey(key)) throw new FormatException("Duplicate JSON field name.");
            SkipWhitespace();
            if (pos >= text.Length || text[pos] != ':') throw new FormatException("Expected colon after JSON field name.");
            pos++;
            SkipWhitespace();
            map[key] = ReadValue(depth);
            SkipWhitespace();
            if (pos >= text.Length) throw new FormatException("Unterminated JSON object.");
            if (text[pos] == '}') { pos++; return map; }
            if (text[pos] != ',') throw new FormatException("Expected comma in JSON object.");
            pos++;
        }
    }

    List<object> ReadArray(int depth) {
        pos++; // '['
        var list = new List<object>();
        SkipWhitespace();
        if (pos < text.Length && text[pos] == ']') { pos++; return list; }
        while (true) {
            SkipWhitespace();
            list.Add(ReadValue(depth));
            SkipWhitespace();
            if (pos >= text.Length) throw new FormatException("Unterminated JSON list.");
            if (text[pos] == ']') { pos++; return list; }
            if (text[pos] != ',') throw new FormatException("Expected comma in JSON list.");
            pos++;
        }
    }

    string ReadString() {
        pos++; // '"'
        var sb = new StringBuilder();
        while (pos < text.Length) {
            char c = text[pos++];
            if (c == '"') return sb.ToString();
            if (c < 0x20) throw new FormatException("Unescaped control character in JSON string.");
            if (c == '\\') {
                if (pos >= text.Length) throw new FormatException("Unterminated escape in JSON string.");
                char esc = text[pos++];
                if (esc == '"' || esc == '\\' || esc == '/') sb.Append(esc);
                else if (esc == 'b') sb.Append('\b');
                else if (esc == 'f') sb.Append('\f');
                else if (esc == 'n') sb.Append('\n');
                else if (esc == 'r') sb.Append('\r');
                else if (esc == 't') sb.Append('\t');
                else if (esc == 'u') {
                    if (pos + 4 > text.Length) throw new FormatException("Invalid unicode escape in JSON string.");
                    int code = 0;
                    for (int i = 0; i < 4; i++) {
                        int d = HexVal(text[pos++]);
                        if (d < 0) throw new FormatException("Invalid unicode escape in JSON string.");
                        code = (code << 4) | d;
                    }
                    sb.Append((char)code);
                } else {
                    throw new FormatException("Invalid escape in JSON string.");
                }
            } else {
                sb.Append(c);
            }
        }
        throw new FormatException("Unterminated JSON string.");
    }

    static int HexVal(char c) {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return c - 'a' + 10;
        if (c >= 'A' && c <= 'F') return c - 'A' + 10;
        return -1;
    }

    object ReadNumber() {
        int start = pos;
        if (text[pos] == '-') pos++;
        if (pos >= text.Length) throw new FormatException("Invalid JSON number.");
        if (text[pos] == '0') {
            pos++;
        } else if (text[pos] >= '1' && text[pos] <= '9') {
            while (pos < text.Length && text[pos] >= '0' && text[pos] <= '9') pos++;
        } else {
            throw new FormatException("Invalid JSON number.");
        }
        bool isFloat = false;
        if (pos < text.Length && text[pos] == '.') {
            isFloat = true;
            pos++;
            int fracStart = pos;
            while (pos < text.Length && text[pos] >= '0' && text[pos] <= '9') pos++;
            if (pos == fracStart) throw new FormatException("Invalid JSON decimal number.");
        }
        if (pos < text.Length && (text[pos] == 'e' || text[pos] == 'E')) {
            isFloat = true;
            pos++;
            if (pos < text.Length && (text[pos] == '+' || text[pos] == '-')) pos++;
            int expStart = pos;
            while (pos < text.Length && text[pos] >= '0' && text[pos] <= '9') pos++;
            if (pos == expStart) throw new FormatException("Invalid JSON exponent.");
        }
        if (isFloat) return FloatMarker;
        long val;
        if (!Int64.TryParse(text.Substring(start, pos - start), NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture, out val))
            return FloatMarker;
        return val;
    }
}

// Deterministic, pretty-printed UTF-8 JSON writer for decision records.
sealed class QuoteJsonWriter {
    readonly StringBuilder sb = new StringBuilder();
    readonly Stack<bool> containerHasItem = new Stack<bool>();
    readonly Stack<bool> containerIsArray = new Stack<bool>();
    bool expectingValue;

    void Indent(int level) {
        for (int i = 0; i < level; i++) sb.Append("  ");
    }

    void BeforeValue() {
        if (expectingValue) {
            expectingValue = false;
            return;
        }
        if (containerIsArray.Count > 0 && containerIsArray.Peek()) {
            bool had = containerHasItem.Pop();
            if (had) sb.Append(',');
            containerHasItem.Push(true);
            sb.Append('\n');
            Indent(containerIsArray.Count);
        }
    }

    public void BeginObject() {
        BeforeValue();
        sb.Append('{');
        containerHasItem.Push(false);
        containerIsArray.Push(false);
    }

    public void EndObject() {
        bool had = containerHasItem.Pop();
        containerIsArray.Pop();
        if (had) {
            sb.Append('\n');
            Indent(containerIsArray.Count);
        }
        sb.Append('}');
    }

    public void BeginArray() {
        BeforeValue();
        sb.Append('[');
        containerHasItem.Push(false);
        containerIsArray.Push(true);
    }

    public void EndArray() {
        bool had = containerHasItem.Pop();
        containerIsArray.Pop();
        if (had) {
            sb.Append('\n');
            Indent(containerIsArray.Count);
        }
        sb.Append(']');
    }

    public void Key(string name) {
        bool had = containerHasItem.Pop();
        if (had) sb.Append(',');
        containerHasItem.Push(true);
        sb.Append('\n');
        Indent(containerIsArray.Count);
        WriteEscaped(name);
        sb.Append(": ");
        expectingValue = true;
    }

    public void StringValue(string value) {
        BeforeValue();
        WriteEscaped(value);
    }

    public void StringOrNull(string value) {
        if (value == null) NullValue();
        else StringValue(value);
    }

    public void IntValue(int value) {
        BeforeValue();
        sb.Append(value.ToString(CultureInfo.InvariantCulture));
    }

    public void BoolValue(bool value) {
        BeforeValue();
        sb.Append(value ? "true" : "false");
    }

    public void NullValue() {
        BeforeValue();
        sb.Append("null");
    }

    void WriteEscaped(string value) {
        sb.Append('"');
        for (int i = 0; i < value.Length; i++) {
            char c = value[i];
            if (c == '"') sb.Append("\\\"");
            else if (c == '\\') sb.Append("\\\\");
            else if (c == '\b') sb.Append("\\b");
            else if (c == '\f') sb.Append("\\f");
            else if (c == '\n') sb.Append("\\n");
            else if (c == '\r') sb.Append("\\r");
            else if (c == '\t') sb.Append("\\t");
            else if (c < 0x20) sb.Append("\\u" + ((int)c).ToString("x4", CultureInfo.InvariantCulture));
            else sb.Append(c);
        }
        sb.Append('"');
    }

    public override string ToString() {
        return sb.ToString();
    }
}
