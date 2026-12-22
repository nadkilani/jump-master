using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using Path = System.IO.Path;

// Check setup (#26): a Settings section that checks what a task needs before
// anything is shared, one plain line per check, and an opt-in model test.
//
// Any feature adds its own check with AddSetupCheck(name, order, run) from its
// Init_ method. run() executes on a background thread (do not touch controls)
// and returns SetupResult.Ready, .Problem or .NotChecked, or null when the
// check does not apply to this setup. A check that throws shows as not checked,
// never as ready.
//
// Elevated apps: the app list marks an app that runs as administrator, and a
// Background task in one is refused before the review (AddRunCheck), because
// Windows blocks Jump Master's input there and Esc twice may not be heard.

// What one setup check found. State: "ready", "problem" or "not checked".
class SetupResult {
    public string State, Text;
    // Why the model check failed, as the worker names it (setup_check.py reason_for): "key",
    // "location", "billing", "access", "model", "quota", "network" or "other". Null when it is not said.
    public string Reason;
    public static SetupResult Ready(string text){return new SetupResult{State="ready",Text=text};}
    // What is wrong and the one thing to do about it, in one or two sentences.
    public static SetupResult Problem(string text){return new SetupResult{State="problem",Text=text};}
    // The check could not run. Say why.
    public static SetupResult NotChecked(string text){return new SetupResult{State="not checked",Text=text};}
}

// Windows calls for the setup check and the elevation test (own class: no
// clash with other partial Desktop parts).
static class SetupNative {
    [DllImport("kernel32.dll",SetLastError=true)] static extern IntPtr OpenProcess(uint access,bool inherit,int pid);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
    [DllImport("advapi32.dll",SetLastError=true)] static extern bool OpenProcessToken(IntPtr process,uint access,out IntPtr token);
    [DllImport("advapi32.dll",SetLastError=true)] static extern bool GetTokenInformation(IntPtr token,int cls,out int info,int length,out int returned);
    [DllImport("kernel32.dll")] static extern IntPtr GetCurrentProcess();
    public delegate IntPtr HookProc(int code,IntPtr w,IntPtr l);
    [DllImport("user32.dll",SetLastError=true)] static extern IntPtr SetWindowsHookEx(int id,HookProc proc,IntPtr module,uint thread);
    [DllImport("user32.dll")] static extern bool UnhookWindowsHookEx(IntPtr hook);
    [DllImport("user32.dll")] static extern IntPtr CallNextHookEx(IntPtr hook,int code,IntPtr w,IntPtr l);
    [DllImport("kernel32.dll")] static extern IntPtr GetModuleHandle(string name);
    [DllImport("winmm.dll")] public static extern uint waveInGetNumDevs();

    const uint QueryLimited=0x1000, TokenQuery=0x0008;
    const int TokenElevation=20;

    // True when the process runs elevated, false when not, null when Windows would not say.
    public static bool? Elevated(int pid){
        IntPtr process=OpenProcess(QueryLimited,false,pid);
        if(process==IntPtr.Zero)return null;
        try{return TokenElevated(process);}finally{CloseHandle(process);}
    }
    public static bool? SelfElevated(){return TokenElevated(GetCurrentProcess());}
    static bool? TokenElevated(IntPtr process){
        IntPtr token;
        if(!OpenProcessToken(process,TokenQuery,out token))return null;
        try{
            int elevated,size;
            if(!GetTokenInformation(token,TokenElevation,out elevated,4,out size))return null;
            return elevated!=0;
        }finally{CloseHandle(token);}
    }
    // Install the low-level keyboard hook the Esc twice stop relies on, then remove it.
    // Returns 0 when it installed, or the Windows error.
    public static int TryKeyboardHook(){
        HookProc proc=delegate(int code,IntPtr w,IntPtr l){return CallNextHookEx(IntPtr.Zero,code,w,l);};
        IntPtr hook=SetWindowsHookEx(13,proc,GetModuleHandle(null),0);
        if(hook==IntPtr.Zero)return Math.Max(1,Marshal.GetLastWin32Error());
        UnhookWindowsHookEx(hook);
        GC.KeepAlive(proc);
        return 0;
    }
}

partial class Desktop {
    class SetupCheck {public string Name; public int Order; public Func<SetupResult> Run;}
    readonly List<SetupCheck> setupChecks=new List<SetupCheck>();
    // Add a line to Check setup in Settings. run: on a background thread; return
    // SetupResult.Ready/Problem/NotChecked, or null when it does not apply. Lower order first.
    void AddSetupCheck(string name,int order,Func<SetupResult> run){
        setupChecks.Add(new SetupCheck{Name=name,Order=order,Run=run});
    }

    // Short words after an app in the app list ("administrator"). Each tag function
    // returns a word or null; the list shows "notepad · 4312 · administrator".
    readonly List<Func<Process,string>> appTags=new List<Func<Process,string>>();
    void AddAppTag(Func<Process,string> tag){appTags.Add(tag);}
    // Called by Apps() (App.cs) for each listed process. Never throws.
    string AppTags(Process p){
        var words=new List<string>();
        foreach(var tag in appTags){
            try{var w=tag(p);if(!String.IsNullOrWhiteSpace(w))words.Add(w.Trim());}catch{}
        }
        return words.Count==0?"":" · "+String.Join(" · ",words);
    }

    StackPanel setupRows;
    Button setupRun, modelTest;
    TextBlock modelNote;
    bool setupBusy;

    void Init_SetupCheck(){
        AddSettingsSection("Check setup",450,delegate{
            setupRun=Ui.Secondary("Check setup","Check setup",async delegate{await RunSetupChecks();});
            modelTest=Ui.Secondary("Test model connection","Test model connection",async delegate{await TestModel();});
            modelTest.Margin=Theme.Before;
            var buttons=new StackPanel{Orientation=Orientation.Horizontal};
            buttons.Children.Add(setupRun);buttons.Children.Add(modelTest);
            modelNote=Ui.Note("");
            setupRows=new StackPanel();
            var s=new StackPanel();
            s.Children.Add(buttons);s.Children.Add(modelNote);s.Children.Add(setupRows);
            Vendor.SelectionChanged+=delegate{DescribeModelTest();};
            return s;
        },delegate(Profile p){setupRows.Children.Clear();DescribeModelTest();},null,null);

        AddSetupCheck("Files",100,CheckFiles);
        AddSetupCheck("Screen",110,CheckCapture);
        AddSetupCheck("Esc twice",120,CheckHook);
        AddSetupCheck("Speech",130,CheckSpeech);
        AddSetupCheck("Microphone",140,CheckMicrophone);
        AddSetupCheck("Local model",150,CheckLocalServer);
        AddSetupCheck("Admin apps",160,CheckElevated);

        AddAppTag(delegate(Process p){
            if(SelfElevated)return null;
            return SetupNative.Elevated(p.Id)==true?"administrator":null;
        });
        AddRunCheck(ElevatedTarget);
    }

    // ---- the model test (opt-in: sends nothing until the button is pressed)
    void DescribeModelTest(){
        if(modelNote==null || Vendor==null)return;
        int v=Vendor.SelectedIndex;
        modelTest.Visibility=Show(v>=0 && v!=7);
        modelNote.Text=ModelTestRules.Note(v,Names);
    }
    // The request for the worker's model check (setup_check.py). Uses what Settings shows now.
    Dictionary<string,object> PingRequest(){
        int v=Vendor.SelectedIndex;
        string key=KeyRules.Clean(Secret.Password);
        // A custom server's key is the one typed for the address shown (Models.cs clears it when the address changes).
        if(key=="" && cfg.Keys[v]!=null && v!=VendorCustom)key=cfg.Keys[v];
        var request=new Dictionary<string,object>{{"vendor",Vendors[v]},{"model",v==0?"demo":Model.Text.Trim()},{"key",TakesKey(v)?key:""},
            {"task","Check the model connection"},{"context",""},{"instructions",""},{"desktop",true},{"mode","dry-run"},
            {"app",""},{"identity",""},{"approved",true},{"setup_ping",true}};
        // The address Settings shows now (endpoints.py), and for a custom server's key, the address it is for.
        string url=TakesAddress(v) && address!=null?Normal(address.Text):"";
        if(url!="")request["base_url"]=url;
        if(v==VendorCustom && key!="")request["key_for"]=url;
        return request;
    }
    async Task TestModel(){
        if(setupBusy || Busy)return;
        int v=Vendor.SelectedIndex;
        if(v<0 || v==7)return;
        if(NeedsKey(v) && KeyRules.Clean(Secret.Password)=="" && String.IsNullOrWhiteSpace(cfg.Keys[v])){ShowModelResult(SetupResult.Problem("Add your key above, then test again."));return;}
        if(!KeyRules.Plain(KeyRules.Clean(Secret.Password))){ShowModelResult(SetupResult.Problem(KeyRules.NotPlain));return;}
        if(v>0 && String.IsNullOrWhiteSpace(Model.Text)){ShowModelResult(SetupResult.Problem("Enter the model name above, then test again."));return;}
        setupBusy=true;modelTest.IsEnabled=setupRun.IsEnabled=false;
        ShowModelResult(SetupResult.NotChecked("Waiting for the model"));
        try{ShowModelResult(await Ping(PingRequest()));}
        finally{setupBusy=false;modelTest.IsEnabled=setupRun.IsEnabled=true;}
    }
    // Run the worker with setup_ping and read its answer. The key goes to the worker only.
    async Task<SetupResult> Ping(Dictionary<string,object> request,int timeoutMs=45000,System.Threading.CancellationToken cancel=default(System.Threading.CancellationToken)){
        var start=new ProcessStartInfo(Path.Combine(Root,"runtime","python.exe"),"-I -B bridge.py"){
            UseShellExecute=false,CreateNoWindow=true,WorkingDirectory=Path.Combine(Root,"runtime"),
            RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8};
        SetupResult found=null; string problem=null;
        try{
            using(var p=Process.Start(start))
            using(cancel.Register(delegate{try{Kill(p);}catch(System.ComponentModel.Win32Exception){}})){
                var errors=p.StandardError.ReadToEndAsync();
                var bytes=Encoding.UTF8.GetBytes(json.Serialize(request)+"\n");
                p.StandardInput.BaseStream.Write(bytes,0,bytes.Length);p.StandardInput.BaseStream.Flush();
                var reading=Task.Run(async delegate{
                    string line;
                    while((line=await p.StandardOutput.ReadLineAsync())!=null){
                        Dictionary<string,object> e;
                        try{e=json.Deserialize<Dictionary<string,object>>(line);}catch{continue;}
                        object kind,text,ok,reason;
                        if(e==null || !e.TryGetValue("kind",out kind))continue;
                        e.TryGetValue("text",out text);
                        if((string)kind=="setup_ping"){
                            e.TryGetValue("ok",out ok);
                            e.TryGetValue("reason",out reason);
                            found=ok is bool && (bool)ok?SetupResult.Ready((string)text):SetupResult.Problem((string)text);
                            found.Reason=reason as string;
                        }else if((string)kind=="error" && problem==null)problem=text as string;
                    }
                });
                if(await Task.WhenAny(reading,Task.Delay(timeoutMs))!=reading){Kill(p);return SetupResult.NotChecked("The model did not answer in "+(timeoutMs/1000)+" seconds. Check that it is running, then test again.");}
                await errors;p.WaitForExit();
            }
        }catch(Exception e){return SetupResult.NotChecked("The check could not start ("+e.GetType().Name+"). Check that the runtime folder is intact.");}
        if(found!=null)return found;
        return SetupResult.NotChecked(problem??"The check ended without an answer. Check that the runtime folder is intact.");
    }
    FrameworkElement modelRow;
    void ShowModelResult(SetupResult r){
        if(modelRow!=null)setupRows.Children.Remove(modelRow);
        modelRow=SetupRow("Model",r);
        setupRows.Children.Add(modelRow);
    }
    static FrameworkElement SetupRow(string name,SetupResult r){
        string state=r.State=="ready"?"Ready":r.State=="problem"?"Problem":"Not checked";
        return Ui.Row(name,r.Text,state);
    }

    // ---- the checks, in order
    readonly List<Tuple<string,SetupResult>> lastSetup=new List<Tuple<string,SetupResult>>();
    int setupVendor;   // the model service shown in Settings when the checks started
    async Task RunSetupChecks(){
        if(setupBusy)return;
        setupBusy=true;setupRun.IsEnabled=modelTest.IsEnabled=false;
        setupRows.Children.Clear();modelRow=null;lastSetup.Clear();
        setupVendor=Vendor!=null && Vendor.SelectedIndex>=0?Vendor.SelectedIndex:cfg.Vendor;
        try{
            foreach(var c in setupChecks.OrderBy(x=>x.Order).ToList()){
                var check=c;
                SetupResult r;
                try{r=await Task.Run(check.Run);}
                catch(Exception e){r=SetupResult.NotChecked("This check failed to run ("+e.GetType().Name+").");}
                if(r==null)continue;
                if(r.State!="ready" && r.State!="problem")r=SetupResult.NotChecked(String.IsNullOrWhiteSpace(r.Text)?"This check gave no answer.":r.Text);
                if(String.IsNullOrWhiteSpace(r.Text))r=SetupResult.NotChecked("This check gave no answer.");
                setupRows.Children.Add(SetupRow(check.Name,r));
                lastSetup.Add(Tuple.Create(check.Name,r));
            }
        }finally{setupBusy=false;setupRun.IsEnabled=modelTest.IsEnabled=true;}
    }

    SetupResult CheckFiles(){
        var missing=new[]{@"runtime\python.exe",@"runtime\bridge.py",@"runtime\freefall_pc\worker.py","freefall-windows.exe"}
            .Where(f=>!File.Exists(Path.Combine(Root,f))).ToList();
        if(missing.Count>0)return SetupResult.Problem("Missing "+String.Join(", ",missing)+". Unpack or install Jump Master again.");
        string sums=Path.Combine(Root,"runtime","FILES.sha256");
        if(!File.Exists(sums))return SetupResult.NotChecked("All files are in place. Their contents were not checked: this build has no checksum list for them.");
        var bad=new List<string>();
        foreach(var line in File.ReadAllLines(sums)){
            var parts=line.Split(new[]{"  "},2,StringSplitOptions.None);
            if(parts.Length!=2)continue;
            string path=Path.Combine(Root,parts[1].Trim());
            if(!File.Exists(path)){bad.Add(parts[1].Trim());continue;}
            using(var sha=System.Security.Cryptography.SHA256.Create())
            using(var file=File.OpenRead(path))
                if(BitConverter.ToString(sha.ComputeHash(file)).Replace("-","").ToLowerInvariant()!=parts[0].Trim().ToLowerInvariant())bad.Add(parts[1].Trim());
        }
        return bad.Count==0?SetupResult.Ready("All files are in place and match their checksums."):
            SetupResult.Problem(String.Join(", ",bad.Take(3))+" changed since this build. Install Jump Master again.");
    }
    static int WindowsBuild(){
        using(var k=Microsoft.Win32.Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\Windows NT\CurrentVersion")){
            int build;
            return k!=null && Int32.TryParse(k.GetValue("CurrentBuildNumber") as string,out build)?build:0;
        }
    }
    SetupResult CheckCapture(){
        int build=WindowsBuild();
        if(build==0)return SetupResult.NotChecked("Windows did not say which build it is.");
        // Windows.Graphics.Capture for one window needs Windows 10 version 1903 (build 18362) or later.
        return build>=18362?SetupResult.Ready("Windows build "+build+" can share one app's windows."):
            SetupResult.Problem("Windows build "+build+" cannot share one app's windows. Update Windows, or share the primary screen.");
    }
    SetupResult CheckHook(){
        int error=SetupNative.TryKeyboardHook();
        return error==0?SetupResult.Ready("Jump Master can watch for Esc twice."):
            SetupResult.Problem("Windows refused the keyboard hook (error "+error+"), so Esc twice may not stop a task. Use Stop, or restart the PC.");
    }
    SetupResult CheckSpeech(){
        var list=System.Speech.Recognition.SpeechRecognitionEngine.InstalledRecognizers();
        if(list.Count==0)return SetupResult.Problem("No Windows speech language is installed, so dictation will not work. Add one in Windows Settings, under time and language.");
        var info=list.FirstOrDefault(x=>x.Culture.Equals(System.Globalization.CultureInfo.CurrentUICulture))??list[0];
        return SetupResult.Ready("Dictation uses "+info.Culture.DisplayName+".");
    }
    SetupResult CheckMicrophone(){
        const string store=@"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone";
        foreach(var path in new[]{store,store+@"\NonPackaged"}){
            using(var k=Microsoft.Win32.Registry.CurrentUser.OpenSubKey(path))
                if(k!=null && String.Equals(k.GetValue("Value") as string,"Deny",StringComparison.OrdinalIgnoreCase))
                    return SetupResult.Problem("Windows blocks desktop apps from the microphone. Turn on microphone access for desktop apps in Windows Settings, under privacy.");
        }
        uint devices=SetupNative.waveInGetNumDevs();
        return devices==0?SetupResult.Problem("No microphone is connected. Connect one, then check again."):
            SetupResult.Ready(devices==1?"1 microphone is connected.":devices+" microphones are connected.");
    }
    SetupResult CheckLocalServer(){
        int v=setupVendor;
        if(v!=5 && v!=6)return null;
        int port=v==5?11434:1234;
        // Loopback only: a connection to this PC, nothing is sent.
        using(var client=new TcpClient()){
            try{
                var connect=client.ConnectAsync("127.0.0.1",port);
                if(!connect.Wait(1500) || !client.Connected)
                    return SetupResult.Problem("Nothing answers on 127.0.0.1 port "+port+". Start "+Names[v]+", then check again.");
            }catch(Exception){
                return SetupResult.Problem("Nothing answers on 127.0.0.1 port "+port+". Start "+Names[v]+", then check again.");
            }
        }
        return SetupResult.Ready(Names[v]+" answers on 127.0.0.1 port "+port+". Test the model connection to check the model name.");
    }
    bool? selfElevated; bool selfKnown;
    bool SelfElevated{get{
        if(!selfKnown){selfElevated=SetupNative.SelfElevated();selfKnown=true;}
        return selfElevated==true;
    }}
    SetupResult CheckElevated(){
        bool? self=SetupNative.SelfElevated();
        if(self==true)return SetupResult.Ready("Jump Master runs as administrator, so it can act in apps that run as administrator too.");
        if(self==null)return SetupResult.NotChecked("Windows did not say whether Jump Master runs as administrator.");
        var names=new List<string>();
        int selfId=Process.GetCurrentProcess().Id;
        foreach(var p in Process.GetProcesses()){
            using(p)try{
                if(p.Id==selfId || p.MainWindowHandle==IntPtr.Zero)continue;
                if(SetupNative.Elevated(p.Id)==true)names.Add(p.ProcessName);
            }catch{}
        }
        if(names.Count==0)return SetupResult.Ready("No open app runs as administrator.");
        var shown=names.Distinct().Take(3).ToList();
        return SetupResult.Ready((names.Count==1?"1 open app runs":names.Count+" open apps run")+" as administrator ("+String.Join(", ",shown)+
            "). To act in them, turn on run as administrator in Settings, under full access.");
    }

    // ---- the run check: no Background or Drive task in an app known to run as administrator.
    // When Windows will not say, the task runs (as the original does).
    string ElevatedTarget(RunPlan plan){
        if(!Acting(plan.Mode) || String.IsNullOrEmpty(plan.Identity) || SelfElevated)return null;
        string[] parts=plan.Identity.Split('-');
        int pid;long started;
        if(parts.Length!=2 || !Int32.TryParse(parts[0],out pid) || !Int64.TryParse(parts[1],out started))return null;
        try{
            using(var p=Process.GetProcessById(pid))
                if(p.StartTime.ToFileTimeUtc()!=started)return plan.App+" is no longer running. Choose it again from the app list.";
        }catch(Exception){return plan.App+" is no longer running. Choose it again from the app list.";}
        bool? elevated=SetupNative.Elevated(pid);
        if(elevated!=true)return null;
        return plan.App+" runs as administrator. Turn on run as administrator in Settings, under full access, to work in this app.";
    }

    async Task Check_SetupCheck(){
        // A check that throws, or answers with an unknown state, shows as not checked, never ready.
        AddSetupCheck("Test throws",900,delegate{throw new InvalidOperationException("boom");});
        AddSetupCheck("Test odd",901,delegate{return new SetupResult{State="fine",Text="All good"};});
        AddSetupCheck("Test skip",902,delegate{return null;});
        Edit();
        await RunSetupChecks();
        CheckLog("setup check: "+String.Join(" | ",lastSetup.Select(r=>r.Item1+": "+r.Item2.State+", "+r.Item2.Text)));
        if(setupRows.Children.Count!=lastSetup.Count)throw new Exception("Setup check rows and results differ");
        Func<string,SetupResult> row=name=>lastSetup.Where(r=>r.Item1==name).Select(r=>r.Item2).FirstOrDefault();
        if(row("Test throws")==null || row("Test throws").State!="not checked")throw new Exception("A failing setup check did not show as not checked");
        if(row("Test odd")==null || row("Test odd").State!="not checked" || row("Test odd").Text!="All good")throw new Exception("An unknown setup state did not show as not checked");
        if(row("Test skip")!=null)throw new Exception("A setup check that does not apply was shown");
        foreach(var name in new[]{"Files","Screen","Esc twice","Speech","Microphone","Admin apps"})
            if(row(name)==null)throw new Exception("Setup check missing: "+name);
        setupChecks.RemoveAll(c=>c.Order>=900);
        // The model test with the offline demo: runs the worker, sends nothing off the PC.
        Vendor.SelectedIndex=0;
        var demo=await Ping(PingRequest());
        if(demo.State!="ready")throw new Exception("The offline model check failed: "+demo.Text);
        // The note under the button: a cloud service is never said to be on this PC.
        Vendor.SelectedIndex=8;
        if(modelNote.Text.Contains("on this PC") || !modelNote.Text.Contains("tokens"))throw new Exception("The model test says a cloud service is on this PC: "+modelNote.Text);
        Vendor.SelectedIndex=VendorOllama;
        if(!modelNote.Text.Contains("on this PC"))throw new Exception("The model test does not say a local model is on this PC");
        // A key copied with quotes goes without them, and one that is not plain text stops a save.
        Vendor.SelectedIndex=8;Secret.Password="\u201Csk-test\u201D";Model.Text="m";
        if((string)PingRequest()["key"]!="sk-test")throw new Exception("The model test sends the quotes around a key");
        if(ValidateSettings()!=null)throw new Exception("A key in quotes stopped a save: "+ValidateSettings());
        Secret.Password="sk-\u201Dtest";
        if(ValidateSettings()!=KeyRules.NotPlain)throw new Exception("A key that is not plain text could be saved");
        // Every service that takes a key gets it, and a server address goes with the test.
        Vendor.SelectedIndex=8;Secret.Password="sk-test";Model.Text="m";
        if((string)PingRequest()["key"]!="sk-test")throw new Exception("The model test sends no key for "+Names[8]);
        Vendor.SelectedIndex=VendorCustom;address.Text="https://gw.example.com/v1";Secret.Password="sk-test";Model.Text="m";
        var custom=PingRequest();
        if(!custom.ContainsKey("base_url") || (string)custom["base_url"]!="https://gw.example.com/v1" || (string)custom["key"]!="sk-test" || (string)custom["key_for"]!="https://gw.example.com/v1")
            throw new Exception("The model test does not send the custom server's address and key");
        Vendor.SelectedIndex=VendorOllama;
        if((string)PingRequest()["key"]!="")throw new Exception("The model test sends a key to a local model");
        Vendor.SelectedIndex=0;
        // A Background task in an elevated app is refused; a plain one is not judged.
        if(ElevatedTarget(new RunPlan{Mode=0,Identity="1-2",App="x"})!=null)throw new Exception("Dry run was refused for elevation");
        // Jump Master itself running as administrator (this self-test on the runner) judges no app.
        if(!SelfElevated && ElevatedTarget(new RunPlan{Mode=2,Identity="999999-1",App="gone"})==null)throw new Exception("A gone app was not refused");
        if(SelfElevated && ElevatedTarget(new RunPlan{Mode=2,Identity="999999-1",App="gone"})!=null)throw new Exception("An elevated Jump Master judged an app");
        if(!SelfElevated && ElevatedTarget(new RunPlan{Mode=3,Identity="999999-1",App="gone"})==null)throw new Exception("A gone app was not refused when acting");
        // The whole desktop is not judged: no app is bound.
        if(ElevatedTarget(new RunPlan{Mode=3,Identity="",App=""})!=null)throw new Exception("The whole desktop was judged for elevation");
        // This app itself: not elevated or unknown runs; only a known administrator app is refused.
        using(var self=Process.GetCurrentProcess()){
            var mine=new RunPlan{Mode=3,Identity=self.Id+"-"+self.StartTime.ToFileTimeUtc(),App=self.ProcessName};
            if(SetupNative.Elevated(self.Id)!=true && ElevatedTarget(mine)!=null)throw new Exception("An app that is not known to be elevated was refused: "+ElevatedTarget(mine));
        }
        Back();
    }
}
