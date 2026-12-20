using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

// Reusable, bounded runner for offline Python modules packaged inside Jump Master's
// bundled runtime (Root/runtime/python.exe -I -B -m <module> ...).
// Used by verified Excel workbook export (freefall.order_workbook) and designed to
// be reused by quote intake (freefall.quote_intake). No shell evaluation, no PATH
// lookup, no provider keys or credentials, bounded output and timeout, clean cancel.

enum QuotePythonOutcome {
    Succeeded,
    Refused,
    ModuleMissing,
    RuntimeMissing,
    Canceled,
    TimedOut,
    StartFailed
}

sealed class QuotePythonRequest {
    public string ModuleName;
    public string[] Arguments;
    public int TimeoutMs;
}

sealed class QuotePythonResult {
    public QuotePythonOutcome Outcome;
    public int ExitCode;
    public string StdOut;
    public string StdErr;
    public string CommandLine;
    public string Detail;
}

static class QuotePythonRunner {
    public const int DefaultTimeoutMs = 30000;
    public const int MinTimeoutMs = 100;
    public const int MaxTimeoutMs = 120000;
    public const int MaxOutputChars = 65536;
    const int KillWaitMs = 2000;

    static readonly string[] KeptEnvVars = { "SystemRoot", "WINDIR", "TEMP", "TMP" };

    // Resolves Root/runtime/python.exe without ever consulting PATH.
    // Returns null if the runtime directory or python.exe is absent or linked.
    public static string ResolveBundledPython(string appRoot, out string runtimeDir) {
        runtimeDir = null;
        if (String.IsNullOrWhiteSpace(appRoot)) return null;
        try {
            string fullRoot = Path.GetFullPath(appRoot);
            string candidateRuntime = Path.GetFullPath(Path.Combine(fullRoot, "runtime"));
            string candidateExe = Path.GetFullPath(Path.Combine(candidateRuntime, "python.exe"));
            string runtimePrefix = candidateRuntime.EndsWith(Path.DirectorySeparatorChar.ToString(), StringComparison.Ordinal)
                ? candidateRuntime
                : candidateRuntime + Path.DirectorySeparatorChar;
            if (!candidateExe.StartsWith(runtimePrefix, StringComparison.OrdinalIgnoreCase))
                return null;
            if (!Directory.Exists(candidateRuntime) || !File.Exists(candidateExe))
                return null;
            if ((File.GetAttributes(candidateRuntime) & FileAttributes.ReparsePoint) != 0)
                return null;
            var exeAttr = File.GetAttributes(candidateExe);
            if ((exeAttr & (FileAttributes.ReparsePoint | FileAttributes.Directory | FileAttributes.Offline)) != 0)
                return null;
            runtimeDir = candidateRuntime;
            return candidateExe;
        } catch (Exception) {
            runtimeDir = null;
            return null;
        }
    }

    // Builds the safely quoted Windows command-line arguments:
    // -I -B -m <moduleName> <arg1> <arg2> ...
    // Reuses FullAccessRules.Join (CommandLineToArgvW / C runtime quoting rules).
    public static string BuildQuotedArguments(string moduleName, IEnumerable<string> moduleArgs) {
        if (!QuoteReviewRules.IsValidPythonModuleName(moduleName))
            throw new ArgumentException("Invalid module name.");
        var all = new List<string> { "-I", "-B", "-m", moduleName };
        if (moduleArgs != null) {
            foreach (string arg in moduleArgs) {
                if (!QuoteReviewRules.IsSafeProcessArgument(arg))
                    throw new ArgumentException("Unsafe process argument.");
                all.Add(arg);
                if (all.Count > QuoteReviewRules.MaxProcessArgs)
                    throw new ArgumentException("Too many process arguments.");
            }
        }
        return FullAccessRules.Join(all);
    }

    public static ProcessStartInfo BuildStartInfo(string appRoot, QuotePythonRequest request, out string quotedArgs) {
        if (request == null) throw new ArgumentNullException("request");
        quotedArgs = BuildQuotedArguments(request.ModuleName, request.Arguments);
        string runtimeDir;
        string pythonExe = ResolveBundledPython(appRoot, out runtimeDir);
        if (pythonExe == null) return null;
        var start = new ProcessStartInfo(pythonExe, quotedArgs) {
            WorkingDirectory = runtimeDir,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8
        };
        ScrubEnvironment(start);
        return start;
    }

    static void ScrubEnvironment(ProcessStartInfo start) {
        start.EnvironmentVariables.Clear();
        for (int i = 0; i < KeptEnvVars.Length; i++) {
            string name = KeptEnvVars[i];
            string val = Environment.GetEnvironmentVariable(name);
            if (val != null) start.EnvironmentVariables[name] = val;
        }
    }

    static int ClampTimeout(int requestedMs) {
        if (requestedMs <= 0) return DefaultTimeoutMs;
        if (requestedMs < MinTimeoutMs) return MinTimeoutMs;
        if (requestedMs > MaxTimeoutMs) return MaxTimeoutMs;
        return requestedMs;
    }

    static void KillSafe(Process process) {
        if (process == null) return;
        try {
            if (!process.HasExited) process.Kill();
        } catch (InvalidOperationException) {
        } catch (Win32Exception) {
        }
    }

    static async Task<string> ReadBoundedAsync(StreamReader reader, int maxChars) {
        var sb = new StringBuilder();
        var buf = new char[2048];
        try {
            while (true) {
                int n = await reader.ReadAsync(buf, 0, buf.Length).ConfigureAwait(false);
                if (n <= 0) break;
                int room = maxChars - sb.Length;
                if (room > 0) sb.Append(buf, 0, Math.Min(n, room));
            }
        } catch (IOException) {
        } catch (ObjectDisposedException) {
        }
        return sb.ToString();
    }

    public static async Task<QuotePythonResult> RunAsync(string appRoot, QuotePythonRequest request, CancellationToken cancel) {
        if (request == null) throw new ArgumentNullException("request");
        string quotedArgs;
        ProcessStartInfo start = BuildStartInfo(appRoot, request, out quotedArgs);
        if (start == null) {
            return new QuotePythonResult {
                Outcome = QuotePythonOutcome.RuntimeMissing,
                ExitCode = -1,
                StdOut = "",
                StdErr = "",
                CommandLine = quotedArgs,
                Detail = "The bundled runtime was not found. Reinstall or rebuild Jump Master before exporting."
            };
        }
        if (cancel.IsCancellationRequested) {
            return new QuotePythonResult {
                Outcome = QuotePythonOutcome.Canceled,
                ExitCode = -1,
                StdOut = "",
                StdErr = "",
                CommandLine = quotedArgs
            };
        }

        int timeoutMs = ClampTimeout(request.TimeoutMs);
        Process process = null;
        try {
            process = Process.Start(start);
        } catch (Exception) {
            return new QuotePythonResult {
                Outcome = QuotePythonOutcome.StartFailed,
                ExitCode = -1,
                StdOut = "",
                StdErr = "",
                CommandLine = quotedArgs,
                Detail = "Could not start the bundled runtime."
            };
        }
        if (process == null) {
            return new QuotePythonResult {
                Outcome = QuotePythonOutcome.StartFailed,
                ExitCode = -1,
                StdOut = "",
                StdErr = "",
                CommandLine = quotedArgs,
                Detail = "Could not start the bundled runtime."
            };
        }

        bool timedOut = false;
        using (process)
        using (var cancelReg = cancel.Register(delegate { KillSafe(process); })) {
            try {
                try { process.StandardInput.Close(); } catch (IOException) { } catch (ObjectDisposedException) { }

                var stdoutTask = ReadBoundedAsync(process.StandardOutput, MaxOutputChars);
                var stderrTask = ReadBoundedAsync(process.StandardError, MaxOutputChars);
                var exitTask = Task.Run(delegate { process.WaitForExit(); });

                using (var delayCts = new CancellationTokenSource()) {
                    var delayTask = Task.Delay(timeoutMs, delayCts.Token);
                    var finished = await Task.WhenAny(exitTask, delayTask).ConfigureAwait(false);
                    delayCts.Cancel();
                    if (finished != exitTask) {
                        if (!cancel.IsCancellationRequested) timedOut = true;
                        KillSafe(process);
                        using (var killDelayCts = new CancellationTokenSource()) {
                            await Task.WhenAny(exitTask, Task.Delay(KillWaitMs, killDelayCts.Token)).ConfigureAwait(false);
                            killDelayCts.Cancel();
                        }
                    }
                }

                using (var drainDelayCts = new CancellationTokenSource()) {
                    await Task.WhenAny(Task.WhenAll(stdoutTask, stderrTask), Task.Delay(KillWaitMs, drainDelayCts.Token)).ConfigureAwait(false);
                    drainDelayCts.Cancel();
                }
                string stdout = stdoutTask.IsCompleted && !stdoutTask.IsFaulted ? stdoutTask.Result : "";
                string stderr = stderrTask.IsCompleted && !stderrTask.IsFaulted ? stderrTask.Result : "";

                if (cancel.IsCancellationRequested) {
                    return new QuotePythonResult {
                        Outcome = QuotePythonOutcome.Canceled,
                        ExitCode = -1,
                        StdOut = stdout,
                        StdErr = stderr,
                        CommandLine = quotedArgs
                    };
                }
                if (timedOut) {
                    return new QuotePythonResult {
                        Outcome = QuotePythonOutcome.TimedOut,
                        ExitCode = -1,
                        StdOut = stdout,
                        StdErr = stderr,
                        CommandLine = quotedArgs
                    };
                }

                int code = process.HasExited ? process.ExitCode : -1;
                if (code == 0) {
                    return new QuotePythonResult {
                        Outcome = QuotePythonOutcome.Succeeded,
                        ExitCode = 0,
                        StdOut = stdout,
                        StdErr = stderr,
                        CommandLine = quotedArgs
                    };
                }
                if (QuoteReviewRules.IsModuleMissingStderr(stderr, request.ModuleName)) {
                    return new QuotePythonResult {
                        Outcome = QuotePythonOutcome.ModuleMissing,
                        ExitCode = code,
                        StdOut = stdout,
                        StdErr = stderr,
                        CommandLine = quotedArgs
                    };
                }
                return new QuotePythonResult {
                    Outcome = QuotePythonOutcome.Refused,
                    ExitCode = code,
                    StdOut = stdout,
                    StdErr = stderr,
                    CommandLine = quotedArgs
                };
            } finally {
                KillSafe(process);
            }
        }
    }

    // Portable self-tests for quoting, environment scrubbing and bundled runtime resolution.
    public static void RunProcessSelfTests() {
        string reportPath = @"C:\Quotes & Orders\Sub Folder\report.json";
        string decisionsPath = @"C:\Quotes & Orders\Sub Folder\a ""quoted""\decisions.json";
        string outPath = @"C:\Quotes & Orders\Trailing Path\shortlist.xlsx";
        var moduleArgs = QuoteReviewRules.BuildOrderWorkbookModuleArgs(reportPath, decisionsPath, outPath);
        string cmd = BuildQuotedArguments(QuoteReviewRules.OrderWorkbookModule, moduleArgs);

        if (!cmd.StartsWith("-I -B -m freefall.order_workbook --report ", StringComparison.Ordinal))
            throw new Exception("Workbook command line prefix did not match contract.");
        if (!cmd.Contains("\"" + reportPath + "\""))
            throw new Exception("Report path with spaces and ampersand was not safely quoted.");
        if (!cmd.Contains("\"C:\\Quotes & Orders\\Sub Folder\\a \\\"quoted\\\"\\decisions.json\""))
            throw new Exception("Embedded quotes in decision path were not escaped.");
        if (cmd.IndexOf("allow-unbound-legacy", StringComparison.OrdinalIgnoreCase) >= 0)
            throw new Exception("Legacy unbound flag must never appear in workbook arguments.");

        string trailingSlash = BuildQuotedArguments("freefall.quote_intake", new[] { "--out", @"C:\My Folder\" });
        if (trailingSlash != @"-I -B -m freefall.quote_intake --out ""C:\My Folder\\""")
            throw new Exception("Trailing backslash quoting failed.");

        bool badModRejected = false;
        try {
            BuildQuotedArguments("freefall.order_workbook;calc", new[] { "--out", outPath });
        } catch (ArgumentException) {
            badModRejected = true;
        }
        if (!badModRejected) throw new Exception("Shell separator in module name was accepted.");

        // Missing runtime must return null without falling back to PATH.
        string emptyDir = Path.Combine(Path.GetTempPath(), "JumpMissingRuntime-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(emptyDir);
        try {
            string resolvedRuntime;
            if (ResolveBundledPython(emptyDir, out resolvedRuntime) != null)
                throw new Exception("Missing bundled runtime resolved unexpectedly.");

            // Verify BuildStartInfo sets UseShellExecute=false, CreateNoWindow=true and scrubs env.
            string fakeRuntime = Path.Combine(emptyDir, "runtime");
            Directory.CreateDirectory(fakeRuntime);
            string fakeExe = Path.Combine(fakeRuntime, "python.exe");
            File.WriteAllText(fakeExe, "stub");
            string builtArgs;
            var psi = BuildStartInfo(emptyDir, new QuotePythonRequest {
                ModuleName = QuoteReviewRules.OrderWorkbookModule,
                Arguments = moduleArgs
            }, out builtArgs);
            if (psi == null || psi.UseShellExecute || !psi.CreateNoWindow ||
                !String.Equals(psi.FileName, Path.GetFullPath(fakeExe), StringComparison.OrdinalIgnoreCase) ||
                !String.Equals(psi.WorkingDirectory, Path.GetFullPath(fakeRuntime), StringComparison.OrdinalIgnoreCase) ||
                builtArgs != cmd)
                throw new Exception("Process start configuration did not match safety contract.");
            if (psi.EnvironmentVariables.ContainsKey("PATH") || psi.EnvironmentVariables.ContainsKey("OPENAI_API_KEY"))
                throw new Exception("Environment was not scrubbed before starting the process.");
        } finally {
            try { Directory.Delete(emptyDir, true); } catch (IOException) { }
        }
    }
}
