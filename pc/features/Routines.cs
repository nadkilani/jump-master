using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

// Routines (#41). After a Background task in one app finishes, the home screen
// offers "Save as routine" (pc/freefall_pc/features/routines.py sends the steps:
// control role and label only, never coordinates or field values, and nothing at
// all after typing into a password field). The plan also holds the task in the
// person's words: a typed step names one word of it by position. Nothing is kept
// unless the person saves it, with a name they can edit. Routines are stored
// in routines.dat in the app's data folder, encrypted for the Windows account.
//
// "run <name>" (home or companion) runs one as a new task: the same approval,
// safety gate, confirmations and Stop as any task, tied to the app it was saved
// in, never in Guide. The brain checks each control again before acting and
// stops at the first one that changed. Settings lists them to rename or delete.
//
// The same task asked for again in the person's words, with a new word where a step
// types one (RoutineRules.cs), asks first: run the routine, or do it as a task. It never
// runs unasked, because the same words may want something else now. Only for a task the person
// starts: not in hands-free, Live, Guide or Drive, not on Resume, and not for an MCP client.
partial class Desktop {
    class RoutineEntry {
        public string Name, App, Plan;   // Plan: the worker's portable steps, as JSON
        public string[] Steps;           // one readable line each
    }

    const int RoutineMaxName=80;   // no count limit: routines.dat holds what the serializer can (about 2 MB)
    static readonly string RoutinesFile=Path.Combine(Folder,"routines.dat");
    static readonly string RoutinesWhere="Saved on this PC in your "+(DesktopPreview?"JumpMasterDesktopPreview":"FreefallPC")+" app data folder (routines.dat), encrypted for your Windows account.";

    List<RoutineEntry> routineList=new List<RoutineEntry>();
    List<RoutineEntry> routinePending;     // the settings page's copy until Save settings
    Dictionary<string,object> routineOffer; string[] routineOfferSteps; string routineOfferTask;
    RoutineEntry routineRun;               // the routine this task runs
    string routineRunTask, routineRunPlan; // the task it was matched to, and its steps with the new words
    string routineAsTask;                  // words answered with Do as a task: not asked about again before they start
    Func<RoutineMatch,RoutineEntry,string> askRoutine;   // "run", "task" or "" for neither; the self-test answers it
    FrameworkElement routineCard;
    TextBlock routineFacts;
    StackPanel routineRows;

    void Init_Routines(){
        if(!testing)LoadRoutines();
        askRoutine=AskRoutine;
        // The offer: hidden until a finished Background task sends its steps; cleared with the activity.
        routineFacts=Ui.FactLine();
        var row=new DockPanel();
        var save=Ui.Plain("Save as routine","Save this task as a routine",delegate{SaveRoutineDialog();});
        DockPanel.SetDock(save,Dock.Right);row.Children.Add(save);row.Children.Add(routineFacts);
        routineCard=Ui.Card(row);routineCard.Visibility=Visibility.Collapsed;
        AddDashboardCard(660,delegate{return routineCard;});

        On("routine_offer",e=>{
            object plan,steps;
            routineOffer=e.Data.TryGetValue("plan",out plan)?plan as Dictionary<string,object>:null;
            routineOfferSteps=e.Data.TryGetValue("steps",out steps) && steps is IEnumerable?((IEnumerable)steps).OfType<string>().ToArray():new string[0];
            routineOfferTask=e.Text;
        });
        TaskStarting+=delegate{ForgetRoutineOffer();routineAsTask=null;};
        TaskEnded+=r=>{
            bool offer=r.Outcome=="done" && r.Mode==2 && routineRun==null && routineOffer!=null && routineOfferSteps.Length>0;
            routineRun=null;
            if(!offer)ForgetRoutineOffer();
            else{
                routineFacts.Text=Ui.Facts(StepCount(routineOfferSteps.Length),"can run again by name");
                ShowRoutineCard(true);
            }
        };
        HomeReset+=ForgetRoutineOffer;
        ConversationCleared+=ForgetRoutineOffer;
        SettingsSaved+=delegate{
            ForgetRoutineOffer();
            if(routinePending==null)return;
            routineList=routinePending;routinePending=null;
            Safely("Could not save routines",WriteRoutines);
        };

        // "run <name>", or a yes to the question the saved words bring: this task runs a saved routine.
        AddRunCheck(delegate(RunPlan plan){
            routineRun=null;
            var r=FindRoutine(plan.Task);
            if(r==null){MatchRoutine(plan);return null;}
            if(plan.Mode==1)return "Routines repeat steps, so they run in Background or as a dry run. Guide never acts.";
            if(!String.Equals(plan.App,r.App,StringComparison.Ordinal))return "This routine was saved for "+r.App+". Choose "+r.App+" from the app list to run it.";
            routineRun=r;plan.Task=routineRunTask="run "+r.Name;routineRunPlan=r.Plan;
            return null;
        });
        AddRequestFields(delegate(RunPlan plan,Dictionary<string,object> request){
            if(!RoutineRuns(plan))return;
            request["task"]="run "+routineRun.Name;   // the worker takes a routine only by its name
            request["routine"]=new Dictionary<string,object>{{"name",routineRun.Name},{"plan",json.DeserializeObject(routineRunPlan)}};
        });
        // Live may run a saved routine too, after its card (a review, Session.cs). Dry run and Guide do not act.
        AddRequestFields(delegate(RunPlan plan,Dictionary<string,object> request){
            if(!plan.Live || plan.Mode<2)return;
            var fit=RoutineRules.ForLive(routineList.Select(r=>new[]{r.Name,r.App,r.Plan}),plan.App??"",IsHidden,json.DeserializeObject);
            if(fit.Count>0)request["live_routines"]=fit;
        });
        AddApprovalLine(delegate(RunPlan plan){
            // Only the task the run check matched: a declined or refused run leaves routineRun set.
            if(!RoutineRuns(plan))return null;
            int n=routineRun.Steps.Length;
            return "Routine "+routineRun.Name+": "+(n==1?"1 saved step":n+" saved steps")+". Jump Master checks each control again before it acts and stops at the first one that changed.";
        });

        AddSettingsSection("Routines",660,delegate{
            routineRows=new StackPanel();
            var s=new StackPanel();
            s.Children.Add(routineRows);
            s.Children.Add(Ui.Note(RoutinesWhere+" To run one, type run and its name, or ask in the words you saved."));
            return s;
        },delegate(Profile p){
            routinePending=routineList.Select(r=>new RoutineEntry{Name=r.Name,App=r.App,Plan=r.Plan,Steps=r.Steps}).ToList();
            FillRoutineRows();
        },delegate(Profile p){
            KeepRoutineNames();
        },delegate{
            KeepRoutineNames();
            return routinePending==null?null:RoutineNamesProblem(routinePending);
        });
    }

    void ForgetRoutineOffer(){
        routineOffer=null;routineOfferSteps=null;routineOfferTask=null;
        if(routineCard!=null)ShowRoutineCard(false);
    }
    void ShowRoutineCard(bool on){
        routineCard.Visibility=Show(on);
        Fill(Dashboard,dashboardSlots);
        Dashboard.Visibility=Show(Dashboard.Children.OfType<UIElement>().Any(c=>c.Visibility==Visibility.Visible));
    }

    static string RoutineKey(string name){
        var key=String.Join(" ",(name??"").Split((char[])null,StringSplitOptions.RemoveEmptyEntries)).ToLowerInvariant();
        return key.EndsWith(".")?key.Substring(0,key.Length-1):key;
    }
    // The routine a task names: "run <name>", case and spaces ignored, as the brain matches it.
    RoutineEntry FindRoutine(string task){
        var key=RoutineKey(task);
        if(!key.StartsWith("run "))return null;
        key=key.Substring(4);
        return routineList.FirstOrDefault(r=>RoutineKey(r.Name)==key);
    }
    static string StepCount(int n){return n==1?"1 step":n+" steps";}
    static string RoutineTitle(RoutineMatch m){
        Func<string,string> quoted=s=>"\u201c"+s+"\u201d";
        return quoted(m.Routine.Name)+(m.Values.Length>0?" with "+String.Join(" and ",m.Values.Select(quoted)):"");
    }
    bool RoutineRuns(RunPlan plan){return routineRun!=null && plan.Task==routineRunTask && plan.App==routineRun.App;}

    // ---- the saved task asked for again in the person's words (RoutineRules.cs)
    // What the rules read from a plan: the saved task and which of its words the steps type.
    static SavedRoutine SavedOf(string name,IDictionary<string,object> plan){
        object request,steps,word=null;
        plan.TryGetValue("request",out request);plan.TryGetValue("steps",out steps);
        var typed=((steps as IEnumerable)??new object[0]).OfType<IDictionary<string,object>>()
            .Where(s=>s.TryGetValue("word",out word)).Select(s=>word is int?(int)word:0);
        return new SavedRoutine{Name=name,Request=request as string??"",Blanks=typed.ToArray()};
    }
    // A plan that cannot be read matches nothing: it must not get in the way of a task.
    Dictionary<string,object> PlanOf(RoutineEntry r){
        try{return json.Deserialize<Dictionary<string,object>>(r.Plan)??new Dictionary<string,object>();}
        catch(ArgumentException){return new Dictionary<string,object>();}
        catch(InvalidOperationException){return new Dictionary<string,object>();}
    }
    void MatchRoutine(RunPlan plan){
        if(plan.Task==routineAsTask || (plan.Mode!=0 && plan.Mode!=2) || plan.Vendor==0 || plan.Live || plan.ReviewPointer || String.IsNullOrEmpty(plan.App) ||
           live || liveOn || paused || replaying || mcpTaskId>0 || guideActRun!=null || handoffRunIdentity!=null)return;
        var here=routineList.Where(r=>String.Equals(r.App,plan.App,StringComparison.Ordinal)).ToList();
        if(here.Count==0)return;
        var match=RoutineRules.Match(plan.Task,here.Select(r=>SavedOf(r.Name,PlanOf(r))));
        if(match==null)return;
        var entry=here.First(r=>r.Name==match.Routine.Name);
        string answer=askRoutine(match,entry);
        if(answer!="run"){
            if(answer=="task")routineAsTask=plan.Task;
            else plan.Task="";   // nothing starts; the words stay in the field
            return;
        }
        var filled=PlanOf(entry);
        filled["request"]=match.Request;
        routineRun=entry;routineRunTask=plan.Task;routineRunPlan=json.Serialize(filled);
    }
    string AskRoutine(RoutineMatch match,RoutineEntry entry){
        string answer="";
        var dialog=RoutineQuestion(match,entry,a=>answer=a);
        reviewing=true;   // as the approval: nothing else starts meanwhile
        try{dialog.ShowDialog();}finally{reviewing=false;}
        return answer;
    }
    // The question: the routine, its steps with the new word, and what it would leave out or undo.
    // Enter and Esc cancel: a held or doubled Enter must not answer it unread.
    Window RoutineQuestion(RoutineMatch match,RoutineEntry entry,Action<string> answered){
        var dialog=RoutineWindow("Run a routine");
        var stack=new StackPanel{Margin=Theme.WindowPad};
        var heading=Ui.Text("Run "+RoutineTitle(match)+"?",Theme.SayLarge,Token.Ink);heading.TextWrapping=TextWrapping.Wrap;heading.TextTrimming=TextTrimming.None;
        stack.Children.Add(heading);
        stack.Children.Add(RoutineSteps(entry.Steps,match.Request));
        foreach(var note in RoutineRules.Notes(match,entry.Steps)){
            var line=Ui.Text(note,Theme.Body,Token.Ink);line.TextWrapping=TextWrapping.Wrap;line.TextTrimming=TextTrimming.None;line.Margin=Theme.Above;
            stack.Children.Add(line);
        }
        var buttons=new StackPanel{Orientation=Orientation.Horizontal,HorizontalAlignment=HorizontalAlignment.Right,Margin=Theme.ActionsRow};
        var cancel=Ui.Secondary("Cancel","Cancel and start nothing",delegate{dialog.Close();});
        cancel.IsCancel=true;cancel.IsDefault=true;cancel.Margin=Theme.After;
        var task=Ui.Secondary("Do as a task","Do it as an ordinary task, with all your words",delegate{answered("task");dialog.Close();});task.Margin=Theme.After;
        var run=Ui.Primary("Run it","Run the routine as shown here",delegate{answered("run");dialog.Close();});
        buttons.Children.Add(cancel);buttons.Children.Add(task);buttons.Children.Add(run);stack.Children.Add(buttons);
        dialog.Content=stack;
        dialog.Loaded+=delegate{cancel.Focus();};
        return dialog;
    }
    Window RoutineWindow(string title){
        var dialog=new Window{Title=title,Owner=Floating?bubble:win,ShowInTaskbar=false,WindowStartupLocation=WindowStartupLocation.CenterOwner,
            Width=Theme.DialogWidth,SizeToContent=SizeToContent.Height,ResizeMode=ResizeMode.NoResize,UseLayoutRounding=true};
        Ui.Paint(dialog,Window.BackgroundProperty,Token.Ground);Ui.Paint(dialog,Window.ForegroundProperty,Token.Ink);
        dialog.SetResourceReference(Window.FontFamilyProperty,"FontSans");dialog.FontSize=Theme.SizeBody;
        dialog.SourceInitialized+=delegate{Chrome(dialog);};
        return dialog;
    }
    static FrameworkElement RoutineSteps(string[] lines,string task){
        var steps=new StackPanel{Margin=Theme.Above};
        for(int i=0;i<lines.Length;i++)steps.Children.Add(Ui.Row("Step "+(i+1),RoutineRules.StepWords(lines[i],task)));
        return new ScrollViewer{MaxHeight=Theme.MenuMax,Content=steps,VerticalScrollBarVisibility=ScrollBarVisibility.Auto};
    }
    // Which words can change next time, before the person saves.
    static string RoutineChanges(SavedRoutine r){
        var words=r.Request.Split((char[])null,StringSplitOptions.RemoveEmptyEntries);
        var change=r.Blanks.Where(b=>b>=1 && b<=words.Length).Distinct().Select(b=>words[b-1]).ToList();
        return change.Count==0?"Ask in the same words to be offered it again.":
            String.Join(" and ",change)+" can change each time. Ask in the same words with another one.";
    }
    static string RoutineNameProblem(string name){
        name=(name??"").Trim();
        if(name.Length==0)return "Give the routine a name.";
        if(name.Length>RoutineMaxName)return "Keep a routine name to "+RoutineMaxName+" characters.";
        if(name.Any(c=>Char.IsControl(c)))return "Use letters, numbers and spaces in a routine name.";
        return null;
    }
    static string RoutineNamesProblem(List<RoutineEntry> list){
        foreach(var r in list){
            var problem=RoutineNameProblem(r.Name);
            if(problem!=null)return problem;
        }
        var twice=list.GroupBy(r=>RoutineKey(r.Name)).FirstOrDefault(g=>g.Count()>1);
        return twice!=null?"Two routines are called "+twice.First().Name.Trim()+". Rename one.":null;
    }

    // ---- storage: routines.dat, DPAPI for the current Windows account, like settings.dat
    void LoadRoutines(){
        if(!File.Exists(RoutinesFile))return;
        try{
            var data=ProtectedData.Unprotect(File.ReadAllBytes(RoutinesFile),null,DataProtectionScope.CurrentUser);
            var list=json.Deserialize<List<RoutineEntry>>(Encoding.UTF8.GetString(data))??new List<RoutineEntry>();
            routineList=list.Where(r=>r!=null && RoutineNameProblem(r.Name)==null && !String.IsNullOrEmpty(r.App) &&
                !String.IsNullOrEmpty(r.Plan) && r.Steps!=null).ToList();
        }catch(Exception){initErrors.Add("Routines: could not read routines.dat, so no routines are listed.");}
    }
    // The one limit: the file is read back with the same serializer, so the list must fit its size limit.
    bool RoutinesTooLarge(List<RoutineEntry> list){
        try{return json.Serialize(list).Length>json.MaxJsonLength;}
        catch(InvalidOperationException){return true;}
    }
    void WriteRoutines(){
        if(testing)return;
        Directory.CreateDirectory(Folder);
        var bytes=Encoding.UTF8.GetBytes(json.Serialize(routineList));
        File.WriteAllBytes(RoutinesFile,ProtectedData.Protect(bytes,null,DataProtectionScope.CurrentUser));
    }

    // ---- Save as routine: an editable name and the steps, read before anything is kept.
    void SaveRoutineDialog(){
        if(routineOffer==null || Busy)return;
        var dialog=RoutineWindow("Save as routine");
        object app;routineOffer.TryGetValue("target",out app);
        var stack=new StackPanel{Margin=Theme.WindowPad};
        stack.Children.Add(Ui.FactLine("Routine for "+(app as string??"this app"),StepCount(routineOfferSteps.Length)));
        var name=Ui.TextField("Routine name",RoutineMaxName);
        var task=routineOfferTask??"";
        name.Text=task.Length>RoutineMaxName?task.Substring(0,RoutineMaxName).Trim():task;
        var field=Ui.Field("Name",name);field.Margin=Theme.NoteGap;stack.Children.Add(field);
        stack.Children.Add(RoutineSteps(routineOfferSteps,task));
        stack.Children.Add(Ui.Row("Your words",task));
        stack.Children.Add(Ui.Note(RoutineChanges(SavedOf("",routineOffer))));
        stack.Children.Add(Ui.Note(RoutinesWhere+" It keeps your words and the steps shown here, never screenshots or other text in the app."));
        var problem=Ui.Note("");problem.Visibility=Visibility.Collapsed;stack.Children.Add(problem);
        var buttons=new StackPanel{Orientation=Orientation.Horizontal,HorizontalAlignment=HorizontalAlignment.Right,Margin=Theme.ActionsRow};
        var cancel=Ui.Secondary("Don't save","Don't save this routine",delegate{dialog.DialogResult=false;});
        cancel.IsCancel=true;cancel.IsDefault=true;cancel.Margin=Theme.After;
        var keep=Ui.Primary("Save routine","Save routine",delegate{
            var why=AddRoutine(name.Text);
            if(why==null){dialog.DialogResult=true;return;}
            problem.Text=why;problem.Visibility=Visibility.Visible;
        });
        buttons.Children.Add(cancel);buttons.Children.Add(keep);stack.Children.Add(buttons);
        dialog.Content=stack;
        dialog.Loaded+=delegate{name.Focus();name.SelectAll();};
        if(dialog.ShowDialog()==true)ForgetRoutineOffer();
    }
    // Keep the offered routine under this name. Returns a problem, or null when saved.
    string AddRoutine(string name){
        if(routineOffer==null)return "Nothing to save. Run the task again first.";
        name=(name??"").Trim();
        var list=routineList.ToList();
        object app;routineOffer.TryGetValue("target",out app);
        var entry=new RoutineEntry{Name=name,App=app as string,Plan=json.Serialize(routineOffer),Steps=routineOfferSteps};
        if(String.IsNullOrEmpty(entry.App))return "This routine has no app. Run the task again.";
        var same=RoutineRules.SameWords(SavedOf(name,routineOffer),list.Where(r=>String.Equals(r.App,entry.App,StringComparison.Ordinal)).Select(r=>SavedOf(r.Name,PlanOf(r))));
        list.Add(entry);
        var problem=RoutineNamesProblem(list);
        if(problem!=null)return problem;
        if(same!=null)return "The routine "+same.Name+" already has these words.";
        if(RoutinesTooLarge(list))return "Your routines no longer fit in one file. Delete one in Settings first.";
        routineList=list;
        try{WriteRoutines();}
        catch(Exception e){routineList.Remove(entry);return "Could not save the routine. "+e.Message;}
        return null;
    }

    // ---- Settings: one row per routine, its name to rename it, and Delete.
    void FillRoutineRows(){
        routineRows.Children.Clear();
        if(routinePending.Count==0){
            routineRows.Children.Add(Ui.Note("No routines yet. You can save one when a Background task finishes."));
            return;
        }
        foreach(var r in routinePending){
            var entry=r;
            var name=Ui.TextField("Routine name",RoutineMaxName);name.Text=entry.Name;name.Tag=entry;
            var delete=Ui.Plain("Delete routine","Delete routine "+entry.Name,delegate{
                KeepRoutineNames();routinePending.Remove(entry);FillRoutineRows();
            });
            var line=new DockPanel();
            DockPanel.SetDock(delete,Dock.Right);delete.Margin=Theme.Before;line.Children.Add(delete);line.Children.Add(name);
            var block=new StackPanel{Margin=Theme.Below};
            block.Children.Add(line);
            block.Children.Add(Ui.FactLine(entry.App,StepCount(entry.Steps.Length)));
            routineRows.Children.Add(block);
        }
    }
    void KeepRoutineNames(){
        if(routineRows==null || routinePending==null)return;
        foreach(var box in routineRows.Children.OfType<StackPanel>().SelectMany(b=>b.Children.OfType<DockPanel>()).SelectMany(d=>d.Children.OfType<TextBox>())){
            var entry=box.Tag as RoutineEntry;
            if(entry!=null)entry.Name=box.Text.Trim();
        }
    }

    async Task Check_Routines(){
        Restore();Back();
        var saved=routineList;
        try{
            routineList=new List<RoutineEntry>();
            // Nothing is offered on the first screen, and a demo task offers nothing.
            if(routineCard.Visibility==Visibility.Visible)throw new Exception("A routine is offered on the first screen");
            await Run();
            if(routineCard.Visibility==Visibility.Visible)throw new Exception("A demo task offered a routine");
            // An offer is kept only under a valid, unused name.
            routineOffer=new Dictionary<string,object>{{"request","export the weekly report"},{"target","notepad"},
                {"steps",new object[]{new Dictionary<string,object>{{"action","press"},{"role","button"},{"label","Export"}}}}};
            routineOfferSteps=new[]{"Press button \"Export\""};routineOfferTask="export the weekly report";
            if(AddRoutine("  ")==null)throw new Exception("An empty routine name was accepted");
            if(AddRoutine(new string('a',RoutineMaxName+1))==null)throw new Exception("A long routine name was accepted");
            if(AddRoutine("weekly report")!=null || routineList.Count!=1)throw new Exception("A routine was not saved");
            if(AddRoutine("weekly  REPORT")==null)throw new Exception("A duplicate routine name was accepted");
            if(AddRoutine("other name")!="The routine weekly report already has these words." || routineList.Count!=1)throw new Exception("A second routine with the same words was accepted");
            // No count limit: many routines are kept, and only a list too large for one file is refused.
            for(int i=0;i<40;i++){
                routineOffer["request"]="export report "+i;
                if(AddRoutine("report "+i)!=null)throw new Exception("Routine "+(i+2)+" was refused");
            }
            var huge=Enumerable.Range(0,5).Select(i=>new RoutineEntry{Name="r"+i,App="notepad",Plan=new string('x',json.MaxJsonLength/4),Steps=new string[0]}).ToList();
            if(!RoutinesTooLarge(huge) || RoutinesTooLarge(routineList))throw new Exception("The routines file size is not judged");
            // run <name> finds it; Guide and another app are refused before any approval.
            if(FindRoutine("Run weekly report.")!=routineList[0] || FindRoutine("weekly report")!=null)throw new Exception("Routine names do not match");
            var plan=new RunPlan{Task="run weekly report",App="notepad",Mode=1,Vendor=1};
            if(runChecks.Select(c=>c(plan)).All(p=>String.IsNullOrEmpty(p)) || routineRun!=null)throw new Exception("Guide ran a routine");
            plan.Mode=2;plan.App="calc";
            if(runChecks.Select(c=>c(plan)).All(p=>String.IsNullOrEmpty(p)) || routineRun!=null)throw new Exception("A routine ran in another app");
            plan.App="notepad";
            foreach(var c in runChecks)c(plan);
            var fields=new Dictionary<string,object>();
            foreach(var fill in requestHooks)fill(plan,fields);
            if(routineRun==null || plan.Task!="run weekly report" || !fields.ContainsKey("routine"))throw new Exception("A routine run carries no routine");
            if(String.IsNullOrEmpty(approvalHooks.Select(h=>h(plan)).FirstOrDefault(s=>s!=null && s.StartsWith("Routine "))))throw new Exception("The approval does not name the routine");
            routineRun=null;
            // Live gets the routines of the shared app, or of the whole desktop without hidden apps; no other task does.
            var hiddenBefore=cfg.HiddenApps;
            try{
                routineList.Add(new RoutineEntry{Name="mail report",App="mail",Plan=routineList[0].Plan,Steps=new string[0]});
                Func<string,int,bool,int> liveCount=(app,mode,on)=>{
                    var sent=new Dictionary<string,object>();
                    foreach(var fill in requestHooks)fill(new RunPlan{Task="",App=app,Identity="",Mode=mode,Vendor=3,Live=on},sent);
                    return sent.ContainsKey("live_routines")?((System.Collections.ICollection)sent["live_routines"]).Count:0;
                };
                cfg.HiddenApps=new string[0];
                if(liveCount("notepad",2,true)!=41 || liveCount("mail",3,true)!=1 || liveCount("",3,true)!=42)throw new Exception("Live does not get the routines that fit");
                if(liveCount("calc",2,true)!=0 || liveCount("notepad",1,true)!=0 || liveCount("notepad",0,true)!=0 || liveCount("notepad",2,false)!=0)throw new Exception("Routines are sent where Live cannot run them");
                cfg.HiddenApps=new[]{"mail"};
                if(liveCount("",3,true)!=41)throw new Exception("Live gets the routine of a hidden app");
            }finally{cfg.HiddenApps=hiddenBefore;routineList.RemoveAt(routineList.Count-1);}
            await CheckRoutineWords();
            // The offer card clears with the activity.
            ShowRoutineCard(true);Back();
            if(routineCard.Visibility==Visibility.Visible || routineOffer!=null)throw new Exception("The routine offer outlived the cleared activity");
        }finally{routineList=saved;routineRun=null;routineAsTask=null;askRoutine=AskRoutine;ForgetRoutineOffer();}
    }
    // The saved task asked for again in the person's words, and the question it always brings.
    async Task CheckRoutineWords(){
        const string plan="{\"request\":\"search for ana in customers\",\"target\":\"notepad\",\"steps\":[{\"action\":\"type\",\"role\":\"field\",\"label\":\"search\",\"word\":3},{\"action\":\"press\",\"role\":\"button\",\"label\":\"open\"}]}";
        var entry=new RoutineEntry{Name="find a person",App="notepad",Plan=plan,Steps=new[]{"Type word 3 of the task into field \"search\"","Press button \"open\""}};
        routineList=new List<RoutineEntry>{entry};
        if(!RoutineChanges(SavedOf("",PlanOf(entry))).StartsWith("ana can change each time."))throw new Exception("Saving does not say which word can change");
        int asked=0;string answer="";
        askRoutine=(m,r)=>{asked++;return answer;};
        // Never unasked: not with every word the same, and not with a new one. A task keeps every word and is not asked again.
        foreach(var words in new[]{"search for ana in customers","search for ben in customers"}){
            answer="";asked=0;
            var same=new RunPlan{Task=words,App="notepad",Mode=2,Vendor=1};
            if(RoutineFields(same).ContainsKey("routine") || asked!=1 || same.Task!="")throw new Exception("The saved words ran a routine unasked");
            answer="task";
            for(int i=0;i<2;i++){
                same.Task=words;
                if(RoutineFields(same).ContainsKey("routine") || asked!=2 || same.Task!=words)throw new Exception("Do as a task was not one press");
            }
            routineAsTask=null;
        }
        // Yes gives the brain the new task under the routine's name.
        answer="run";asked=0;
        var run=new RunPlan{Task="SEARCH for ben in customers",App="notepad",Mode=2,Vendor=1};
        var fields=RoutineFields(run);
        var sent=fields.ContainsKey("routine")?(IDictionary<string,object>)((Dictionary<string,object>)fields["routine"])["plan"]:null;
        if(asked!=1 || run.Task!="SEARCH for ben in customers" || sent==null || (string)sent["request"]!="search for ben in customers" || (string)fields["task"]!="run find a person")
            throw new Exception("The saved task with a new word did not run the routine");
        if(entry.Plan!=plan)throw new Exception("Running a routine changed the saved one");
        if(!approvalHooks.Select(h=>h(run)).Any(s=>s!=null && s.StartsWith("Routine find a person: 2 saved steps.")))throw new Exception("The approval does not name the routine");
        // Words left over. Cancel starts nothing, a task keeps every word, and only yes runs it.
        const string near="search for ben in my customers";
        foreach(var a in new[]{"","task","run"}){
            answer=a;asked=0;routineAsTask=null;
            run=new RunPlan{Task=near,App="notepad",Mode=2,Vendor=1};
            fields=RoutineFields(run);
            if(asked!=1 || fields.ContainsKey("routine")!=(a=="run") || run.Task!=(a==""?"":near))throw new Exception("The routine question answered \""+a+"\" was not followed");
        }
        if(SavedOf("",PlanOf(new RoutineEntry{Plan="{broken"})).Request!="")throw new Exception("An unreadable plan was read");
        // Never in Guide or Drive, in another app, for an MCP client or on Resume.
        asked=0;routineAsTask=null;
        foreach(var other in new[]{new RunPlan{Mode=1,App="notepad"},new RunPlan{Mode=3,App="notepad"},new RunPlan{Mode=2,App="calc"}}){
            other.Task=near;other.Vendor=1;
            if(RoutineFields(other).ContainsKey("routine") || asked!=0)throw new Exception("A routine took over a task in mode "+other.Mode+" in "+other.App);
        }
        run=new RunPlan{Task=near,App="notepad",Mode=2,Vendor=1};
        mcpTaskId=1;try{MatchRoutine(run);}finally{mcpTaskId=0;}
        paused=true;try{MatchRoutine(run);}finally{paused=false;}
        if(asked!=0)throw new Exception("A routine took over a task it must leave alone");
        // The question names the routine, its steps with the new word and the unused words. Enter and Esc cancel, also when every word is used.
        foreach(var want in new[]{new[]{"Cancel","",near},new[]{"Do as a task","task",near},new[]{"Run it","run",near},new[]{"Run it","run","search for ben in customers"}}){
            answer="";
            var match=RoutineRules.Match(want[2],new[]{SavedOf(entry.Name,PlanOf(entry))});
            var dialog=RoutineQuestion(match,entry,a=>answer=a);
            dialog.Show();
            try{
                await Settle();
                if(want[1]=="")Look("routine-question",dialog,0,true);
                var words=FindAll<TextBlock>(dialog).Select(t=>t.Text??"").ToList();
                if(!words.Contains("Run \u201cfind a person\u201d with \u201cben\u201d?") || !words.Contains("Type \"ben\" into field \"search\"") || !RoutineRules.Notes(match,entry.Steps).All(words.Contains))
                    throw new Exception("The routine question does not say what would happen: "+String.Join(" | ",words));
                string enter=(string)FindAll<Button>(dialog).Single(b=>b.IsDefault).Content,esc=(string)FindAll<Button>(dialog).Single(b=>b.IsCancel).Content;
                if(esc!="Cancel" || enter!="Cancel")throw new Exception("Enter is "+enter+" and Esc is "+esc+" in the routine question");
                if(!FindAll<Button>(dialog).Single(b=>b.IsDefault).IsFocused)throw new Exception("The safe choice in the routine question is not focused");
                FindAll<Button>(dialog).First(b=>(string)b.Content==want[0]).RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                if(answer!=want[1])throw new Exception(want[0]+" answered \""+answer+"\"");
            }finally{dialog.Close();}
        }
    }
    Dictionary<string,object> RoutineFields(RunPlan plan){
        foreach(var c in runChecks)c(plan);
        var fields=new Dictionary<string,object>{{"task",plan.Task}};
        foreach(var fill in requestHooks)fill(plan,fields);
        return fields;
    }
}
