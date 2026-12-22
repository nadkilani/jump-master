using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

// Local file comparison runner for the shared Windows contract:
//   Root\runtime\python.exe -I -B -m freefall.parallel_review
// Working directory is Root\runtime, no shell, no PATH lookup, no inherited
// credentials, bounded stdout/stderr reads (256 KiB max reply), timeout,
// cancellation via job object + process kill, and strict response checks.
public sealed class ParallelReviewResult {
    public bool Ok;
    public string Review;
    public string Error;
    public bool Parallel;
    public bool Verified;
    public bool Cancelled;
    public bool TimedOut;
    public int ExitCode;
}

public static class ParallelReviewRunner {
    public const int ProtocolVersion = 1;
    public const int MaxReplyBytes = 256 * 1024;
    public const int DefaultTimeoutMs = 60000;
    public const int MaxErrorChars = 240;
    public const string WorkflowRevisions = "revisions";
    public const string WorkflowExports = "exports";
    public const string ModuleArguments = "-I -B -m freefall.parallel_review";

    static readonly UTF8Encoding Utf8Strict = new UTF8Encoding(false, true);
    static readonly UTF8Encoding Utf8Write = new UTF8Encoding(false);
    static readonly string[] SafeEnvironmentNames = { "SystemRoot", "WINDIR", "TEMP", "TMP" };

    // Patterns that indicate raw stack traces, exception dumps, or local path leaks.
    static readonly Regex UnsafeErrorPattern = new Regex(
        @"(traceback\s*\(|file\s+""|\b[A-Za-z_][A-Za-z0-9_]*(?:Error|Exception)\s*:|[a-zA-Z]:\\|\\\\[^\s\\]+|/home/|/Users/|at\s+[A-Za-z0-9_.]+\(|0x[0-9a-fA-F]{6,})",
        RegexOptions.IgnoreCase);

    const string FallbackError = "Could not compare these files. Check that both files are readable and try again.";

    // ---- Job object P/Invoke (Windows only; kills python.exe and any child workers together)
    [StructLayout(LayoutKind.Sequential)]
    struct JobLimits {
        public long ProcessTime, JobTime;
        public uint Flags;
        public UIntPtr MinSet, MaxSet;
        public uint ActiveProcesses;
        public UIntPtr Affinity;
        public uint Priority, Scheduling;
        public ulong ReadOps, WriteOps, OtherOps, ReadBytes, WriteBytes, OtherBytes;
        public UIntPtr ProcessMemory, JobMemory, PeakProcess, PeakJob;
    }
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern IntPtr CreateJobObject(IntPtr attributes, string name);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool SetInformationJobObject(IntPtr job, int kind, ref JobLimits limits, int length);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool TerminateJobObject(IntPtr job, uint code);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool CloseHandle(IntPtr handle);

    static IntPtr TryAttachJob(Process process) {
        if (Path.DirectorySeparatorChar != '\\') return IntPtr.Zero;
        IntPtr job = IntPtr.Zero;
        try {
            job = CreateJobObject(IntPtr.Zero, null);
            if (job == IntPtr.Zero) return IntPtr.Zero;
            var limits = new JobLimits { Flags = 0x2000 }; // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if (!SetInformationJobObject(job, 9, ref limits, Marshal.SizeOf(typeof(JobLimits))) ||
                !AssignProcessToJobObject(job, process.Handle)) {
                CloseHandle(job);
                return IntPtr.Zero;
            }
            return job;
        } catch (Exception) {
            if (job != IntPtr.Zero) {
                try { CloseHandle(job); } catch (Exception) { }
            }
            return IntPtr.Zero;
        }
    }

    static void TerminateRun(ref IntPtr job, Process process) {
        IntPtr handle = Interlocked.Exchange(ref job, IntPtr.Zero);
        if (handle != IntPtr.Zero) {
            try { TerminateJobObject(handle, 1); } catch (Exception) { }
            try { CloseHandle(handle); } catch (Exception) { }
        }
        if (process != null) {
            try { if (!process.HasExited) process.Kill(); }
            catch (InvalidOperationException) { }
            catch (System.ComponentModel.Win32Exception) { }
        }
    }

    static void CloseJob(ref IntPtr job) {
        IntPtr handle = Interlocked.Exchange(ref job, IntPtr.Zero);
        if (handle != IntPtr.Zero) {
            try { CloseHandle(handle); } catch (Exception) { }
        }
    }

    // ---- Validation and path privacy helpers
    public static bool IsValidWorkflow(string workflow) {
        return String.Equals(workflow, WorkflowRevisions, StringComparison.Ordinal) ||
               String.Equals(workflow, WorkflowExports, StringComparison.Ordinal);
    }

    public static string ExpectedExtension(string workflow) {
        if (String.Equals(workflow, WorkflowRevisions, StringComparison.Ordinal)) return ".txt";
        if (String.Equals(workflow, WorkflowExports, StringComparison.Ordinal)) return ".csv";
        return null;
    }

    public static string ValidateLocalFile(string workflow, string path, string slotName) {
        string ext = ExpectedExtension(workflow);
        if (ext == null) return "Choose revisions or exports before comparing files.";
        string prefix = String.IsNullOrEmpty(slotName) ? "" : slotName + ": ";
        if (String.IsNullOrWhiteSpace(path)) return prefix + "choose a local " + ext + " file.";
        for (int i = 0; i < path.Length; i++) {
            if (path[i] < 0x20 || path[i] == 0x7F) return prefix + "choose a regular local " + ext + " file.";
        }
        bool windows = Path.DirectorySeparatorChar == '\\';
        if (windows) {
            if (path.Length < 4 || !IsAsciiLetter(path[0]) || path[1] != ':' || path[2] != '\\' || path.IndexOf(':', 2) >= 0)
                return prefix + "choose a local " + ext + " file on this PC.";
        } else {
            if (!Path.IsPathRooted(path)) return prefix + "choose a local " + ext + " file on this PC.";
        }
        string full;
        try { full = Path.GetFullPath(path); }
        catch (Exception) { return prefix + "choose a local " + ext + " file on this PC."; }
        if (!String.Equals(full, path, StringComparison.Ordinal))
            return prefix + "choose a direct local " + ext + " path.";
        if (!String.Equals(Path.GetExtension(path), ext, StringComparison.OrdinalIgnoreCase))
            return prefix + "choose a " + ext + " file for this comparison.";
        if (windows) {
            try {
                var drive = new DriveInfo(Path.GetPathRoot(path));
                if (drive.DriveType == DriveType.Network || drive.DriveType == DriveType.Unknown ||
                    drive.DriveType == DriveType.NoRootDirectory)
                    return prefix + "choose a local file on this PC, not a network location.";
            } catch (Exception) {
                return prefix + "choose a local file on this PC.";
            }
        }
        if (Directory.Exists(path) || !File.Exists(path))
            return prefix + "the selected file is missing. Choose it again.";
        try {
            string cursor = path;
            while (!String.IsNullOrEmpty(cursor)) {
                if (ParallelReviewFileStamp.IsLink(cursor))
                    return prefix + "choose a regular local file, not a link.";
                string parent = Path.GetDirectoryName(cursor);
                if (String.Equals(parent, cursor, StringComparison.Ordinal)) break;
                cursor = parent;
            }
            if (ParallelReviewFileStamp.IsOnlineOnly(path))
                return prefix + "this file is only online. Right-click it and choose: Always keep on this device.";
        } catch (Exception) {
            return prefix + "could not verify that this file is readable.";
        }
        return null;
    }

    public static string ValidatePair(string workflow, string leftPath, string rightPath) {
        if (!IsValidWorkflow(workflow)) return "Choose revisions or exports before comparing files.";
        string leftLabel = workflow == WorkflowRevisions ? "Before" : "Ledger";
        string rightLabel = workflow == WorkflowRevisions ? "After" : "Summary";
        string err = ValidateLocalFile(workflow, leftPath, leftLabel);
        if (err != null) return err;
        err = ValidateLocalFile(workflow, rightPath, rightLabel);
        if (err != null) return err;
        var cmp = Path.DirectorySeparatorChar == '\\' ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal;
        if (String.Equals(leftPath, rightPath, cmp))
            return "Choose two different files to compare.";
        return null;
    }

    // Never expose full directory paths in UI labels or error messages.
    // Shows only the file name, plus the immediate parent folder name when both files share the same name.
    public static string DisplayName(string path, string otherPath) {
        if (String.IsNullOrWhiteSpace(path)) return "";
        string name = FileNameOnly(path);
        if (String.IsNullOrEmpty(name)) return "";
        if (!String.IsNullOrWhiteSpace(otherPath)) {
            string otherName = FileNameOnly(otherPath);
            if (String.Equals(name, otherName, StringComparison.OrdinalIgnoreCase)) {
                string parent = ImmediateParentName(path);
                string otherParent = ImmediateParentName(otherPath);
                if (!String.IsNullOrEmpty(parent) && !String.Equals(parent, otherParent, StringComparison.OrdinalIgnoreCase))
                    return parent + " / " + name;
            }
        }
        return name;
    }

    static string FileNameOnly(string path) {
        int slash = path.LastIndexOfAny(new[] { '\\', '/' });
        return slash >= 0 ? path.Substring(slash + 1) : path;
    }

    static string ImmediateParentName(string path) {
        int slash = path.LastIndexOfAny(new[] { '\\', '/' });
        if (slash <= 0) return "";
        string dir = path.Substring(0, slash).TrimEnd('\\', '/');
        if (dir.Length <= 2 && dir.EndsWith(":", StringComparison.Ordinal)) return "";
        int prev = dir.LastIndexOfAny(new[] { '\\', '/' });
        return prev >= 0 ? dir.Substring(prev + 1) : dir;
    }

    static bool IsAsciiLetter(char c) {
        return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z');
    }

    // ---- Protocol serialization and strict validation
    public static string BuildRequestJson(string workflow, string leftPath, string rightPath) {
        var serializer = new JavaScriptSerializer();
        var payload = new Dictionary<string, object> {
            { "version", ProtocolVersion },
            { "workflow", workflow },
            { "left", leftPath },
            { "right", rightPath }
        };
        string line = serializer.Serialize(payload);
        if (line.IndexOf('\n') >= 0 || line.IndexOf('\r') >= 0)
            throw new InvalidOperationException("Request payload must be a single line.");
        return line;
    }

    public static ParallelReviewResult ParseResponse(byte[] stdoutBytes, bool stdoutTruncated, int exitCode) {
        if (stdoutTruncated)
            return Fail("The comparison reply was too large to display. Try smaller files.", exitCode);
        if (stdoutBytes == null || stdoutBytes.Length == 0)
            return Fail("The comparison ended without a reply. Try again.", exitCode);

        string text;
        try { text = Utf8Strict.GetString(stdoutBytes); }
        catch (DecoderFallbackException) {
            return Fail("The comparison returned an unreadable reply. Try again.", exitCode);
        }
        text = text.Trim();
        if (text.Length < 2 || text[0] != '{' || text[text.Length - 1] != '}')
            return Fail("The comparison returned a malformed reply. Try again.", exitCode);

        Dictionary<string, object> data;
        try {
            var serializer = new JavaScriptSerializer { MaxJsonLength = MaxReplyBytes * 2, RecursionLimit = 16 };
            data = serializer.Deserialize<Dictionary<string, object>>(text);
        } catch (Exception) {
            return Fail("The comparison returned a malformed reply. Try again.", exitCode);
        }
        if (data == null)
            return Fail("The comparison returned a malformed reply. Try again.", exitCode);

        object versionObj;
        if (!data.TryGetValue("version", out versionObj) || !(versionObj is int) || (int)versionObj != ProtocolVersion)
            return Fail("The comparison returned an unsupported reply version.", exitCode);

        object okObj;
        if (!data.TryGetValue("ok", out okObj) || !(okObj is bool))
            return Fail("The comparison returned an incomplete reply. Try again.", exitCode);

        bool ok = (bool)okObj;
        if (!ok) {
            object errObj;
            string rawError = data.TryGetValue("error", out errObj) ? errObj as string : null;
            return Fail(SanitizeSafeError(rawError), exitCode);
        }

        if (exitCode != 0)
            return Fail("The comparison reported an error before finishing. Try again.", exitCode);

        object parallelObj, verifiedObj, reviewObj;
        bool parallel = data.TryGetValue("parallel", out parallelObj) && parallelObj is bool && (bool)parallelObj;
        bool verified = data.TryGetValue("verified", out verifiedObj) && verifiedObj is bool && (bool)verifiedObj;
        if (!parallel || !verified)
            return Fail("The comparison could not confirm a verified parallel result. No result was shown.", exitCode);

        string rawReview = data.TryGetValue("review", out reviewObj) ? reviewObj as string : null;
        string cleanReview = SanitizeReviewText(rawReview);
        if (String.IsNullOrWhiteSpace(cleanReview))
            return Fail("The comparison returned an empty review. Try again.", exitCode);

        return new ParallelReviewResult {
            Ok = true,
            Review = cleanReview,
            Error = null,
            Parallel = true,
            Verified = true,
            ExitCode = 0
        };
    }

    public static string SanitizeSafeError(string raw) {
        if (String.IsNullOrWhiteSpace(raw)) return FallbackError;
        var sb = new StringBuilder(Math.Min(raw.Length, MaxErrorChars));
        bool lastSpace = false;
        for (int i = 0; i < raw.Length; i++) {
            char c = raw[i];
            if (c == '\r' || c == '\n' || c == '\t') {
                if (!lastSpace && sb.Length > 0) { sb.Append(' '); lastSpace = true; }
                continue;
            }
            if (c < 0x20 || c == 0x7F) continue;
            if (c == ' ') {
                if (!lastSpace && sb.Length > 0) { sb.Append(' '); lastSpace = true; }
                continue;
            }
            sb.Append(c);
            lastSpace = false;
            if (sb.Length > MaxErrorChars) return FallbackError;
        }
        string clean = sb.ToString().Trim();
        if (clean.Length == 0 || UnsafeErrorPattern.IsMatch(clean)) return FallbackError;
        return clean;
    }

    static string SanitizeReviewText(string raw) {
        if (String.IsNullOrEmpty(raw)) return "";
        string normalized = raw.Replace("\r\n", "\n").Replace('\r', '\n');
        var sb = new StringBuilder(normalized.Length);
        for (int i = 0; i < normalized.Length; i++) {
            char c = normalized[i];
            if (c == '\n' || c == '\t' || (c >= 0x20 && c != 0x7F)) sb.Append(c);
        }
        // Trailing whitespace may be the only edit in the final line.
        return sb.ToString();
    }

    static ParallelReviewResult Fail(string message, int exitCode) {
        return new ParallelReviewResult {
            Ok = false,
            Review = null,
            Error = message,
            Parallel = false,
            Verified = false,
            ExitCode = exitCode
        };
    }

    // ---- ProcessStartInfo builder (exposed for checks and tests)
    public static ProcessStartInfo BuildStartInfo(string root, out string problem) {
        problem = null;
        if (String.IsNullOrWhiteSpace(root)) {
            problem = "The bundled comparison runtime is missing. Reinstall Jump Master and try again.";
            return null;
        }
        string fullRoot;
        try { fullRoot = Path.GetFullPath(root); }
        catch (Exception) {
            problem = "The bundled comparison runtime is missing. Reinstall Jump Master and try again.";
            return null;
        }
        string runtimeDir = Path.Combine(fullRoot, "runtime");
        string pythonExe = Path.Combine(runtimeDir, Path.DirectorySeparatorChar == '\\' ? "python.exe" : "python3");
        if (!Directory.Exists(runtimeDir) || !File.Exists(pythonExe)) {
            problem = "The bundled comparison runtime is missing. Reinstall Jump Master and try again.";
            return null;
        }
        var start = new ProcessStartInfo(pythonExe, ModuleArguments) {
            WorkingDirectory = runtimeDir,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true
        };
        start.EnvironmentVariables.Clear();
        foreach (var envName in SafeEnvironmentNames) {
            string val = Environment.GetEnvironmentVariable(envName);
            if (!String.IsNullOrEmpty(val)) start.EnvironmentVariables[envName] = val;
        }
        return start;
    }

    // ---- Exact reflection entry point for Codex integration verification on synthetic data:
    // Type:   ParallelReviewRunner (global namespace in JumpMaster.exe)
    // Method: RunReal(string root, string workflow, string leftPath, string rightPath, int timeoutMs)
    // Returns: ParallelReviewResult (public fields: Ok, Review, Error, Parallel, Verified, Cancelled, TimedOut, ExitCode)
    public static ParallelReviewResult RunReal(string root, string workflow, string leftPath, string rightPath, int timeoutMs) {
        int effectiveTimeout = timeoutMs > 0 ? timeoutMs : DefaultTimeoutMs;
        return Task.Run(delegate {
            return RunAsync(root, workflow, leftPath, rightPath, CancellationToken.None, effectiveTimeout);
        }).GetAwaiter().GetResult();
    }

    public static Task<ParallelReviewResult> RunAsync(string root, string workflow, string leftPath, string rightPath, CancellationToken cancel) {
        return RunAsync(root, workflow, leftPath, rightPath, cancel, DefaultTimeoutMs);
    }

    public static async Task<ParallelReviewResult> RunAsync(string root, string workflow, string leftPath, string rightPath, CancellationToken cancel, int timeoutMs) {
        if (cancel.IsCancellationRequested) {
            return new ParallelReviewResult { Ok = false, Cancelled = true, Error = "Comparison stopped.", ExitCode = -1 };
        }
        string pairError = ValidatePair(workflow, leftPath, rightPath);
        if (pairError != null) return Fail(pairError, -1);

        string runtimeProblem;
        ProcessStartInfo start = BuildStartInfo(root, out runtimeProblem);
        if (start == null) return Fail(runtimeProblem, -1);

        int effectiveTimeout = timeoutMs > 0 ? timeoutMs : DefaultTimeoutMs;
        byte[] requestBytes = Utf8Write.GetBytes(BuildRequestJson(workflow, leftPath, rightPath) + "\n");

        return await RunProcessAsync(start, requestBytes, cancel, effectiveTimeout).ConfigureAwait(false);
    }

    // Internal helper also used by offline tests with synthetic process invocations.
    internal static async Task<ParallelReviewResult> RunProcessAsync(ProcessStartInfo start, byte[] requestBytes, CancellationToken cancel, int timeoutMs) {
        using (var timeoutCts = new CancellationTokenSource(timeoutMs))
        using (var linked = CancellationTokenSource.CreateLinkedTokenSource(cancel, timeoutCts.Token)) {
            Process process = null;
            IntPtr job = IntPtr.Zero;
            try {
                process = Process.Start(start);
                if (process == null) return Fail("Could not start the comparison process. Reinstall Jump Master and try again.", -1);
                job = TryAttachJob(process);

                var overflowed = new int[1];
                using (linked.Token.Register(delegate { TerminateRun(ref job, process); })) {
                    Task<byte[]> stdoutTask = ReadBoundedAsync(process.StandardOutput.BaseStream, MaxReplyBytes, overflowed, delegate {
                        TerminateRun(ref job, process);
                    }, linked.Token);
                    Task stderrTask = DrainStreamAsync(process.StandardError.BaseStream, linked.Token);
                    Task writeTask = Task.Run(delegate {
                        try {
                            process.StandardInput.BaseStream.Write(requestBytes, 0, requestBytes.Length);
                            process.StandardInput.BaseStream.Flush();
                        } catch (IOException) { }
                        catch (ObjectDisposedException) { }
                        catch (InvalidOperationException) { }
                        try { process.StandardInput.Close(); }
                        catch (IOException) { }
                        catch (ObjectDisposedException) { }
                        catch (InvalidOperationException) { }
                    });
                    Task exitTask = Task.Run(delegate {
                        try { process.WaitForExit(); }
                        catch (InvalidOperationException) { }
                    });

                    Task allWork = Task.WhenAll(writeTask, stdoutTask, stderrTask, exitTask);
                    Task cancelSignal = WaitForCancellationAsync(linked.Token);
                    Task finished = await Task.WhenAny(allWork, cancelSignal).ConfigureAwait(false);

                    if (finished == cancelSignal) {
                        TerminateRun(ref job, process);
                        await Task.WhenAny(allWork, Task.Delay(1500)).ConfigureAwait(false);
                        if (Volatile.Read(ref overflowed[0]) != 0)
                            return Fail("The comparison reply was too large to display. Try smaller files.", -1);
                        if (cancel.IsCancellationRequested)
                            return new ParallelReviewResult { Ok = false, Cancelled = true, Error = "Comparison stopped.", ExitCode = -1 };
                        return new ParallelReviewResult { Ok = false, TimedOut = true, Error = "The comparison timed out. Try smaller files or run it again.", ExitCode = -1 };
                    }

                    await allWork.ConfigureAwait(false);
                    if (Volatile.Read(ref overflowed[0]) != 0)
                        return Fail("The comparison reply was too large to display. Try smaller files.", -1);
                    if (cancel.IsCancellationRequested)
                        return new ParallelReviewResult { Ok = false, Cancelled = true, Error = "Comparison stopped.", ExitCode = -1 };
                    if (timeoutCts.IsCancellationRequested)
                        return new ParallelReviewResult { Ok = false, TimedOut = true, Error = "The comparison timed out. Try smaller files or run it again.", ExitCode = -1 };

                    int exitCode = process.ExitCode;
                    return ParseResponse(stdoutTask.Result, false, exitCode);
                }
            } catch (OperationCanceledException) {
                TerminateRun(ref job, process);
                if (cancel.IsCancellationRequested)
                    return new ParallelReviewResult { Ok = false, Cancelled = true, Error = "Comparison stopped.", ExitCode = -1 };
                return new ParallelReviewResult { Ok = false, TimedOut = true, Error = "The comparison timed out. Try smaller files or run it again.", ExitCode = -1 };
            } catch (Exception) {
                TerminateRun(ref job, process);
                return Fail("Could not start the comparison process. Check that the runtime folder is intact.", -1);
            } finally {
                if (process != null) {
                    try { if (!process.HasExited) TerminateRun(ref job, process); }
                    catch (Exception) { TerminateRun(ref job, process); }
                    CloseJob(ref job);
                    try { process.Dispose(); } catch (Exception) { }
                } else {
                    CloseJob(ref job);
                }
            }
        }
    }

    static async Task<byte[]> ReadBoundedAsync(Stream stream, int maxBytes, int[] overflowed, Action onOverflow, CancellationToken cancel) {
        using (var memory = new MemoryStream()) {
            var buffer = new byte[4096];
            int total = 0;
            try {
                while (!cancel.IsCancellationRequested) {
                    int read = await stream.ReadAsync(buffer, 0, buffer.Length, cancel).ConfigureAwait(false);
                    if (read <= 0) break;
                    total += read;
                    if (total > maxBytes) {
                        Volatile.Write(ref overflowed[0], 1);
                        if (onOverflow != null) onOverflow();
                        return null;
                    }
                    memory.Write(buffer, 0, read);
                }
            } catch (IOException) { }
            catch (ObjectDisposedException) { }
            catch (OperationCanceledException) { }
            return memory.ToArray();
        }
    }

    static async Task DrainStreamAsync(Stream stream, CancellationToken cancel) {
        var buffer = new byte[4096];
        try {
            while (!cancel.IsCancellationRequested) {
                int read = await stream.ReadAsync(buffer, 0, buffer.Length, cancel).ConfigureAwait(false);
                if (read <= 0) break;
            }
        } catch (IOException) { }
        catch (ObjectDisposedException) { }
        catch (OperationCanceledException) { }
    }

    static Task WaitForCancellationAsync(CancellationToken token) {
        var tcs = new TaskCompletionSource<bool>();
        if (token.IsCancellationRequested) {
            tcs.TrySetResult(true);
            return tcs.Task;
        }
        token.Register(delegate { tcs.TrySetResult(true); });
        return tcs.Task;
    }
}
