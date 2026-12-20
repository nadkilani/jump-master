using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Threading;

// Watch for a button: when to scan. The timer still scans on its own schedule;
// a wake only asks for the next scan sooner. One scan at a time: a wake that
// arrives during a scan is kept and served once that scan has ended.
sealed class ControlWakeGate {
    readonly long every,gap;
    long next,earliest;
    bool pending,scanning;

    // every: the timer's own spacing. gap: the least time from the end of one
    // scan to a scan a wake asked for, so a busy app cannot keep UI Automation running.
    public ControlWakeGate(long every,long gap){this.every=every;this.gap=gap;}
    public bool Scanning{get{return scanning;}}
    public bool Pending{get{return pending;}}
    public void Wake(){pending=true;}
    static long Add(long a,long b){
        if(b>0 && a>Int64.MaxValue-b)return Int64.MaxValue;
        if(b<0 && a<Int64.MinValue-b)return Int64.MinValue;
        return a+b;
    }
    public int DelayMs(long now){
        if(scanning || !pending)return -1;
        long deadline=next<earliest?next:earliest;
        if(now>=deadline)return 0;
        ulong wait=unchecked((ulong)deadline-(ulong)now);
        return wait>=(ulong)Int32.MaxValue?Int32.MaxValue:(int)wait;
    }
    public bool Take(long now){
        if(scanning)return false;
        if(now<next && !(pending && now>=earliest))return false;
        scanning=true;
        pending=false;
        next=Add(now,every);
        return true;
    }
    public void Done(long now){
        scanning=false;
        earliest=Add(now,gap);
    }
}

// A content-free nudge from the selected app's own WinEvents. Scoped to one
// process, out of context (no code is loaded into the app), never for this
// process. It reads nothing from the event: no window, object or text. It only
// posts one wake at a time to the thread that started it, and it is undone
// there. Without it the timer still finds the button.
sealed class ControlWake : IDisposable {
    internal delegate void WinEventProc(IntPtr hook,uint kind,IntPtr window,int item,int child,uint thread,uint time);
    [DllImport("user32.dll")]
    static extern IntPtr SetWinEventHook(uint min,uint max,IntPtr module,WinEventProc proc,uint pid,uint thread,uint flags);
    [DllImport("user32.dll")]
    static extern bool UnhookWinEvent(IntPtr hook);

    internal const uint OutOfContext=0x0000,SkipOwnProcess=0x0002;
    // Created to hidden (0x8000 to 0x8003), state (0x800A) and name (0x800C).
    // Not location, focus, selection or value: they say nothing new about a button.
    internal static readonly uint[][] Ranges={new uint[]{0x8000,0x8003},new uint[]{0x800A,0x800A},new uint[]{0x800C,0x800C}};
    const int Caret=-8,Cursor=-9;

    readonly Action wake;
    readonly SynchronizationContext owner;
    readonly Func<IntPtr,bool> unhook;
    readonly WinEventProc proc;
    readonly int ownerThread;
    readonly List<IntPtr> hooks=new List<IntPtr>();
    bool closed,queued;

    ControlWake(Action wake,SynchronizationContext owner,Func<IntPtr,bool> unhook){
        this.wake=wake;
        this.owner=owner;
        this.unhook=unhook;
        proc=Event;
        ownerThread=Thread.CurrentThread.ManagedThreadId;
    }

    // Call on the dispatcher that owns the watch. Null when it cannot be scoped
    // to the app: the timer then works alone.
    public static ControlWake Start(int pid,Action wake){
        return Start(pid,wake,SynchronizationContext.Current,
            (min,max,p,id,flags)=>SetWinEventHook(min,max,IntPtr.Zero,p,id,0,flags),UnhookWinEvent);
    }

    internal static ControlWake Start(int pid,Action wake,SynchronizationContext owner,
        Func<uint,uint,WinEventProc,uint,uint,IntPtr> hook,Func<IntPtr,bool> unhook){
        // pid 0 would hook every process.
        if(pid<=0 || wake==null || owner==null)return null;
        var w=new ControlWake(wake,owner,unhook);
        try{
            foreach(var r in Ranges){
                IntPtr h=hook(r[0],r[1],w.proc,(uint)pid,OutOfContext|SkipOwnProcess);
                if(h==IntPtr.Zero){w.Dispose();return null;}
                w.hooks.Add(h);
            }
            return w;
        }catch(Exception){w.Dispose();return null;}
    }

    void Event(IntPtr hook,uint kind,IntPtr window,int item,int child,uint thread,uint time){
        if(item==Caret || item==Cursor || closed || queued)return;
        queued=true;
        try{owner.Post(Deliver,null);}catch(Exception){queued=false;}
    }
    void Deliver(object state){
        queued=false;
        if(!closed)wake();
    }

    // Idempotent. Off the owner thread it stops wakes at once and unhooks on the owner.
    public void Dispose(){
        if(closed)return;
        closed=true;
        if(Thread.CurrentThread.ManagedThreadId!=ownerThread){
            try{owner.Post(delegate{Unhook();},null);}catch(Exception){}
            return;
        }
        Unhook();
    }
    void Unhook(){
        foreach(var h in hooks)
            try{unhook(h);}catch(Exception){}
        hooks.Clear();
    }
}
