// Synthetic cross-process Windows UI fixture (WPF and WinForms, C# 5 / .NET Framework 4.8).
// Launches one disposable window with synthetic report-export controls, writes only
// PID/HWND/control IDs to the ready handshake, and records ground truth separately.
// Zero input injection, zero real apps, zero network.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;
using WF = System.Windows.Forms;

internal static class FixtureHost
{
    const string BaselineStatus = "Working";
    const string BaselineScope = "Scope: book-a";
    const string BaselineHint = "Tip: monitor export";
    const int ReadyWaitTimeoutMs = 15000;

    static readonly Encoding Utf8NoBom = new UTF8Encoding(false);

    sealed class Config
    {
        public string Toolkit = "wpf";
        public string Mode = "trials";
        public string Scenario = "";
        public string SchedulePath = "";
        public string GroundTruthPath = "";
        public string ArtifactDir = "";
        public string ReadyFilePath = "";
        public string StartEventName = "";
        public long QpcOrigin = 0;
        public string Nonce = "";
    }

    sealed class TrialSpec
    {
        public int TrialId;
        public string Split = "train";
        public string Category = "";
        public string Scenario = "";
        public int GapMs = 250;
        public int RequestedMs = 150;
        public string Scope = "book-a";
        public string StatusText = BaselineStatus;
        public string HintText = BaselineHint;
        public string VisualMode = "none";
        public string ArtifactMode = "none";
        public string PostCancelText = "";
        public string ExpectedState = "working";
        public string ExpectedScope = "book-a";
        public bool ShouldTrigger = true;
        public bool DetectableUia = true;
        public bool DetectableVisual = true;
    }

    interface IFixtureSurface
    {
        IntPtr Handle { get; }
        void ApplyState(string scopeText, string statusText, string hintText, string visualMode);
        void CloseWindow();
    }

    sealed class WpfSurface : IFixtureSurface
    {
        readonly Window _window;
        readonly TextBlock _scopeLabel;
        readonly TextBlock _statusLabel;
        readonly TextBlock _hintLabel;
        readonly Border _visualCanvas;
        readonly IntPtr _handle;

        public WpfSurface(string title)
        {
            _scopeLabel = new TextBlock
            {
                Text = BaselineScope,
                FontSize = 14,
                Margin = new Thickness(12, 10, 12, 4)
            };
            AutomationProperties.SetAutomationId(_scopeLabel, "jm_scope");

            _statusLabel = new TextBlock
            {
                Text = BaselineStatus,
                FontSize = 18,
                Margin = new Thickness(12, 4, 12, 4)
            };
            AutomationProperties.SetAutomationId(_statusLabel, "jm_status");

            _hintLabel = new TextBlock
            {
                Text = BaselineHint,
                FontSize = 12,
                Margin = new Thickness(12, 4, 12, 6)
            };
            AutomationProperties.SetAutomationId(_hintLabel, "jm_hint");

            _visualCanvas = new Border
            {
                Width = 380,
                Height = 46,
                Margin = new Thickness(12, 4, 12, 10),
                Background = new SolidColorBrush(System.Windows.Media.Color.FromRgb(235, 238, 242))
            };
            AutomationProperties.SetAutomationId(_visualCanvas, "jm_visual_canvas");

            var panel = new StackPanel();
            panel.Children.Add(_scopeLabel);
            panel.Children.Add(_statusLabel);
            panel.Children.Add(_hintLabel);
            panel.Children.Add(_visualCanvas);

            _window = new Window
            {
                Title = title,
                Width = 420,
                Height = 200,
                Left = 40,
                Top = 40,
                WindowStartupLocation = WindowStartupLocation.Manual,
                ShowActivated = false,
                ShowInTaskbar = false,
                Topmost = false,
                Content = panel
            };
            _window.Show();
            _window.UpdateLayout();
            _handle = new WindowInteropHelper(_window).Handle;
        }

        public IntPtr Handle { get { return _handle; } }

        public void ApplyState(string scopeText, string statusText, string hintText, string visualMode)
        {
            _window.Dispatcher.Invoke(new Action(delegate
            {
                if (_scopeLabel.Text != scopeText) _scopeLabel.Text = scopeText;
                if (_statusLabel.Text != statusText) _statusLabel.Text = statusText;
                if (_hintLabel.Text != hintText) _hintLabel.Text = hintText;
                _visualCanvas.Background = BrushForVisualMode(visualMode);
            }));
        }

        public void CloseWindow()
        {
            _window.Dispatcher.BeginInvoke(new Action(delegate { _window.Close(); }));
        }

        static System.Windows.Media.Brush BrushForVisualMode(string mode)
        {
            if (mode == "warning_amber")
                return new SolidColorBrush(System.Windows.Media.Color.FromRgb(230, 126, 34));
            if (mode == "fake_ready_green")
                return new SolidColorBrush(System.Windows.Media.Color.FromRgb(39, 174, 96));
            return new SolidColorBrush(System.Windows.Media.Color.FromRgb(235, 238, 242));
        }
    }

    sealed class VisualIndicatorPanel : WF.Panel
    {
        System.Drawing.Color _fill = System.Drawing.Color.FromArgb(235, 238, 242);

        public VisualIndicatorPanel()
        {
            this.DoubleBuffered = true;
            this.Name = "jm_visual_canvas";
        }

        public void SetMode(string mode)
        {
            if (mode == "warning_amber")
                _fill = System.Drawing.Color.FromArgb(230, 126, 34);
            else if (mode == "fake_ready_green")
                _fill = System.Drawing.Color.FromArgb(39, 174, 96);
            else
                _fill = System.Drawing.Color.FromArgb(235, 238, 242);
            this.Invalidate();
            this.Update();
        }

        protected override void OnPaint(WF.PaintEventArgs e)
        {
            base.OnPaint(e);
            using (var brush = new System.Drawing.SolidBrush(_fill))
            {
                e.Graphics.FillRectangle(brush, this.ClientRectangle);
            }
        }
    }

    sealed class NonActivatingForm : WF.Form
    {
        protected override bool ShowWithoutActivation { get { return true; } }
    }

    sealed class WinFormsSurface : IFixtureSurface
    {
        readonly NonActivatingForm _form;
        readonly WF.Label _scopeLabel;
        readonly WF.Label _statusLabel;
        readonly WF.Label _hintLabel;
        readonly VisualIndicatorPanel _visualCanvas;
        readonly IntPtr _handle;

        public WinFormsSurface(string title)
        {
            _form = new NonActivatingForm();
            _form.Text = title;
            _form.Width = 420;
            _form.Height = 200;
            _form.StartPosition = WF.FormStartPosition.Manual;
            _form.Location = new System.Drawing.Point(40, 40);
            _form.ShowInTaskbar = false;
            _form.TopMost = false;

            _scopeLabel = new WF.Label();
            _scopeLabel.Name = "jm_scope";
            _scopeLabel.Text = BaselineScope;
            _scopeLabel.AccessibleName = BaselineScope;
            _scopeLabel.Location = new System.Drawing.Point(12, 10);
            _scopeLabel.Size = new System.Drawing.Size(380, 24);
            _scopeLabel.Font = new System.Drawing.Font("Segoe UI", 10f);

            _statusLabel = new WF.Label();
            _statusLabel.Name = "jm_status";
            _statusLabel.Text = BaselineStatus;
            _statusLabel.AccessibleName = BaselineStatus;
            _statusLabel.Location = new System.Drawing.Point(12, 38);
            _statusLabel.Size = new System.Drawing.Size(380, 30);
            _statusLabel.Font = new System.Drawing.Font("Segoe UI", 13f);

            _hintLabel = new WF.Label();
            _hintLabel.Name = "jm_hint";
            _hintLabel.Text = BaselineHint;
            _hintLabel.AccessibleName = BaselineHint;
            _hintLabel.Location = new System.Drawing.Point(12, 72);
            _hintLabel.Size = new System.Drawing.Size(380, 22);
            _hintLabel.Font = new System.Drawing.Font("Segoe UI", 9f);

            _visualCanvas = new VisualIndicatorPanel();
            _visualCanvas.Location = new System.Drawing.Point(12, 100);
            _visualCanvas.Size = new System.Drawing.Size(380, 46);

            _form.Controls.Add(_scopeLabel);
            _form.Controls.Add(_statusLabel);
            _form.Controls.Add(_hintLabel);
            _form.Controls.Add(_visualCanvas);

            _form.FormClosed += delegate { WF.Application.ExitThread(); };
            _form.Show();
            _form.Refresh();
            _handle = _form.Handle;
        }

        public IntPtr Handle { get { return _handle; } }

        public void ApplyState(string scopeText, string statusText, string hintText, string visualMode)
        {
            _form.Invoke(new Action(delegate
            {
                if (_scopeLabel.Text != scopeText)
                {
                    _scopeLabel.Text = scopeText;
                    _scopeLabel.AccessibleName = scopeText;
                }
                if (_statusLabel.Text != statusText)
                {
                    _statusLabel.Text = statusText;
                    _statusLabel.AccessibleName = statusText;
                }
                if (_hintLabel.Text != hintText)
                {
                    _hintLabel.Text = hintText;
                    _hintLabel.AccessibleName = hintText;
                }
                _visualCanvas.SetMode(visualMode);
            }));
        }

        public void CloseWindow()
        {
            try
            {
                if (!_form.IsDisposed && _form.IsHandleCreated)
                    _form.BeginInvoke(new Action(delegate { _form.Close(); }));
            }
            catch (ObjectDisposedException) { }
        }
    }

    static long NowMs(long qpcOrigin)
    {
        return (long)(((Stopwatch.GetTimestamp() - qpcOrigin) * 1000.0) / Stopwatch.Frequency);
    }

    static string GetString(IDictionary<string, object> dict, string key, string fallback)
    {
        object val;
        if (dict != null && dict.TryGetValue(key, out val) && val != null)
            return Convert.ToString(val);
        return fallback;
    }

    static int GetInt(IDictionary<string, object> dict, string key, int fallback)
    {
        object val;
        if (dict != null && dict.TryGetValue(key, out val) && val != null)
            return Convert.ToInt32(val);
        return fallback;
    }

    static bool GetBool(IDictionary<string, object> dict, string key, bool fallback)
    {
        object val;
        if (dict != null && dict.TryGetValue(key, out val) && val != null)
            return Convert.ToBoolean(val);
        return fallback;
    }

    static List<TrialSpec> LoadSchedule(Config cfg)
    {
        var js = new JavaScriptSerializer();
        js.MaxJsonLength = 16 * 1024 * 1024;
        var root = js.Deserialize<Dictionary<string, object>>(File.ReadAllText(cfg.SchedulePath, Utf8NoBom));
        var list = new List<TrialSpec>();

        if (cfg.Mode == "workflow")
        {
            var scenarios = root["scenarios"] as ArrayList;
            if (scenarios == null) throw new InvalidOperationException("Missing scenarios list");
            int idx = 1;
            foreach (object raw in scenarios)
            {
                var d = raw as Dictionary<string, object>;
                if (d == null) continue;
                string sc = GetString(d, "scenario", "");
                if (!string.IsNullOrEmpty(cfg.Scenario) && sc != cfg.Scenario) continue;
                list.Add(new TrialSpec
                {
                    TrialId = idx++,
                    Split = "workflow",
                    Category = "workflow_" + sc,
                    Scenario = sc,
                    GapMs = GetInt(d, "gap_ms", 850),
                    RequestedMs = GetInt(d, "requested_ms", 300),
                    Scope = GetString(d, "target_scope", "book-a"),
                    StatusText = GetString(d, "status_text", BaselineStatus),
                    HintText = BaselineHint,
                    VisualMode = GetString(d, "visual_mode", "none"),
                    ArtifactMode = GetString(d, "artifact_mode", "none"),
                    ExpectedState = sc,
                    ExpectedScope = GetString(d, "target_scope", "book-a"),
                    ShouldTrigger = true,
                    DetectableUia = GetString(d, "visual_mode", "none") == "none",
                    DetectableVisual = true
                });
            }
            return list;
        }

        var trials = root["trials"] as ArrayList;
        if (trials == null) throw new InvalidOperationException("Missing trials list");
        foreach (object raw in trials)
        {
            var d = raw as Dictionary<string, object>;
            if (d == null) continue;
            list.Add(new TrialSpec
            {
                TrialId = GetInt(d, "trial_id", 0),
                Split = GetString(d, "split", "train"),
                Category = GetString(d, "category", ""),
                Scenario = GetString(d, "scenario", ""),
                GapMs = GetInt(d, "gap_ms", 250),
                RequestedMs = GetInt(d, "requested_ms", 150),
                Scope = GetString(d, "scope", "book-a"),
                StatusText = GetString(d, "status_text", BaselineStatus),
                HintText = GetString(d, "hint_text", BaselineHint),
                VisualMode = GetString(d, "visual_mode", "none"),
                ArtifactMode = GetString(d, "artifact_mode", "none"),
                PostCancelText = GetString(d, "post_cancel_text", ""),
                ExpectedState = GetString(d, "expected_state", "working"),
                ExpectedScope = GetString(d, "expected_scope", "book-a"),
                ShouldTrigger = GetBool(d, "should_trigger", true),
                DetectableUia = GetBool(d, "detectable_uia", true),
                DetectableVisual = GetBool(d, "detectable_visual", true)
            });
        }
        return list;
    }

    static void SetSyntheticArtifact(string artifactDir, string mode, string scope, int trialId)
    {
        if (string.IsNullOrEmpty(artifactDir)) return;
        Directory.CreateDirectory(artifactDir);
        string target = Path.Combine(artifactDir, "book-a-export.json");
        string tmp = target + ".tmp";

        if (mode == "none")
        {
            if (File.Exists(target)) File.Delete(target);
            return;
        }

        var js = new JavaScriptSerializer();
        var payload = new Dictionary<string, object>();
        if (mode == "valid")
        {
            payload["scope"] = scope;
            payload["status"] = "complete";
            payload["rows"] = 42;
            payload["total_usd"] = 1250;
            payload["generation"] = trialId;
        }
        else
        {
            payload["scope"] = scope;
            payload["status"] = "incomplete";
            payload["rows"] = 0;
            payload["total_usd"] = 0;
            payload["generation"] = trialId;
        }
        File.WriteAllText(tmp, js.Serialize(payload), Utf8NoBom);
        if (File.Exists(target)) File.Delete(target);
        File.Move(tmp, target);
    }

    static void WriteHandshake(Config cfg, IntPtr handle, string title)
    {
        var js = new JavaScriptSerializer();
        // Handshake contains ONLY process/window identity and synthetic control IDs.
        // Never include schedule, expected states, seed, or ground truth.
        var info = new Dictionary<string, object>();
        info["pid"] = Process.GetCurrentProcess().Id;
        info["hwnd"] = handle.ToInt64();
        info["toolkit"] = cfg.Toolkit;
        info["title"] = title;
        info["status_automation_id"] = "jm_status";
        info["scope_automation_id"] = "jm_scope";
        string tmp = cfg.ReadyFilePath + ".tmp";
        File.WriteAllText(tmp, js.Serialize(info), Utf8NoBom);
        if (File.Exists(cfg.ReadyFilePath)) File.Delete(cfg.ReadyFilePath);
        File.Move(tmp, cfg.ReadyFilePath);
    }

    static void WaitForObserverArming(string startEventName)
    {
        if (string.IsNullOrEmpty(startEventName)) return;
        using (var ev = new EventWaitHandle(false, EventResetMode.ManualReset, startEventName))
        {
            if (!ev.WaitOne(ReadyWaitTimeoutMs))
                throw new TimeoutException("Timed out waiting for observer arming signal");
        }
    }

    static void RunSchedule(Config cfg, IFixtureSurface surface, List<TrialSpec> trials)
    {
        var js = new JavaScriptSerializer();
        var gtLines = new List<string>();
        try
        {
            SetSyntheticArtifact(cfg.ArtifactDir, "none", "book-a", 0);
            WaitForObserverArming(cfg.StartEventName);

            foreach (TrialSpec trial in trials)
            {
                Thread.Sleep(trial.GapMs);
                SetSyntheticArtifact(cfg.ArtifactDir, trial.ArtifactMode, trial.Scope, trial.TrialId);
                string scopeText = "Scope: " + trial.Scope;

                long startMs = NowMs(cfg.QpcOrigin);
                surface.ApplyState(scopeText, trial.StatusText, trial.HintText, trial.VisualMode);

                if (trial.Category == "cancellation" && !string.IsNullOrEmpty(trial.PostCancelText))
                {
                    int firstHalf = Math.Max(40, trial.RequestedMs / 2);
                    int secondHalf = Math.Max(40, trial.RequestedMs - firstHalf);
                    Thread.Sleep(firstHalf);
                    // Simulate a late stray status update after cancellation/hold.
                    surface.ApplyState(scopeText, trial.PostCancelText, trial.HintText, "none");
                    Thread.Sleep(secondHalf);
                }
                else
                {
                    Thread.Sleep(trial.RequestedMs);
                }

                long endMs = NowMs(cfg.QpcOrigin);
                surface.ApplyState(BaselineScope, BaselineStatus, BaselineHint, "none");
                SetSyntheticArtifact(cfg.ArtifactDir, "none", "book-a", trial.TrialId);

                var rec = new Dictionary<string, object>();
                rec["trial_id"] = trial.TrialId;
                rec["toolkit"] = cfg.Toolkit;
                rec["split"] = trial.Split;
                rec["category"] = trial.Category;
                rec["scenario"] = trial.Scenario;
                rec["requested_ms"] = trial.RequestedMs;
                rec["gap_ms"] = trial.GapMs;
                rec["start_ms"] = startMs;
                rec["end_ms"] = endMs;
                rec["expected_state"] = trial.ExpectedState;
                rec["expected_scope"] = trial.ExpectedScope;
                rec["artifact_mode"] = trial.ArtifactMode;
                rec["should_trigger"] = trial.ShouldTrigger;
                rec["detectable_uia"] = trial.DetectableUia;
                rec["detectable_visual"] = trial.DetectableVisual;
                gtLines.Add(js.Serialize(rec));
            }

            // Allow observer's final poll/batch window to drain before closing.
            Thread.Sleep(300);

            if (!string.IsNullOrEmpty(cfg.GroundTruthPath))
            {
                string dir = Path.GetDirectoryName(cfg.GroundTruthPath);
                if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
                File.WriteAllLines(cfg.GroundTruthPath, gtLines.ToArray(), Utf8NoBom);
            }
        }
        finally
        {
            SetSyntheticArtifact(cfg.ArtifactDir, "none", "book-a", 0);
            surface.CloseWindow();
        }
    }

    static Config ParseArgs(string[] args)
    {
        var cfg = new Config();
        for (int i = 0; i < args.Length; i++)
        {
            string a = args[i];
            if (a == "--toolkit" && i + 1 < args.Length) cfg.Toolkit = args[++i];
            else if (a == "--mode" && i + 1 < args.Length) cfg.Mode = args[++i];
            else if (a == "--scenario" && i + 1 < args.Length) cfg.Scenario = args[++i];
            else if (a == "--schedule" && i + 1 < args.Length) cfg.SchedulePath = args[++i];
            else if (a == "--ground-truth" && i + 1 < args.Length) cfg.GroundTruthPath = args[++i];
            else if (a == "--artifact-dir" && i + 1 < args.Length) cfg.ArtifactDir = args[++i];
            else if (a == "--ready-file" && i + 1 < args.Length) cfg.ReadyFilePath = args[++i];
            else if (a == "--start-event" && i + 1 < args.Length) cfg.StartEventName = args[++i];
            else if (a == "--qpc-origin" && i + 1 < args.Length) cfg.QpcOrigin = long.Parse(args[++i]);
            else if (a == "--nonce" && i + 1 < args.Length) cfg.Nonce = args[++i];
        }
        if (string.IsNullOrEmpty(cfg.SchedulePath) || string.IsNullOrEmpty(cfg.ReadyFilePath))
            throw new ArgumentException("Required: --schedule <path> --ready-file <path>");
        if (cfg.QpcOrigin == 0) cfg.QpcOrigin = Stopwatch.GetTimestamp();
        if (string.IsNullOrEmpty(cfg.Nonce)) cfg.Nonce = Guid.NewGuid().ToString("N").Substring(0, 8);
        return cfg;
    }

    [STAThread]
    static int Main(string[] args)
    {
        try
        {
            Config cfg = ParseArgs(args);
            List<TrialSpec> trials = LoadSchedule(cfg);
            string title = "JumpMasterPerceptionFixture-" + cfg.Toolkit + "-" + cfg.Nonce;
            int exitCode = 0;

            if (cfg.Toolkit == "wpf")
            {
                var app = new System.Windows.Application();
                var surface = new WpfSurface(title);
                WriteHandshake(cfg, surface.Handle, title);
                var worker = new Thread(delegate()
                {
                    try { RunSchedule(cfg, surface, trials); }
                    catch (Exception ex)
                    {
                        Console.Error.WriteLine("FixtureHost error: " + ex.Message);
                        exitCode = 1;
                        surface.CloseWindow();
                    }
                });
                worker.IsBackground = true;
                worker.Start();
                app.Run();
                worker.Join(5000);
                return exitCode;
            }
            if (cfg.Toolkit == "winforms")
            {
                WF.Application.EnableVisualStyles();
                var surface = new WinFormsSurface(title);
                WriteHandshake(cfg, surface.Handle, title);
                var worker = new Thread(delegate()
                {
                    try { RunSchedule(cfg, surface, trials); }
                    catch (Exception ex)
                    {
                        Console.Error.WriteLine("FixtureHost error: " + ex.Message);
                        exitCode = 1;
                        surface.CloseWindow();
                    }
                });
                worker.IsBackground = true;
                worker.Start();
                WF.Application.Run();
                worker.Join(5000);
                return exitCode;
            }
            Console.Error.WriteLine("Unsupported toolkit: " + cfg.Toolkit);
            return 2;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine("FixtureHost fatal: " + ex.Message);
            return 1;
        }
    }
}
