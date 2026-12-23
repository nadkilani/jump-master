using System;
using System.Diagnostics;
using System.Windows.Threading;

// A worker started ahead of the next request, so pressing Live does not wait for
// Python to start and load the brain (pc/freefall_pc/worker.py main, --warm).
//
// In Local commands or with a Live key saved (a Live key alone starts Live, even from
// the offline demo, features/Live.cs LivePlanner). It starts when the
// app starts, when the companion opens, after settings are saved and after each
// run. It loads the features and the brain's Live modules and then waits on its
// stdin for a request: until then it holds no key, no microphone and no screen,
// starts no client and connects to nothing. The next run of any kind takes it
// (App.cs Run, TakeSpare); then the next one starts after that run.
//
// It ends with the app: closing the app kills it, and if the app goes away any
// other way its stdin closes and it exits without a word. Changing settings
// to a mode that no longer needs the spare ends it too.
partial class Desktop {
    Process spare;

    void Init_WarmWorker(){
        AppClosing+=DropSpare;
        TaskEnded+=delegate{WarmSoon();};
        SettingsSaved+=delegate{DropSpare();WarmSoon();};
        ScopeChanged+=delegate{DropSpare();WarmSoon();};
        if(!testing)win.Dispatcher.BeginInvoke(new Action(WarmSoon),DispatcherPriority.ApplicationIdle);
    }
    static bool NeedsSpare(int vendor,bool ready){
        return vendor>0 || ready;
    }
    // Every configured vendor (cloud, local or Live) shares the same warm worker.
    void WarmSoon(){
        if(testing || closing)return;
        if(!NeedsSpare(cfg.Vendor,LiveReady)){DropSpare();return;}
        if(Busy || SpareAlive)return;
        DropSpare();
        try{spare=Process.Start(WorkerStart(true));spare.StandardError.ReadToEndAsync();}
        catch(Exception){spare=null;}   // the run starts its own worker and says what is wrong
    }
    bool SpareAlive{get{
        try{return spare!=null && !spare.HasExited;}
        catch(InvalidOperationException){return false;}
    }}
    // The waiting worker for this run, or null. Whoever takes it owns it.
    Process TakeSpare(){
        if(!SpareAlive){DropSpare();return null;}
        var p=spare;spare=null;
        return p;
    }
    // Keep a healthy keep-alive worker (with warm Python + TLS pool) for the next task.
    bool ReturnSpare(Process p){
        if(p==null)return false;
        try{
            if(closing || testing || !NeedsSpare(cfg.Vendor,LiveReady) || p.HasExited){
                Kill(p);p.Dispose();return false;
            }
        }catch(InvalidOperationException){p.Dispose();return false;}
        DropSpare();
        spare=p;
        return true;
    }
    void DropSpare(){
        var p=spare;spare=null;
        if(p==null)return;
        try{if(!p.HasExited)p.Kill();}catch(Exception){}
        p.Dispose();
    }
    System.Threading.Tasks.Task Check_WarmWorker(){
        if(!NeedsSpare(7,false) || !NeedsSpare(3,true) || !NeedsSpare(0,true) || !NeedsSpare(1,false) || !NeedsSpare(3,false) || NeedsSpare(0,false))
            throw new Exception("Unexpected preloading policy");
        return System.Threading.Tasks.Task.FromResult(0);
    }
}
