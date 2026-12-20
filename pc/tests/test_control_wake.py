"""Watch for a button: the scoped wake and the scan gate, checked on Linux.

pc/features/ControlWake.cs is compiled alone with a driver. The WinEvent hook is
replaced by a fake that records each call and hands back its callback, and the
owner dispatcher by a queue the driver drains by hand, so every ordering is
deterministic. The real hook, UI Automation and the dialog run on Windows
(Check_ControlWatch in the --check self-test)."""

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
    <Compile Include="{wake}" />
    <Compile Include="Driver.cs" />
  </ItemGroup>
</Project>
"""

# Each scenario prints one line per fact. Hook calls print as
# "hook min max pid flags", unhooks as "unhook n", wakes as "wake".
DRIVER = """using System;
using System.Collections.Generic;
using System.Threading;

sealed class Queue : SynchronizationContext {
    public readonly List<Tuple<SendOrPostCallback,object>> Items=new List<Tuple<SendOrPostCallback,object>>();
    public override void Post(SendOrPostCallback d,object state){Items.Add(Tuple.Create(d,state));}
    public int Drain(){
        int n=0;
        while(Items.Count>0){var i=Items[0];Items.RemoveAt(0);i.Item1(i.Item2);n++;}
        return n;
    }
}

static class Driver {
    static List<ControlWake.WinEventProc> procs=new List<ControlWake.WinEventProc>();
    static int failAt=-1,made;
    static IntPtr Hook(uint min,uint max,ControlWake.WinEventProc p,uint pid,uint flags){
        made++;
        Console.WriteLine("hook "+min.ToString("X")+" "+max.ToString("X")+" "+pid+" "+flags);
        if(made==failAt)return IntPtr.Zero;
        procs.Add(p);
        return new IntPtr(made);
    }
    static bool Unhook(IntPtr h){Console.WriteLine("unhook "+h.ToInt32());return true;}
    static void Fire(int item){foreach(var p in procs)p(IntPtr.Zero,0x800C,new IntPtr(7),item,0,0,0);}
    static ControlWake Make(int pid,Queue q){
        procs.Clear();made=0;
        return ControlWake.Start(pid,delegate{Console.WriteLine("wake");},q,Hook,Unhook);
    }

    static int Main(string[] args){
        var q=new Queue();
        switch(args[0]){
        case "refuse":
            Console.WriteLine(Make(0,q)==null);
            Console.WriteLine(Make(-4,q)==null);
            Console.WriteLine(ControlWake.Start(1234,delegate{},null,Hook,Unhook)==null);
            Console.WriteLine(ControlWake.Start(1234,null,q,Hook,Unhook)==null);
            break;
        case "native":
            // No user32 here: the watch keeps its timer alone.
            SynchronizationContext.SetSynchronizationContext(q);
            Console.WriteLine(ControlWake.Start(1234,delegate{})==null);
            break;
        case "scope":
            Console.WriteLine(Make(4312,q)!=null);
            break;
        case "storm": {
            var w=Make(4312,q);
            for(int i=0;i<100;i++)Fire(0);
            Console.WriteLine("posted "+q.Items.Count);
            Console.WriteLine("ran "+q.Drain());
            Fire(-8);Fire(-9);
            Console.WriteLine("caret "+q.Items.Count);
            Fire(0);
            q.Drain();
            w.Dispose();
            break;
        }
        case "dispose": {
            var w=Make(4312,q);
            Fire(0);
            w.Dispose();
            w.Dispose();
            Fire(0);
            Console.WriteLine("ran "+q.Drain());
            break;
        }
        case "fail":
            failAt=2;
            Console.WriteLine(Make(4312,q)==null);
            failAt=-1;
            break;
        case "elsewhere": {
            var w=Make(4312,q);
            var t=new Thread(()=>w.Dispose());
            t.Start();t.Join();
            Console.WriteLine("before");
            Fire(0);
            q.Drain();
            break;
        }
        case "gate": {
            // Each line: "t action" -> printed result.
            var g=new ControlWakeGate(1500,250);
            string line;
            while((line=Console.In.ReadLine())!=null){
                var p=line.Split(' ');
                long t=Int64.Parse(p[0]);
                string r=p[1];
                if(p[1]=="take")r=g.Take(t)?"scan":"no";
                else if(p[1]=="wake")g.Wake();
                else if(p[1]=="done")g.Done(t);
                Console.WriteLine(p[0]+" "+r+(g.Pending?" pending":""));
            }
            break;
        }
        }
        return 0;
    }
}
"""


@pytest.fixture(scope="module")
def wake(tmp_path_factory):
    if not Path(DOTNET).exists() and not shutil.which(DOTNET):
        pytest.skip("no .NET SDK")
    work = tmp_path_factory.mktemp("wake")
    (work / "wake.csproj").write_text(PROJECT.format(wake=PC / "features" / "ControlWake.cs"), encoding="utf-8")
    (work / "Driver.cs").write_text(DRIVER, encoding="utf-8")
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    build = subprocess.run(
        [DOTNET, "build", str(work / "wake.csproj"), "-v", "q", "-o", str(work / "out")],
        capture_output=True,
        text=True,
        env=env,
        timeout=600,
    )
    assert build.returncode == 0, build.stdout + build.stderr

    def run(scenario, text=""):
        out = subprocess.run(
            [DOTNET, str(work / "out" / "wake.dll"), scenario],
            input=text,
            capture_output=True,
            text=True,
            env=env,
            timeout=120,
        )
        assert out.returncode == 0, out.stderr
        return out.stdout.splitlines()

    return run


RANGES = ["hook 8000 8003 4312 2", "hook 800A 800A 4312 2", "hook 800C 800C 4312 2"]


def test_never_global_and_never_without_an_owner(wake):
    # pid 0 would hook every process; no hook call is even made.
    assert wake("refuse") == ["True"] * 4


def test_without_user32_the_timer_works_alone(wake):
    assert wake("native") == ["True"]


def test_one_process_out_of_context_skipping_our_own(wake):
    assert wake("scope") == RANGES + ["True"]


def test_a_storm_posts_one_wake_and_caret_and_cursor_are_ignored(wake):
    assert wake("storm") == RANGES + [
        "posted 1",
        "wake",
        "ran 1",
        "caret 0",
        "wake",
        "unhook 1",
        "unhook 2",
        "unhook 3",
    ]


def test_dispose_unhooks_once_and_drops_a_queued_wake(wake):
    # The wake posted before Dispose is drained after it and does nothing.
    assert wake("dispose") == RANGES + ["unhook 1", "unhook 2", "unhook 3", "ran 1"]


def test_a_failed_hook_undoes_the_ones_made(wake):
    assert wake("fail") == ["hook 8000 8003 4312 2", "hook 800A 800A 4312 2", "unhook 1", "True"]


def test_dispose_off_the_owner_stops_wakes_and_unhooks_on_the_owner(wake):
    # Nothing unhooks on the other thread; the owner's queue does it, and no wake runs.
    assert wake("elsewhere") == RANGES + ["before", "unhook 1", "unhook 2", "unhook 3"]


def gate(wake, *steps):
    return wake("gate", "".join(f"{t} {a}\n" for t, a in steps))


def test_the_timer_alone_scans_every_one_and_a_half_seconds(wake):
    assert gate(
        wake,
        (500, "take"),
        (700, "done"),
        (1000, "take"),
        (1500, "take"),
        (2000, "take"),
        (2100, "done"),
        (3500, "take"),
    ) == ["500 scan", "700 done", "1000 no", "1500 no", "2000 scan", "2100 done", "3500 scan"]


def test_a_wake_scans_at_once_when_idle(wake):
    assert gate(wake, (0, "take"), (100, "done"), (600, "wake"), (600, "take")) == [
        "0 scan",
        "100 done",
        "600 wake pending",
        "600 scan",
    ]


def test_wakes_during_a_scan_are_kept_and_served_once_with_no_second_scan(wake):
    assert gate(
        wake,
        (0, "take"),
        (10, "wake"),
        (20, "wake"),
        (30, "take"),
        (40, "take"),
        (900, "done"),
        (1150, "take"),
        (1160, "take"),
    ) == [
        "0 scan",
        "10 wake pending",
        "20 wake pending",
        "30 no pending",
        "40 no pending",
        "900 done pending",
        "1150 scan",
        "1160 no",
    ]


def test_a_wake_right_after_a_scan_waits_for_the_gap_and_is_not_lost(wake):
    assert gate(wake, (0, "take"), (100, "done"), (200, "wake"), (200, "take"), (349, "take"), (350, "take")) == [
        "0 scan",
        "100 done",
        "200 wake pending",
        "200 no pending",
        "349 no pending",
        "350 scan",
    ]
