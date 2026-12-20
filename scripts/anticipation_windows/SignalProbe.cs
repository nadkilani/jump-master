// Offline experiment. Only the synthetic TextBlock in this process is observed.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Interop;

internal static class SignalProbe
{
    const string Failure = "Export failed";
    const string Working = "Working";
    const int Period = 250;
    const int BatchWindow = 12;
    static readonly Stopwatch Clock = new Stopwatch();
    static readonly AutoResetEvent Changed = new AutoResetEvent(false);
    static readonly ManualResetEvent Stop = new ManualResetEvent(false);

    sealed class Trial
    {
        public int Duration;
        public long Start, End;
    }

    sealed class Reader
    {
        public int Reads;
        public readonly List<long> Hits = new List<long>();

        public void Sample(AutomationElement element)
        {
            // Notification payloads can be stale. Read the control again.
            string text = element.Current.Name;
            long at = Clock.ElapsedMilliseconds;
            Reads++;
            if (text == Failure) Hits.Add(at);
        }

        public void Report(string method, List<Trial> trials)
        {
            foreach (var group in trials.GroupBy(t => t.Duration))
            {
                var delays = new List<long>();
                foreach (var t in group)
                {
                    foreach (long at in Hits)
                    {
                        if (at < t.Start || at >= t.End) continue;
                        delays.Add(at - t.Start);
                        break;
                    }
                }
                delays.Sort();
                Console.WriteLine("{0},{1},{2},{3},{4},{5},{6},{7}", method, group.Key, group.Count(),
                    delays.Count, group.Min(t => t.End - t.Start), group.Max(t => t.End - t.Start),
                    delays.Count > 0 ? delays[(delays.Count - 1) / 2].ToString() : "",
                    delays.Count > 0 ? delays.Last().ToString() : "");
            }
            int outside = Hits.Count(at => !trials.Any(t => t.Start <= at && at < t.End));
            Console.Error.WriteLine("{0} reads={1} positive_reads_outside_interval={2}", method, Reads, outside);
        }
    }

    static void Measure(Window window, TextBlock label, IntPtr handle)
    {
        var root = AutomationElement.FromHandle(handle);
        var element = root.FindFirst(TreeScope.Descendants,
            new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Text));
        if (element == null || element.Current.Name != Working)
            throw new InvalidOperationException("Fixture text is unavailable");

        var poll = new Reader();
        var events = new Reader();
        var batched = new Reader();
        var trials = new List<Trial>();
        AutomationPropertyChangedEventHandler wake = (sender, args) => Changed.Set();
        Automation.AddAutomationPropertyChangedEventHandler(element, TreeScope.Element, wake,
            AutomationElement.NameProperty);
        var worker = new Thread(delegate()
        {
            try
            {
                var handles = new WaitHandle[] { Stop, Changed };
                long next = 0;
                long batch = long.MaxValue;
                while (!Stop.WaitOne(0))
                {
                    long now = Clock.ElapsedMilliseconds;
                    if (now >= next)
                    {
                        poll.Sample(element);
                        next += Period;
                        if (next <= Clock.ElapsedMilliseconds) next = Clock.ElapsedMilliseconds + Period;
                    }
                    else if (now >= batch)
                    {
                        batched.Sample(element);
                        batch = long.MaxValue;
                    }
                    else if (WaitHandle.WaitAny(handles, (int)(Math.Min(next, batch) - now)) == 1)
                    {
                        // Fixed window from the first wake. A noisy app cannot postpone a read forever.
                        if (batch == long.MaxValue) batch = Clock.ElapsedMilliseconds + BatchWindow;
                        events.Sample(element);
                    }
                }
            }
            catch (Exception e)
            {
                Console.Error.WriteLine(e.Message);
                Environment.ExitCode = 1;
                Stop.Set();
            }
        });
        try
        {
            Clock.Start();
            worker.Start();
            // Vary the phase relative to the periodic reader. Never wake it from the fixture.
            foreach (int gap in new[] { 263, 387, 291, 331, 419 })
            {
                foreach (int duration in new[] { 75, 150, 300 })
                {
                    if (Stop.WaitOne(gap)) return;
                    var trial = new Trial { Duration = duration };
                    window.Dispatcher.Invoke(new Action(delegate
                    {
                        trial.Start = Clock.ElapsedMilliseconds;
                        label.Text = Failure;
                    }));
                    if (Stop.WaitOne(duration)) return;
                    window.Dispatcher.Invoke(new Action(delegate
                    {
                        trial.End = Clock.ElapsedMilliseconds;
                        label.Text = Working;
                    }));
                    trials.Add(trial);
                }
            }
            Stop.WaitOne(Period);
        }
        finally
        {
            Stop.Set();
            worker.Join();
            Automation.RemoveAutomationPropertyChangedEventHandler(element, wake);
        }
        Console.WriteLine("method,requested_ms,trials,caught,min_interval_ms,max_interval_ms,p50_ms,max_ms");
        poll.Report("poll", trials);
        events.Report("event", trials);
        batched.Report("batched", trials);
    }

    [STAThread]
    static int Main()
    {
        var label = new TextBlock { Text = Working, FontSize = 20, Margin = new Thickness(16) };
        var window = new Window
        {
            Content = label, Title = "Jump Master timing experiment", Width = 340, Height = 110,
            ShowActivated = false, ShowInTaskbar = false
        };
        var app = new Application();
        window.Show();
        var handle = new WindowInteropHelper(window).Handle;
        new Thread(delegate()
        {
            try { Measure(window, label, handle); }
            catch (Exception e)
            {
                Console.Error.WriteLine(e.Message);
                Environment.ExitCode = 1;
            }
            finally { window.Dispatcher.BeginInvoke(new Action(window.Close)); }
        }) { IsBackground = true }.Start();
        app.Run();
        return Stop.WaitOne(0) ? Environment.ExitCode : 1;
    }
}
