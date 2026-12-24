using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Text;
using System.Threading.Tasks;

// A worker of its own for files the person chose (FileNames.cs, Receipts.cs, Slides.cs). It shares no app and nothing on
// the screen, runs beside the home screen's task, and its requests to the model count in the usage as any other.
partial class Desktop {
    Dictionary<string,object> OwnRequest(int vendor,string task){
        var fields=new Dictionary<string,object>{{"vendor",Vendors[vendor]},{"model",RunModel(vendor)},{"key",RunKey(vendor)},{"task",task},{"context",""},
            {"instructions",""},{"desktop",true},{"mode","dry-run"},{"app",""},{"identity",""},{"approved",true}};
        // As a desk: the model's address and the usage limit. The rest is about an app or the screen.
        var extra=DeskFeatureFields(new RunPlan{Task=task,Scope="",App="",Identity="",Mode=0,Vendor=vendor});
        foreach(var name in new[]{"base_url","key_for","usage_budget"})if(extra.ContainsKey(name))fields[name]=extra[name];
        return fields;
    }
    // The files go to the service the window names, at the address it had then, or nowhere: why not, or null.
    string OwnMoved(int vendor,string address){
        return vendor!=cfg.Vendor || address!=AddressFor(vendor)?"You chose another model service since. Close this window and ask again.":null;
    }
    // Why no worker can start now, or null. vendor: the service the window names, which alone gets the files. sent: the words of the person
    // that go with the files. Custom instructions and earlier activity never do, so they are not judged.
    string OwnProblem(int vendor,string sent){
        string held=PrivateWords(vendor,sent);   // Request privacy holds here too
        if(held!=null)return held;
        UsageMeasure();
        if(usage.Check()!=null){UsagePause(false);return usage.PauseText();}
        return vendor!=VendorCustom?null:
            !String.IsNullOrEmpty(cfg.Keys[vendor]) && Normal(cfg.KeyAddresses[vendor])!=AddressFor(vendor)?"The key was saved for another address. Enter the key for this address in Settings.":
            AddressFor(vendor)==""?"Enter the server address in Settings.":null;
    }
    Func<Dictionary<string,object>,Action<Dictionary<string,object>>,Task> ownCheck;   // the self-test's worker: no process, no model
    // Runs it to its end. hold: gets the process, then null when it is over; heard: each event. Returns what went wrong, or null.
    async Task<string> OwnWork(Dictionary<string,object> fields,Action<Process> hold,Func<bool> stopped,Action<Dictionary<string,object>> heard){
        if(testing && ownCheck!=null){await ownCheck(fields,heard);return null;}
        string problem=null,request=json.Serialize(fields);
        workspaceCalls++;UsageMeasure();   // time in use, as a working desk is (features/Usage.cs)
        try{
            using(var w=Process.Start(WorkerStart(false))){
                try{
                    hold(w);
                    var errors=w.StandardError.ReadToEndAsync();
                    var bytes=Encoding.UTF8.GetBytes(request+"\n");
                    w.StandardInput.BaseStream.Write(bytes,0,bytes.Length);w.StandardInput.BaseStream.Flush();
                    string line;
                    while((line=await w.StandardOutput.ReadLineAsync())!=null){
                        Dictionary<string,object> data;
                        try{data=json.Deserialize<Dictionary<string,object>>(line);}catch(ArgumentException){continue;}catch(InvalidOperationException){continue;}
                        if(data!=null)heard(data);
                    }
                    await errors;w.WaitForExit();
                }catch(Exception){Kill(w);throw;}   // never on its own, with files still to send
            }
        }catch(Exception e){if(!stopped())problem=e.Message;}
        finally{hold(null);workspaceCalls--;UsageMeasure();UsageShow();}
        return problem;
    }
    // True when the event was about usage. ended(true): the limit is reached and the worker must be stopped, ended(false): it stops itself.
    bool OwnUsage(Dictionary<string,object> data,Action<bool> ended){
        string kind=DeskWord(data,"kind");
        if(kind=="usage_limit"){ended(false);if(usage.Check()!=null)UsagePause(true);return true;}
        if(kind!="usage")return false;
        // Counted as a task's. The limit on requests holds in the worker; one on cost or time ends the reading here.
        Dispatch(data);UsageMeasure();
        string reached=usage.Check();
        if(reached!=null && reached!="requests"){ended(true);UsagePause(true);}
        return true;
    }
}
