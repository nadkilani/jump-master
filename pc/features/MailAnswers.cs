using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using Microsoft.Win32;

// What needs an answer: with a mail program or a browser chosen, the words in MailRules.cs read the
// mail list on the screen, once, and show who waits for what. It is a Guide task with one more
// field: the worker (freefall_pc/features/mail_answers.py) sends the words of the list to the chosen
// model with no tools, and checks every row against the words it read. Everything here is text a
// stranger wrote, so it is shown as text only: no link, no button. The list is held by its window
// and is gone when that closes.
partial class Desktop {
    // All a mail request may carry (FIELDS in mail_answers.py): nothing of earlier tasks, no notes, no second model.
    static readonly string[] MailFieldNames={"vendor","model","key","task","context","instructions","desktop","mode","app","identity","approved",
        "base_url","key_for","model_speed","time_limit","usage_budget","exclude_apps"};
    bool mailRun;           // only while its own Run is under way
    string mailFrom="";     // the app and the service of that run, in words
    string mailBy="";
    Window mailWindow;

    void Init_MailAnswers(){
        AddApprovalLine(delegate(RunPlan plan){
            return mailRun?"Only the words of the mail list are sent, with no picture. A password, PIN or code written in a mail can be among them: only some are recognised and taken out. No mail is opened, marked or sent.":null;
        });
        On("mail_answers",e=>MailShow(e.Data));
        TaskStarting+=HideMail;
        AppClosing+=delegate{MailClose();};
        if(testing)return;
        SessionSwitchEventHandler switched=(s,e)=>win.Dispatcher.Invoke(new Action(delegate{MailLocked(e.Reason);}));
        SystemEvents.SessionSwitch+=switched;
        AppClosing+=delegate{SystemEvents.SessionSwitch-=switched;};
    }
    // The mail list is not read or sent while the PC is locked or its screen is taken away, as with hands-free (OnSession).
    void MailLocked(SessionSwitchReason reason){
        if(mailRun && Busy && (reason==SessionSwitchReason.SessionLock || reason==SessionSwitchReason.RemoteDisconnect ||
           reason==SessionSwitchReason.ConsoleDisconnect || reason==SessionSwitchReason.SessionLogoff))Stop();
    }
    // The title of the chosen app's window: in a browser, that of the page in front.
    string MailTitle(int index){
        int pid;
        if(index<=0 || index>=identities.Count || !Int32.TryParse(identities[index].Split('-')[0],out pid))return "";
        try{using(var p=Process.GetProcessById(pid))return p.MainWindowTitle??"";}catch(Exception){return "";}
    }
    void MailClose(){if(mailWindow!=null)mailWindow.Close();}
    // An older list goes when the mail is read again, and before a model is shown a whole screen.
    void HideMail(RunPlan plan){
        if(mailRun || (plan.Vendor!=0 && plan.Vendor!=7 && ScreenAt(Scope.SelectedIndex)))MailClose();
    }

    // From Run (App.cs): true when the words were taken.
    bool TryMailAnswers(string task){
        if(mailRun || Demo || live || mcpTaskId>0)return false;
        int index=Scope.SelectedIndex;
        var fit=MailRules.Fit(task,index<0?null:ScreenAt(index)?"":VideoApp(),MailTitle(index));
        if(fit==MailFit.No || RoutineRules.Match(task,routineList.Select(r=>SavedOf(r.Name,PlanOf(r))))!=null)return false;
        if(fit==MailFit.Share)Add("Issue","Share Outlook, or the browser your mail is open in, then ask again.");
        else if(cfg.Vendor==7)Add("Issue","Reading mail needs a model. Choose one in Settings, then ask again.");
        else MailRun(index);
        return true;
    }
    async void MailRun(int index){
        int before=mode;
        mailRun=true;mailFrom=AppTitle(index);mailBy=ServiceWords(cfg.Vendor);
        SetMode(1);
        try{await Run();}
        catch(Exception ex){Add("Issue",ex.Message);}
        finally{mailRun=false;if(!Busy && mode==1)SetMode(before);}
    }
    static void MailFields(Dictionary<string,object> fields){
        foreach(string name in fields.Keys.Except(MailFieldNames).ToList())fields.Remove(name);
        fields["task"]="What needs an answer";fields["context"]=fields["instructions"]="";
        fields["mail_answers"]=true;
    }

    // ---- the window
    static string MailText(Dictionary<string,object> data,string name){object v;return data.TryGetValue(name,out v)?v as string??"":"";}
    static int MailCount(Dictionary<string,object> data,string name){object v;return data.TryGetValue(name,out v) && v is int?(int)v:0;}
    void MailShow(Dictionary<string,object> data){
        MailClose();
        object list;data.TryGetValue("rows",out list);
        var rows=(list as IEnumerable??new object[0]).OfType<Dictionary<string,object>>().ToList();
        int read=MailCount(data,"read");
        var gaps=MailRules.Gaps(Flag(data,"partial"),MailCount(data,"dropped"),Flag(data,"cut"),Flag(data,"aimed"));
        var view=mailWindow=new Window{Title="What needs an answer",Width=Theme.PageWidth,Height=Math.Min(Theme.PageWidth,SystemParameters.WorkArea.Height),
            MinWidth=Theme.PracticeWidth,MinHeight=Theme.DialogWidth,WindowStartupLocation=WindowStartupLocation.CenterScreen,UseLayoutRounding=true};
        DeskStyle(view);
        // No screen capture holds the list either, as with Due this week.
        view.SourceInitialized+=delegate{SetWindowDisplayAffinity(new WindowInteropHelper(view).Handle,0x11);};
        view.Closed+=delegate{if(mailWindow==view)mailWindow=null;};
        var pane=new DockPanel{Margin=Theme.WindowPad};
        var head=new StackPanel();DeskDock(pane,head,Theme.Below);
        head.Children.Add(Ui.Text("What needs an answer",Theme.SayLarge,Token.Ink));
        head.Children.Add(DeskGap(Ui.FactLine(mailFrom,"Read at "+DateTime.Now.ToString("t")),Theme.NoteGap));
        foreach(string line in new[]{MailRules.Read(read)}.Concat(gaps)){
            var says=DueText(Theme.Body);says.Text=line;head.Children.Add(DeskGap(says,Theme.NoteGap));
        }
        if(rows.Count>0){
            var foot=Ui.Note("The rows were written by "+mailBy+". The words in quotation marks are from the mail. Read the mail before you answer.");
            foot.Margin=Theme.Above;DockPanel.SetDock(foot,Dock.Bottom);pane.Children.Add(foot);
        }
        var body=new StackPanel();
        foreach(var row in rows)body.Children.Add(MailRow(row));
        if(rows.Count==0){
            var none=DueText(Theme.Say);none.Text=MailRules.None(read,gaps.Count==0);body.Children.Add(none);
        }
        pane.Children.Add(new ScrollViewer{Content=body,VerticalScrollBarVisibility=ScrollBarVisibility.Auto});
        view.Content=pane;
        view.Show();
    }
    static FrameworkElement MailRow(Dictionary<string,object> row){
        string who=MailText(row,"who"),wants=MailText(row,"wants"),by=MailText(row,"by"),quote="\u201c"+MailText(row,"quote")+"\u201d";
        var words=new StackPanel();
        words.Children.Add(Ui.FactLine(who==""?"Sender not clear":who,by==""?"":"By: "+by));
        var strong=DueText(Theme.BodyStrong);strong.Text=wants==""?quote:wants;words.Children.Add(strong);
        if(wants!="")words.Children.Add(Ui.Note(quote));
        return Ui.Card(words);
    }

    // ---- self-test: a made-up answer of the worker. No mail program, no model.
    async Task Check_MailAnswers(){
        string savedIdentity=cfg.ScopeIdentity;
        int savedVendor=cfg.Vendor,savedScope=Scope.SelectedIndex,items=Scope.Items.Count,ids=identities.Count;
        string from=mailFrom,by=mailBy;
        Func<string> says=delegate{return String.Join(" | ",FindAll<TextBlock>(mailWindow).Where(t=>t.IsVisible).Select(t=>t.Text));};
        Func<string,bool,int,bool,Task> show=async delegate(string rows,bool partial,int dropped,bool aimed){
            Dispatch(json.Deserialize<Dictionary<string,object>>("{\"kind\":\"mail_answers\",\"text\":\"\",\"rows\":["+rows+"],\"read\":14,\"partial\":"+(partial?"true":"false")+
                ",\"dropped\":"+dropped+",\"cut\":false,\"aimed\":"+(aimed?"true":"false")+"}"));
            await Settle();
        };
        const string jane="{\"who\":\"Jane\",\"wants\":\"Confirm the room\",\"by\":\"Friday 5 pm\",\"quote\":\"can you confirm the room by Friday 5 pm\"}",
            link="{\"who\":\"\",\"wants\":\"\",\"by\":\"\",\"quote\":\"please sign at https://sign.example.test today\"}";
        try{
            Restore();Back();
            // Which words are taken, and what is asked for when they cannot be answered. Nothing starts.
            cfg.Vendor=7;
            Scope.Items.Add("notepad   \u00b7   4312");identities.Add("4312-1");
            Scope.Items.Add("olk   \u00b7   4313");identities.Add("4313-1");
            Scope.SelectedIndex=Scope.Items.Count-2;
            if(TryMailAnswers("What needs an answer?") || !TryMailAnswers("Which emails need a reply?"))throw new Exception("Mail words are not told from other words in Notepad");
            Scope.SelectedIndex=Scope.Items.Count-1;
            if(!TryMailAnswers("What needs an answer?") || TryMailAnswers("Open the newest mail") || Busy || mailWindow!=null)throw new Exception("Mail words in Outlook are not taken, or a task began");
            // What earlier tasks, notes and a second model put in a request does not go with the mail.
            var fields=new Dictionary<string,object>{{"vendor","openai"},{"app","olk"},{"task","x"},{"context","earlier"},{"instructions","mine"},{"decider","x"},{"app_notes","x"},{"time_limit",120}};
            MailFields(fields);
            if(String.Join(" ",fields.Keys.OrderBy(k=>k,StringComparer.Ordinal))!="app context instructions mail_answers task time_limit vendor" ||
               fields["context"] as string!="" || fields["instructions"] as string!="")throw new Exception("A mail request carries more than the mail: "+String.Join(" ",fields.Keys));

            mailFrom="Outlook";mailBy="OpenAI";
            await show(jane+","+link,true,1,true);
            string all=says();
            foreach(string part in new[]{"Read 14 messages that were on the screen. Older ones were not read","Part of the list","Part of the answer","seems to give orders to an assistant",
                "Jane \u00b7 By: Friday 5 pm","Confirm the room","\u201ccan you confirm the room by Friday 5 pm\u201d","Sender not clear","\u201cplease sign at https://sign.example.test today\u201d","written by OpenAI"})
                if(!all.Contains(part))throw new Exception("The mail list does not say \""+part+"\": "+all);
            // A mail can be pressed nowhere.
            if(FindAll<Button>(mailWindow).Any(b=>b.IsVisible) || FindAll<TextBlock>(mailWindow).Any(t=>t.Inlines.OfType<System.Windows.Documents.Hyperlink>().Any()))
                throw new Exception("Something in the mail list can be pressed");
            string palette=Theme.Current.Name;
            try{
                foreach(string p in new[]{"dark","light"}){Theme.Use(p);await Settle();Snapshot(Theme.Look+"-"+p+"-mail-answers",mailWindow);}
            }finally{Theme.Use(palette);}

            var first=mailWindow;
            await show("",false,0,false);
            if(first==mailWindow || !says().Contains("None of these 14 messages seems to ask for an answer."))throw new Exception("An empty list says: "+says());
            await show("",true,0,false);
            if(says().Contains("None of") || !says().Contains("not everything could be checked"))throw new Exception("A partial reading sounds complete: "+says());

            HideMail(new RunPlan{Vendor=1});
            if(mailWindow==null)throw new Exception("The mail list closed for a task in one app");
            Scope.SelectedIndex=0;HideMail(new RunPlan{Vendor=1});
            if(mailWindow!=null)throw new Exception("The mail list stayed on a screen shared with a model");

            // The PC is locked while the list is read. The demo's task stands in for the reading.
            cfg.Vendor=0;Prompt.Clear();Back();
            var running=Run();
            mailRun=true;
            if(!Busy)throw new Exception("The demo did not start");
            MailLocked(SessionSwitchReason.SessionUnlock);
            bool early=cancelled;
            MailLocked(SessionSwitchReason.SessionLock);
            bool stopped=cancelled;
            await running;
            if(early || !stopped || Busy)throw new Exception("Locking the PC does not stop the reading, or unlocking it does");
        }finally{
            MailClose();
            mailRun=false;mailFrom=from;mailBy=by;cfg.Vendor=savedVendor;
            Scope.SelectedIndex=savedScope;
            while(Scope.Items.Count>items)Scope.Items.RemoveAt(Scope.Items.Count-1);
            while(identities.Count>ids)identities.RemoveAt(identities.Count-1);
            cfg.ScopeIdentity=savedIdentity;Prompt.Clear();Back();
        }
    }
}
