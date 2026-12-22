using System;
using System.Collections.Generic;
using System.IO;

// Explorer pair-drop validation and deterministic slot ordering for Compare files.
// Reads only path syntax and filesystem metadata via existing ParallelReviewRunner and
// ParallelReviewFileStamp helpers. Never reads file contents, never follows links,
// and never runs comparisons or model calls.
public enum ParallelReviewIntakeRejectReason {
    None = 0,
    Busy = 1,
    SessionLocked = 2,
    NoFileDrop = 3,
    WrongCount = 4,
    Folder = 5,
    NetworkPath = 6,
    DisallowedExtension = 7,
    MixedExtensions = 8,
    DuplicatePath = 9,
    InvalidPath = 10
}

public sealed class ParallelReviewIntakeDecision {
    public readonly bool Accepted;
    public readonly ParallelReviewIntakeRejectReason Reason;
    public readonly string Workflow;
    public readonly string LeftPath;
    public readonly string RightPath;
    public readonly string Error;
    public readonly bool OrderInferred;

    public ParallelReviewIntakeDecision(
        bool accepted,
        ParallelReviewIntakeRejectReason reason,
        string workflow,
        string leftPath,
        string rightPath,
        string error,
        bool orderInferred) {
        Accepted = accepted;
        Reason = reason;
        Workflow = workflow ?? "";
        LeftPath = leftPath ?? "";
        RightPath = rightPath ?? "";
        Error = error ?? "";
        OrderInferred = orderInferred;
    }
}

public static class ParallelReviewIntake {
    const string ErrDropTwo = "Drop two local .txt or .csv files.";
    const string ErrBusy = "Wait for the current comparison to finish or stop it before dropping new files.";
    const string ErrLocked = "Files cannot be dropped while this PC is locked.";
    const string ErrOneItem = "Drop two files at once, not one.";
    const string ErrTooMany = "Drop only two files at once.";
    const string ErrFolder = "Folders cannot be compared. Drop two local .txt or .csv files.";
    const string ErrNetwork = "Network locations are not allowed. Drop two local .txt or .csv files on this PC.";
    const string ErrMixedExt = "Drop two .txt files or two .csv files, not a mix of both.";
    const string ErrDuplicate = "Drop two different files to compare.";
    const string ErrRegular = "Drop two regular local .txt or .csv files.";

    static readonly string[] RevisionsLeftTokens = {
        "before", "old", "orig", "original", "prev", "previous", "prior", "baseline", "base", "initial", "draft"
    };
    static readonly string[] RevisionsRightTokens = {
        "after", "new", "revised", "revision", "updated", "update", "current", "final", "next", "latest", "edited"
    };
    static readonly string[] ExportsLeftTokens = {
        "ledger", "ledgers", "transactions", "transaction", "entries", "journal", "detail", "details"
    };
    static readonly string[] ExportsRightTokens = {
        "summary", "summaries", "totals", "total", "rollup", "rollups", "overview"
    };

    public static ParallelReviewIntakeDecision EvaluateDrop(string[] paths, bool isBusy, bool isSessionLocked) {
        if (isBusy) return Reject(ParallelReviewIntakeRejectReason.Busy, ErrBusy);
        if (isSessionLocked) return Reject(ParallelReviewIntakeRejectReason.SessionLocked, ErrLocked);
        if (paths == null) return Reject(ParallelReviewIntakeRejectReason.NoFileDrop, ErrDropTwo);
        if (paths.Length == 0) return Reject(ParallelReviewIntakeRejectReason.WrongCount, ErrDropTwo);

        if (paths.Length == 1) {
            string single = paths[0];
            if (IsNetworkOrUriPath(single)) return Reject(ParallelReviewIntakeRejectReason.NetworkPath, ErrNetwork);
            if (IsSafeLocalDirectory(single)) return Reject(ParallelReviewIntakeRejectReason.Folder, ErrFolder);
            return Reject(ParallelReviewIntakeRejectReason.WrongCount, ErrOneItem);
        }
        if (paths.Length != 2) {
            return Reject(ParallelReviewIntakeRejectReason.WrongCount, ErrTooMany);
        }

        string p0 = paths[0];
        string p1 = paths[1];
        if (!HasSafeCharacters(p0) || !HasSafeCharacters(p1)) {
            return Reject(ParallelReviewIntakeRejectReason.InvalidPath, ErrRegular);
        }

        // Reject network, UNC, device, and URI paths before touching the filesystem.
        if (IsNetworkOrUriPath(p0) || IsNetworkOrUriPath(p1)) {
            return Reject(ParallelReviewIntakeRejectReason.NetworkPath, ErrNetwork);
        }
        if (IsNetworkDrive(p0) || IsNetworkDrive(p1)) {
            return Reject(ParallelReviewIntakeRejectReason.NetworkPath, ErrNetwork);
        }

        // Reject folders explicitly before extension checks (even folders named e.g. "notes.txt").
        if (IsSafeLocalDirectory(p0) || IsSafeLocalDirectory(p1)) {
            return Reject(ParallelReviewIntakeRejectReason.Folder, ErrFolder);
        }

        string ext0 = SafeExtension(p0);
        string ext1 = SafeExtension(p1);
        bool ext0Txt = String.Equals(ext0, ".txt", StringComparison.OrdinalIgnoreCase);
        bool ext0Csv = String.Equals(ext0, ".csv", StringComparison.OrdinalIgnoreCase);
        bool ext1Txt = String.Equals(ext1, ".txt", StringComparison.OrdinalIgnoreCase);
        bool ext1Csv = String.Equals(ext1, ".csv", StringComparison.OrdinalIgnoreCase);

        if ((!ext0Txt && !ext0Csv) || (!ext1Txt && !ext1Csv)) {
            return Reject(ParallelReviewIntakeRejectReason.DisallowedExtension, ErrDropTwo);
        }
        if ((ext0Txt && ext1Csv) || (ext0Csv && ext1Txt)) {
            return Reject(ParallelReviewIntakeRejectReason.MixedExtensions, ErrMixedExt);
        }

        string workflow = ext0Txt ? ParallelReviewRunner.WorkflowRevisions : ParallelReviewRunner.WorkflowExports;

        var pathCmp = Path.DirectorySeparatorChar == '\\' ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal;
        if (String.Equals(p0, p1, pathCmp)) {
            return Reject(ParallelReviewIntakeRejectReason.DuplicatePath, ErrDuplicate);
        }

        string left;
        string right;
        bool inferred;
        OrderPair(workflow, p0, p1, out left, out right, out inferred);

        // Enforce all canonical local-file, drive, existence, link, and online-only rules via the existing validator.
        string pairError = ParallelReviewRunner.ValidatePair(workflow, left, right);
        if (pairError != null) {
            return Reject(ParallelReviewIntakeRejectReason.InvalidPath, pairError);
        }

        // Reject distinct paths that resolve to the same underlying file (e.g. NTFS hard links) using metadata only.
        ParallelReviewFileStamp leftStamp = ParallelReviewFileStamp.Capture(left);
        ParallelReviewFileStamp rightStamp = ParallelReviewFileStamp.Capture(right);
        if (!leftStamp.Exists || !rightStamp.Exists) {
            return Reject(ParallelReviewIntakeRejectReason.InvalidPath, ErrRegular);
        }
        if (leftStamp.VolumeSerial != 0 && leftStamp.FileIndex != 0 &&
            leftStamp.VolumeSerial == rightStamp.VolumeSerial &&
            leftStamp.FileIndex == rightStamp.FileIndex) {
            return Reject(ParallelReviewIntakeRejectReason.DuplicatePath, ErrDuplicate);
        }

        return new ParallelReviewIntakeDecision(true, ParallelReviewIntakeRejectReason.None, workflow, left, right, "", inferred);
    }

    // Deterministically orders two paths into (left, right) for the workflow regardless of Explorer drag order.
    // Symmetric: OrderPair(wf, a, b) always yields the same (left, right) as OrderPair(wf, b, a).
    public static void OrderPair(
        string workflow,
        string firstPath,
        string secondPath,
        out string leftPath,
        out string rightPath,
        out bool inferredFromRole) {
        string a = firstPath ?? "";
        string b = secondPath ?? "";

        int scoreA = RoleScore(workflow, FileStemOnly(a));
        int scoreB = RoleScore(workflow, FileStemOnly(b));
        if (scoreA != scoreB) {
            inferredFromRole = true;
            if (scoreA < scoreB) { leftPath = a; rightPath = b; }
            else { leftPath = b; rightPath = a; }
            return;
        }

        string parentA = ImmediateParentOnly(a);
        string parentB = ImmediateParentOnly(b);
        if (!String.Equals(parentA, parentB, StringComparison.OrdinalIgnoreCase)) {
            int pScoreA = RoleScore(workflow, parentA);
            int pScoreB = RoleScore(workflow, parentB);
            if (pScoreA != pScoreB) {
                inferredFromRole = true;
                if (pScoreA < pScoreB) { leftPath = a; rightPath = b; }
                else { leftPath = b; rightPath = a; }
                return;
            }
        }

        inferredFromRole = false;
        string dispA = ParallelReviewRunner.DisplayName(a, b);
        string dispB = ParallelReviewRunner.DisplayName(b, a);
        int cmp = NaturalCompare(dispA, dispB);
        if (cmp == 0) cmp = NaturalCompare(a, b);
        if (cmp == 0) cmp = String.CompareOrdinal(a, b);

        if (cmp <= 0) { leftPath = a; rightPath = b; }
        else { leftPath = b; rightPath = a; }
    }

    static ParallelReviewIntakeDecision Reject(ParallelReviewIntakeRejectReason reason, string error) {
        return new ParallelReviewIntakeDecision(false, reason, "", "", "", error, false);
    }

    static bool HasSafeCharacters(string path) {
        if (String.IsNullOrWhiteSpace(path)) return false;
        for (int i = 0; i < path.Length; i++) {
            if (path[i] < 0x20 || path[i] == 0x7F) return false;
        }
        return true;
    }

    static bool IsNetworkOrUriPath(string path) {
        if (String.IsNullOrWhiteSpace(path)) return false;
        if (path.StartsWith(@"\\", StringComparison.Ordinal) || path.StartsWith("//", StringComparison.Ordinal))
            return true;
        if (path.IndexOf("://", StringComparison.Ordinal) >= 0)
            return true;
        return false;
    }

    static bool IsNetworkDrive(string path) {
        if (Path.DirectorySeparatorChar != '\\') return false;
        if (String.IsNullOrWhiteSpace(path) || path.Length < 3 || !IsAsciiLetter(path[0]) || path[1] != ':' || path[2] != '\\')
            return false;
        try {
            var drive = new DriveInfo(path.Substring(0, 3));
            return drive.DriveType == DriveType.Network ||
                   drive.DriveType == DriveType.Unknown ||
                   drive.DriveType == DriveType.NoRootDirectory;
        } catch (Exception) {
            return true;
        }
    }

    static bool IsSafeLocalDirectory(string path) {
        if (!HasSafeCharacters(path) || IsNetworkOrUriPath(path)) return false;
        if (Path.DirectorySeparatorChar == '\\') {
            if (path.Length < 3 || !IsAsciiLetter(path[0]) || path[1] != ':' || path[2] != '\\' || path.IndexOf(':', 2) >= 0)
                return false;
        } else {
            if (!Path.IsPathRooted(path)) return false;
        }
        try { return Directory.Exists(path); }
        catch (Exception) { return false; }
    }

    static string SafeExtension(string path) {
        try { return Path.GetExtension(path) ?? ""; }
        catch (Exception) { return ""; }
    }

    static bool IsAsciiLetter(char c) {
        return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z');
    }

    static string FileStemOnly(string path) {
        if (String.IsNullOrEmpty(path)) return "";
        int slash = path.LastIndexOfAny(new[] { '\\', '/' });
        string name = slash >= 0 ? path.Substring(slash + 1) : path;
        int dot = name.LastIndexOf('.');
        return dot > 0 ? name.Substring(0, dot) : name;
    }

    static string ImmediateParentOnly(string path) {
        if (String.IsNullOrEmpty(path)) return "";
        int slash = path.LastIndexOfAny(new[] { '\\', '/' });
        if (slash <= 0) return "";
        string dir = path.Substring(0, slash).TrimEnd('\\', '/');
        if (dir.Length <= 2 && dir.EndsWith(":", StringComparison.Ordinal)) return "";
        int prev = dir.LastIndexOfAny(new[] { '\\', '/' });
        return prev >= 0 ? dir.Substring(prev + 1) : dir;
    }

    static int RoleScore(string workflow, string text) {
        if (String.IsNullOrEmpty(text)) return 0;
        List<string> tokens = Tokenize(text);
        string[] leftList = String.Equals(workflow, ParallelReviewRunner.WorkflowExports, StringComparison.Ordinal)
            ? ExportsLeftTokens
            : RevisionsLeftTokens;
        string[] rightList = String.Equals(workflow, ParallelReviewRunner.WorkflowExports, StringComparison.Ordinal)
            ? ExportsRightTokens
            : RevisionsRightTokens;

        bool hasLeft = false;
        bool hasRight = false;
        for (int i = 0; i < tokens.Count; i++) {
            string token = tokens[i];
            if (ContainsWord(leftList, token)) hasLeft = true;
            if (ContainsWord(rightList, token)) hasRight = true;
        }
        if (hasLeft && !hasRight) return -1;
        if (hasRight && !hasLeft) return 1;
        return 0;
    }

    static bool ContainsWord(string[] list, string word) {
        for (int i = 0; i < list.Length; i++) {
            if (String.Equals(list[i], word, StringComparison.Ordinal)) return true;
        }
        return false;
    }

    static List<string> Tokenize(string text) {
        var result = new List<string>();
        int start = -1;
        for (int i = 0; i < text.Length; i++) {
            char c = text[i];
            if (Char.IsLetterOrDigit(c)) {
                if (start < 0) {
                    start = i;
                } else if (i > start && Char.IsUpper(c) && Char.IsLower(text[i - 1])) {
                    result.Add(text.Substring(start, i - start).ToLowerInvariant());
                    start = i;
                }
            } else if (start >= 0) {
                result.Add(text.Substring(start, i - start).ToLowerInvariant());
                start = -1;
            }
        }
        if (start >= 0) result.Add(text.Substring(start).ToLowerInvariant());
        return result;
    }

    // Antisymmetric natural (numeric-aware) case-insensitive comparison.
    internal static int NaturalCompare(string a, string b) {
        string sa = a ?? "";
        string sb = b ?? "";
        int ia = 0;
        int ib = 0;
        while (ia < sa.Length && ib < sb.Length) {
            char ca = sa[ia];
            char cb = sb[ib];
            if (IsAsciiDigit(ca) && IsAsciiDigit(cb)) {
                int ea = ia;
                while (ea < sa.Length && IsAsciiDigit(sa[ea])) ea++;
                int eb = ib;
                while (eb < sb.Length && IsAsciiDigit(sb[eb])) eb++;

                int za = ia;
                while (za < ea && sa[za] == '0') za++;
                int zb = ib;
                while (zb < eb && sb[zb] == '0') zb++;

                int lenA = ea - za;
                int lenB = eb - zb;
                if (lenA != lenB) return lenA < lenB ? -1 : 1;
                for (int k = 0; k < lenA; k++) {
                    if (sa[za + k] != sb[zb + k]) return sa[za + k] < sb[zb + k] ? -1 : 1;
                }
                ia = ea;
                ib = eb;
                continue;
            }

            char ua = Char.ToUpperInvariant(ca);
            char ub = Char.ToUpperInvariant(cb);
            if (ua != ub) return ua < ub ? -1 : 1;
            ia++;
            ib++;
        }
        if (ia < sa.Length) return 1;
        if (ib < sb.Length) return -1;
        return String.CompareOrdinal(sa, sb);
    }

    static bool IsAsciiDigit(char c) {
        return c >= '0' && c <= '9';
    }
}
