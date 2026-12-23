using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using Microsoft.Win32;

// Local MCP control (#27). Off by default: Settings, "Allow a local MCP client".
// Then "Connect MCP client" in the companion asks the person to approve one app
// (the one selected, by process and start time) and the current mode, and
// starts the gateway (bridge.py --mcp-host, pc/freefall_pc/features/mcp.py) on
// 127.0.0.1 with a new random key. An MCP host starts bridge.py --mcp, which
// forwards three tools: status, run a task, stop it.
//
// A task an MCP client asks for is put in the task field and run by Run(),
// exactly as a typed task: the approval dialog (which says who asked), the
// app and mode chosen when connecting, the safety gate, single-use review,
// Guide and Dry run posting nothing, Stop and Esc twice. The caller never
// approves anything and never names an app, a mode or a setting.
//
// While connected the companion stays up with "MCP connected · <app>". Disconnect,
// Stop or Esc twice on a task, hiding the companion, opening the main window,
// another app or mode, the app closing, locking or suspending the PC, or turning
// the setting off end the gateway and its key at once.
partial class Desktop {
    public partial class Profile { public bool McpAllowed; }

    // The packaged self-check must never touch a real connection's endpoint.
    string checkMcpEndpoint;
    string McpEndpoint{get{return testing?checkMcpEndpoint:Path.Combine(Folder,"mcp-endpoint.json");}}
    CheckBox mcpToggle;
    TextBox mcpCommand;
    Process mcpHost;
    string mcpApp="", mcpIdentity="";
    int mcpMode=-1, mcpTaskId;
    bool mcpStarted, mcpCallerStop, mcpRevokeAfter;
    TaskResult mcpResult;
    string mcpSummary, mcpProblem;
    FrameworkElement mcpCard;
    TextBlock mcpFacts;
    Button mcpButton;
    readonly DispatcherTimer mcpWatch=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(250)};
    bool McpOpen{get{return mcpHost!=null;}}

    void Init_Mcp(){
        if(DesktopPreview)return;
        AddSettingsSection("Local MCP client",670,delegate{
            mcpToggle=Ui.Toggle("Allow a local MCP client to ask for tasks");
            mcpCommand=Ui.TextField("Command for your MCP client",1000);
            mcpCommand.IsReadOnly=true;mcpCommand.IsReadOnlyCaretVisible=true;
            mcpCommand.Text="\""+Path.Combine(Root,"runtime","python.exe")+"\" -I -B \""+Path.Combine(Root,"runtime","bridge.py")+"\" --mcp";
            var s=new StackPanel();
            s.Children.Add(Ui.Rows(mcpToggle));
            s.Children.Add(Ui.Note("When on, a program you set up as an MCP client on this PC, such as a coding agent, can ask for tasks in the one app you connect it to from the companion. You approve every task here. It cannot approve steps, change settings, read your keys or choose another app. Nothing listens until you connect, and only this PC can reach it."));
            var field=Ui.Field("Command for your MCP client",mcpCommand);field.Margin=Theme.Above;
            s.Children.Add(field);
            return s;
        },delegate(Profile p){mcpToggle.IsChecked=p.McpAllowed;},
        delegate(Profile p){p.McpAllowed=mcpToggle.IsChecked==true;},null);

        mcpFacts=Ui.FactLine();
        var row=new DockPanel();
        mcpButton=Ui.Plain("Connect MCP client","Connect or disconnect your MCP client",delegate{McpToggle();});
        DockPanel.SetDock(mcpButton,Dock.Right);row.Children.Add(mcpButton);row.Children.Add(mcpFacts);
        mcpCard=Ui.Card(row);
        AddCompanionCard(670,delegate{McpShow();return mcpCard;});
        AddTrayItem("Disconnect MCP client",delegate{McpClose("");});

        AddApprovalLine(delegate(RunPlan plan){
            return mcpTaskId>0?"Asked by your MCP client on this PC, not typed by you. Approve it only if you want this task.":null;
        });
        On("summary",e=>{if(mcpTaskId>0)mcpSummary=e.Text;});
        On("error",e=>{if(mcpTaskId>0)mcpProblem=e.Text;});
        TaskStarting+=delegate{if(mcpTaskId>0)mcpStarted=true;};
        TaskEnded+=r=>{
            bool stopped=r.Outcome=="stopped" && !mcpCallerStop;
            if(mcpTaskId>0){mcpResult=r;if(stopped)mcpRevokeAfter=true;}
            else if(McpOpen && stopped)McpClose("Stopped.");
        };
        ScopeChanged+=delegate{if(McpOpen)McpClose("The shared app changed.");};
        SettingsSaved+=delegate{if(!cfg.McpAllowed)McpClose("");McpShow();};
        AppClosing+=delegate{McpClose("");};
        mcpWatch.Tick+=delegate{McpCheckBinding();};
    }

    void McpShow(){
        if(mcpCard==null)return;
        mcpCard.Visibility=Show(McpOpen || (cfg.McpAllowed && !Demo));
        mcpButton.Content=McpOpen?"Disconnect MCP client":"Connect MCP client";
        // No fact of its own: the caption says "MCP connected · app" and the companion's fact
        // line the mode and app, so repeating them here showed each twice (DESIGN.md section 2),
        // and "not connected" put the companion over its 12 words. The button says the state.
        mcpFacts.Text="";
    }
    void McpToggle(){
        if(McpOpen)McpClose("");else McpConnect();
    }

    // The bound app instance: still selected, still running, same process and start time.
    bool McpScopeAlive(){
        if(Scope.SelectedIndex<=0 || Scope.SelectedIndex>=identities.Count || identities[Scope.SelectedIndex]!=mcpIdentity)return false;
        try{
            using(var p=Process.GetProcessById(Int32.Parse(mcpIdentity.Split('-')[0])))
                return p.Id+"-"+p.StartTime.ToFileTimeUtc()==mcpIdentity;
        }catch{return false;}
    }
    void McpCheckBinding(){
        if(!McpOpen){mcpWatch.Stop();return;}
        if(!Floating)McpClose("The companion was closed.");
        else if(mode!=mcpMode)McpClose("The mode changed.");
        else if(!McpScopeAlive())McpClose("The shared app closed or changed.");
    }

    Process StartMcpHost(){
        var start=new ProcessStartInfo(Path.Combine(Root,"runtime","python.exe"),"-I -B bridge.py --mcp-host"){
            UseShellExecute=false,CreateNoWindow=true,WorkingDirectory=Path.Combine(Root,"runtime"),
            RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8};
        return Process.Start(start);
    }

    void McpConnect(){
        if(McpOpen || Busy || paused || live || reviewing || replacing || speech!=null)return;
        WalkEnd();   // features/Walk.cs: its Guide is not the person's own mode
        if(!cfg.McpAllowed){Add("Issue","Turn on the local MCP client in Settings first.");return;}
        if(Demo){Add("Issue","The offline demo cannot take tasks from an MCP client. Choose a model in Settings first.");return;}
        int index=Scope.SelectedIndex;
        if(index<=0 || ScreenAt(index)){Add("Issue","Choose one app from the list first. An MCP client works in one app.");return;}
        string scope=(string)Scope.SelectedItem;
        string name=scope.Substring(0,scope.LastIndexOf("   ·   ",StringComparison.Ordinal));
        string identity=identities[index];
        int chosen=mode;
        string message="A program on this PC that you set up as an MCP client can ask Jump Master for tasks and list saved routines in "+name+", in "+ModeNames[chosen]+". "+
            "Each task waits for your approval here before anything is shared, and steps that need a separate approval are asked here too."+
            "\n\nIt cannot approve steps, change settings, read your keys or choose another app."+
            "\n\nStop, Esc twice, hiding the companion, changing the app or mode, or locking the PC disconnects it.";
        reviewing=true;
        try{
            if(!ApproveTask("Connect an MCP client to "+name,Ui.Facts(ModeNames[chosen],scope.Replace("   ·   "," · "),"MCP client on this PC"),message,"Connect MCP client"))return;
        }finally{reviewing=false;}
        if(mode!=chosen || Scope.SelectedIndex!=index || identities[index]!=identity)return;
        Process host;
        try{host=StartMcpHost();}
        catch(Exception e){Add("Issue","Could not start the MCP connection. "+e.Message);return;}
        mcpHost=host;mcpApp=name;mcpIdentity=identity;mcpMode=chosen;
        var mcpRoutines=new List<Dictionary<string,object>>();
        if(routineList!=null){
            foreach(var r in routineList){
                if(mcpRoutines.Count>=30)break;
                if(r!=null && !string.IsNullOrWhiteSpace(r.Name) && string.Equals(r.App,name,StringComparison.OrdinalIgnoreCase)){
                    var steps=new List<string>();
                    if(r.Steps!=null){
                        for(int i=0;i<r.Steps.Length && i<20;i++){
                            var st=(r.Steps[i]??"").Trim();
                            if(st.Length>120)st=st.Substring(0,120);
                            if(st.Length>0)steps.Add(st);
                        }
                    }
                    mcpRoutines.Add(new Dictionary<string,object>{{"name",r.Name},{"app",r.App},{"steps",steps}});
                }
            }
        }
        McpWrite(new Dictionary<string,object>{{"app",name},{"mode",Modes[chosen]},{"endpoint",McpEndpoint},{"routines",mcpRoutines}});
        SetState("mcp","MCP connected · "+name,StateAttention+50);
        if(!testing){SystemEvents.SessionSwitch+=McpOnSession;SystemEvents.PowerModeChanged+=McpOnPower;}
        if(!Floating)Compact();
        mcpWatch.Start();
        McpShow();
        host.StandardError.ReadToEndAsync();
        McpRead(host);
    }
    async void McpRead(Process host){
        try{
            string line;
            while((line=await host.StandardOutput.ReadLineAsync())!=null){
                if(mcpHost!=host)break;
                Dictionary<string,object> data;
                try{data=json.Deserialize<Dictionary<string,object>>(line);}catch(Exception){continue;}
                if(data==null)continue;
                object kind,id,text,routine;
                data.TryGetValue("kind",out kind);data.TryGetValue("id",out id);data.TryGetValue("text",out text);data.TryGetValue("routine",out routine);
                int n=id is int?(int)id:0;
                if((kind as string)=="mcp_task")McpRun(n,text as string??"",routine as string);
                else if((kind as string)=="mcp_stop" && n>0 && n==mcpTaskId && Busy){mcpCallerStop=true;Stop();}
                else if((kind as string)=="mcp_closed")McpClose(text as string??"");
            }
        }catch(Exception){}
        if(mcpHost==host)McpClose("The MCP connection ended.");
    }
    void McpWrite(Dictionary<string,object> msg){
        var h=mcpHost;
        if(h==null)return;
        try{
            var bytes=Encoding.UTF8.GetBytes(json.Serialize(msg)+"\n");
            h.StandardInput.BaseStream.Write(bytes,0,bytes.Length);h.StandardInput.BaseStream.Flush();
        }catch(IOException){}catch(InvalidOperationException){}
    }
    void McpAnswer(int id,string outcome,string reply,string summary,string problem){
        McpWrite(new Dictionary<string,object>{{"op","answer"},{"id",id},{"outcome",outcome},{"reply",reply??""},{"summary",summary??""},{"problem",problem??""}});
    }

    // One task an MCP client asked for: the same Run() as a typed task, with the person's approval.
    async void McpRun(int id,string text,string routine=null){
        if(id<=0)return;
        if(!McpOpen){return;}
        if(Busy || paused || live || reviewing || replacing || speech!=null || mcpTaskId>0){
            McpAnswer(id,"refused",null,null,"Jump Master is busy. Ask again when the current task ends.");return;
        }
        if(mode!=mcpMode || !McpScopeAlive()){
            McpAnswer(id,"refused",null,null,"The shared app or mode changed, so Jump Master disconnected the MCP client.");
            McpClose("The shared app or mode changed.");return;
        }
        if(!string.IsNullOrEmpty(routine)){
            var found=FindRoutine("run "+routine);
            if(found==null || !string.Equals(found.App,mcpApp,StringComparison.OrdinalIgnoreCase)){
                McpAnswer(id,"refused",null,null,"That saved routine is no longer available for "+mcpApp+".");return;
            }
        }
        mcpTaskId=id;mcpStarted=mcpCallerStop=mcpRevokeAfter=false;mcpResult=null;mcpSummary=mcpProblem=null;
        string draft=Prompt.Text;
        lastError="";
        Prompt.Text=text;
        try{await Run();}
        catch(Exception e){if(lastError=="")lastError=e.Message;}
        finally{
            mcpTaskId=0;
            if(!mcpStarted){
                if(Prompt.Text==text)Prompt.Text=draft;
                if(lastError!="")McpAnswer(id,"refused",null,null,lastError);
                else McpAnswer(id,"declined",null,null,"The person did not approve this task.");
            }else{
                var r=mcpResult;
                McpAnswer(id,r==null?"failed":r.Outcome,r==null?"":r.Answer,mcpSummary,mcpProblem);
            }
            mcpCallerStop=false;
            if(mcpRevokeAfter){mcpRevokeAfter=false;McpClose("Stopped.");}
        }
    }

    void McpOnSession(object sender,SessionSwitchEventArgs e){
        if(e.Reason==SessionSwitchReason.SessionLock || e.Reason==SessionSwitchReason.RemoteDisconnect ||
           e.Reason==SessionSwitchReason.ConsoleDisconnect || e.Reason==SessionSwitchReason.SessionLogoff)
            win.Dispatcher.Invoke(new Action(()=>McpClose("PC locked.")));
    }
    void McpOnPower(object sender,PowerModeChangedEventArgs e){
        if(e.Mode==PowerModes.Suspend)win.Dispatcher.Invoke(new Action(()=>McpClose("PC suspended.")));
    }

    // End the gateway and its key now; stop a task the MCP client asked for.
    void McpClose(string why){
        var h=mcpHost;
        if(h==null)return;
        McpWrite(new Dictionary<string,object>{{"op","close"}});
        mcpHost=null;
        mcpWatch.Stop();
        if(!testing){SystemEvents.SessionSwitch-=McpOnSession;SystemEvents.PowerModeChanged-=McpOnPower;}
        ClearState("mcp");
        if(mcpTaskId>0 && Busy){mcpCallerStop=false;Stop();}
        try{h.StandardInput.Close();}catch(Exception){}
        var kill=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(closing?0:1000)};
        kill.Tick+=delegate{
            kill.Stop();
            try{if(!h.HasExited)h.Kill();}catch(Exception){}
            try{if(File.Exists(McpEndpoint))File.Delete(McpEndpoint);}catch(Exception){}
            h.Dispose();
        };
        if(closing){try{if(!h.HasExited)h.Kill();}catch(Exception){}try{if(File.Exists(McpEndpoint))File.Delete(McpEndpoint);}catch(Exception){}}
        else kill.Start();
        if(!String.IsNullOrEmpty(why))Add("MCP","Disconnected. "+why);
        McpShow();
    }

    // Exercise the real close path with the packaged gateway and synthetic
    // session events. No task reader, model, application or capture is attached.
    async Task CheckMcpLock(){
        if(!testing || McpOpen)throw new Exception("Expected an isolated MCP check");
        checkMcpEndpoint=Path.Combine(Path.GetTempPath(),Guid.NewGuid().ToString("N")+".json");
        var host=StartMcpHost();
        mcpHost=host;
        try{
            McpWrite(new Dictionary<string,object>{{"app","fixture"},{"mode","dry-run"},{"endpoint",McpEndpoint}});
            var ready=host.StandardOutput.ReadLineAsync();
            if(await Task.WhenAny(ready,Task.Delay(10000))!=ready || ready.Result==null ||
               (string)json.Deserialize<Dictionary<string,object>>(ready.Result)["kind"]!="mcp_ready" ||
               !File.Exists(McpEndpoint))throw new Exception("The test gateway did not start");
            mcpWatch.Start();
            McpOnSession(null,new SessionSwitchEventArgs(SessionSwitchReason.SessionUnlock));
            if(!McpOpen || host.HasExited)throw new Exception("The connection ended before lock");
            McpOnSession(null,new SessionSwitchEventArgs(SessionSwitchReason.SessionLock));
            if(McpOpen || mcpWatch.IsEnabled)throw new Exception("Lock left a connection active");
            // Keep the dispatcher timer from doing cleanup on the gateway's behalf.
            if(!host.WaitForExit(5000) || host.ExitCode!=0 || File.Exists(McpEndpoint))
                throw new Exception("Lock did not end the gateway and remove its endpoint");
        }finally{
            if(mcpHost==host)McpClose("");
            if(!host.HasExited){host.Kill();host.WaitForExit(5000);}
            File.Delete(McpEndpoint);
        }
    }

    async Task Check_Mcp(){
        Restore();Back();
        if(new Profile().McpAllowed)throw new Exception("Local MCP is on by default");
        if(mcpCard!=null && mcpCard.Visibility==Visibility.Visible && !cfg.McpAllowed)throw new Exception("The MCP control shows while it is off");
        if(DesktopPreview){
            if(mcpCommand!=null || mcpToggle!=null || mcpCard!=null || McpOpen)
                throw new Exception("Preview exposed a local client connection");
            return;
        }
        if(!mcpCommand.Text.EndsWith("--mcp") || !mcpCommand.IsReadOnly)throw new Exception("The MCP command is wrong or editable");
        // Off, or the demo, or no app: nothing starts.
        McpConnect();
        if(McpOpen)throw new Exception("MCP connected while it is off");
        bool was=cfg.McpAllowed;
        try{
            cfg.McpAllowed=true;
            McpConnect();
            if(McpOpen)throw new Exception("MCP connected for the offline demo");
            // Nothing runs without a connection.
            McpRun(1,"Click Export");
            if(Busy || mcpTaskId!=0)throw new Exception("A task ran with no MCP connection");
            // The approval says who asked, only for a task an MCP client asked for.
            var plan=new RunPlan{Task="Click Export",App="notepad",Mode=2,Vendor=1};
            foreach(var h in approvalHooks){var s=h(plan);if(s!=null && s.StartsWith("Asked by your MCP client"))throw new Exception("A typed task reads as an MCP task");}
            mcpTaskId=7;
            bool said=false;
            foreach(var h in approvalHooks){var s=h(plan);if(s!=null && s.StartsWith("Asked by your MCP client"))said=true;}
            mcpTaskId=0;
            if(!said)throw new Exception("The approval does not say an MCP client asked");
            // The control repeats no fact the caption or the fact line already shows.
            McpShow();
            if(mcpFacts.Text!="" || (string)mcpButton.Content!="Connect MCP client")throw new Exception("The MCP control repeats a fact: "+mcpFacts.Text);
        }finally{cfg.McpAllowed=was;mcpTaskId=0;McpShow();}
        await CheckMcpLock();
    }
}
