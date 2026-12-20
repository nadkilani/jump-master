"""Unit tests for pc/features/WatchOutcome.cs (C# 5, partial class Desktop).

Compiles the real pc/features/WatchOutcome.cs offline under .NET with
LangVersion=5 against lightweight stubs for System.Windows.Automation,
System.Windows.Rect, Box, Overlay, and Desktop's shared scanActive/GuideAlive
members. Exercises outcome classification, ambiguity, cancellation, scope loss,
owner/visibility checks, scanActive concurrency/cleanup, one-pass-per-window
UIA querying, and no-other-text/no-password guarantees.
"""

import os
from pathlib import Path
import shutil
import subprocess

import pytest

PC = Path(__file__).resolve().parents[1]
WATCH_OUTCOME_CS = PC / "features" / "WatchOutcome.cs"
CONTROL_WATCH_CS = PC / "features" / "ControlWatch.cs"
DOTNET = os.environ.get("DOTNET") or shutil.which("dotnet") or "/opt/dotnet/dotnet"

PROJECT = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <OutputType>Exe</OutputType>
    <TargetFramework>net8.0</TargetFramework>
    <LangVersion>5</LangVersion>
    <UseAppHost>false</UseAppHost>
    <EnableDefaultCompileItems>false</EnableDefaultCompileItems>
    <GenerateAssemblyInfo>false</GenerateAssemblyInfo>
    <Nullable>disable</Nullable>
    <ImplicitUsings>disable</ImplicitUsings>
  </PropertyGroup>
  <ItemGroup>
    <Compile Include="{watch_outcome}" />
    <Compile Include="Harness.cs" />
  </ItemGroup>
</Project>
"""

HARNESS = r"""using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Automation;

sealed class Box {
    public readonly double X, Y, W, H;
    public Box(double x, double y, double w, double h) { X = x; Y = y; W = w; H = h; }
}

namespace System.Windows {
    public struct Rect {
        public double X, Y, Width, Height;
        readonly bool empty;
        public static readonly Rect Empty = new Rect(true);
        Rect(bool isEmpty) { X = Double.PositiveInfinity; Y = Double.PositiveInfinity; Width = Double.NegativeInfinity; Height = Double.NegativeInfinity; empty = isEmpty; }
        public Rect(double x, double y, double w, double h) { X = x; Y = y; Width = w; Height = h; empty = false; }
        public bool IsEmpty { get { return empty; } }
    }
}

namespace System.Windows.Automation {
    public enum TreeScope { Element = 1, Children = 2, Descendants = 4, Subtree = 7 }

    [Flags]
    public enum PropertyConditionFlags { None = 0, IgnoreCase = 1 }

    public sealed class AutomationProperty {
        public readonly string Id;
        public AutomationProperty(string id) { Id = id; }
    }

    public sealed class ControlType {
        public readonly string ProgrammaticName;
        public ControlType(string name) { ProgrammaticName = name; }
        public static readonly ControlType Button = new ControlType("ControlType.Button");
        public static readonly ControlType Text = new ControlType("ControlType.Text");
        public static readonly ControlType Edit = new ControlType("ControlType.Edit");
        public static readonly ControlType Document = new ControlType("ControlType.Document");
        public static readonly ControlType Window = new ControlType("ControlType.Window");
        public override bool Equals(object obj) {
            var other = obj as ControlType;
            return other != null && other.ProgrammaticName == ProgrammaticName;
        }
        public override int GetHashCode() { return ProgrammaticName.GetHashCode(); }
    }

    public abstract class Condition {
        public abstract bool Matches(AutomationElement el);
    }

    public sealed class PropertyCondition : Condition {
        public readonly AutomationProperty Property;
        public readonly object Value;
        public readonly PropertyConditionFlags Flags;
        public PropertyCondition(AutomationProperty property, object value) : this(property, value, PropertyConditionFlags.None) {}
        public PropertyCondition(AutomationProperty property, object value, PropertyConditionFlags flags) {
            Property = property;
            Value = value;
            Flags = flags;
        }
        public override bool Matches(AutomationElement el) {
            if (Property == AutomationElement.ProcessIdProperty) return el.RawProcessId == (int)Value;
            if (Property == AutomationElement.IsPasswordProperty) return el.RawIsPassword == (bool)Value;
            if (Property == AutomationElement.IsOffscreenProperty) return el.RawIsOffscreen == (bool)Value;
            if (Property == AutomationElement.IsEnabledProperty) return el.RawIsEnabled == (bool)Value;
            if (Property == AutomationElement.ControlTypeProperty) return object.Equals(el.RawControlType, Value);
            if (Property == AutomationElement.NameProperty) {
                var cmp = (Flags & PropertyConditionFlags.IgnoreCase) != 0
                    ? StringComparison.OrdinalIgnoreCase
                    : StringComparison.Ordinal;
                return String.Equals(el.RawName, (string)Value, cmp);
            }
            return false;
        }
    }

    public sealed class AndCondition : Condition {
        public readonly Condition[] Conditions;
        public AndCondition(params Condition[] conditions) { Conditions = conditions; }
        public override bool Matches(AutomationElement el) {
            foreach (var c in Conditions) if (!c.Matches(el)) return false;
            return true;
        }
    }

    public sealed class OrCondition : Condition {
        public readonly Condition[] Conditions;
        public OrCondition(params Condition[] conditions) { Conditions = conditions; }
        public override bool Matches(AutomationElement el) {
            foreach (var c in Conditions) if (c.Matches(el)) return true;
            return false;
        }
    }

    public sealed class AutomationElementCollection : IEnumerable {
        readonly List<AutomationElement> items;
        public AutomationElementCollection(List<AutomationElement> list) { items = list; }
        public int Count { get { return items.Count; } }
        public AutomationElement this[int index] { get { return items[index]; } }
        public IEnumerator GetEnumerator() { return items.GetEnumerator(); }
    }

    public sealed class AutomationElement {
        public static readonly AutomationProperty ProcessIdProperty = new AutomationProperty("ProcessId");
        public static readonly AutomationProperty ControlTypeProperty = new AutomationProperty("ControlType");
        public static readonly AutomationProperty IsPasswordProperty = new AutomationProperty("IsPassword");
        public static readonly AutomationProperty IsOffscreenProperty = new AutomationProperty("IsOffscreen");
        public static readonly AutomationProperty IsEnabledProperty = new AutomationProperty("IsEnabled");
        public static readonly AutomationProperty NameProperty = new AutomationProperty("Name");

        public int RawProcessId;
        public ControlType RawControlType;
        public bool RawIsPassword;
        public bool RawIsOffscreen;
        public bool RawIsEnabled;
        public Rect RawBounds;
        public string RawName;
        public bool ThrowOnCurrent;
        public bool BypassFilter;
        public Action OnCurrentRead;

        // Track what caller code actually read via .Current
        public int NameReads;
        public int AnyCurrentReads;

        public List<AutomationElement> Descendants = new List<AutomationElement>();
        public bool ReturnNullFindAll;
        public bool ThrowOnFindAll;
        public Action OnFindAll;
        public int FindAllCalls;
        public Condition LastCondition;
        public TreeScope LastScope;

        public struct AutomationElementInformation {
            readonly AutomationElement owner;
            public AutomationElementInformation(AutomationElement el) { owner = el; }
            void Touch() {
                owner.AnyCurrentReads++;
                if (owner.OnCurrentRead != null) owner.OnCurrentRead();
                if (owner.ThrowOnCurrent) throw new InvalidOperationException("Element unavailable");
            }
            public int ProcessId { get { Touch(); return owner.RawProcessId; } }
            public ControlType ControlType { get { Touch(); return owner.RawControlType; } }
            public bool IsPassword { get { Touch(); return owner.RawIsPassword; } }
            public bool IsOffscreen { get { Touch(); return owner.RawIsOffscreen; } }
            public bool IsEnabled { get { Touch(); return owner.RawIsEnabled; } }
            public Rect BoundingRectangle { get { Touch(); return owner.RawBounds; } }
            public string Name { get { Touch(); owner.NameReads++; return owner.RawName; } }
        }

        public AutomationElementInformation Current { get { return new AutomationElementInformation(this); } }

        public AutomationElementCollection FindAll(TreeScope scope, Condition condition) {
            FindAllCalls++;
            LastScope = scope;
            LastCondition = condition;
            if (OnFindAll != null) OnFindAll();
            if (ThrowOnFindAll) throw new UnauthorizedAccessException("Access denied");
            if (ReturnNullFindAll) return null;
            var found = new List<AutomationElement>();
            foreach (var d in Descendants) {
                if (d == null) { found.Add(null); continue; }
                if (d.BypassFilter || condition.Matches(d)) found.Add(d);
            }
            return new AutomationElementCollection(found);
        }

        public static Func<IntPtr, AutomationElement> FromHandleImpl;
        public static AutomationElement FromHandle(IntPtr hwnd) {
            return FromHandleImpl(hwnd);
        }
    }
}

static class Overlay {
    public static Func<int, List<Tuple<IntPtr, Box>>> WindowsOfImpl;
    public static Func<IntPtr, int> ProcessOfImpl;
    public static Func<IntPtr, bool> IsWindowImpl;
    public static Func<IntPtr, bool> ShowingImpl;

    public static List<Tuple<IntPtr, Box>> WindowsOf(int pid) { return WindowsOfImpl(pid); }
    public static int ProcessOf(IntPtr h) { return ProcessOfImpl(h); }
    public static bool IsWindow(IntPtr h) { return IsWindowImpl(h); }
    public static bool Showing(IntPtr h) { return ShowingImpl(h); }
}

partial class Desktop {
    static int scanActive;
    static Func<string, bool> guideAliveImpl;
    static bool GuideAlive(string id) { return guideAliveImpl != null && guideAliveImpl(id); }

    static AutomationElement MakeControl(int pid, ControlType type, string name, bool offscreen, bool enabled, bool password, Rect bounds) {
        return new AutomationElement {
            RawProcessId = pid,
            RawControlType = type,
            RawName = name,
            RawIsOffscreen = offscreen,
            RawIsEnabled = enabled,
            RawIsPassword = password,
            RawBounds = bounds
        };
    }

    static Rect VisibleRect() { return new Rect(10, 20, 100, 30); }

    static void ResetWorld(int pid, params AutomationElement[] roots) {
        scanActive = 0;
        var map = new Dictionary<IntPtr, AutomationElement>();
        var list = new List<Tuple<IntPtr, Box>>();
        for (int i = 0; i < roots.Length; i++) {
            var h = new IntPtr(1000 + i);
            map[h] = roots[i];
            list.Add(Tuple.Create(h, new Box(0, 0, 800, 600)));
        }
        guideAliveImpl = id => id == pid + "-133000000000000000";
        Overlay.WindowsOfImpl = p => p == pid ? list : new List<Tuple<IntPtr, Box>>();
        Overlay.ProcessOfImpl = h => pid;
        Overlay.IsWindowImpl = h => true;
        Overlay.ShowingImpl = h => true;
        AutomationElement.FromHandleImpl = h => map.ContainsKey(h) ? map[h] : null;
    }

    static AutomationElement MakeWindow(int pid, params AutomationElement[] children) {
        var w = new AutomationElement {
            RawProcessId = pid,
            RawControlType = ControlType.Window,
            RawIsOffscreen = false,
            RawIsEnabled = true,
            RawBounds = new Rect(0, 0, 800, 600)
        };
        foreach (var c in children) w.Descendants.Add(c);
        return w;
    }

    static void Expect(bool cond, string msg) {
        if (!cond) throw new Exception("FAIL: " + msg);
    }

    static void CollectProps(Condition c, List<PropertyCondition> outList) {
        var pc = c as PropertyCondition;
        if (pc != null) { outList.Add(pc); return; }
        var andC = c as AndCondition;
        if (andC != null) { foreach (var x in andC.Conditions) CollectProps(x, outList); return; }
        var orC = c as OrCondition;
        if (orC != null) { foreach (var x in orC.Conditions) CollectProps(x, outList); }
    }

    static int Main(string[] args) {
        string id = "4242-133000000000000000";
        int pid = 4242;
        var cases = new Dictionary<string, Action>();

        cases["signature_and_no_fields"] = () => {
            var m = typeof(Desktop).GetMethod("WatchOutcome", BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public);
            Expect(m != null, "WatchOutcome method missing");
            Expect(m.ReturnType == typeof(int), "wrong return type");
            var ps = m.GetParameters();
            Expect(ps.Length == 4, "expected 4 parameters");
            Expect(ps[0].ParameterType == typeof(string) && ps[0].Name == "id", "param 0");
            Expect(ps[1].ParameterType == typeof(string) && ps[1].Name == "ready", "param 1");
            Expect(ps[2].ParameterType == typeof(string) && ps[2].Name == "failed", "param 2");
            Expect(ps[3].ParameterType == typeof(CancellationToken) && ps[3].Name == "stop", "param 3");
            // WatchOutcome.cs must not add any fields (no stored names or state)
            var fields = typeof(Desktop)
                .GetFields(BindingFlags.Instance | BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic)
                .Select(f => f.Name)
                .OrderBy(n => n, StringComparer.Ordinal)
                .ToArray();
            Expect(fields.SequenceEqual(new[] { "guideAliveImpl", "scanActive" }),
                "WatchOutcome.cs added fields: " + String.Join(",", fields));
        };

        cases["filter_structure_and_privacy"] = () => {
            var otherText = MakeControl(pid, ControlType.Text, "Secret draft body", false, true, false, VisibleRect());
            var substringBtn = MakeControl(pid, ControlType.Button, "Done now", false, true, false, VisibleRect());
            var editMatch = MakeControl(pid, ControlType.Edit, "Done", false, true, false, VisibleRect());
            var docMatch = MakeControl(pid, ControlType.Document, "Failed", false, true, false, VisibleRect());
            var pwdMatch = MakeControl(pid, ControlType.Text, "Done", false, true, true, VisibleRect());
            var otherPidMatch = MakeControl(9999, ControlType.Button, "Done", false, true, false, VisibleRect());

            var win = MakeWindow(pid, otherText, substringBtn, editMatch, docMatch, pwdMatch, otherPidMatch);
            ResetWorld(pid, win);
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == 0, "should wait when no eligible match");
            Expect(win.FindAllCalls == 1, "must do exactly one pass per window");
            Expect(win.LastScope == TreeScope.Descendants, "must scan descendants");

            var props = new List<PropertyCondition>();
            CollectProps(win.LastCondition, props);
            Expect(props.Any(p => p.Property == AutomationElement.ProcessIdProperty && (int)p.Value == pid), "ProcessIdProperty missing");
            Expect(props.Any(p => p.Property == AutomationElement.IsPasswordProperty && (bool)p.Value == false), "IsPasswordProperty=false missing");
            Expect(props.Any(p => p.Property == AutomationElement.IsOffscreenProperty && (bool)p.Value == false), "IsOffscreenProperty=false missing");
            Expect(props.Any(p => p.Property == AutomationElement.IsEnabledProperty && (bool)p.Value == true), "IsEnabledProperty=true missing");
            Expect(props.Any(p => p.Property == AutomationElement.ControlTypeProperty && ControlType.Button.Equals(p.Value)), "ControlType.Button missing");
            Expect(props.Any(p => p.Property == AutomationElement.ControlTypeProperty && ControlType.Text.Equals(p.Value)), "ControlType.Text missing");
            Expect(props.Count(p => p.Property == AutomationElement.ControlTypeProperty) == 2, "only Button and Text allowed");
            Expect(props.Any(p => p.Property == AutomationElement.NameProperty && (string)p.Value == "Done" && p.Flags == PropertyConditionFlags.IgnoreCase), "ready NameProperty missing");
            Expect(props.Any(p => p.Property == AutomationElement.NameProperty && (string)p.Value == "Failed" && p.Flags == PropertyConditionFlags.IgnoreCase), "failed NameProperty missing");

            // Privacy: never read Name or Current on non-matching or password controls
            Expect(otherText.AnyCurrentReads == 0 && otherText.NameReads == 0, "must never read unrelated text");
            Expect(substringBtn.AnyCurrentReads == 0, "must never read substring control");
            Expect(editMatch.AnyCurrentReads == 0, "must never read Edit control");
            Expect(docMatch.AnyCurrentReads == 0, "must never read Document control");
            Expect(pwdMatch.AnyCurrentReads == 0 && pwdMatch.NameReads == 0, "must never read password control");
            Expect(otherPidMatch.AnyCurrentReads == 0, "must never read foreign process control");
        };

        cases["waiting_cases"] = () => {
            // No visible windows while process alive -> 0 (waiting)
            ResetWorld(pid);
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == 0, "empty windows should wait");

            // Invisible/disabled/invalid-bounds controls matching names -> 0 (waiting)
            var offscreenMatch = MakeControl(pid, ControlType.Button, "Done", true, true, false, VisibleRect());
            var disabledMatch = MakeControl(pid, ControlType.Button, "Failed", false, false, false, VisibleRect());
            var emptyRectMatch = MakeControl(pid, ControlType.Button, "Done", false, true, false, Rect.Empty);
            var zeroWidthMatch = MakeControl(pid, ControlType.Text, "Failed", false, true, false, new Rect(10, 10, 0, 20));
            var zeroHeightMatch = MakeControl(pid, ControlType.Text, "Done", false, true, false, new Rect(10, 10, 20, 0));
            var nanMatch = MakeControl(pid, ControlType.Button, "Done", false, true, false, new Rect(Double.NaN, 0, 20, 20));
            var infMatch = MakeControl(pid, ControlType.Button, "Failed", false, true, false, new Rect(0, 0, Double.PositiveInfinity, 20));
            var bypassedOffscreen = MakeControl(pid, ControlType.Text, "Done", true, true, false, VisibleRect());
            bypassedOffscreen.BypassFilter = true;
            var bypassedDisabled = MakeControl(pid, ControlType.Button, "Failed", false, false, false, VisibleRect());
            bypassedDisabled.BypassFilter = true;

            var win = MakeWindow(pid, offscreenMatch, disabledMatch, emptyRectMatch, zeroWidthMatch,
                zeroHeightMatch, nanMatch, infMatch, bypassedOffscreen, bypassedDisabled);
            ResetWorld(pid, win);
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == 0, "invisible/disabled controls must wait");
        };

        cases["unique_success_and_failure"] = () => {
            var secret = MakeControl(pid, ControlType.Text, "Private content", false, true, false, VisibleRect());
            var readyBtn = MakeControl(pid, ControlType.Button, "Export complete", false, true, false, new Rect(-500, 100, 80, 24));
            var hiddenReady = MakeControl(pid, ControlType.Button, "Export complete", false, true, false, Rect.Empty);
            var w1 = MakeWindow(pid, secret);
            var w2 = MakeWindow(pid, hiddenReady, readyBtn);
            ResetWorld(pid, w1, w2);
            Expect(WatchOutcome(id, "  export complete ", "Export failed", CancellationToken.None) == 1, "unique visible Button success");
            Expect(w1.FindAllCalls == 1 && w2.FindAllCalls == 1, "one pass per window");
            Expect(secret.AnyCurrentReads == 0, "never read unrelated text");

            var readyText = MakeControl(pid, ControlType.Text, "Ready", false, true, false, VisibleRect());
            ResetWorld(pid, MakeWindow(pid, readyText));
            Expect(WatchOutcome(id, "Ready", "Error", CancellationToken.None) == 1, "unique visible Text success");

            var failText = MakeControl(pid, ControlType.Text, "Build Failed", false, true, false, VisibleRect());
            ResetWorld(pid, MakeWindow(pid, failText));
            Expect(WatchOutcome(id, "Build Succeeded", "build failed", CancellationToken.None) == 2, "unique visible Text failure");

            var failBtn = MakeControl(pid, ControlType.Button, "Retry", false, true, false, VisibleRect());
            ResetWorld(pid, MakeWindow(pid, failBtn));
            Expect(WatchOutcome(id, "Continue", "Retry", CancellationToken.None) == 2, "unique visible Button failure");
        };

        cases["ambiguity"] = () => {
            // Both ready and failed in one window (Button + Text)
            var r1 = MakeControl(pid, ControlType.Button, "Done", false, true, false, VisibleRect());
            var f1 = MakeControl(pid, ControlType.Text, "Failed", false, true, false, VisibleRect());
            ResetWorld(pid, MakeWindow(pid, r1, f1));
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "both in one window must be -1");

            // Ready in window 1, failed in window 2 -> never report success!
            var w1 = MakeWindow(pid, MakeControl(pid, ControlType.Button, "Done", false, true, false, VisibleRect()));
            var w2 = MakeWindow(pid, MakeControl(pid, ControlType.Text, "Failed", false, true, false, VisibleRect()));
            ResetWorld(pid, w1, w2);
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "ready in w1 + failed in w2 must be -1");

            // Failed in window 1, ready in window 2 -> -1
            ResetWorld(pid, w2, w1);
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "failed in w1 + ready in w2 must be -1");

            // Two ready controls in one window (Button + Text with same name)
            var rBtn = MakeControl(pid, ControlType.Button, "Done", false, true, false, VisibleRect());
            var rTxt = MakeControl(pid, ControlType.Text, "Done", false, true, false, VisibleRect());
            ResetWorld(pid, MakeWindow(pid, rBtn, rTxt));
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "Button + Text both matching ready must be -1");

            // Two ready controls across two windows
            var wa = MakeWindow(pid, MakeControl(pid, ControlType.Text, "Done", false, true, false, VisibleRect()));
            var wb = MakeWindow(pid, MakeControl(pid, ControlType.Text, "Done", false, true, false, VisibleRect()));
            ResetWorld(pid, wa, wb);
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "two ready across windows must be -1");

            // Two failed controls across two windows
            var fc = MakeWindow(pid, MakeControl(pid, ControlType.Button, "Failed", false, true, false, VisibleRect()));
            var fd = MakeWindow(pid, MakeControl(pid, ControlType.Button, "Failed", false, true, false, VisibleRect()));
            ResetWorld(pid, fc, fd);
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "two failed across windows must be -1");
        };

        cases["invalid_inputs"] = () => {
            var w = MakeWindow(pid, MakeControl(pid, ControlType.Button, "Done", false, true, false, VisibleRect()));
            ResetWorld(pid, w);
            Expect(WatchOutcome(null, "Done", "Failed", CancellationToken.None) == -1, "null id");
            Expect(WatchOutcome("", "Done", "Failed", CancellationToken.None) == -1, "empty id");
            Expect(WatchOutcome("0-0", "Done", "Failed", CancellationToken.None) == -1, "zero id");
            Expect(WatchOutcome("-4242-1", "Done", "Failed", CancellationToken.None) == -1, "negative pid");
            Expect(WatchOutcome("4242-0", "Done", "Failed", CancellationToken.None) == -1, "zero start");
            Expect(WatchOutcome(" 4242-133000000000000000", "Done", "Failed", CancellationToken.None) == -1, "padded id");
            Expect(WatchOutcome("4242", "Done", "Failed", CancellationToken.None) == -1, "no hyphen");
            Expect(WatchOutcome("4242-1-2", "Done", "Failed", CancellationToken.None) == -1, "extra hyphen");
            Expect(WatchOutcome(id, null, "Failed", CancellationToken.None) == -1, "null ready");
            Expect(WatchOutcome(id, "   ", "Failed", CancellationToken.None) == -1, "blank ready");
            Expect(WatchOutcome(id, "Done", null, CancellationToken.None) == -1, "null failed");
            Expect(WatchOutcome(id, "Done", "  ", CancellationToken.None) == -1, "blank failed");
            Expect(WatchOutcome(id, "Done", "Done", CancellationToken.None) == -1, "duplicate exact");
            Expect(WatchOutcome(id, "Done", "done", CancellationToken.None) == -1, "duplicate case-insensitive");
            Expect(WatchOutcome(id, " Done ", "done", CancellationToken.None) == -1, "duplicate after trim");
            Expect(w.FindAllCalls == 0, "invalid inputs must not scan");
        };

        cases["cancellation"] = () => {
            var w = MakeWindow(pid, MakeControl(pid, ControlType.Button, "Done", false, true, false, VisibleRect()));
            ResetWorld(pid, w);
            Expect(WatchOutcome(id, "Done", "Failed", new CancellationToken(true)) == -1, "pre-cancelled");
            Expect(w.FindAllCalls == 0, "pre-cancelled must not scan");

            // Cancel between window 1 (which matched ready!) and window 2
            var cts1 = new CancellationTokenSource();
            var w1 = MakeWindow(pid, MakeControl(pid, ControlType.Button, "Done", false, true, false, VisibleRect()));
            var w2 = MakeWindow(pid);
            w1.OnFindAll = () => cts1.Cancel();
            ResetWorld(pid, w1, w2);
            Expect(WatchOutcome(id, "Done", "Failed", cts1.Token) == -1, "cancel during scan must return -1, never 1");
            Expect(w2.FindAllCalls == 0, "cancel must stop before window 2");
            cts1.Dispose();

            // Cancel right before post-scan finalization (single window, cancelled during item Current read)
            var cts2 = new CancellationTokenSource();
            var btn = MakeControl(pid, ControlType.Button, "Done", false, true, false, VisibleRect());
            btn.OnCurrentRead = () => cts2.Cancel();
            var w3 = MakeWindow(pid, btn);
            ResetWorld(pid, w3);
            Expect(WatchOutcome(id, "Done", "Failed", cts2.Token) == -1, "cancel on item read must return -1");
            cts2.Dispose();
        };

        cases["scope_lost"] = () => {
            var w1 = MakeWindow(pid, MakeControl(pid, ControlType.Button, "Done", false, true, false, VisibleRect()));
            var w2 = MakeWindow(pid);
            ResetWorld(pid, w1, w2);
            guideAliveImpl = _ => false;
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "dead initially");
            Expect(w1.FindAllCalls == 0, "dead initially must not scan");

            // Dies after window 1 had unique ready match
            bool alive = true;
            w1 = MakeWindow(pid, MakeControl(pid, ControlType.Button, "Done", false, true, false, VisibleRect()));
            w2 = MakeWindow(pid);
            w1.OnFindAll = () => { alive = false; };
            ResetWorld(pid, w1, w2);
            guideAliveImpl = _ => alive;
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "scope lost mid-scan must not report success");
            Expect(w2.FindAllCalls == 0, "scope lost must stop before window 2");

            // Dies on final post-scan check (single window)
            int aliveCalls = 0;
            w1 = MakeWindow(pid, MakeControl(pid, ControlType.Button, "Done", false, true, false, VisibleRect()));
            ResetWorld(pid, w1);
            // Call 1: pre-scan, Call 2: before window 1, Call 3: before item 1, Call 4: post-scan -> false!
            guideAliveImpl = _ => ++aliveCalls < 4;
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "scope lost at final check must return -1");
        };

        cases["unreadable_and_provider_anomalies"] = () => {
            // WindowsOf returns null
            ResetWorld(pid);
            Overlay.WindowsOfImpl = _ => null;
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "null WindowsOf");

            // WindowsOf returns a null tuple entry
            ResetWorld(pid);
            Overlay.WindowsOfImpl = _ => new List<Tuple<IntPtr, Box>> { null };
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "null window tuple");

            // WindowsOf throws
            ResetWorld(pid);
            Overlay.WindowsOfImpl = _ => { throw new Exception("enum failed"); };
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "throwing WindowsOf");

            // FromHandle returns null on window 2 after window 1 matched ready!
            var w1 = MakeWindow(pid, MakeControl(pid, ControlType.Button, "Done", false, true, false, VisibleRect()));
            var w2 = MakeWindow(pid);
            ResetWorld(pid, w1, w2);
            var origFromHandle = AutomationElement.FromHandleImpl;
            AutomationElement.FromHandleImpl = h => h == new IntPtr(1001) ? null : origFromHandle(h);
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "null root on w2 must override w1 ready");

            // FindAll throws on window 2 after window 1 matched ready!
            w1 = MakeWindow(pid, MakeControl(pid, ControlType.Button, "Done", false, true, false, VisibleRect()));
            w2 = MakeWindow(pid);
            w2.ThrowOnFindAll = true;
            ResetWorld(pid, w1, w2);
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "FindAll throw on w2 must override w1 ready");

            // FindAll returns null
            w1 = MakeWindow(pid);
            w1.ReturnNullFindAll = true;
            ResetWorld(pid, w1);
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "null FindAll collection");

            // FindAll collection contains null item
            w1 = MakeWindow(pid);
            w1.Descendants.Add(null);
            ResetWorld(pid, w1);
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "null element in FindAll");

            // Item.Current throws
            var badItem = MakeControl(pid, ControlType.Button, "Done", false, true, false, VisibleRect());
            badItem.ThrowOnCurrent = true;
            ResetWorld(pid, MakeWindow(pid, badItem));
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "Current throw");

            // Provider lies and returns a password control bypassing filter
            var liePwd = MakeControl(pid, ControlType.Text, "Done", false, true, true, VisibleRect());
            liePwd.BypassFilter = true;
            ResetWorld(pid, MakeWindow(pid, liePwd));
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "provider returning password must fail closed");

            // Provider lies and returns wrong PID control bypassing filter
            var liePid = MakeControl(9999, ControlType.Button, "Done", false, true, false, VisibleRect());
            liePid.BypassFilter = true;
            ResetWorld(pid, MakeWindow(pid, liePid));
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "provider returning wrong pid must fail closed");

            // Provider lies and returns Edit control bypassing filter
            var lieEdit = MakeControl(pid, ControlType.Edit, "Done", false, true, false, VisibleRect());
            lieEdit.BypassFilter = true;
            ResetWorld(pid, MakeWindow(pid, lieEdit));
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "provider returning Edit must fail closed");

            // Provider lies or control mutates to unrelated Name after FindAll
            var lieName = MakeControl(pid, ControlType.Text, "Unexpected", false, true, false, VisibleRect());
            lieName.BypassFilter = true;
            ResetWorld(pid, MakeWindow(pid, lieName));
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "unexpected name must fail closed");
        };

        cases["owner_and_window_visibility"] = () => {
            var wGood = MakeWindow(pid, MakeControl(pid, ControlType.Button, "Done", false, true, false, VisibleRect()));
            var wForeignWin32 = MakeWindow(9999, MakeControl(9999, ControlType.Button, "Failed", false, true, false, VisibleRect()));
            var wForeignUia = MakeWindow(9999, MakeControl(pid, ControlType.Button, "Failed", false, true, false, VisibleRect()));
            var wHidden = MakeWindow(pid, MakeControl(pid, ControlType.Button, "Failed", false, true, false, VisibleRect()));
            var wOffscreenRoot = MakeWindow(pid, MakeControl(pid, ControlType.Button, "Failed", false, true, false, VisibleRect()));
            wOffscreenRoot.RawIsOffscreen = true;

            ResetWorld(pid, wGood, wForeignWin32, wForeignUia, wHidden, wOffscreenRoot);
            // Also include an invalid-box and zero-handle entry in WindowsOf
            var list = new List<Tuple<IntPtr, Box>>(Overlay.WindowsOf(pid));
            list.Add(Tuple.Create(IntPtr.Zero, new Box(0, 0, 100, 100)));
            list.Add(Tuple.Create(new IntPtr(1099), new Box(0, 0, 0, 100)));
            Overlay.WindowsOfImpl = _ => list;

            int fromHandleSkipped = 0;
            var baseFromHandle = AutomationElement.FromHandleImpl;
            Overlay.ProcessOfImpl = h => h == new IntPtr(1001) ? 9999 : pid;
            Overlay.ShowingImpl = h => h != new IntPtr(1003);
            AutomationElement.FromHandleImpl = h => {
                if (h == new IntPtr(1001) || h == new IntPtr(1003) || h == IntPtr.Zero || h == new IntPtr(1099))
                    fromHandleSkipped++;
                return baseFromHandle(h);
            };
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == 1, "only owned visible window should count");
            Expect(fromHandleSkipped == 0, "must never call FromHandle for foreign, hidden, or empty-box HWND");
            Expect(wForeignUia.FindAllCalls == 0, "must never call FindAll when root PID differs");
            Expect(wOffscreenRoot.FindAllCalls == 0, "must never call FindAll when root is offscreen");
            Expect(wGood.FindAllCalls == 1, "target window scanned once");
        };

        cases["scan_active_lock"] = () => {
            var w = MakeWindow(pid, MakeControl(pid, ControlType.Button, "Done", false, true, false, VisibleRect()));
            ResetWorld(pid, w);
            scanActive = 1;
            Expect(WatchOutcome(id, "Done", "Failed", CancellationToken.None) == -1, "busy scanActive must return -1");
            Expect(scanActive == 1, "busy scanActive must remain 1 (owned by other scan)");
            Expect(w.FindAllCalls == 0, "busy scanActive must not scan");
            scanActive = 0;

            // Re-entrant call during active scan returns -1 without clobbering outer scan
            int nestedResult = 99;
            w.OnFindAll = () => {
                nestedResult = WatchOutcome(id, "Done", "Failed", CancellationToken.None);
            };
            int outerResult = WatchOutcome(id, "Done", "Failed", CancellationToken.None);
            Expect(nestedResult == -1, "re-entrant call must return -1");
            Expect(outerResult == 1, "outer call must still succeed");
            Expect(scanActive == 0, "scanActive must reset after outer call");
        };

        cases["self_check"] = () => {
            ResetWorld(pid);
            new Desktop().Check_WatchOutcome().GetAwaiter().GetResult();
        };

        string target = args.Length > 0 ? args[0] : "all";
        if (target == "all") {
            foreach (var kv in cases) {
                scanActive = 0;
                kv.Value();
                Expect(scanActive == 0, kv.Key + ": scanActive leaked");
            }
            Console.WriteLine("OK all " + cases.Count);
            return 0;
        }
        Action fn;
        if (!cases.TryGetValue(target, out fn)) throw new Exception("Unknown case: " + target);
        scanActive = 0;
        fn();
        Expect(scanActive == 0, target + ": scanActive leaked");
        Console.WriteLine("OK " + target);
        return 0;
    }
}
"""

CASES = [
    "signature_and_no_fields",
    "filter_structure_and_privacy",
    "waiting_cases",
    "unique_success_and_failure",
    "ambiguity",
    "invalid_inputs",
    "cancellation",
    "scope_lost",
    "unreadable_and_provider_anomalies",
    "owner_and_window_visibility",
    "scan_active_lock",
    "self_check",
]


@pytest.fixture(scope="module")
def runner_exe(tmp_path_factory):
    if not Path(DOTNET).exists() and not shutil.which(DOTNET):
        pytest.skip("no .NET SDK")
    work = tmp_path_factory.mktemp("watch_outcome")
    (work / "watch_outcome.csproj").write_text(
        PROJECT.format(watch_outcome=WATCH_OUTCOME_CS),
        encoding="utf-8",
    )
    (work / "Harness.cs").write_text(HARNESS, encoding="utf-8")
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    build = subprocess.run(
        [DOTNET, "build", str(work / "watch_outcome.csproj"), "-v", "q", "-o", str(work / "out")],
        capture_output=True,
        text=True,
        env=env,
        timeout=300,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    return work / "out" / "watch_outcome.dll"


@pytest.mark.parametrize("case", CASES)
def test_watch_outcome_case(runner_exe, case):
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    run = subprocess.run(
        [DOTNET, str(runner_exe), case],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    assert run.stdout.strip() == f"OK {case}", run.stdout


def test_watch_outcome_source_safety_and_boundaries():
    src = WATCH_OUTCOME_CS.read_text(encoding="utf-8")
    # Exact required contract signature
    assert "static int WatchOutcome(string id,string ready,string failed,CancellationToken stop)" in src
    # Uses shared scanActive, GuideAlive, Overlay.WindowsOf
    assert "Interlocked.CompareExchange(ref scanActive,1,0)" in src
    assert "Interlocked.Exchange(ref scanActive,0)" in src
    assert "GuideAlive(id)" in src
    assert "Overlay.WindowsOf(pid)" in src
    # Never invokes actions, never reads values/text patterns, never logs
    forbidden = (
        "InvokePattern",
        "ValuePattern",
        "TextPattern",
        "TogglePattern",
        "GetCurrentPattern",
        "TryGetCurrentPattern",
        "SetFocus",
        "Console.",
        "Debug.",
        "Trace.",
        "File.",
        "TestLog",
        "HelpText",
        "ItemStatus",
    )
    for token in forbidden:
        assert token not in src, f"unexpected {token!r} in WatchOutcome.cs"
    # Existing ControlWatch.WatchMatches stays untouched
    cw = CONTROL_WATCH_CS.read_text(encoding="utf-8")
    assert "static int WatchMatches(string id,string label,CancellationToken stop)" in cw
