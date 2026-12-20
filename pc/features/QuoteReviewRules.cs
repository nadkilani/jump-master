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
                Reason = ""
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

    public string Choose(string item, string offerId, string reason) {
        QuoteGroup g;
        if (item == null || !groupsByItem.TryGetValue(item, out g)) return "Choose a valid item.";
        if (String.IsNullOrEmpty(offerId) || !g.Ids.Contains(offerId, StringComparer.Ordinal))
            return "Choose an offer belonging to this item.";
        var r = reviews[item];
        r.Status = QuoteReviewRules.StatusChosen;
        r.ChosenOfferId = offerId;
        r.Reason = reason ?? "";
        return null;
    }

    public string Defer(string item, string reason) {
        if (item == null || !groupsByItem.ContainsKey(item)) return "Choose a valid item.";
        var r = reviews[item];
        r.Status = QuoteReviewRules.StatusDeferred;
        r.ChosenOfferId = null;
        r.Reason = reason ?? "";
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

    public string ValidateForExport(Func<string, bool> sensitiveCheck) {
        if (!QuoteReviewRules.IsSafeFileName(Report.ReportSource))
            return "The report file name is not valid.";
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

    public const string StatusChosen = "chosen";
    public const string StatusDeferred = "deferred";
    public const string StatusUndecided = "undecided";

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

    public static bool IsFreshBytes(string expectedSha256, byte[] currentBytes) {
        if (String.IsNullOrEmpty(expectedSha256) || currentBytes == null) return false;
        return String.Equals(expectedSha256, Sha256Hex(currentBytes), StringComparison.OrdinalIgnoreCase);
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

    public static string SuggestExportFileName(string reportFileName) {
        string baseName = "quote_report";
        if (!String.IsNullOrWhiteSpace(reportFileName)) {
            string name = reportFileName;
            if (name.EndsWith(".json", StringComparison.OrdinalIgnoreCase))
                name = name.Substring(0, name.Length - 5);
            name = StemBadChars.Replace(name, "_").Trim('.', '_', '-');
            if (name.Length > 64) name = name.Substring(0, 64);
            if (!String.IsNullOrEmpty(name)) baseName = name;
        }
        string candidate = baseName + "_decisions.json";
        if (String.Equals(candidate, reportFileName, StringComparison.OrdinalIgnoreCase))
            candidate = baseName + "_review.json";
        return candidate;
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

    // Portable self-tests called by Check_QuoteReview and Linux .NET verification.
    public static void RunSelfTests(Func<string, bool> sensitiveCheck = null) {
        // 1. Synthetic case: A is 35.00 with shipping, B is 29.00; explicit B selection, reason, evidence and accepted decision record.
        byte[] sampleBytes = StrictUtf8.GetBytes(BuildSyntheticExampleReportJson());
        var report = ParseReportBytes(sampleBytes, "synthetic_quotes_report.json");
        if (report.Groups.Length != 2 || report.Offers.Length != 4 || report.Issues.Length != 1)
            throw new Exception("Synthetic report counts failed.");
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
        if ((long)parsedExport["version"] != 1 || (string)parsedExport["record_type"] != "quote_decision_record" ||
            (string)parsedExport["report_source"] != "synthetic_quotes_report.json" ||
            (long)parsedExport["report_version"] != 1 ||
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
