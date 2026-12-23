using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Interop;

// "Fill in this form from my CV": the person picks a file, the model says once what it answers of the form in the chosen
// app, and a window lists each field with its value to correct or untick. Nothing is typed before "Fill in": that starts an
// ordinary task in the same app with exactly these values, under the same approvals as any other, and it is told not to
// submit. The first half is the task of a table from the screen (ScreenTable.cs) with the question in freefall_pc/form.py.
partial class Desktop {
    bool tableForm;               // the last such task was about a form
    string formApp="",formFrom="";   // the app instance it was read from, and its name
    List<FormItem> formItems=new List<FormItem>();
    Window formWindow;
    Button formGo;
    TextBlock formSaid;
    int formBack=-1;              // while its values are typed: the mode the person had
    string formTask="";
    bool formStarted;

    void Init_Form(){
        On("form_fields",e=>FormShow(e.Data));
        AppClosing+=FormClose;ConversationCleared+=FormClose;
        TaskStarting+=delegate(RunPlan plan){
            if(formBack>=0){formStarted=true;FormSay("Typing. You can stop it on the home screen or with Esc twice.");}   // the list stays, to compare or to try again
            else if(tableRun || (plan.Vendor!=0 && plan.Vendor!=7 && ScreenAt(Scope.SelectedIndex)))FormClose();
        };
        // Also after a pause and Resume. Later than what else happens at the end of a task, which puts its words back in the task field.
        TaskEnded+=r=>{
            if(formBack<0 || r.Task!=formTask)return;
            if(paused){FormSay("Paused. Resume on the home screen to go on.");return;}
            string said=FormRules.Over(r.Outcome,usage.Paused!=null);
            win.Dispatcher.BeginInvoke(new Action(delegate{FormOver(said);}));
        };
    }
    void FormSay(string text){if(formWindow!=null)formSaid.Text=text;}
    // It ended, or never began: the person's own mode is back, and the long words are not left in the task field.
    void FormOver(string said){
        if(formBack<0)return;
        int back=formBack;formBack=-1;
        if(mode==2)SetMode(back);
        if(Prompt.Text.Trim()==formTask)Prompt.Clear();
        if(usageInterrupted==formTask){usageInterrupted=null;UsageShow();}   // started again from the list, not by Allow more
        FormSay(said);FormCount();
    }
    void FormClose(){if(formWindow!=null)formWindow.Close();}

    // From Run (App.cs): true when the words were taken.
    bool TryForm(string task){
        if(tableRun || formBack>=0 || Demo || live || mcpTaskId>0 || (handoffRunIdentity!=null && task==(handoffRunTask??"").Trim()))return false;
        int index=Scope.SelectedIndex;
        var fit=FormRules.Fit(task,index<0?null:ScreenAt(index)?"":VideoApp());
        if(fit==TableFit.No || RoutineRules.Match(task,routineList.Select(r=>SavedOf(r.Name,PlanOf(r))))!=null)return false;
        if(fit==TableFit.Share)Add("Issue","Choose the app that shows the form, not the whole screen, then ask again.");
        else if(cfg.Vendor==0 || cfg.Vendor==7)Add("Issue","Filling in a form from a file needs a model. Choose one in Settings, then ask again.");
        else{
            string file=ChosenFile(index,task,"Choose the file with the answers","nothing was read");
            if(file!=null){var t=TableRun(index,task,false,false,file,false,true);}
        }
        return true;
    }

    // ---- the window
    void FormShow(Dictionary<string,object> data){
        object value;
        string problem=Field(data,"problem");
        if(!String.IsNullOrEmpty(problem)){Add("Issue",problem);return;}
        data.TryGetValue("items",out value);
        var items=(value as IEnumerable??new object[0]).Cast<object>().OfType<Dictionary<string,object>>().Select(d=>{
            object check;d.TryGetValue("check",out check);
            return new FormItem{Name=Field(d,"field")??"",Value=Field(d,"value")??"",Where=Field(d,"where")??"",Check=TableTexts(check)};
        }).Where(i=>i.Name!="").ToList();
        if(items.Count==0)return;
        FormClose();
        formItems=items;formFrom=tableFrom;formApp=tableApp;
        data.TryGetValue("missing",out value);
        int pages=(int)(UsageInt(data,"pages")??0);
        var view=formWindow=new Window{Title="Fill in this form",Width=Math.Min(Theme.PageWidth,SystemParameters.WorkArea.Width),
            Height=Math.Min(Theme.PageWidth,SystemParameters.WorkArea.Height),MinWidth=Theme.PracticeWidth,MinHeight=Theme.DialogWidth,
            WindowStartupLocation=WindowStartupLocation.CenterScreen,UseLayoutRounding=true};
        DeskStyle(view);
        // No screen capture holds the list, as with Due this week.
        view.SourceInitialized+=delegate{SetWindowDisplayAffinity(new WindowInteropHelper(view).Handle,0x11);};
        view.Closed+=delegate{if(formWindow==view){formWindow=null;formGo=null;formItems=new List<FormItem>();}};
        var pane=new DockPanel{Margin=Theme.WindowPad};
        var head=new StackPanel();DeskDock(pane,head,Theme.Below);
        head.Children.Add(Ui.Text("Fill in this form",Theme.SayLarge,Token.Ink));
        head.Children.Add(DeskGap(Ui.FactLine(formFrom,tableFile==null?"":Path.GetFileName(tableFile),"Nothing is filled in yet"),Theme.NoteGap));
        foreach(string note in FormRules.Notes(pages,Flag(data,"more"),Flag(data,"aimed"),TableTexts(value)))head.Children.Add(Ui.Note(note));
        var foot=new StackPanel{Margin=Theme.Above};DockPanel.SetDock(foot,Dock.Bottom);pane.Children.Add(foot);
        formGo=Ui.Primary("Fill in","Type the ticked values into the form",delegate{var t=FormFill();});
        formGo.HorizontalAlignment=HorizontalAlignment.Left;foot.Children.Add(formGo);
        formSaid=Ui.Note("Jump Master types only the ticked ones. It is told not to send the form: you do that yourself.");foot.Children.Add(formSaid);
        var list=new StackPanel();
        foreach(var item in items){
            var i=item;
            var row=new StackPanel{Margin=Theme.After};
            var name=Ui.Text(i.Name,Theme.BodyStrong,Token.Ink);name.TextWrapping=TextWrapping.Wrap;name.TextTrimming=TextTrimming.None;
            var box=new CheckBox{Content=name,IsChecked=true};
            System.Windows.Automation.AutomationProperties.SetName(box,i.Name);
            RoutedEventHandler changed=delegate{i.Take=box.IsChecked==true;FormCount();};
            box.Checked+=changed;box.Unchecked+=changed;
            row.Children.Add(box);
            var field=Ui.TextField("Value for "+i.Name,300);field.Text=i.Value;field.Margin=Theme.NoteGap;
            field.TextChanged+=delegate{i.Value=field.Text;FormCount();};
            row.Children.Add(field);
            if(i.Where!="")row.Children.Add(Ui.Note(pages==0?"In the file under "+i.Where:"Page "+i.Where));
            foreach(string note in i.Check){var look=Ui.Note("Check: "+note);Ui.Paint(look,TextBlock.ForegroundProperty,Token.Signal);row.Children.Add(look);}
            list.Children.Add(Ui.Card(row));
        }
        pane.Children.Add(new ScrollViewer{Content=list,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,HorizontalScrollBarVisibility=ScrollBarVisibility.Disabled});
        view.Content=pane;FormCount();
        view.Show();
    }
    void FormCount(){
        if(formGo==null)return;
        int n=FormRules.Count(formItems);
        formGo.Content=n==1?"Fill in 1 field":"Fill in "+n+" fields";formGo.IsEnabled=n>0 && formBack<0;
    }
    // Why it cannot start now, or null.
    string FormProblem(){
        int index=Scope.SelectedIndex;
        return Busy || speech!=null || reviewing || paused || replacing || usage.Paused!=null?"Something is still under way or paused. Finish it, then press this again.":
            live || liveOn || McpOpen || walkGoal!=null?"End hands-free, Live, the walkthrough or the connection of another program first.":
            Prompt.Text.Trim().Length>0?"Send or clear the words in the task field first.":
            index<=0 || index>=identities.Count || identities[index]!=formApp?"Choose "+formFrom+" as the app again. The values are for the form it showed.":
            cfg.Vendor==0 || cfg.Vendor==7?"Typing into a form needs a model. Choose one in Settings.":null;
    }
    async Task FormFill(){
        string problem=FormProblem();
        if(problem!=null){formSaid.Text=problem;return;}
        if(FormRules.Count(formItems)==0)return;
        formTask=FormRules.Task(formItems);formStarted=false;
        formBack=mode;SetMode(2);FormCount();   // Background, for this one task: never saved as the person's choice
        Prompt.Text=formTask;
        try{await Run();}catch(Exception ex){Add("Issue",ex.Message);}
        if(!formStarted)FormOver("Nothing was typed.");
    }

    // ---- self-test: a made-up answer of the worker. No model, no dialog, no other app.
    async Task Check_Form(){
        int vendor=cfg.Vendor,scope=Scope.SelectedIndex,items=Scope.Items.Count,ids=identities.Count,was=cfg.Mode;
        string identity=cfg.ScopeIdentity,from=tableFrom,file=tableFile,app=formApp,readFrom=tableApp,palette=Theme.Current.Name;int picked=0;
        checkPick=delegate{picked++;return null;};
        try{
            Restore();Back();
            Scope.Items.Add("chrome   \u00b7   4321");identities.Add("4321-1");
            Scope.SelectedIndex=Scope.Items.Count-1;
            cfg.Vendor=7;
            if(!TryForm("Fill in this form from my CV") || picked>0)throw new Exception("A file is asked for without a model");
            cfg.Vendor=1;
            if(!TryForm("Fill in this form from my CV") || TryForm("Fill in this form") || picked!=1 || Busy || formWindow!=null)throw new Exception("Words that ask for a form are not taken, others are, or a task began with no file");
            tableFrom="Chrome";tableFile=@"C:\x\cv.pdf";tableApp="4321-1";
            Dispatch(json.Deserialize<Dictionary<string,object>>("{\"kind\":\"form_fields\",\"text\":\"\",\"problem\":\"\",\"aimed\":false,\"pages\":2,\"more\":false,\"missing\":[\"Password\"],\"items\":["+
                "{\"field\":\"First name\",\"value\":\"Ann\",\"where\":\"1\",\"check\":[]},{\"field\":\"City\",\"value\":\"Lisbon\",\"where\":\"1\",\"check\":[\"More than one field has this name.\"]}]}"));
            await Settle();
            string all=String.Join(" | ",FindAll<TextBlock>(formWindow).Where(t=>t.IsVisible).Select(t=>t.Text).Reverse());   // it finds the last first
            foreach(string part in new[]{"Chrome \u00b7 cv.pdf \u00b7 Nothing is filled in yet","Left for you: Password.","First name","Page 1","Check: More than one field has this name.","Fill in 2 fields"})
                if(!all.Contains(part))throw new Exception("The form does not say \""+part+"\": "+all);
            foreach(string p in new[]{"dark","light"}){Theme.Use(p);await Settle();Snapshot(Theme.Look+"-"+p+"-form",formWindow);}
            FindAll<CheckBox>(formWindow).First(b=>System.Windows.Automation.AutomationProperties.GetName(b)=="City").IsChecked=false;
            FindAll<TextBox>(formWindow).First(t=>t.Text=="Ann").Text="Anna";
            string task=FormRules.Task(formItems);
            if(!Equals(formGo.Content,"Fill in 1 field") || !task.Contains("- \"First name\": \"Anna\"") || task.Contains("Lisbon"))throw new Exception("What would be typed: "+formGo.Content+" "+task);
            // Another app, or words of the person's own: nothing starts.
            Scope.SelectedIndex=0;formGo.RaiseEvent(new RoutedEventArgs(ButtonBase.ClickEvent));
            if(Busy || !formSaid.Text.StartsWith("Choose Chrome"))throw new Exception("The form would be filled in elsewhere: "+formSaid.Text);
            Scope.SelectedIndex=Scope.Items.Count-1;Prompt.Text="mine";await FormFill();
            if(Busy || Prompt.Text!="mine" || !formSaid.Text.Contains("task field"))throw new Exception("The person's own words are lost: "+Prompt.Text);
            // Declined: the window stays, the words and the mode do not.
            Prompt.Clear();SetMode(1);arranging=true;
            try{await FormFill();}finally{arranging=false;}
            if(Busy || formWindow==null || Prompt.Text!="" || mode!=1 || cfg.Mode!=1 || !formGo.IsEnabled || formSaid.Text!="Nothing was typed.")throw new Exception("After a form that did not start: "+Prompt.Text+", mode "+mode+", "+formSaid.Text);
            // Paused, then ended for good: the list and the person's mode are back only at the end.
            formTask="typed";formBack=1;SetMode(2);Prompt.Text="typed";paused=true;
            Raise(TaskEnded,new TaskResult{Task="typed",Mode=2,Answer="",Outcome="stopped"});
            await Settle();
            if(mode!=2 || cfg.Mode!=1 || formBack!=1 || !formSaid.Text.StartsWith("Paused"))throw new Exception("A paused form lost its mode: "+mode+", "+formSaid.Text);
            paused=false;
            Raise(TaskEnded,new TaskResult{Task="typed",Mode=2,Answer="",Outcome="done"});
            await Settle();
            if(mode!=1 || cfg.Mode!=1 || formBack!=-1 || Prompt.Text!="" || !formSaid.Text.StartsWith("Finished"))throw new Exception("After a form: mode "+mode+", "+formSaid.Text+", "+Prompt.Text);
        }finally{
            checkPick=null;FormClose();tableFile=file;tableFrom=from;tableApp=readFrom;formApp=app;formBack=-1;formTask="";paused=false;Theme.Use(palette);cfg.Vendor=vendor;Scope.SelectedIndex=scope;
            while(Scope.Items.Count>items)Scope.Items.RemoveAt(Scope.Items.Count-1);
            while(identities.Count>ids)identities.RemoveAt(identities.Count-1);
            cfg.ScopeIdentity=identity;cfg.Mode=was;SetMode(was);Prompt.Clear();Back();
        }
    }
}
