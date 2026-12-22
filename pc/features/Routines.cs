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
    FrameworkElement routineCard;
    TextBlock routineFacts;
    StackPanel routineRows;

    void Init_Routines(){
        if(!testing)LoadRoutines();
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
        TaskStarting+=delegate{ForgetRoutineOffer();};
        TaskEnded+=r=>{
            bool offer=r.Outcome=="done" && r.Mode==2 && routineRun==null && routineOffer!=null && routineOfferSteps.Length>0;
            routineRun=null;
            if(!offer)ForgetRoutineOffer();
            else{
                routineFacts.Text=Ui.Facts(routineOfferSteps.Length==1?"1 step":routineOfferSteps.Length+" steps","can run again by name");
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

        // "run <name>": this task runs a saved routine.
        AddRunCheck(delegate(RunPlan plan){
            routineRun=null;
            var r=FindRoutine(plan.Task);
            if(r==null)return null;
            if(plan.Mode==1)return "Routines repeat steps, so they run in Background or as a dry run. Guide never acts.";
            if(!String.Equals(plan.App,r.App,StringComparison.Ordinal))return "This routine was saved for "+r.App+". Choose "+r.App+" from the app list to run it.";
            routineRun=r;plan.Task="run "+r.Name;
            return null;
        });
        AddRequestFields(delegate(RunPlan plan,Dictionary<string,object> request){
            if(routineRun==null)return;
            request["routine"]=new Dictionary<string,object>{{"name",routineRun.Name},{"plan",json.DeserializeObject(routineRun.Plan)}};
        });
        AddApprovalLine(delegate(RunPlan plan){
            // Only the task the run check matched: a declined or refused run leaves routineRun set.
            if(routineRun==null || FindRoutine(plan.Task)!=routineRun)return null;
            int n=routineRun.Steps.Length;
            return "Routine "+routineRun.Name+": "+(n==1?"1 saved step":n+" saved steps")+". Jump Master checks each control again before it acts and stops at the first one that changed.";
        });

        AddSettingsSection("Routines",660,delegate{
            routineRows=new StackPanel();
            var s=new StackPanel();
            s.Children.Add(routineRows);
            s.Children.Add(Ui.Note(RoutinesWhere+" To run one, type run and its name."));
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
        var dialog=new Window{Title="Save as routine",Owner=Floating?bubble:win,ShowInTaskbar=false,WindowStartupLocation=WindowStartupLocation.CenterOwner,
            Width=Theme.DialogWidth,SizeToContent=SizeToContent.Height,ResizeMode=ResizeMode.NoResize,UseLayoutRounding=true};
        Ui.Paint(dialog,Window.BackgroundProperty,Token.Ground);Ui.Paint(dialog,Window.ForegroundProperty,Token.Ink);
        dialog.SetResourceReference(Window.FontFamilyProperty,"FontSans");dialog.FontSize=Theme.SizeBody;
        dialog.SourceInitialized+=delegate{Chrome(dialog);};
        object app;routineOffer.TryGetValue("target",out app);
        var stack=new StackPanel{Margin=Theme.WindowPad};
        stack.Children.Add(Ui.FactLine("Routine for "+(app as string??"this app"),routineOfferSteps.Length==1?"1 step":routineOfferSteps.Length+" steps"));
        var name=Ui.TextField("Routine name",RoutineMaxName);
        var task=routineOfferTask??"";
        name.Text=task.Length>RoutineMaxName?task.Substring(0,RoutineMaxName).Trim():task;
        var field=Ui.Field("Name",name);field.Margin=Theme.NoteGap;stack.Children.Add(field);
        var steps=new StackPanel{Margin=Theme.Above};
        for(int i=0;i<routineOfferSteps.Length;i++)steps.Children.Add(Ui.Row("Step "+(i+1),routineOfferSteps[i]));
        stack.Children.Add(new ScrollViewer{MaxHeight=Theme.MenuMax,Content=steps,VerticalScrollBarVisibility=ScrollBarVisibility.Auto});
        stack.Children.Add(Ui.Row("Your words",task));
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
        list.Add(entry);
        var problem=RoutineNamesProblem(list);
        if(problem!=null)return problem;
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
            block.Children.Add(Ui.FactLine(entry.App,entry.Steps.Length==1?"1 step":entry.Steps.Length+" steps"));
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
            // No count limit: many routines are kept, and only a list too large for one file is refused.
            for(int i=0;i<40;i++)if(AddRoutine("report "+i)!=null)throw new Exception("Routine "+(i+2)+" was refused");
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
            // The offer card clears with the activity.
            ShowRoutineCard(true);Back();
            if(routineCard.Visibility==Visibility.Visible || routineOffer!=null)throw new Exception("The routine offer outlived the cleared activity");
        }finally{routineList=saved;routineRun=null;ForgetRoutineOffer();}
    }
}
