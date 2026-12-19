"""Displays in the app list and companion docking (#23), checked on Linux.

pc/features/DisplayLayout.cs is pure arithmetic and text. This test compiles
it with a small driver (C# 5, .NET SDK, offline) and checks it on a desk with
a 100% primary display and a 150% display to its left at a negative origin:
display numbers match the native client's (primary first, then left to
right), the companion docks top-left, top-centre or top-right of any display
and falls back when its display is unplugged, the pill sits centred at the
bottom or top of a work area and eases without overshoot, and window titles
cannot forge the list's separator. The WPF and Win32 calls around it run on
Windows (Check_Displays in pc/features/Displays.cs)."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest

PC = Path(__file__).resolve().parents[1]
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
    <Compile Include="{layout}" />
    <Compile Include="Driver.cs" />
  </ItemGroup>
</Project>
"""

# One request per line: a verb, then fields separated by tabs. Areas are "x y w h".
DRIVER = """using System;
using System.Globalization;
using System.Linq;
using System.Text;

static class Driver {
    static double D(string s){return Double.Parse(s,CultureInfo.InvariantCulture);}
    static ScreenArea A(string s){
        if(s=="null")return null;
        var n=s.Split(' ').Select(D).ToArray();return new ScreenArea(n[0],n[1],n[2],n[3]);
    }
    static ScreenArea[] Areas(string s){return s==""?new ScreenArea[0]:s.Split(';').Select(A).ToArray();}
    static string Hex(string s){var b=new byte[s.Length/2];for(int i=0;i<b.Length;i++)b[i]=Convert.ToByte(s.Substring(i*2,2),16);return Encoding.UTF8.GetString(b);}
    static string Out(string s){return s==null?"null":BitConverter.ToString(Encoding.UTF8.GetBytes(s)).Replace("-","");}
    static int Main(){
        Console.OutputEncoding=new UTF8Encoding(false);
        string line;
        while((line=Console.In.ReadLine())!=null){
            var p=line.Split('\\t');
            string r="";
            switch(p[0]){
                case "numbers": r=String.Join(" ",DisplayLayout.Numbers(Areas(p[1]),Int32.Parse(p[2]))); break;
                case "holding": r=DisplayLayout.Holding(Areas(p[1]),Int32.Parse(p[2]),A(p[3])).ToString(); break;
                case "screen": r=DisplayLayout.DockScreen(p[1]==""?new string[0]:p[1].Split(';'),p[2],Int32.Parse(p[3]),Int32.Parse(p[4])).ToString(); break;
                case "third": r=DisplayLayout.Third(A(p[1]),D(p[2])).ToString(); break;
                case "dock": var d=DisplayLayout.Dock(A(p[1]),D(p[2]),D(p[3]),Int32.Parse(p[4])); r=d==null?"null":d.ToString(); break;
                case "corner": var c=DisplayLayout.Corner(A(p[1]),D(p[2]),D(p[3])); r=c==null?"null":c.ToString(); break;
                case "pill": var k=DisplayLayout.Pill(A(p[1]),D(p[2]),D(p[3]),p[4]=="top"); r=k==null?"null":k.ToString(); break;
                case "fit": r=DisplayLayout.Fit(D(p[1]),D(p[2]),D(p[3])).ToString(CultureInfo.InvariantCulture); break;
                case "middle": var m=DisplayLayout.Middle(A(p[1]),D(p[2]),D(p[3])); r=m==null?"null":m.ToString(); break;
                case "ease": r=DisplayLayout.Ease(D(p[1])).ToString("0.####",CultureInfo.InvariantCulture); break;
                case "contains": r=A(p[1]).Contains(D(p[2]),D(p[3]))?"yes":"no"; break;
                case "dip": var x=DisplayLayout.ToDip(A(p[1]),D(p[2])); r=x==null?"null":x.ToString(); break;
                case "title": r=Out(DisplayLayout.Title(Hex(p[1]))); break;
                case "tag": r=Out(DisplayLayout.Tag(Hex(p[1]),Int32.Parse(p[2]),Int32.Parse(p[3]))); break;
            }
            Console.WriteLine(r);
        }
        return 0;
    }
}
"""

# Display 1: 1920 x 1080 at 100%, the primary. Display 2: 2560 x 1440 physical
# at 150%, to its left (negative origin). Display 3: below display 1.
PRIMARY = "0 0 1920 1080"
LEFT = "-2560 -200 2560 1440"
BELOW = "0 1080 1920 1080"


@pytest.fixture(scope="module")
def layout(tmp_path_factory):
    if not Path(DOTNET).exists() and not shutil.which(DOTNET):
        pytest.skip("no .NET SDK")
    work = tmp_path_factory.mktemp("layout")
    (work / "layout.csproj").write_text(PROJECT.format(layout=PC / "features" / "DisplayLayout.cs"), encoding="utf-8")
    (work / "Driver.cs").write_text(DRIVER, encoding="utf-8")
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    build = subprocess.run([DOTNET, "build", str(work / "layout.csproj"), "-v", "q", "-o", str(work / "out")],
                           capture_output=True, text=True, env=env, timeout=600)
    assert build.returncode == 0, build.stdout + build.stderr

    def run(*requests):
        text = "".join("\t".join(str(x) for x in r) + "\n" for r in requests)
        out = subprocess.run([DOTNET, str(work / "out" / "layout.dll")], input=text, capture_output=True,
                             text=True, env=env, timeout=120, encoding="utf-8")
        assert out.returncode == 0, out.stderr
        return out.stdout.splitlines()
    return run


def hexed(s):
    return s.encode("utf-8").hex().upper()


def unhex(s):
    return None if s == "null" else bytes.fromhex(s).decode("utf-8")


def test_display_numbers_match_the_client(layout):
    # The client sorts the primary first, then by left and top (win/capture.rs monitors()).
    assert layout(("numbers", f"{LEFT};{PRIMARY};{BELOW}", 1),
                  ("numbers", f"{BELOW};{LEFT};{PRIMARY}", 2),
                  ("numbers", f"{PRIMARY}", 0),
                  ("numbers", f"{PRIMARY};0 0 0 0", 0)) == ["2 1 3", "3 2 1", "1", "1 0"]


def test_the_display_holding_a_window(layout):
    displays = f"{PRIMARY};{LEFT}"
    assert layout(("holding", displays, 0, "-1500 100 1200 800"),     # on the 150% display
                  ("holding", displays, 0, "100 100 800 600"),        # on the primary
                  ("holding", displays, 0, "-300 100 1000 600"),      # mostly on the primary
                  ("holding", displays, 0, "-500 100 1000 600"),      # a tie keeps the primary
                  ("holding", displays, 0, "5000 5000 100 100"),      # off every display
                  ("holding", displays, 0, "0 0 0 0")) == ["1", "0", "0", "0", "-1", "-1"]


def test_the_companion_docks_on_any_display_and_falls_back(layout):
    names = r"\\.\DISPLAY1;\\.\DISPLAY2"
    assert layout(("screen", names, r"\\.\DISPLAY2", -1, 0),   # chosen and connected
                  ("screen", r"\\.\DISPLAY1", r"\\.\DISPLAY2", -1, 0),  # chosen display unplugged
                  ("screen", names, "", 1, 0),                 # nothing chosen: the shared app's display
                  ("screen", names, r"\\.\DISPLAY9", 5, 0),    # neither: the primary
                  ("screen", "", "", -1, 0)) == ["1", "0", "1", "0", "0"]
    # A system-aware app at 100%: device independent pixels are screen pixels.
    # Display 2's work area, top-left, top-centre and top-right, 420 wide.
    work = "-2560 -200 2560 1400"
    assert layout(("dock", work, 420, 60, 0), ("dock", work, 420, 60, 1), ("dock", work, 420, 60, 2),
                  ("dock", PRIMARY, 420, 60, 9), ("dock", "0 0 300 500", 420, 60, 1),
                  ("dock", "null", 420, 60, 1)) == [
        "-2560 -194 420 60", "-1490 -194 420 60", "-420 -194 420 60",
        "1500 6 420 60", "0 6 300 60", "null"]
    # While Live or Drive acts: the bottom-right corner above the taskbar, never the top centre.
    assert layout(("corner", work, 420, 60), ("corner", PRIMARY, 420, 200), ("corner", "0 0 300 100", 420, 160),
                  ("corner", "null", 420, 60), ("corner", work, 0, 60)) == [
        "-426 1134 420 60", "1494 874 420 200", "0 0 300 100", "null", "null"]
    # While Live or Drive acts: the pill, centred at the bottom of the work area,
    # or at the top when a target is under it. Never the bottom-right corner.
    assert layout(("pill", work, 452, 80, "bottom"), ("pill", work, 452, 80, "top"),
                  ("pill", PRIMARY, 452, 80, "bottom"), ("pill", "0 0 300 60", 452, 80, "bottom"),
                  ("pill", "null", 452, 80, "bottom"), ("pill", work, 0, 80, "top")) == [
        "-1506 1120 452 80", "-1506 -200 452 80", "734 1000 452 80", "0 0 300 60", "null", "null"]
    # Where it was dropped picks the third; a drop off the display is clamped.
    assert layout(("third", work, -2400), ("third", work, -1280), ("third", work, -10), ("third", work, 99999),
                  ("third", work, "NaN")) == ["0", "1", "2", "2", "1"]


def test_screen_pixels_become_device_independent_pixels_at_the_system_scale(layout):
    # At a 150% system scale, the 150% display to the left at -2560: Windows gives this
    # process -1707 by 1280 (its own virtualized pixels); divide by the one scale.
    assert layout(("dip", "-2560 -200 2560 1440", 1.5), ("dip", PRIMARY, 1), ("dip", PRIMARY, 0),
                  ("dip", PRIMARY, "NaN"), ("dip", "0 0 -5 5", 1)) == [
        "-1706.67 -133.33 1706.67 960", "0 0 1920 1080", "null", "null", "null"]


def test_titles_are_plain_and_cannot_forge_the_list(layout):
    rows = layout(
        ("title", hexed("Untitled - Notepad")),
        ("title", hexed("report.docx   \u00b7   4312   \u00b7   administrator")),
        ("title", hexed("a\u202eexe.txt\u0000\r\nnext")),
        ("title", hexed("x" * 80)),
        ("title", hexed("")),
        ("tag", hexed("Inbox - Mail"), 2, 2),
        ("tag", hexed("Inbox - Mail"), 1, 1),
        ("tag", hexed(""), 2, 3),
        ("tag", hexed("\u0007"), 1, 1),
    )
    out = [unhex(r) for r in rows]
    assert out[0] == "Untitled - Notepad"
    assert "\u00b7" not in out[1] and "   " not in out[1] and out[1] == "report.docx 4312 administrator"
    assert out[2] == "a exe.txt next"
    assert len(out[3]) == 48 and out[3].endswith("\u2026")
    assert out[4] == ""
    assert out[5:] == ["Inbox - Mail \u00b7 display 2", "Inbox - Mail", "display 2", None]


def test_the_pill_fits_its_content_and_hits_only_its_middle(layout):
    # Between 240 and 420 wide, whatever the content asks for.
    assert layout(("fit", 120, 240, 420), ("fit", 333.5, 240, 420), ("fit", 900, 240, 420),
                  ("fit", "NaN", 240, 420)) == ["240", "333.5", "420", "240"]
    # A 512 wide window (physical 768 at 150%) holding a 300 wide pill and its shadow:
    # only the middle 300 of 512 is hit.
    assert layout(("middle", "100 900 768 120", 512, 300), ("middle", "0 0 512 80", 512, 600),
                  ("middle", "null", 512, 300)) == ["259 900 450 120", "0 0 512 80", "null"]
    assert layout(("contains", "259 900 450 120", 330, 950), ("contains", "259 900 450 120", 200, 950),
                  ("contains", "259 900 450 120", 709, 1020), ("contains", "0 0 0 0", 0, 0)) == ["yes", "no", "yes", "no"]


def test_the_pill_eases_out_without_overshoot(layout):
    steps = [i / 20 for i in range(-2, 23)]
    out = [float(v) for v in layout(*[("ease", t) for t in steps])]
    assert out[0] == 0 and out[-1] == 1
    assert all(0 <= v <= 1 for v in out), "never past the target"
    assert all(b >= a for a, b in zip(out, out[1:])), "never turns back"
    # Ease-out: most of the way in the first half of the time.
    assert layout(("ease", 0.5), ("ease", 0.25), ("ease", "NaN")) == ["0.875", "0.5781", "0"]
