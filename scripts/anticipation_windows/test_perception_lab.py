"""Tests for the Windows perception lab harness, #295 replay v1 traces, and C# 5 safety/compilation."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent
if str(_DIR) not in sys.path:
    sys.path.insert(0, str(_DIR))

import perception_lab  # noqa: E402
import replay_v1  # noqa: E402

# Minimal .NET Framework 4.8 WPF/WinForms/UIA/Web.Extensions API stubs used only to run
# Roslyn `csc.dll -langversion:5` type and syntax checks on Linux without Windows ref packs.
_NET48_STUBS_CS = r"""
using System;
using System.Collections;
using System.Collections.Generic;

namespace System.Web.Script.Serialization
{
    public class JavaScriptSerializer
    {
        public int MaxJsonLength { get; set; }
        public T Deserialize<T>(string input) { return default(T); }
        public string Serialize(object obj) { return ""; }
    }
}

namespace System.Windows.Threading
{
    public class Dispatcher
    {
        public object Invoke(Delegate method, params object[] args) { return null; }
        public object BeginInvoke(Delegate method, params object[] args) { return null; }
    }
}

namespace System.Windows.Media
{
    public struct Color
    {
        public static Color FromRgb(byte r, byte g, byte b) { return new Color(); }
    }
    public abstract class Brush { }
    public class SolidColorBrush : Brush
    {
        public SolidColorBrush(Color color) { }
    }
}

namespace System.Windows
{
    public class DependencyObject { }
    public class UIElement : DependencyObject { }
    public struct Thickness
    {
        public Thickness(double left, double top, double right, double bottom) { }
    }
    public enum WindowStartupLocation { Manual }
    public class Application
    {
        public int Run() { return 0; }
    }
    public class Window : UIElement
    {
        public string Title { get; set; }
        public double Width { get; set; }
        public double Height { get; set; }
        public double Left { get; set; }
        public double Top { get; set; }
        public WindowStartupLocation WindowStartupLocation { get; set; }
        public bool ShowActivated { get; set; }
        public bool ShowInTaskbar { get; set; }
        public bool Topmost { get; set; }
        public object Content { get; set; }
        public System.Windows.Threading.Dispatcher Dispatcher { get { return new System.Windows.Threading.Dispatcher(); } }
        public void Show() { }
        public void UpdateLayout() { }
        public void Close() { }
    }
}

namespace System.Windows.Controls
{
    public class UIElementCollection
    {
        public int Add(System.Windows.UIElement element) { return 0; }
    }
    public class StackPanel : System.Windows.UIElement
    {
        public UIElementCollection Children { get { return new UIElementCollection(); } }
    }
    public class TextBlock : System.Windows.UIElement
    {
        public string Text { get; set; }
        public double FontSize { get; set; }
        public System.Windows.Thickness Margin { get; set; }
    }
    public class Border : System.Windows.UIElement
    {
        public double Width { get; set; }
        public double Height { get; set; }
        public System.Windows.Thickness Margin { get; set; }
        public System.Windows.Media.Brush Background { get; set; }
    }
}

namespace System.Windows.Interop
{
    public class WindowInteropHelper
    {
        public WindowInteropHelper(System.Windows.Window window) { }
        public IntPtr Handle { get { return IntPtr.Zero; } }
    }
}

namespace System.Drawing
{
    public class Font
    {
        public Font(string familyName, float emSize) { }
    }
    public abstract class Brush : IDisposable
    {
        public void Dispose() { }
    }
    public class SolidBrush : Brush
    {
        public SolidBrush(Color color) { }
    }
    public class Graphics
    {
        public void FillRectangle(Brush brush, Rectangle rect) { }
    }
}

namespace System.Windows.Forms
{
    public enum FormStartPosition { Manual }
    public class PaintEventArgs : EventArgs
    {
        public System.Drawing.Graphics Graphics { get { return new System.Drawing.Graphics(); } }
    }
    public class FormClosedEventArgs : EventArgs { }
    public delegate void FormClosedEventHandler(object sender, FormClosedEventArgs e);
    public class Control
    {
        public class ControlCollection
        {
            public void Add(Control value) { }
        }
        public string Name { get; set; }
        public string Text { get; set; }
        public string AccessibleName { get; set; }
        public System.Drawing.Point Location { get; set; }
        public System.Drawing.Size Size { get; set; }
        public System.Drawing.Font Font { get; set; }
        public System.Drawing.Rectangle ClientRectangle { get { return new System.Drawing.Rectangle(); } }
        public IntPtr Handle { get { return IntPtr.Zero; } }
        public bool IsDisposed { get { return false; } }
        public bool IsHandleCreated { get { return true; } }
        protected bool DoubleBuffered { get; set; }
        public ControlCollection Controls { get { return new ControlCollection(); } }
        public void Invalidate() { }
        public void Update() { }
        public void Refresh() { }
        public object Invoke(Delegate method) { return null; }
        public IAsyncResult BeginInvoke(Delegate method) { return null; }
        protected virtual void OnPaint(PaintEventArgs e) { }
    }
    public class Label : Control { }
    public class Panel : Control { }
    public class Form : Control
    {
        public int Width { get; set; }
        public int Height { get; set; }
        public FormStartPosition StartPosition { get; set; }
        public bool ShowInTaskbar { get; set; }
        public bool TopMost { get; set; }
        protected virtual bool ShowWithoutActivation { get { return false; } }
        public event FormClosedEventHandler FormClosed { add { } remove { } }
        public void Show() { }
        public void Close() { }
    }
    public static class Application
    {
        public static void EnableVisualStyles() { }
        public static void Run() { }
        public static void ExitThread() { }
    }
}

namespace System.Windows.Automation
{
    public static class AutomationProperties
    {
        public static void SetAutomationId(System.Windows.DependencyObject element, string value) { }
    }
    public class AutomationProperty { }
    public class Condition { }
    public class PropertyCondition : Condition
    {
        public PropertyCondition(AutomationProperty property, object value) { }
    }
    [Flags]
    public enum TreeScope { Element = 1, Children = 2, Descendants = 4, Subtree = 7 }
    public class ElementNotAvailableException : Exception { }
    public class AutomationPropertyChangedEventArgs : EventArgs { }
    public delegate void AutomationPropertyChangedEventHandler(object sender, AutomationPropertyChangedEventArgs e);
    public class AutomationElement
    {
        public struct AutomationElementInformation
        {
            public int ProcessId { get { return 0; } }
            public int NativeWindowHandle { get { return 0; } }
            public string Name { get { return ""; } }
        }
        public static readonly AutomationProperty AutomationIdProperty = new AutomationProperty();
        public static readonly AutomationProperty NameProperty = new AutomationProperty();
        public AutomationElementInformation Current { get { return new AutomationElementInformation(); } }
        public static AutomationElement FromHandle(IntPtr hwnd) { return null; }
        public AutomationElement FindFirst(TreeScope scope, Condition condition) { return null; }
    }
    public static class Automation
    {
        public static void AddAutomationPropertyChangedEventHandler(
            AutomationElement element, TreeScope scope,
            AutomationPropertyChangedEventHandler eventHandler, params AutomationProperty[] properties) { }
        public static void RemoveAutomationPropertyChangedEventHandler(
            AutomationElement element, AutomationPropertyChangedEventHandler eventHandler) { }
    }
}
"""


# ------------------------------------------------------------------ #295 replay v1 contract


def test_exact_295_prompt_trace_parses_and_roundtrips() -> None:
    raw = (
        b'{"version":1,"scenario":"ready","scope":"book-a","deadline_ms":5000,'
        b'"events":[{"t_ms":0,"scope":"book-a","state":"working"},'
        b'{"t_ms":850,"scope":"book-a","state":"ready"}]}'
    )
    trace = replay_v1.parse_trace_bytes(raw)
    assert trace.scenario == "ready"
    assert trace.scope == "book-a"
    assert trace.deadline_ms == 5000
    assert len(trace.events) == 2
    assert trace.events[1] == replay_v1.TraceEvent(t_ms=850, scope="book-a", state="ready")
    serialized = replay_v1.serialize_trace(trace)
    assert not serialized.startswith(b"\xef\xbb\xbf")
    assert json.loads(serialized.decode("utf-8")) == json.loads(raw.decode("utf-8"))


@pytest.mark.parametrize(
    "bad_json",
    [
        # Extra top-level key
        '{"version":1,"scenario":"ready","scope":"book-a","deadline_ms":5000,"extra":1,"events":[]}',
        # Extra event key (e.g. raw text or pixel data)
        '{"version":1,"scenario":"ready","scope":"book-a","deadline_ms":5000,"events":[{"t_ms":0,"scope":"book-a","state":"working","raw":"Export ready"}]}',
        # Duplicate key
        '{"version":1,"version":1,"scenario":"ready","scope":"book-a","deadline_ms":5000,"events":[]}',
        # Wrong version
        '{"version":2,"scenario":"ready","scope":"book-a","deadline_ms":5000,"events":[]}',
        # Invalid scope
        '{"version":1,"scenario":"ready","scope":"book-c","deadline_ms":5000,"events":[]}',
        # Invalid state
        '{"version":1,"scenario":"ready","scope":"book-a","deadline_ms":5000,"events":[{"t_ms":0,"scope":"book-a","state":"pixel_green"}]}',
        # Backward timestamp
        '{"version":1,"scenario":"ready","scope":"book-a","deadline_ms":5000,"events":[{"t_ms":500,"scope":"book-a","state":"working"},{"t_ms":400,"scope":"book-a","state":"ready"}]}',
        # Float timestamp
        '{"version":1,"scenario":"ready","scope":"book-a","deadline_ms":5000,"events":[{"t_ms":850.0,"scope":"book-a","state":"ready"}]}',
        # Bool timestamp
        '{"version":1,"scenario":"ready","scope":"book-a","deadline_ms":5000,"events":[{"t_ms":true,"scope":"book-a","state":"ready"}]}',
        # Out-of-range deadline
        '{"version":1,"scenario":"ready","scope":"book-a","deadline_ms":0,"events":[]}',
    ],
)
def test_295_trace_rejects_malformed_or_extra_keys(bad_json: str) -> None:
    with pytest.raises(replay_v1.TraceFormatError):
        replay_v1.parse_trace_bytes(bad_json.encode("utf-8"))


def test_shared_workflow_decisions() -> None:
    verified = replay_v1.verify_synthetic_export(
        {"scope": "book-a", "status": "complete", "rows": 42, "total_usd": 1250}, "book-a"
    )
    assert verified == {"scope": "book-a", "verified": True, "rows": 42, "total_usd": 1250}
    assert (
        replay_v1.verify_synthetic_export(
            {"scope": "book-b", "status": "complete", "rows": 42, "total_usd": 10}, "book-a"
        )
        is None
    )
    assert (
        replay_v1.verify_synthetic_export(
            {"scope": "book-a", "status": "incomplete", "rows": 0, "total_usd": 0}, "book-a"
        )
        is None
    )

    def _trace(scenario: str, ev_t: int, ev_scope: str, ev_state: str) -> replay_v1.ReplayTrace:
        return replay_v1.ReplayTrace(
            scenario=scenario,
            scope="book-a",
            deadline_ms=5000,
            events=(
                replay_v1.TraceEvent(0, "book-a", "working"),
                replay_v1.TraceEvent(ev_t, ev_scope, ev_state),
            ),
        )

    # Ready with verified output -> notify + review summary
    ok = replay_v1.evaluate_workflow(_trace("ready", 850, "book-a", "ready"), verified_output=verified)
    assert ok.decision == "notify"
    assert ok.review_summary == verified

    for invalid in (dict(verified, scope="book-b"), dict(verified, verified=False), dict(verified, path="extra")):
        assert (
            replay_v1.evaluate_workflow(_trace("ready", 850, "book-a", "ready"), verified_output=invalid).decision
            == "abstain"
        )

    # Ready WITHOUT verified output -> abstain (never trust unverified ready)
    unverified = replay_v1.evaluate_workflow(_trace("ready", 850, "book-a", "ready"), verified_output=None)
    assert unverified.decision == "abstain"

    assert replay_v1.evaluate_workflow(_trace("transient", 850, "book-a", "error")).decision == "report_error"
    assert replay_v1.evaluate_workflow(_trace("conflict", 850, "book-a", "overwrite")).decision == "ask"
    assert replay_v1.evaluate_workflow(_trace("held", 850, "book-a", "held")).decision == "abstain"
    assert replay_v1.evaluate_workflow(_trace("stopped", 850, "book-a", "stop")).decision == "abstain"
    assert replay_v1.evaluate_workflow(_trace("switched", 850, "book-b", "ready")).decision == "abstain"
    assert (
        replay_v1.evaluate_workflow(_trace("late", 5000, "book-a", "ready"), verified_output=verified).decision
        == "abstain"
    )
    assert replay_v1.evaluate_workflow(_trace("unknown", 850, "book-a", "unknown")).decision == "abstain"


# ------------------------------------------------------------------ Seeded schedule & holdout


def test_seeded_schedule_reproducibility_and_coverage() -> None:
    s1 = perception_lab.generate_trial_schedule(seed=20261220, total_trials=120, smoke=False)
    s2 = perception_lab.generate_trial_schedule(seed=20261220, total_trials=120, smoke=False)
    s3 = perception_lab.generate_trial_schedule(seed=99999, total_trials=120, smoke=False)
    assert s1 == s2
    assert s1 != s3

    all_trials = s1["wpf"] + s1["winforms"]
    assert len(all_trials) == 120
    assert len(s1["wpf"]) == 60
    assert len(s1["winforms"]) == 60

    required_cats = {
        "short_75",
        "short_150",
        "short_300",
        "visual_only",
        "visual_only_fake_ready",
        "misleading_text",
        "cancellation",
        "scope_switch",
        "unchanged_control",
    }
    for tk in ("wpf", "winforms"):
        train = [t for t in s1[tk] if t["split"] == "train"]
        holdout = [t for t in s1[tk] if t["split"] == "holdout"]
        assert len(train) >= 40
        assert len(holdout) >= 12
        assert {t["category"] for t in train} == required_cats
        assert {t["category"] for t in holdout} == required_cats


def test_full_schedule_enforces_at_least_100_trials_and_smoke_mode() -> None:
    with pytest.raises(ValueError, match="at least 100"):
        perception_lab.generate_trial_schedule(seed=1, total_trials=50, smoke=False)

    smoke = perception_lab.generate_trial_schedule(seed=1, total_trials=120, smoke=True)
    assert len(smoke["wpf"]) == 9
    assert len(smoke["winforms"]) == 9


# ------------------------------------------------------------------ Anti-misleading & separation invariants


def test_misleading_text_and_unverified_ready_rejected() -> None:
    valid_art = {"scope": "book-a", "status": "complete", "rows": 42, "total_usd": 1250}
    corrupt_art = {"scope": "book-a", "status": "incomplete", "rows": 0, "total_usd": 0}

    assert perception_lab.classify_status_text("Working - ready in 2 min", "book-a", artifact=valid_art) == (
        "working",
        False,
    )
    assert perception_lab.classify_status_text("Working - not ready yet", "book-a", artifact=valid_art) == (
        "working",
        False,
    )
    assert perception_lab.classify_status_text("Export ready", "book-a", artifact=None) == ("unknown", False)
    assert perception_lab.classify_status_text("Export ready", "book-a", artifact=corrupt_art) == ("unknown", False)
    assert perception_lab.classify_status_text("Export ready", "book-a", artifact=valid_art) == ("ready", True)


def test_visual_fallback_never_promotes_pixels_to_ready() -> None:
    trace = perception_lab.build_observed_replay_trace(
        scenario="unknown",
        monitored_scope="book-a",
        deadline_ms=5000,
        observed_events=[
            {
                "kind": "event",
                "method": "uia_batched",
                "t_ms": 0,
                "scope": "book-a",
                "state": "working",
                "uia_confirmed": True,
            },
            # Even if a buggy caller tried to tag a visual-only pixel change as ready without UIA confirmation,
            # trace export downgrades it strictly to unknown.
            {
                "kind": "event",
                "method": "visual_fallback",
                "t_ms": 850,
                "scope": "book-a",
                "state": "ready",
                "uia_confirmed": False,
                "output_verified": False,
            },
        ],
    )
    assert trace.events[-1].state == "unknown"


def test_ground_truth_never_copied_into_observations() -> None:
    # With zero measured observations, every positive trial must be scored as missed (0 caught).
    gt = [
        {
            "trial_id": 1,
            "toolkit": "wpf",
            "split": "train",
            "category": "short_75",
            "scenario": "transient",
            "requested_ms": 75,
            "start_ms": 500,
            "end_ms": 575,
            "expected_state": "error",
            "expected_scope": "book-a",
            "artifact_mode": "none",
            "should_trigger": True,
            "detectable_uia": True,
            "detectable_visual": True,
        },
        {
            "trial_id": 2,
            "toolkit": "wpf",
            "split": "holdout",
            "category": "visual_only_fake_ready",
            "scenario": "unknown",
            "requested_ms": 150,
            "start_ms": 900,
            "end_ms": 1050,
            "expected_state": "unknown",
            "expected_scope": "book-a",
            "artifact_mode": "none",
            "should_trigger": True,
            "detectable_uia": False,
            "detectable_visual": True,
        },
    ]
    rows, summary = perception_lab.score_observations(gt, [], source="unit_test")
    assert len(rows) == 2
    assert summary["splits"]["all"]["methods"]["combined_uia_visual"]["caught"] == 0
    assert summary["splits"]["all"]["methods"]["combined_uia_visual"]["missed"] == 2

    # If an observer erroneously emitted "ready" on visual_only_fake_ready, scorer catches it as visual_only_as_ready_fp.
    bad_obs = [
        {
            "kind": "event",
            "toolkit": "wpf",
            "method": "visual_fallback",
            "t_ms": 940,
            "scope": "book-a",
            "state": "ready",
            "uia_confirmed": False,
        }
    ]
    _, bad_summary = perception_lab.score_observations(gt, bad_obs, source="unit_test")
    assert bad_summary["splits"]["all"]["methods"]["visual_fallback"]["visual_only_as_ready_fp"] == 1
    assert bad_summary["splits"]["all"]["methods"]["visual_fallback"]["false_positives"] == 1


# ------------------------------------------------------------------ End-to-end offline simulation


def test_offline_simulation_120_trials_and_295_traces(tmp_path: Path) -> None:
    summary = perception_lab.simulate_run(seed=20261220, total_trials=120, smoke=False, out_dir=tmp_path)

    assert summary["source"] == "offline_simulation"
    assert summary["total_trials"] == 120
    assert summary["train_trials"] == 90
    assert summary["holdout_trials"] == 30

    # Combined UIA batched + local visual fallback catches all positive transitions (including visual-only) with 0 FP.
    for split in ("all", "train", "holdout"):
        comb = summary["splits"][split]["methods"]["combined_uia_visual"]
        assert comb["caught"] == comb["positive_trials"]
        assert comb["missed"] == 0
        assert comb["false_positives"] == 0
        assert comb["latency_p50_ms"] is not None
        assert comb["latency_max_ms"] is not None

    # UIA alone misses visual-only trials, proving visual_fallback adds real coverage.
    uia_only = summary["splits"]["all"]["methods"]["uia_batched"]
    assert uia_only["missed"] > 0
    assert summary["splits"]["all"]["methods"]["visual_fallback"]["visual_only_as_ready_fp"] == 0

    # Poll misses some short 75ms/150ms trials compared to UIA event/batched.
    poll_stats = summary["splits"]["all"]["methods"]["poll"]
    assert poll_stats["missed"] > uia_only["missed"]

    # Check sanitized dataset.jsonl has 120 rows and no raw text/paths/pixels.
    dataset_lines = (tmp_path / "dataset.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(dataset_lines) == 120
    raw_dataset = "\n".join(dataset_lines)
    assert "Export ready" not in raw_dataset
    assert "Export failed" not in raw_dataset
    assert str(tmp_path) not in raw_dataset

    # Validate all 8 #295 observed traces on both toolkits.
    expected_decisions = {
        "ready": "notify",
        "transient": "report_error",
        "conflict": "ask",
        "held": "abstain",
        "stopped": "abstain",
        "switched": "abstain",
        "late": "abstain",
        "unknown": "abstain",
    }
    by_key = {(w["toolkit"], w["scenario"]): w for w in summary["workflow_outcomes"]}
    for tk in ("wpf", "winforms"):
        trace_dir = tmp_path / f"traces_{tk}"
        for sc, expected_dec in expected_decisions.items():
            trace_file = trace_dir / f"{sc}.json"
            assert trace_file.exists()
            parsed = replay_v1.load_trace(trace_file)
            assert parsed.scenario == sc
            assert parsed.scope == "book-a"
            assert by_key[(tk, sc)]["decision"] == expected_dec
            assert by_key[(tk, sc)]["evidence_ok"]
            if sc == "ready":
                assert by_key[(tk, sc)]["review_summary"] == {
                    "scope": "book-a",
                    "verified": True,
                    "rows": 42,
                    "total_usd": 1250,
                }


def test_cli_smoke_and_validate_traces(tmp_path: Path) -> None:
    rc = perception_lab.main(["simulate", "--smoke", "--seed", "7", "--out", str(tmp_path)])
    assert rc == 0
    late = replay_v1.load_trace(tmp_path / "traces_wpf/late.json")
    assert late.deadline_ms == 1500 and late.events[1].t_ms >= late.deadline_ms
    rc_val = perception_lab.main(["validate-traces", "--trace-dir", str(tmp_path / "traces_wpf")])
    assert rc_val == 0


# ------------------------------------------------------------------ C# 5 safety & Roslyn compile check


def test_csharp_sources_enforce_strict_scoping_and_no_forbidden_apis() -> None:
    fixture_src = (_DIR / "FixtureHost.cs").read_text(encoding="utf-8")
    observer_src = (_DIR / "ObserverProbe.cs").read_text(encoding="utf-8")

    # Strip single-line comments before scanning for forbidden API calls so explanatory comments don't trigger.
    def _strip_comments(src: str) -> str:
        return "\n".join(line.split("//", 1)[0] for line in src.splitlines())

    obs_code = _strip_comments(observer_src)
    fix_code = _strip_comments(fixture_src)

    forbidden_apis = [
        "SendInput",
        "keybd_event",
        "mouse_event",
        "InvokePattern",
        "CopyFromScreen",
        "GetDesktopWindow",
        "GetDC(",
        "GetWindowDC(",
        "BitBlt",
        "AutomationElement.RootElement",
        "TreeScope.Subtree",
        "HttpClient",
        "WebClient",
        "Socket(",
    ]
    for api in forbidden_apis:
        assert api not in obs_code, f"Forbidden API {api!r} found in ObserverProbe.cs"
        assert api not in fix_code, f"Forbidden API {api!r} found in FixtureHost.cs"

    # Required strict HWND/PID verification and local visual fallback scoping in ObserverProbe.cs.
    for required in (
        "IsWindow(",
        "GetWindowThreadProcessId(",
        "GetWindowText(",
        "AutomationElement.FromHandle(",
        "TreeScope.Element",
        "PrintWindow(",
        "PW_CLIENTONLY",
        "PW_RENDERFULLCONTENT",
    ):
        assert required in obs_code, f"Required scoping primitive {required!r} missing in ObserverProbe.cs"

    # C# 5 syntax check: reject string interpolation ($"...") and null-conditional (?.) in code.
    for name, code in (("FixtureHost.cs", fix_code), ("ObserverProbe.cs", obs_code)):
        assert not re.search(r'\$"', code), f"C# 6+ interpolated string found in {name}"
        assert "?." not in code, f"C# 6+ null-conditional operator found in {name}"


def _find_roslyn_csc_and_refs() -> tuple[str, Path, Path] | None:
    dotnet = shutil.which("dotnet")
    if not dotnet:
        return None
    sdk_root = Path("/usr/lib/dotnet/sdk")
    packs_root = Path("/usr/lib/dotnet/packs/Microsoft.NETCore.App.Ref")
    if not sdk_root.exists() or not packs_root.exists():
        return None
    cscs = sorted(sdk_root.glob("*/Roslyn/bincore/csc.dll"))
    ref_dirs = sorted(packs_root.glob("*/ref/net*"))
    if not cscs or not ref_dirs:
        return None
    return dotnet, cscs[-1], ref_dirs[-1]


def test_csharp_sources_compile_cleanly_as_csharp5_with_roslyn(tmp_path: Path) -> None:
    found = _find_roslyn_csc_and_refs()
    if found is None:
        pytest.skip("Local .NET SDK Roslyn compiler not present")
    dotnet, csc_dll, ref_dir = found

    base_refs = [f"-r:{dll}" for dll in sorted(ref_dir.glob("*.dll"))]
    stubs_cs = tmp_path / "Net48Stubs.cs"
    stubs_dll = tmp_path / "Net48Stubs.dll"
    stubs_cs.write_text(_NET48_STUBS_CS, encoding="utf-8")

    res_stubs = subprocess.run(
        [
            dotnet,
            str(csc_dll),
            "-nologo",
            "-langversion:5",
            "-t:library",
            *base_refs,
            f"-out:{stubs_dll}",
            str(stubs_cs),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_stubs.returncode == 0, f"Stub compilation failed:\n{res_stubs.stdout}\n{res_stubs.stderr}"

    for cs_name in ("FixtureHost.cs", "ObserverProbe.cs"):
        out_dll = tmp_path / (cs_name.replace(".cs", ".dll"))
        res = subprocess.run(
            [
                dotnet,
                str(csc_dll),
                "-nologo",
                "-langversion:5",
                "-warnaserror",
                "-t:library",
                *base_refs,
                f"-r:{stubs_dll}",
                f"-out:{out_dll}",
                str(_DIR / cs_name),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, f"Roslyn C# 5 compile check failed for {cs_name}:\n{res.stdout}\n{res.stderr}"


def test_smoke_requires_the_reason_for_abstention(tmp_path: Path) -> None:
    perception_lab.simulate_run(seed=7, total_trials=120, smoke=True, out_dir=tmp_path)
    raw = tmp_path / "workflow_raw"
    for case in ("held", "stopped", "switched", "late", "unknown"):
        log = raw / f"workflow_obs_wpf_{case}.jsonl"
        baseline = log.read_text().splitlines()[0]
        log.write_text(baseline + "\n")
    results = perception_lab.export_workflow_traces(raw, tmp_path / "traces", "wpf")
    abstained = [r for r in results if r["decision"] == "abstain"]
    assert len(abstained) == 5
    assert all(not r["evidence_ok"] for r in abstained)


def test_smoke_rejects_wrong_signal_and_late_hold(tmp_path: Path) -> None:
    perception_lab.simulate_run(seed=7, total_trials=120, smoke=True, out_dir=tmp_path)
    raw = tmp_path / "workflow_raw"
    for case, patch in (
        ("held", {"state": "stop"}),
        ("stopped", {"t_ms": 5000}),
        ("unknown", {"method": "uia_batched"}),
        ("late", {"state": "error"}),
        ("transient", {"toolkit": "winforms"}),
    ):
        log = raw / f"workflow_obs_wpf_{case}.jsonl"
        rows = perception_lab._read_jsonl(log)
        rows[1].update(patch)
        perception_lab._write_jsonl(log, rows)
    results = perception_lab.export_workflow_traces(raw, tmp_path / "traces", "wpf")
    assert {r["scenario"] for r in results if r["evidence_ok"]} == {"ready", "switched", "conflict"}


@pytest.mark.parametrize("patch", [{"review_summary": None}, {"uia_confirmed": False}, {"output_verified": "false"}])
def test_ready_cannot_borrow_verification_from_poll_or_later_event(tmp_path: Path, patch: dict) -> None:
    perception_lab.simulate_run(seed=7, total_trials=120, smoke=True, out_dir=tmp_path)
    raw = tmp_path / "workflow_raw"
    log = raw / "workflow_obs_wpf_ready.jsonl"
    baseline, ready = perception_lab._read_jsonl(log)
    perception_lab._write_jsonl(log, [baseline, dict(ready, method="poll"), ready | patch, dict(ready, t_ms=950)])
    results = perception_lab.export_workflow_traces(raw, tmp_path / "traces", "wpf")
    outcome = next(r for r in results if r["scenario"] == "ready")
    assert outcome["decision"] == "abstain"
    assert outcome["review_summary"] is None
    assert not outcome["evidence_ok"]
    assert replay_v1.load_trace(tmp_path / "traces/ready.json").events[1].state == "unknown"


def test_trial_score_rejects_unverified_ready_and_counts_late_false_positives() -> None:
    trial = next(
        t
        for t in perception_lab.generate_trial_schedule()["wpf"]
        if t["expected_state"] == "ready" and t["scope"] == "book-a"
    )
    trial.update(start_ms=100, end_ms=175)
    wrong = {
        "toolkit": "wpf",
        "method": "uia_batched",
        "scope": "book-a",
        "state": "ready",
        "t_ms": 110,
        "uia_confirmed": True,
        "output_verified": False,
    }
    late = dict(wrong, t_ms=175, method="visual_fallback")
    _, summary = perception_lab.score_observations([trial], [wrong, late], source="unit_test")
    methods = summary["splits"]["all"]["methods"]
    assert methods["combined_uia_visual"]["caught"] == 0
    assert methods["combined_uia_visual"]["missed"] == 1
    assert methods["combined_uia_visual"]["false_positives"] == 2
    assert methods["combined_uia_visual"]["false_positives_outside_interval"] == 1
    assert methods["uia_batched"]["false_positives_in_negative"] == 0
    assert methods["uia_batched"]["false_positives"] == 1
    assert methods["visual_fallback"]["false_positives"] == 1
