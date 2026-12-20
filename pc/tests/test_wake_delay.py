"""Watch for a button: wake delay calculation and deadline scheduling, checked offline on .NET 8.

pc/features/ControlWake.cs is compiled alone under C# 5 against net8.0 with a
deterministic driver covering ControlWakeGate.DelayMs, wakes in flight, a
regular deadline earlier than the cooldown gap, cancellation and time overflow."""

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

DRIVER = """using System;
using System.Collections.Generic;
using System.Threading;

sealed class OwnerQueue : SynchronizationContext {
    public readonly List<Tuple<SendOrPostCallback,object>> Items=new List<Tuple<SendOrPostCallback,object>>();
    public override void Post(SendOrPostCallback d,object state){Items.Add(Tuple.Create(d,state));}
    public int Drain(){
        int n=0;
        while(Items.Count>0){var i=Items[0];Items.RemoveAt(0);i.Item1(i.Item2);n++;}
        return n;
    }
}

sealed class FakeOneShot {
    public bool Armed;
    public long DueAt;
    public void Arm(long now,int delayMs){Armed=true;DueAt=now+delayMs;}
    public void Stop(){Armed=false;}
}

static class Driver {
    static void Check(bool ok,string detail){
        if(!ok)throw new Exception("failed: "+detail);
    }
    static void CheckEq(long got,long want,string detail){
        if(got!=want)throw new Exception("failed "+detail+": got "+got+", want "+want);
    }

    static void RunIdleAndImmediate(){
        var g=new ControlWakeGate(1500,250);
        CheckEq(g.DelayMs(0),-1,"fresh at 0");
        CheckEq(g.DelayMs(1500),-1,"fresh at 1500");

        g.Wake();
        CheckEq(g.DelayMs(0),0,"fresh wake at 0");
        CheckEq(g.DelayMs(500),0,"fresh wake at 500");
        Check(g.Take(0),"first take");
        CheckEq(g.DelayMs(0),-1,"while scanning");

        g.Done(100);
        // No pending wake: even at or past the regular deadline, DelayMs is -1.
        CheckEq(g.DelayMs(100),-1,"idle after done");
        CheckEq(g.DelayMs(350),-1,"idle at earliest");
        CheckEq(g.DelayMs(1500),-1,"idle at regular deadline");
        CheckEq(g.DelayMs(5000),-1,"idle past regular deadline");

        g.Wake();
        CheckEq(g.DelayMs(400),0,"wake after gap");
        Check(g.Take(400),"take after gap");
        CheckEq(g.DelayMs(400),-1,"scanning after wake");
    }

    static void RunCooldownAndSchedule(){
        var g=new ControlWakeGate(1500,250);
        Check(g.Take(0),"start scan 1");
        g.Done(100); // next=1500, earliest=350

        g.Wake();
        CheckEq(g.DelayMs(120),230,"delay at 120");
        Check(!g.Take(120),"take refused at 120");
        // Additional wakes during cooldown do not extend the deadline.
        g.Wake();
        g.Wake();
        CheckEq(g.DelayMs(200),150,"delay at 200");
        CheckEq(g.DelayMs(349),1,"delay at 349");
        Check(!g.Take(349),"take refused at 349");
        CheckEq(g.DelayMs(350),0,"delay at 350");
        Check(g.Take(350),"take accepted at 350");
        Check(!g.Pending,"pending cleared by take");
        CheckEq(g.DelayMs(350),-1,"scanning clears delay");

        // Regular spacing (every=1500) is preserved from the wake scan at 350 -> next=1850.
        g.Done(400);
        CheckEq(g.DelayMs(1850),-1,"no wake at 1850");
        Check(!g.Take(1849),"regular refused at 1849");
        Check(g.Take(1850),"regular accepted at 1850");
    }

    static void RunWakesInFlight(){
        var g=new ControlWakeGate(1500,250);
        Check(g.Take(0),"start scan");
        g.Wake();
        g.Wake();
        Check(g.Pending,"wake kept while scanning");
        CheckEq(g.DelayMs(10),-1,"in flight at 10");
        CheckEq(g.DelayMs(1500),-1,"in flight at next");
        CheckEq(g.DelayMs(5000),-1,"in flight past next");
        Check(!g.Take(1500),"take refused while scanning");

        // Scan ends at 100 -> cooldown ends at 350.
        g.Done(100);
        Check(g.Pending,"pending survives done");
        CheckEq(g.DelayMs(100),250,"delay right after done");

        // Simulate caller with one-shot timer including an early tick at 345.
        var timer=new FakeOneShot();
        timer.Arm(100,g.DelayMs(100));
        CheckEq(timer.DueAt,350,"armed for 350");
        // Early wake tick at 345: Take refuses, DelayMs re-arms for the remaining 5 ms.
        timer.Stop();
        Check(!g.Take(345),"early tick refused");
        int rem=g.DelayMs(345);
        CheckEq(rem,5,"re-arm remaining");
        timer.Arm(345,rem);
        CheckEq(timer.DueAt,350,"re-armed for 350");

        // At 350, exactly one scan runs and pending clears.
        timer.Stop();
        Check(g.Take(350),"scan at 350");
        Check(!g.Pending,"pending cleared");
        g.Done(390);
        CheckEq(g.DelayMs(390),-1,"no second scan scheduled");
    }

    static void RunRegularEarlierThanCooldown(){
        // Slow scan finishes at 1400: next=1500 is 100 ms away, earliest=1650 is 250 ms away.
        var g=new ControlWakeGate(1500,250);
        Check(g.Take(0),"start slow scan");
        g.Wake();
        g.Done(1400);
        CheckEq(g.DelayMs(1400),100,"next beats cooldown");
        CheckEq(g.DelayMs(1499),1,"one ms before next");
        Check(!g.Take(1499),"refused at 1499");
        CheckEq(g.DelayMs(1500),0,"eligible at next");
        Check(g.Take(1500),"accepted at next");

        // Slow scan finishes exactly at next (next=3000, earliest=3250).
        g.Wake();
        g.Done(3000);
        CheckEq(g.DelayMs(3000),0,"eligible when done equals next");
        Check(g.Take(3000),"accepted at 3000");

        // Very slow scan finishes past next (next=4500, earliest=4950).
        g.Wake();
        g.Done(4700);
        CheckEq(g.DelayMs(4700),0,"eligible when done past next");
        Check(g.Take(4700),"accepted at 4700");

        // Config where gap > every: next=200 < earliest=550.
        var h=new ControlWakeGate(200,500);
        Check(h.Take(0),"start h");
        h.Done(50);
        h.Wake();
        CheckEq(h.DelayMs(50),150,"every beats larger gap");
        Check(!h.Take(199),"h refused at 199");
        CheckEq(h.DelayMs(200),0,"h eligible at 200");
        Check(h.Take(200),"h accepted at 200");
    }

    static void RunCancellation(){
        // Subcase A: ControlWake disposed while a wake is queued in owner SynchronizationContext.
        var q=new OwnerQueue();
        var procs=new List<ControlWake.WinEventProc>();
        int nextHandle=1;
        var g=new ControlWakeGate(1500,250);
        var timer=new FakeOneShot();
        bool cancelled=false;
        int scans=0;
        long now=0;

        Action arm=delegate{
            timer.Stop();
            if(cancelled)return;
            int d=g.DelayMs(now);
            if(d>0)timer.Arm(now,d);
        };
        Action tryScan=delegate{
            if(cancelled)return;
            if(!g.Take(now)){arm();return;}
            timer.Stop();
            scans++;
        };

        var wake=ControlWake.Start(4312,delegate{g.Wake();tryScan();},q,
            delegate(uint min,uint max,ControlWake.WinEventProc p,uint pid,uint flags){
                procs.Add(p);return new IntPtr(nextHandle++);
            },
            delegate(IntPtr h){return true;});
        Check(wake!=null,"wake started");

        // Initial scan at 0, done at 100.
        now=0;tryScan();
        CheckEq(scans,1,"initial scan");
        now=100;g.Done(now);

        // WinEvent fires at 150, then watch is cancelled before owner drains the queue.
        now=150;
        procs[0](IntPtr.Zero,0x800C,new IntPtr(1),0,0,0,0);
        CheckEq(q.Items.Count,1,"one wake queued");
        cancelled=true;
        timer.Stop();
        wake.Dispose();
        q.Drain();
        Check(!g.Pending,"disposed wake did not mark pending");
        CheckEq(g.DelayMs(150),-1,"no delay after cancel");
        Check(!timer.Armed,"timer not armed");
        CheckEq(scans,1,"no scan after queued wake dropped");

        // Subcase B: timer armed during cooldown, then cancelled before deadline.
        cancelled=false;
        now=160;
        g.Wake();
        tryScan();
        Check(timer.Armed,"timer armed for cooldown");
        CheckEq(timer.DueAt,350,"due at 350");
        cancelled=true;
        timer.Stop();
        now=350;
        if(timer.Armed && now>=timer.DueAt){timer.Stop();tryScan();}
        CheckEq(scans,1,"stopped timer did not scan at 350");

        // Subcase C: wake arrives while scan is in flight, watch cancels before Done.
        var g2=new ControlWakeGate(1500,250);
        var t2=new FakeOneShot();
        bool c2=false;
        Check(g2.Take(0),"scan 2 started");
        g2.Wake();
        c2=true;
        t2.Stop();
        g2.Done(100);
        if(!c2){int d=g2.DelayMs(100);if(d>0)t2.Arm(100,d);}
        Check(!t2.Armed,"cancelled in-flight scan does not re-arm");
    }

    static void RunTimeOverflow(){
        // Take and Done near Int64.MaxValue saturate instead of wrapping negative.
        var g=new ControlWakeGate(1500,250);
        long t0=Int64.MaxValue-100;
        Check(g.Take(t0),"take near max");
        g.Done(Int64.MaxValue-50);
        g.Wake();
        CheckEq(g.DelayMs(Int64.MaxValue-50),50,"remaining to saturated max");
        Check(!g.Take(Int64.MaxValue-50),"refused before max");
        CheckEq(g.DelayMs(Int64.MaxValue-1),1,"one ms before max");
        Check(!g.Take(Int64.MaxValue-1),"refused at max-1");
        CheckEq(g.DelayMs(Int64.MaxValue),0,"eligible at max");
        Check(g.Take(Int64.MaxValue),"accepted at max");

        // next saturates to Int64.MaxValue while earliest stays finite below it.
        var g2=new ControlWakeGate(5000,250);
        Check(g2.Take(Int64.MaxValue-1000),"take g2");
        g2.Done(Int64.MaxValue-500); // earliest = MaxValue - 250
        g2.Wake();
        CheckEq(g2.DelayMs(Int64.MaxValue-500),250,"finite earliest beats saturated next");
        Check(!g2.Take(Int64.MaxValue-251),"g2 refused at max-251");
        CheckEq(g2.DelayMs(Int64.MaxValue-250),0,"g2 eligible at max-250");
        Check(g2.Take(Int64.MaxValue-250),"g2 accepted at max-250");

        // Remaining delay exceeding Int32.MaxValue clamps to Int32.MaxValue (never negative).
        long bigEvery=(long)Int32.MaxValue+5000L;
        long bigGap=(long)Int32.MaxValue+1000L;
        var g3=new ControlWakeGate(bigEvery,bigGap);
        Check(g3.Take(0),"take g3");
        g3.Done(0);
        g3.Wake();
        CheckEq(g3.DelayMs(0),Int32.MaxValue,"clamped at 0");
        CheckEq(g3.DelayMs(1000),Int32.MaxValue,"exact int max at 1000");
        CheckEq(g3.DelayMs(1001),Int32.MaxValue-1,"below int max at 1001");
        CheckEq(g3.DelayMs(bigGap-1),1,"1 ms left on big gap");
        Check(!g3.Take(bigGap-1),"g3 refused before bigGap");
        CheckEq(g3.DelayMs(bigGap),0,"g3 eligible at bigGap");
        Check(g3.Take(bigGap),"g3 accepted at bigGap");

        // Signed 64-bit subtraction overflow (deadline=Int64.MaxValue, now=Int64.MinValue / negative).
        var g4=new ControlWakeGate(Int64.MaxValue,Int64.MaxValue);
        Check(g4.Take(100),"take g4");
        g4.Done(100);
        g4.Wake();
        CheckEq(g4.DelayMs(Int64.MinValue),Int32.MaxValue,"min to max clamps cleanly");
        CheckEq(g4.DelayMs(-100),Int32.MaxValue,"negative to max clamps cleanly");

        // Negative now before initial 0 deadline.
        var g5=new ControlWakeGate(1500,250);
        g5.Wake();
        CheckEq(g5.DelayMs(-50),50,"negative now before 0");
        Check(!g5.Take(-50),"refused at -50");
        CheckEq(g5.DelayMs(0),0,"eligible at 0");
        Check(g5.Take(0),"accepted at 0");
    }

    static void RunZeroBounds(){
        var g1=new ControlWakeGate(1500,0);
        Check(g1.Take(0),"take zero gap");
        g1.Done(100);
        g1.Wake();
        CheckEq(g1.DelayMs(100),0,"zero gap immediately eligible");
        Check(g1.Take(100),"take immediately with zero gap");

        var g2=new ControlWakeGate(0,250);
        Check(g2.Take(0),"take zero every");
        g2.Done(100);
        g2.Wake();
        CheckEq(g2.DelayMs(100),0,"zero every immediately eligible");
        Check(g2.Take(100),"take immediately with zero every");
    }

    static int Main(string[] args){
        switch(args[0]){
        case "idle": RunIdleAndImmediate(); break;
        case "cooldown": RunCooldownAndSchedule(); break;
        case "inflight": RunWakesInFlight(); break;
        case "regular_earlier": RunRegularEarlierThanCooldown(); break;
        case "cancel": RunCancellation(); break;
        case "overflow": RunTimeOverflow(); break;
        case "zero": RunZeroBounds(); break;
        default: throw new Exception("unknown case: "+args[0]);
        }
        Console.WriteLine("OK "+args[0]);
        return 0;
    }
}
"""


@pytest.fixture(scope="module")
def wake_delay(tmp_path_factory):
    if not Path(DOTNET).exists() and not shutil.which(DOTNET):
        pytest.skip("no .NET SDK")
    work = tmp_path_factory.mktemp("wake_delay")
    (work / "wake_delay.csproj").write_text(
        PROJECT.format(wake=PC / "features" / "ControlWake.cs"),
        encoding="utf-8",
    )
    (work / "Driver.cs").write_text(DRIVER, encoding="utf-8")
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    build = subprocess.run(
        [DOTNET, "build", str(work / "wake_delay.csproj"), "-v", "q", "-o", str(work / "out")],
        capture_output=True,
        text=True,
        env=env,
        timeout=600,
    )
    assert build.returncode == 0, build.stdout + build.stderr

    def run(case):
        out = subprocess.run(
            [DOTNET, str(work / "out" / "wake_delay.dll"), case],
            capture_output=True,
            text=True,
            env=env,
            timeout=120,
        )
        assert out.returncode == 0, out.stdout + out.stderr
        return out.stdout.strip()

    return run


def test_no_pending_wake_and_immediate_eligibility(wake_delay):
    assert wake_delay("idle") == "OK idle"


def test_cooldown_delay_matches_take_to_the_millisecond(wake_delay):
    assert wake_delay("cooldown") == "OK cooldown"


def test_wakes_in_flight_wait_until_done_then_report_exact_delay(wake_delay):
    assert wake_delay("inflight") == "OK inflight"


def test_next_regular_deadline_earlier_than_cooldown(wake_delay):
    assert wake_delay("regular_earlier") == "OK regular_earlier"


def test_cancellation_drops_queued_wake_and_stops_scheduled_rearm(wake_delay):
    assert wake_delay("cancel") == "OK cancel"


def test_time_overflow_saturates_deadlines_and_clamps_delay(wake_delay):
    assert wake_delay("overflow") == "OK overflow"


def test_zero_gap_and_zero_every_boundaries(wake_delay):
    assert wake_delay("zero") == "OK zero"
