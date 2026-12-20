// Cross-process read-only Windows UI observer (C# 5 / .NET Framework 4.8).
// Scopes strictly to one verified synthetic fixture HWND/PID:
//   - Verifies IsWindow, GetWindowThreadProcessId, live process, title prefix, and UIA ProcessId.
//   - Uses UIA NameProperty wakeups with bounded rereads + cancellation drop on stop/held/scope switch.
//   - Uses a local visual-change fallback via PrintWindow(PW_CLIENTONLY|PW_RENDERFULLCONTENT) on the
//     verified fixture HWND only (no desktop capture, no saved pixels, never infers ready from pixels).
//   - Zero clicks, zero keys, zero input injection, zero arbitrary window enumeration.
//   - Never reads ground truth or schedules; records only measured events without raw text/paths/pixels.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Automation;

internal static class ObserverProbe
{
    const int PollPeriodMs = 250;
    const int BatchWindowMs = 12;
    const int VisualCheckPeriodMs = 40;
    const int MinEventRereadIntervalMs = 4;
    const double VisualChangeThreshold = 0.015;
    const double VisualBaselineReturnThreshold = 0.008;
    const uint PW_CLIENTONLY = 0x00000001;
    const uint PW_RENDERFULLCONTENT = 0x00000002;
    const uint DIB_RGB_COLORS = 0;

    static readonly Encoding Utf8NoBom = new UTF8Encoding(false);

    [StructLayout(LayoutKind.Sequential)]
    struct RECT
    {
        public int Left;
        public int Top;
        public int Right;
        public int Bottom;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct BITMAPINFOHEADER
    {
        public uint biSize;
        public int biWidth;
        public int biHeight;
        public ushort biPlanes;
        public ushort biBitCount;
        public uint biCompression;
        public uint biSizeImage;
        public int biXPelsPerMeter;
        public int biYPelsPerMeter;
        public uint biClrUsed;
        public uint biClrImportant;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct BITMAPINFO
    {
        public BITMAPINFOHEADER bmiHeader;
        public uint bmiColors;
    }

    [DllImport("user32.dll")]
    static extern bool IsWindow(IntPtr hWnd);

    [DllImport("user32.dll")]
    static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int GetWindowText(IntPtr hWnd, StringBuilder lpString, int nMaxCount);

    [DllImport("user32.dll")]
    static extern bool GetClientRect(IntPtr hWnd, out RECT lpRect);

    [DllImport("user32.dll")]
    static extern bool PrintWindow(IntPtr hwnd, IntPtr hdcBlt, uint nFlags);

    [DllImport("gdi32.dll")]
    static extern IntPtr CreateCompatibleDC(IntPtr hdc);

    [DllImport("gdi32.dll")]
    static extern IntPtr CreateDIBSection(IntPtr hdc, ref BITMAPINFO pbmi, uint iUsage,
        out IntPtr ppvBits, IntPtr hSection, uint dwOffset);

    [DllImport("gdi32.dll")]
    static extern IntPtr SelectObject(IntPtr hdc, IntPtr hgdiobj);

    [DllImport("gdi32.dll")]
    static extern bool DeleteObject(IntPtr hObject);

    [DllImport("gdi32.dll")]
    static extern bool DeleteDC(IntPtr hdc);

    sealed class Config
    {
        public int Pid = 0;
        public long Hwnd = 0;
        public string TitlePrefix = "JumpMasterPerceptionFixture-";
        public string Toolkit = "wpf";
        public string ArtifactDir = "";
        public string OutPath = "";
        public string StartEventName = "";
        public long QpcOrigin = 0;
        public bool WorkflowClock;
        public int MaxSeconds = 180;
    }

    sealed class Classification
    {
        public string Scope = "book-a";
        public string State = "unknown";
        public bool OutputVerified = false;
        public Dictionary<string, object> ReviewSummary = null;
    }

    sealed class LocalVisualSampler
    {
        byte[] _baseline;
        int _width;
        int _height;
        bool _inChangedState;
        public bool Available;

        public bool CaptureBaseline(IntPtr hwnd, Func<bool> verifyWindow)
        {
            int w, h;
            byte[] buf = CaptureClientPixels(hwnd, verifyWindow, out w, out h);
            if (buf == null || w <= 0 || h <= 0)
            {
                Available = false;
                return false;
            }
            _baseline = buf;
            _width = w;
            _height = h;
            _inChangedState = false;
            Available = true;
            return true;
        }

        public bool SampleChanged(IntPtr hwnd, Func<bool> verifyWindow, out double deltaRatio)
        {
            deltaRatio = 0.0;
            if (!Available || _baseline == null) return false;
            int w, h;
            byte[] cur = CaptureClientPixels(hwnd, verifyWindow, out w, out h);
            if (cur == null || w != _width || h != _height || cur.Length != _baseline.Length)
                return false;

            int totalPixels = w * h;
            if (totalPixels <= 0) return false;
            int changedPixels = 0;
            // Compare downsampled stride=2 (every 2nd pixel) for fast, low-CPU local diff.
            int sampled = 0;
            for (int i = 0; i < cur.Length; i += 8)
            {
                sampled++;
                int db = Math.Abs(cur[i] - _baseline[i]);
                int dg = Math.Abs(cur[i + 1] - _baseline[i + 1]);
                int dr = Math.Abs(cur[i + 2] - _baseline[i + 2]);
                if (dr >= 24 || dg >= 24 || db >= 24) changedPixels++;
            }
            // Immediately discard pixel buffer reference (never stored or serialized).
            cur = null;
            deltaRatio = sampled > 0 ? ((double)changedPixels / (double)sampled) : 0.0;

            if (!_inChangedState && deltaRatio >= VisualChangeThreshold)
            {
                _inChangedState = true;
                return true;
            }
            if (_inChangedState && deltaRatio < VisualBaselineReturnThreshold)
            {
                _inChangedState = false;
            }
            return false;
        }

        static byte[] CaptureClientPixels(IntPtr hwnd, Func<bool> verifyWindow, out int width, out int height)
        {
            width = 0;
            height = 0;
            if (!verifyWindow()) return null;

            RECT rect;
            if (!GetClientRect(hwnd, out rect)) return null;
            width = rect.Right - rect.Left;
            height = rect.Bottom - rect.Top;
            if (width <= 0 || height <= 0 || width > 1024 || height > 1024) return null;

            IntPtr memDc = IntPtr.Zero;
            IntPtr dib = IntPtr.Zero;
            IntPtr prevObj = IntPtr.Zero;
            try
            {
                // Private offscreen memory DC + DIBSection (never GetDC(0) or CopyFromScreen).
                memDc = CreateCompatibleDC(IntPtr.Zero);
                if (memDc == IntPtr.Zero) return null;

                var bmi = new BITMAPINFO();
                bmi.bmiHeader.biSize = (uint)Marshal.SizeOf(typeof(BITMAPINFOHEADER));
                bmi.bmiHeader.biWidth = width;
                bmi.bmiHeader.biHeight = -height;
                bmi.bmiHeader.biPlanes = 1;
                bmi.bmiHeader.biBitCount = 32;
                bmi.bmiHeader.biCompression = 0; // BI_RGB

                IntPtr bitsPtr;
                dib = CreateDIBSection(memDc, ref bmi, DIB_RGB_COLORS, out bitsPtr, IntPtr.Zero, 0);
                if (dib == IntPtr.Zero || bitsPtr == IntPtr.Zero) return null;
                prevObj = SelectObject(memDc, dib);

                if (!verifyWindow()) return null;
                bool ok = PrintWindow(hwnd, memDc, PW_CLIENTONLY | PW_RENDERFULLCONTENT);
                if (!ok) ok = PrintWindow(hwnd, memDc, PW_CLIENTONLY);
                if (!ok) return null;

                int byteLen = width * height * 4;
                var buf = new byte[byteLen];
                Marshal.Copy(bitsPtr, buf, 0, byteLen);
                return buf;
            }
            finally
            {
                if (prevObj != IntPtr.Zero && memDc != IntPtr.Zero) SelectObject(memDc, prevObj);
                if (dib != IntPtr.Zero) DeleteObject(dib);
                if (memDc != IntPtr.Zero) DeleteDC(memDc);
            }
        }
    }

    static long NowMs(long qpcOrigin)
    {
        long ms = (long)(((Stopwatch.GetTimestamp() - qpcOrigin) * 1000.0) / Stopwatch.Frequency);
        return ms < 0 ? 0 : ms;
    }

    static bool VerifyFixtureWindow(IntPtr hwnd, int expectedPid, string titlePrefix, Process targetProc)
    {
        if (hwnd == IntPtr.Zero || expectedPid <= 0) return false;
        try
        {
            if (targetProc == null || targetProc.HasExited) return false;
        }
        catch (Exception) { return false; }

        if (!IsWindow(hwnd)) return false;
        uint actualPid;
        GetWindowThreadProcessId(hwnd, out actualPid);
        if ((int)actualPid != expectedPid) return false;

        var titleBuf = new StringBuilder(256);
        int len = GetWindowText(hwnd, titleBuf, titleBuf.Capacity);
        if (len <= 0) return false;
        string title = titleBuf.ToString();
        return title.StartsWith(titlePrefix, StringComparison.Ordinal);
    }

    static string NormalizeSpaces(string raw)
    {
        if (raw == null) return "";
        string[] parts = raw.Trim().ToLowerInvariant().Split(
            new[] { ' ', '\t', '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries);
        return string.Join(" ", parts);
    }

    static string ParseScope(string rawScope)
    {
        string norm = NormalizeSpaces(rawScope);
        if (norm == "scope: book-a" || norm == "book-a") return "book-a";
        if (norm == "scope: book-b" || norm == "book-b") return "book-b";
        return "unknown";
    }

    static Dictionary<string, object> VerifySyntheticArtifact(string artifactDir, string expectedScope)
    {
        if (string.IsNullOrEmpty(artifactDir)) return null;
        string path = Path.Combine(artifactDir, "book-a-export.json");
        if (!File.Exists(path)) return null;
        try
        {
            var js = new JavaScriptSerializer();
            var doc = js.Deserialize<Dictionary<string, object>>(File.ReadAllText(path, Utf8NoBom));
            if (doc == null) return null;
            object scopeObj, statusObj, rowsObj, totalObj;
            if (!doc.TryGetValue("scope", out scopeObj) || Convert.ToString(scopeObj) != expectedScope) return null;
            if (!doc.TryGetValue("status", out statusObj) || Convert.ToString(statusObj) != "complete") return null;
            if (!doc.TryGetValue("rows", out rowsObj)) return null;
            if (!doc.TryGetValue("total_usd", out totalObj)) return null;
            int rows = Convert.ToInt32(rowsObj);
            int totalUsd = Convert.ToInt32(totalObj);
            if (rows <= 0 || totalUsd < 0) return null;

            var summary = new Dictionary<string, object>();
            summary["scope"] = expectedScope;
            summary["verified"] = true;
            summary["rows"] = rows;
            summary["total_usd"] = totalUsd;
            return summary;
        }
        catch (Exception)
        {
            return null;
        }
    }

    static Classification ClassifyControls(string scopeText, string statusText, string artifactDir)
    {
        var result = new Classification();
        result.Scope = ParseScope(scopeText);
        string norm = NormalizeSpaces(statusText);

        if (norm == "working" || norm.StartsWith("working -", StringComparison.Ordinal)
            || norm.StartsWith("working (", StringComparison.Ordinal))
        {
            result.State = "working";
            return result;
        }
        if (norm == "export failed")
        {
            result.State = "error";
            return result;
        }
        if (norm == "overwrite existing export?")
        {
            result.State = "overwrite";
            return result;
        }
        if (norm == "export held")
        {
            result.State = "held";
            return result;
        }
        if (norm == "export stopped")
        {
            result.State = "stop";
            return result;
        }
        if (norm == "export ready")
        {
            if (result.Scope == "book-a")
            {
                var summary = VerifySyntheticArtifact(artifactDir, "book-a");
                if (summary != null)
                {
                    result.State = "ready";
                    result.OutputVerified = true;
                    result.ReviewSummary = summary;
                    return result;
                }
                // Unverified ready must NEVER claim success.
                result.State = "unknown";
                return result;
            }
            result.State = "ready";
            return result;
        }

        result.State = "unknown";
        return result;
    }

    static Classification SafeReadUia(
        AutomationElement scopeEl,
        AutomationElement statusEl,
        int expectedPid,
        Func<bool> verifyWindow,
        string artifactDir)
    {
        if (!verifyWindow()) return null;
        try
        {
            if (scopeEl.Current.ProcessId != expectedPid || statusEl.Current.ProcessId != expectedPid)
                return null;
            string scopeText = scopeEl.Current.Name;
            string statusText = statusEl.Current.Name;
            return ClassifyControls(scopeText, statusText, artifactDir);
        }
        catch (ElementNotAvailableException)
        {
            return null;
        }
        catch (InvalidOperationException)
        {
            return null;
        }
    }

    static Dictionary<string, object> BuildEventRecord(
        string toolkit,
        string method,
        long tMs,
        string scope,
        string state,
        bool outputVerified,
        Dictionary<string, object> reviewSummary,
        double visualDelta,
        bool uiaConfirmed,
        int generation)
    {
        var rec = new Dictionary<string, object>();
        rec["kind"] = "event";
        rec["toolkit"] = toolkit;
        rec["method"] = method;
        rec["t_ms"] = tMs;
        rec["scope"] = scope;
        rec["state"] = state;
        rec["output_verified"] = outputVerified;
        if (reviewSummary != null) rec["review_summary"] = reviewSummary;
        rec["visual_delta"] = Math.Round(visualDelta, 4);
        rec["uia_confirmed"] = uiaConfirmed;
        rec["generation"] = generation;
        return rec;
    }

    static Config ParseArgs(string[] args)
    {
        var cfg = new Config();
        for (int i = 0; i < args.Length; i++)
        {
            string a = args[i];
            if (a == "--pid" && i + 1 < args.Length) cfg.Pid = int.Parse(args[++i]);
            else if (a == "--hwnd" && i + 1 < args.Length) cfg.Hwnd = long.Parse(args[++i]);
            else if (a == "--title-prefix" && i + 1 < args.Length) cfg.TitlePrefix = args[++i];
            else if (a == "--toolkit" && i + 1 < args.Length) cfg.Toolkit = args[++i];
            else if (a == "--artifact-dir" && i + 1 < args.Length) cfg.ArtifactDir = args[++i];
            else if (a == "--out" && i + 1 < args.Length) cfg.OutPath = args[++i];
            else if (a == "--start-event" && i + 1 < args.Length) cfg.StartEventName = args[++i];
            else if (a == "--workflow-clock") cfg.WorkflowClock = true;
            else if (a == "--qpc-origin" && i + 1 < args.Length) cfg.QpcOrigin = long.Parse(args[++i]);
            else if (a == "--max-seconds" && i + 1 < args.Length) cfg.MaxSeconds = int.Parse(args[++i]);
        }
        if (cfg.Pid <= 0 || cfg.Hwnd == 0 || string.IsNullOrEmpty(cfg.OutPath))
            throw new ArgumentException("Required: --pid <pid> --hwnd <hwnd> --out <path>");
        if (cfg.QpcOrigin == 0) cfg.QpcOrigin = Stopwatch.GetTimestamp();
        return cfg;
    }

    static int Main(string[] args)
    {
        try
        {
            Config cfg = ParseArgs(args);
            IntPtr hwnd = new IntPtr(cfg.Hwnd);
            Process targetProc = Process.GetProcessById(cfg.Pid);
            Func<bool> verifyWindow = delegate { return VerifyFixtureWindow(hwnd, cfg.Pid, cfg.TitlePrefix, targetProc); };

            if (!verifyWindow())
            {
                Console.Error.WriteLine("ObserverProbe refused target: HWND/PID/title verification failed");
                return 2;
            }

            AutomationElement root = AutomationElement.FromHandle(hwnd);
            if (root == null || root.Current.ProcessId != cfg.Pid
                || root.Current.NativeWindowHandle != unchecked((int)hwnd.ToInt64()))
            {
                Console.Error.WriteLine("ObserverProbe refused target: UIA root PID/HWND mismatch");
                return 2;
            }

            AutomationElement statusEl = root.FindFirst(TreeScope.Descendants,
                new PropertyCondition(AutomationElement.AutomationIdProperty, "jm_status"));
            AutomationElement scopeEl = root.FindFirst(TreeScope.Descendants,
                new PropertyCondition(AutomationElement.AutomationIdProperty, "jm_scope"));

            if (statusEl == null || scopeEl == null
                || statusEl.Current.ProcessId != cfg.Pid || scopeEl.Current.ProcessId != cfg.Pid)
            {
                Console.Error.WriteLine("ObserverProbe refused target: required synthetic controls missing or wrong PID");
                return 2;
            }

            var visualSampler = new LocalVisualSampler();
            visualSampler.CaptureBaseline(hwnd, verifyWindow);

            var wakeEvent = new AutoResetEvent(false);
            var js = new JavaScriptSerializer();
            var lines = new List<string>();

            int pollReads = 0, uiaEventReads = 0, uiaBatchedReads = 0, visualReads = 0;
            int uiaBatchedCancelled = 0;
            int generation = 0;
            bool cancelLatchActive = false;
            bool lastBatchedNonBaseline = false;

            AutomationPropertyChangedEventHandler handler = delegate(object sender, AutomationPropertyChangedEventArgs evArgs)
            {
                var el = sender as AutomationElement;
                try
                {
                    if (el != null && el.Current.ProcessId == cfg.Pid)
                        wakeEvent.Set();
                }
                catch (ElementNotAvailableException) { }
            };

            Automation.AddAutomationPropertyChangedEventHandler(
                statusEl, TreeScope.Element, handler, AutomationElement.NameProperty);
            Automation.AddAutomationPropertyChangedEventHandler(
                scopeEl, TreeScope.Element, handler, AutomationElement.NameProperty);

            try
            {
                // Record verified initial baseline state before signaling FixtureHost to start.
                Classification initCls = SafeReadUia(scopeEl, statusEl, cfg.Pid, verifyWindow, cfg.ArtifactDir);
                if (initCls != null)
                {
                    uiaBatchedReads++;
                    lines.Add(js.Serialize(BuildEventRecord(
                        cfg.Toolkit, "uia_batched", 0, initCls.Scope, initCls.State,
                        initCls.OutputVerified, initCls.ReviewSummary, 0.0, true, 0)));
                }

                if (!string.IsNullOrEmpty(cfg.StartEventName))
                {
                    using (var startEv = new EventWaitHandle(false, EventResetMode.ManualReset, cfg.StartEventName))
                    {
                        // Replay starts at the armed baseline. Scored trials still use the shared clock.
                        if (cfg.WorkflowClock) cfg.QpcOrigin = Stopwatch.GetTimestamp();
                        startEv.Set();
                    }
                }

                long startWall = NowMs(cfg.QpcOrigin);
                long deadlineWall = startWall + (long)cfg.MaxSeconds * 1000L;
                long nextPoll = startWall + PollPeriodMs;
                long nextVisual = startWall + VisualCheckPeriodMs;
                long nextBatch = long.MaxValue;
                long lastEventRead = -1000;

                while (verifyWindow())
                {
                    long now = NowMs(cfg.QpcOrigin);
                    if (now >= deadlineWall) break;

                    if (now >= nextPoll)
                    {
                        Classification cls = SafeReadUia(scopeEl, statusEl, cfg.Pid, verifyWindow, cfg.ArtifactDir);
                        if (cls != null)
                        {
                            pollReads++;
                            if (cls.State != "working" || cls.Scope != "book-a")
                            {
                                lines.Add(js.Serialize(BuildEventRecord(
                                    cfg.Toolkit, "poll", NowMs(cfg.QpcOrigin), cls.Scope, cls.State,
                                    cls.OutputVerified, cls.ReviewSummary, 0.0, true, generation)));
                            }
                        }
                        nextPoll += PollPeriodMs;
                        if (nextPoll <= now) nextPoll = now + PollPeriodMs;
                        continue;
                    }

                    if (now >= nextBatch)
                    {
                        nextBatch = long.MaxValue;
                        Classification cls = SafeReadUia(scopeEl, statusEl, cfg.Pid, verifyWindow, cfg.ArtifactDir);
                        if (cls != null)
                        {
                            if (cls.State == "working" && cls.Scope == "book-a")
                            {
                                cancelLatchActive = false;
                                if (lastBatchedNonBaseline)
                                {
                                    lastBatchedNonBaseline = false;
                                    uiaBatchedReads++;
                                    lines.Add(js.Serialize(BuildEventRecord(
                                        cfg.Toolkit, "uia_batched", NowMs(cfg.QpcOrigin), cls.Scope, cls.State,
                                        false, null, 0.0, true, generation)));
                                }
                            }
                            else if (cancelLatchActive)
                            {
                                // Drop stale post-cancellation reread work until fixture returns to baseline.
                                uiaBatchedCancelled++;
                            }
                            else
                            {
                                lastBatchedNonBaseline = true;
                                uiaBatchedReads++;
                                generation++;
                                lines.Add(js.Serialize(BuildEventRecord(
                                    cfg.Toolkit, "uia_batched", NowMs(cfg.QpcOrigin), cls.Scope, cls.State,
                                    cls.OutputVerified, cls.ReviewSummary, 0.0, true, generation)));
                                if (cls.State == "stop" || cls.State == "held" || cls.Scope != "book-a")
                                    cancelLatchActive = true;
                            }
                        }
                        continue;
                    }

                    if (now >= nextVisual)
                    {
                        double delta;
                        if (visualSampler.SampleChanged(hwnd, verifyWindow, out delta))
                        {
                            // Local visual delta triggers a bounded UIA reread; NEVER infers ready from pixels.
                            Classification cls = SafeReadUia(scopeEl, statusEl, cfg.Pid, verifyWindow, cfg.ArtifactDir);
                            if (cls != null)
                            {
                                visualReads++;
                                bool uiaConfirmed = (cls.State != "working" || cls.Scope != "book-a");
                                string state = uiaConfirmed ? cls.State : "unknown";
                                bool verified = uiaConfirmed ? cls.OutputVerified : false;
                                var summary = uiaConfirmed ? cls.ReviewSummary : null;
                                // Extra defense-in-depth: never emit ready without UIA confirmation + verified output.
                                if (!uiaConfirmed && state == "ready") state = "unknown";
                                lines.Add(js.Serialize(BuildEventRecord(
                                    cfg.Toolkit, "visual_fallback", NowMs(cfg.QpcOrigin), cls.Scope, state,
                                    verified, summary, delta, uiaConfirmed, generation)));
                            }
                        }
                        nextVisual += VisualCheckPeriodMs;
                        if (nextVisual <= now) nextVisual = now + VisualCheckPeriodMs;
                        continue;
                    }

                    long nextDue = Math.Min(nextPoll, Math.Min(nextVisual, nextBatch));
                    int waitMs = (int)Math.Max(1, Math.Min(25, nextDue - now));
                    if (wakeEvent.WaitOne(waitMs))
                    {
                        long wakeNow = NowMs(cfg.QpcOrigin);
                        if (nextBatch == long.MaxValue)
                            nextBatch = wakeNow + BatchWindowMs;
                        if (wakeNow - lastEventRead >= MinEventRereadIntervalMs)
                        {
                            lastEventRead = wakeNow;
                            Classification cls = SafeReadUia(scopeEl, statusEl, cfg.Pid, verifyWindow, cfg.ArtifactDir);
                            if (cls != null)
                            {
                                uiaEventReads++;
                                if (cls.State == "working" && cls.Scope == "book-a")
                                {
                                    cancelLatchActive = false;
                                }
                                else
                                {
                                    lines.Add(js.Serialize(BuildEventRecord(
                                        cfg.Toolkit, "uia_event", NowMs(cfg.QpcOrigin), cls.Scope, cls.State,
                                        cls.OutputVerified, cls.ReviewSummary, 0.0, true, generation)));
                                    if (cls.State == "stop" || cls.State == "held" || cls.Scope != "book-a")
                                    {
                                        // Drop pending batch reread on cancellation/scope-switch if already latched.
                                        if (cancelLatchActive && nextBatch != long.MaxValue)
                                        {
                                            nextBatch = long.MaxValue;
                                            uiaBatchedCancelled++;
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
            finally
            {
                try { Automation.RemoveAutomationPropertyChangedEventHandler(statusEl, handler); }
                catch (Exception) { }
                try { Automation.RemoveAutomationPropertyChangedEventHandler(scopeEl, handler); }
                catch (Exception) { }
                wakeEvent.Close();
            }

            var summaryRec = new Dictionary<string, object>();
            summaryRec["kind"] = "summary";
            summaryRec["toolkit"] = cfg.Toolkit;
            summaryRec["visual_probe_available"] = visualSampler.Available;
            summaryRec["poll_reads"] = pollReads;
            summaryRec["uia_event_reads"] = uiaEventReads;
            summaryRec["uia_batched_reads"] = uiaBatchedReads;
            summaryRec["visual_fallback_reads"] = visualReads;
            summaryRec["poll_cancelled_rereads"] = 0;
            summaryRec["uia_event_cancelled_rereads"] = 0;
            summaryRec["uia_batched_cancelled_rereads"] = uiaBatchedCancelled;
            summaryRec["visual_fallback_cancelled_rereads"] = 0;
            lines.Add(js.Serialize(summaryRec));

            string outDir = Path.GetDirectoryName(cfg.OutPath);
            if (!string.IsNullOrEmpty(outDir)) Directory.CreateDirectory(outDir);
            File.WriteAllLines(cfg.OutPath, lines.ToArray(), Utf8NoBom);
            return 0;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine("ObserverProbe fatal: " + ex.Message);
            return 1;
        }
    }
}
