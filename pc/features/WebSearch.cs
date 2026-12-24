using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

// One sentence in, a finished table out. A sentence in the home screen's task box that is a
// search of the web (WebSearchRules.cs, decided on this PC) is planned and searched in browsers
// of its own after one approval, and ends as the table of the Desks window (Desks.cs).
//
// The approval names a number of searches, a time and a service. They are a ceiling: the plan is
// cut to the number, and one that opened a page or names an address the person did not type waits
// in the boxes to be read. With any other service, address, key, check or custom instructions in
// Settings than the ones agreed to, nothing starts and the plan waits in the boxes.
partial class Desktop {
    sealed class WebSearchRun {
        public string Sentence;
        public int AtOnce, Minutes;
        public Desk Planner;
    }
    WebSearchRun webSearch;     // agreed to, and still being planned
    string deskOnlyLook="";     // added to the task of the desks being started now (DesksBegin)
    bool webOnScreen;           // the person chose to do this one on screen
    FrameworkElement webCard; TextBlock webNote; Button webGo, webScreen;

    void Init_WebSearch(){
        webNote=Ui.FactLine("");webNote.VerticalAlignment=VerticalAlignment.Center;
        webGo=Ui.Secondary("Search the web","Look this up in signed-out browsers. You are asked first",delegate{WebSearchStart(Prompt.Text.Trim());});
        webScreen=Ui.Plain("Do it on screen instead","Do this as a task in the shared app, not as a web search",async delegate{
            webOnScreen=true;
            try{await Run();}finally{webOnScreen=false;}
        });
        var row=new DockPanel();
        foreach(var b in new[]{webGo,webScreen}){DockPanel.SetDock(b,Dock.Right);row.Children.Add(b);}
        row.Children.Add(webNote);
        webCard=Ui.Card(row);webCard.Visibility=Visibility.Collapsed;
        AddDashboardCard(485,delegate{return webCard;});
        Prompt.TextChanged+=delegate{WebSearchShow();};
        TaskField.IsVisibleChanged+=delegate{WebSearchShow();};   // a task, Live or a pause began or ended
        SettingsSaved+=WebSearchShow;ScopeChanged+=WebSearchShow;
    }
    WebSearchFit WebSearchFitOf(string text){
        if(Floating || live || mcpTaskId>0 || walkGoal!=null)return WebSearchFit.No;   // only the home screen's own box
        var apps=Enumerable.Range(0,Math.Min(Scope.Items.Count,identities.Count)).Where(i=>!ScreenAt(i))
            .Select(i=>Scope.Items[i].ToString().Split(new[]{"   ·   "},StringSplitOptions.None)[0]);
        var fit=WebSearchRules.Match(text,apps);
        // The demo and Local commands have no model to search with, and a saved routine keeps its own words.
        if(fit==WebSearchFit.Yes && (Demo || cfg.Vendor==7 || RoutineRules.Match(text,routineList.Select(r=>SavedOf(r.Name,PlanOf(r))))!=null))
            return WebSearchFit.Maybe;
        return fit;
    }
    // Nothing shows until there is such a sentence. What Enter will do is said before it is pressed.
    void WebSearchShow(){
        if(webCard==null)return;
        var fit=TaskField.Visibility!=Visibility.Visible || paused?WebSearchFit.No:WebSearchFitOf(Prompt.Text);
        webCard.Visibility=Show(fit!=WebSearchFit.No);
        ShowExamples();
        webNote.Text=fit==WebSearchFit.Yes?"Enter asks you first, then searches the web. Your apps are not used.":"This can be looked up on the web without your apps.";
        webGo.Visibility=Show(fit==WebSearchFit.Maybe);
        webScreen.Visibility=Show(fit==WebSearchFit.Yes);
        Dashboard.Visibility=Show(Dashboard.Children.OfType<UIElement>().Any(c=>c.Visibility==Visibility.Visible));
    }
    // From Run (App.cs): true when the sentence was taken, whatever the person then answered.
    bool TryWebSearch(string task){
        if(webOnScreen){webOnScreen=false;return false;}
        if(WebSearchFitOf(task)!=WebSearchFit.Yes)return false;
        WebSearchStart(task);
        return true;
    }
    void WebSearchStart(string sentence){
        if(closing || sessionLocked || sentence=="")return;
        string problem=UpdateCommandBusy() || UpdateCommandReviewing() || savingUpdate || mcpTaskId>0?UpdateWait.Busy:
            desks.Any(d=>d.Active || d.State==DeskWaiting)?"Searches are already running. Wait for them or stop them, then search again.":
            PrivateTask(new RunPlan{Task=sentence,Scope="",App="",Identity="",Mode=2,Vendor=cfg.Vendor})??DeskReady();   // Request privacy holds here too
        if(problem!=null){Add("Issue",WebSearchRules.Plain(problem));return;}   // the sentence stays in the box
        int v=cfg.Vendor, most=WebSearchRules.MostSearches, atOnce=Math.Max(1,Math.Min(Math.Min(DeskRules.MostAtOnce,most),cfg.DeskCount));
        int minutes=DeskRules.Minutes.Contains(cfg.DeskMinutes)?cfg.DeskMinutes:DeskRules.Minutes[1];
        // What is typed in the Desks window gives way to the plan, so the yes covers that too.
        string draft=deskWindow!=null && deskForm.Visibility==Visibility.Visible && new[]{deskTask,deskLines,deskColumns}.Any(b=>b.Text.Trim()!="")?
            "\n\nThis replaces what is typed in the window where the table appears.":"";
        Button accept;
        var review=Approval(sentence,Ui.Facts("Up to "+most+" searches",WebSearchRules.MostMinutes(most,atOnce,minutes)+" minutes of work at most",Names[v]+" "+RunModel(v)),
            WebSearchRules.Agreement(atOnce,minutes,DeskDisclosure(1))+draft,"Search the web",out accept);
        review.Width=Theme.PageWidth;   // wide enough that all of it, and the buttons, fit a laptop screen
        DeskSpareBegin();
        bool agreed=false;
        reviewing=true;consentWindow=review;   // as every approval: nothing else starts meanwhile, and Stop closes it
        try{agreed=review.ShowDialog()==true;}finally{reviewing=false;consentWindow=null;}
        if(!agreed || closing || sessionLocked){DeskSpareDrop();return;}
        Prompt.Clear();
        OpenDesks();
        deskTask.Text=sentence;deskLines.Clear();deskColumns.Clear();
        var run=webSearch=new WebSearchRun{Sentence=sentence,AtOnce=atOnce,Minutes=minutes};
        DesksPlanBegin(WebSearchRules.Goal(sentence,DateTime.Now),WebSearchRules.PlanMinutes*60,false);
        run.Planner=desks.LastOrDefault(d=>d.Plan);
        if(webSearch==run)DeskSay("Next","The searches start by themselves when the plan is ready.");
    }
    // The planning desk ended (DeskEnd). Its plan is in the boxes when it gave one; the searches
    // start from there, within what was agreed. Stopped, closed or without a plan, nothing starts.
    void WebSearchPlanned(Desk d){
        var run=webSearch;
        if(run==null || (run.Planner!=null && run.Planner!=d))return;
        webSearch=null;
        if(closing || deskWindow==null)return;
        if(d.State!=DeskFinished){
            DeskSay(d.State==DeskFailed?"Nothing was searched, because there is no plan. Your words are in the first box.":null);
            return;
        }
        string task=deskTask.Text.Trim();
        var lines=DeskRules.Lines(deskLines.Text);
        var columns=DeskSheet.Columns(deskColumns.Text);
        string problem=DeskRules.Problem(task,lines)??DeskSheet.Problem(columns);
        string[] safe=null;
        if(problem==null){
            safe=WebSearchRules.Safe(run.Sentence,task,columns,lines);
            problem=d.Steps>0?"The plan was not made from your words alone, so none started. Read the plan, then start it.":
                safe==null?"The plan holds a web address that you did not type, so none started. Read the plan, then start it.":
                WebSearchAgreed(d.Use)?DeskReady():"Settings changed while the searches were planned, so none started. Read the plan, then start it.";
        }
        if(problem!=null){DeskSay(WebSearchRules.Plain(problem));return;}
        var kept=safe.Take(WebSearchRules.MostSearches).ToArray();
        deskLines.Text=String.Join("\r\n",kept);
        // A table of its own: the plan's tile goes, and so do the rows of an earlier search that was planned the same.
        foreach(var old in desks.Where(o=>o.Ended).ToArray()){
            desks.Remove(old);
            if(old.Row!=null)deskRows.Children.Remove(old.Row);
        }
        deskOnlyLook=WebSearchRules.OnlyLook;
        try{DesksBegin(task,kept,columns,run.AtOnce,run.Minutes*60);}finally{deskOnlyLook="";}
        DeskSay("Left out",WebSearchRules.LeftOut(safe));
    }
    // From DesksShow: the Desks window's own words, as searches for a person who came from the home screen.
    void WebSearchWords(bool done){
        bool ours=webSearch!=null || (desks.Count>0 && desks.All(d=>(d.Task??"").EndsWith(WebSearchRules.OnlyLook,StringComparison.Ordinal)));
        string stop=ours?"Stop all":"Stop all desks";
        deskStopAll.Content=stop;System.Windows.Automation.AutomationProperties.SetName(deskStopAll,stop);
        deskClosing.Text=ours?WebSearchRules.Plain(DeskClosingWords):DeskClosingWords;
        if(!ours)return;
        deskFacts.Text=WebSearchRules.Plain(deskFacts.Text);
        if(done)deskDoing.Text=WebSearchRules.Plain(DeskDoneWords());
    }
    // Whether the searches would send to whom, and as what, the person agreed to: the service, the
    // model, its address and key, who checks the steps, and the custom instructions that go along.
    bool WebSearchAgreed(DeskModelUse then){
        var now=DeskUseNow();
        Func<DeskModelUse,string> fields=u=>json.Serialize(DeskModelNames.Select(n=>u.Fields.ContainsKey(n)?u.Fields[n]:null).ToArray());
        return now.Vendor==then.Vendor && now.Model==then.Model && now.Key==then.Key && now.Checker==then.Checker &&
            fields(now)==fields(then) && now.Instructions==then.Instructions;
    }

    // ---- self-test
    const string WebCheckSentence="hotel in lisbon 12 to 15 february under $200 a night";
    // Starts something that asks, and answers the approval from inside its own wait. False when nothing was asked.
    async Task<bool> WebSearchAsked(Action start,Action<Window> answer){
        bool asked=false;
        var reply=win.Dispatcher.BeginInvoke(System.Windows.Threading.DispatcherPriority.ApplicationIdle,new Action(delegate{
            if(consentWindow==null)return;
            asked=true;
            // Whatever goes wrong while it is read, it does not stay open; what it should have said is then missing.
            try{answer(consentWindow);}catch(Exception e){CheckLog("web search: the approval was not read: "+e.Message);if(consentWindow!=null)consentWindow.Close();}
        }));
        try{start();}finally{reply.Abort();}
        await Settle();
        return asked;
    }
    async Task Check_WebSearch(){
        var saved=cfg;
        var kept=desks.ToArray();
        var cols=deskCols;
        string topic=deskTopic;
        bool wasEditing=deskEditing;
        System.Runtime.ExceptionServices.ExceptionDispatchInfo failure=null;
        try{
            cfg=json.Deserialize<Profile>(json.Serialize(saved));
            cfg.Vendor=VendorCustom;cfg.Addresses[VendorCustom]="http://127.0.0.1:9/v1";cfg.Models[VendorCustom]="m";cfg.Keys[VendorCustom]="";
            cfg.Checker="";cfg.Instructions="";cfg.SharedSeen=new string[0];cfg.DeskCount=2;cfg.DeskMinutes=5;
            cfg.Mode=3;cfg.DraftCheck=cfg.LocalTasksOnly=false;
            if(deskWindow!=null)deskWindow.Close();
            desks.Clear();
            Restore();Back();Prompt.Clear();
            await Settle();

            // Home: nothing new until there is such a sentence, and what Enter will do is said.
            DeskExpect(TaskField.IsVisible && !webCard.IsVisible,"the home screen shows the web search with nothing typed, or no task box");
            Prompt.Text="Open the flights tab";
            DeskExpect(webCard.Visibility!=Visibility.Visible && !TryWebSearch(Prompt.Text),"a step in an app is offered as a web search");
            Prompt.Text=WebCheckSentence;
            await Settle();
            DeskExpect(webCard.IsVisible && webScreen.IsVisible && !webGo.IsVisible && webNote.Text.StartsWith("Enter asks you first"),"a search does not say what Enter does");
            DeskExpect(!TryBlock.IsVisible,"the examples stay under the line that offers a web search");
            await LookBoth("home-web-search",win,0,true,null);
            Prompt.Text="hotel in lisbon";
            await Settle();
            DeskExpect(webGo.IsVisible && !webScreen.IsVisible && !TryWebSearch(Prompt.Text),"an unsure sentence changes what Enter does, or is not offered");
            Prompt.Clear();await Settle();
            DeskExpect(TryBlock.IsVisible && !webCard.IsVisible,"the examples do not come back when the sentence is gone");
            cfg.Vendor=7;Prompt.Text=WebCheckSentence;
            DeskExpect(!TryWebSearch(Prompt.Text) && webGo.Visibility==Visibility.Visible,"Local commands lose their own Enter to a web search");
            // The button there says what is missing, starts nothing and keeps the sentence.
            WebSearchStart(Prompt.Text);
            DeskExpect(lastError=="Searches need a model. Choose one in Settings." && Prompt.Text==WebCheckSentence && desks.Count==0 && deskWindow==null,"a search with no model says: "+lastError);
            cfg.Vendor=VendorCustom;lastError="";
            savingUpdate=true;
            try{WebSearchStart(Prompt.Text);}finally{savingUpdate=false;}
            DeskExpect(lastError==UpdateWait.Busy && desks.Count==0,"a search started while the app was busy");
            cfg.DraftCheck=cfg.LocalTasksOnly=true;
            try{WebSearchStart(Prompt.Text);}finally{cfg.DraftCheck=cfg.LocalTasksOnly=false;}
            DeskExpect(lastError.StartsWith("Only the offline demo") && desks.Count==0,"a search went past the limit to local tasks: "+lastError);
            lastError="";

            // The approval, and a no to it. It needs a browser on this PC, or the search says that one is missing.
            string exe=DeskBrowser.Find();
            if(exe==null)CheckLog("web search: no browser on this PC, so the approval was not checked");
            else{
                string heading="", said="";
                double height=0;
                bool asked=await WebSearchAsked(delegate{var ignored=Run();},page=>{
                    var texts=FindAll<TextBlock>(page).Where(t=>t.IsVisible).Select(t=>t.Text??"").ToList();
                    said=String.Join("\n",texts);heading=texts.Contains(WebCheckSentence)?WebCheckSentence:"";height=page.ActualHeight;
                    PressButton("Don\u2019t start")(page);
                });
                CheckLog("web search: its approval is "+Math.Round(height)+" high; the work area is "+Math.Round(SystemParameters.WorkArea.Height));
                DeskExpect(asked && heading!="" && said.Contains("Up to 5 searches") && said.Contains("20 minutes of work at most") && said.Contains("2 at once and up to 5 minutes of work each") &&
                    said.Contains("may ask for a person") && !said.Contains("This replaces") &&
                    said.Contains("never to book, order, pay or sign in") && said.Contains(Names[VendorCustom]+" receives") && said.Contains("signed out") &&
                    said.IndexOf("desk",StringComparison.OrdinalIgnoreCase)<0,"Enter did not ask, or the approval does not say it all: "+said);
                DeskExpect(Prompt.Text==WebCheckSentence && !Busy && !reviewing && desks.Count==0 && deskWindow==null && deskSpare==null && deskSpareWorker==null && webSearch==null,
                    "a search that was refused left something behind");
                // Do it on screen instead: the app's own first-time question, which is not about the web.
                said="";
                asked=await WebSearchAsked(delegate{webScreen.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));},page=>{
                    said=String.Join("\n",FindAll<TextBlock>(page).Where(t=>t.IsVisible).Select(t=>t.Text??""));
                    PressButton("Don\u2019t start")(page);
                });
                DeskExpect(asked && said.Contains("Jump Master will") && !said.Contains("searches") && !webOnScreen && !Busy && Prompt.Text==WebCheckSentence,"the task cannot be done on screen instead: "+said);
            }

            // The custom instructions of the yes go along, not what is saved while a search waits.
            cfg.Instructions="said before";
            DesksReadyToRun(1,600);
            var waits=new Desk{Number=1,Line="a",Task="t",Browser=new DeskBrowser{Endpoint="ws://127.0.0.1:9222/devtools/browser/abc"},Use=DeskBatchUse()};
            cfg.Instructions="said later";
            DeskExpect((string)DeskRequest(waits,"")["instructions"]=="said before" && !WebSearchAgreed(waits.Use),"a search that waited sends custom instructions saved after the yes");
            cfg.Instructions="";

            // A plan that ends without being one, or after Settings changed, or by a stop, starts nothing.
            Prompt.Clear();
            OpenDesks();
            // Words already typed in the window are not taken away without a word.
            if(exe!=null){
                deskTask.Text="a draft";
                string said="";
                bool asked=await WebSearchAsked(delegate{WebSearchStart(WebCheckSentence);},page=>{
                    said=String.Join("\n",FindAll<TextBlock>(page).Where(t=>t.IsVisible).Select(t=>t.Text??""));
                    PressButton("Don\u2019t start")(page);
                });
                DeskExpect(asked && said.Contains("This replaces what is typed in the window where the table appears") && deskTask.Text=="a draft" && desks.Count==0,"a draft in the boxes goes without a word: "+said);
            }
            int took=0;
            Func<string,string,Desk> planned=(state,answer)=>{
                desks.Clear();deskRows.Children.Clear();
                deskTask.Text=WebCheckSentence;deskLines.Clear();deskColumns.Clear();
                var d=new Desk{Number=1,Line="Plan",Task="t",State=DeskWorking,Plan=true,Result=answer,Steps=took,Use=DeskUseNow()};
                desks.Add(d);deskRows.Children.Add(DeskRow(d));
                webSearch=new WebSearchRun{Sentence=WebCheckSentence,AtOnce=2,Minutes=5,Planner=d};
                if(state=="changed"){cfg.Models[VendorCustom]="another";state=DeskFinished;}
                DeskEnd(d,state,null);
                cfg.Models[VendorCustom]="m";
                return d;
            };
            Func<string> words=()=>deskProblem==null?"":String.Join(" ",FindAll<TextBlock>(deskProblem).Select(t=>t.Text??""));
            planned(DeskFinished,"I could not find any");
            deskWindow.UpdateLayout();
            DeskExpect(desks.Count==1 && webSearch==null && deskTask.Text==WebCheckSentence && words().Contains("Nothing was searched") && deskForm.Visibility==Visibility.Visible,
                "an answer that is no plan does not say so, or loses the sentence: "+words());
            planned(DeskStopped,"");
            DeskExpect(desks.Count==1 && webSearch==null && deskTask.Text==WebCheckSentence,"a stopped plan started searches or lost the sentence");
            planned("changed","task: find the price; columns: price; items: a; b");
            deskWindow.UpdateLayout();
            DeskExpect(desks.Count==1 && webSearch==null && deskTask.Text=="find the price" && words().Contains("Settings changed"),"searches start with a model nobody agreed to: "+words());
            // Nobody reads the plan before it runs: one that a page could have steered is left to be read.
            foreach(var hostile in new[]{"task: open https://evil.example/a and report it; columns: price; items: a; b","task: find the price; columns: price; items: a; evil.example/pay",
                "task: find the price; columns: price, see evil dot example; items: a"}){
                planned(DeskFinished,hostile);
                deskWindow.UpdateLayout();
                DeskExpect(desks.Count==1 && desks[0].Plan && webSearch==null && deskLines.Text.StartsWith("a") && words().Contains("web address that you did not type"),"a plan with an address of its own starts: "+hostile+"; "+words());
            }
            took=1;planned(DeskFinished,"task: find the price; columns: price; items: a; b");took=0;
            deskWindow.UpdateLayout();
            DeskExpect(desks.Count==1 && desks[0].Plan && words().Contains("not made from your words alone"),"a plan that opened a page starts: "+words());
            // The window says search to a person who came from the home screen, and desk to everyone else.
            desks.Clear();desks.Add(new Desk{Number=1,Line="a",Task="t"+WebSearchRules.OnlyLook,State=DeskFinished,Result="b"});DesksShow();
            DeskExpect(deskDoing.Text.StartsWith("The search finished") && (string)deskStopAll.Content=="Stop all" && deskClosing.Text.Contains("every search"),"the window says desk after a web search: "+deskDoing.Text);
            desks[0].Task="t";DesksShow();
            DeskExpect(deskDoing.Text.StartsWith("The desk finished") && (string)deskStopAll.Content=="Stop all desks" && deskClosing.Text==DeskClosingWords,"the window keeps the words of a web search: "+deskDoing.Text);
            deskWindow.Close();desks.Clear();

            if(exe!=null && Environment.GetEnvironmentVariable("FREEFALL_DESK_E2E")=="1")await WebSearchCheckChain();
        }catch(Exception e){failure=System.Runtime.ExceptionServices.ExceptionDispatchInfo.Capture(e);}
        webSearch=null;webOnScreen=false;deskAhead=true;
        DesksStopAll(null);
        await DeskUntil(()=>!desks.Any(d=>d.Active),20000);
        DeskSpareDrop();
        if(deskWindow!=null)deskWindow.Close();
        desks.Clear();desks.AddRange(kept);deskCols=cols;deskTopic=topic;deskEditing=wasEditing;
        cfg=saved;lastError="";Prompt.Clear();DesksShow();Back();
        if(failure!=null)failure.Throw();
    }
    // The whole path with a scripted model, as DeskCheckChain has it: Enter, one yes, a plan of 7,
    // and 5 searches that end as a table. Then a search stopped while it is planned.
    async Task WebSearchCheckChain(){
        using(var server=new DeskCheckServer()){
            cfg.Addresses[VendorCustom]=server.Url+"/v1";
            server.Plan("done \"task: find the price of a room; columns: price; items: a; b; c; d; e; f; g\"","done \"price: 90; source: none\"");
            Prompt.Text=WebCheckSentence;
            var clock=System.Diagnostics.Stopwatch.StartNew();
            DeskExpect(await WebSearchAsked(delegate{var ignored=Run();},PressButton("Search the web")),"Enter did not ask before the web search");
            DeskExpect(Prompt.Text=="" && deskWindow!=null && desks.Count==1 && desks[0].Plan && deskDoing.Text==WebCheckSentence && deskStopAll.Visibility==Visibility.Visible,
                "a yes did not show the plan being made, with a stop");
            int most=0;
            bool ended=await DeskUntil(()=>{most=Math.Max(most,desks.Count(d=>d.Active));return webSearch==null && desks.All(d=>d.Ended);},300000);
            DeskExpect(ended,"the searches did not end: "+String.Join(", ",desks.Select(d=>d.Line+" "+d.State)));
            DeskExpect(desks.Count==5 && desks.All(d=>!d.Plan && d.State==DeskFinished && d.Task.EndsWith(WebSearchRules.OnlyLook)) && most<=2 && deskSeconds==300 && deskOnlyLook=="",
                "the searches are not the 5 agreed to, 2 at once: "+most+" at once, "+String.Join(", ",desks.Select(d=>d.Line+" "+d.State+" "+d.Problem)));
            var table=DeskTable();
            DeskExpect(table.Count==6 && table[1][0]=="a" && table[1][1]=="90" && table[5][0]=="e" && deskSave.IsVisible && Ui.Filled(deskSave) &&
                FindAll<TextBlock>(deskProblem).Any(t=>(t.Text??"").EndsWith("Not searched: f, g.")),"the table is not there with its spreadsheet button, or what was left out is not said");
            DeskExpect(deskDoing.Text.StartsWith("All 5 searches finished"),"the end of the searches says: "+deskDoing.Text);
            CheckLog("web search: from the yes to a table of 5 in "+clock.ElapsedMilliseconds+" ms, with a scripted model");

            // The same plan once more: a new table, not more rows for the old one.
            server.Plan("done \"task: find the price of a room; columns: price; items: a; b\"","done \"price: 80; source: none\"");
            Prompt.Text=WebCheckSentence;
            DeskExpect(await WebSearchAsked(delegate{var ignored=Run();},PressButton("Search the web")),"the same search again was not asked about");
            DeskExpect(await DeskUntil(()=>webSearch==null && desks.All(d=>d.Ended),300000) && desks.Count==2 && DeskTable()[1][1]=="80","rows of an earlier search stay in the table of the next: "+desks.Count);

            server.Plan("wait 2000");
            Prompt.Text=WebCheckSentence;
            DeskExpect(await WebSearchAsked(delegate{var ignored=Run();},PressButton("Search the web")),"a second search was not asked about");
            var plan=desks.LastOrDefault(d=>d.Plan);
            DeskExpect(plan!=null && await DeskUntil(()=>plan.State==DeskWorking,120000),"the second plan did not get to work");
            deskWindow.Close();
            DeskExpect(await DeskUntil(()=>plan.Ended,20000) && plan.State==DeskStopped && webSearch==null && !desks.Any(d=>d.Active || d.State==DeskWaiting),
                "closing the window did not stop the plan, or searches started after it");
        }
    }
}
