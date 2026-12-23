using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Input;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Media;
using System.Windows.Shapes;
using System.Windows.Threading;

// JumpMaster.exe --check: drives the app with the offline demo, asserts what it
// does and how it looks, and writes <look>-<palette>-<state>.png snapshots and
// check.log in the working folder. pc/verify.ps1 runs it on the Windows runner.
partial class Desktop {
    const int HomeWords=40, CompanionWords=12;   // first-screen budgets, DESIGN.md section 4
    const int ConsentWords=30;                   // the first-time dialog for an app, buttons included

    static void CheckLog(string line){File.AppendAllText("check.log",line+Environment.NewLine);}
    // The failure first (CI shows the start of check.log), then what was logged before it.
    static void CheckFailed(Exception e){
        string before=File.Exists("check.log")?File.ReadAllText("check.log"):"";
        File.WriteAllText("check.log","FAILED "+e+Environment.NewLine+Environment.NewLine+before);
    }

    async Task SelfTest(){
        if(File.Exists("check.log"))File.Delete("check.log");
        string first=Theme.Current.Name, second=first=="dark"?"light":"dark";
        CheckLog("look "+Theme.Look+", startup palette "+first);
        await Pass(first,true);
        await Pass(second,false);
        // The checks start where they always have: the first screen, with the demo's activity under it.
        demoRan=false;ShowHome();
        await RunChecks();
        CheckLog("passed");
    }

    // One palette: every snapshot state. The first pass also runs the behaviour checks.
    async Task Pass(string palette,bool full){
        Theme.Use(palette);
        Chrome(win);
        CheckTokens();
        Restore();Back();
        await Settle();
        Look("home-idle",win,HomeWords,true);
        homeHeight=win.ActualHeight;
        FieldEdges();

        Edit();
        await Settle();
        Look("settings-top",win,0,true);
        // The end of every section, as after pressing More settings: Look checks them all.
        moreToggle.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        await Settle();
        if(!moreSettings)throw new Exception("More settings did not open");
        Prefs.ScrollToEnd();
        await Settle();
        Look("settings-end",win,0,true);
        Prefs.ScrollToHome();
        if(full){
            Vendor.SelectedIndex=5;
            if(!Model.IsEnabled || Secret.IsEnabled)throw new Exception("Local settings failed");
        }
        Back();

        Compact();
        await Settle();
        Look("companion",bubble,CompanionWords,true);
        CheckIdleBar();
        if(full){
            if(!SendKey(Key.Enter,ModifierKeys.None) || !SendKey(Key.Enter,ModifierKeys.Control) || SendKey(Key.Enter,ModifierKeys.Shift))
                throw new Exception("Shift + Enter must edit the companion draft");
            draft.Text="  ";
            await SubmitBar();
            if(submit.IsEnabled || Busy || draft.Text!="  ")throw new Exception("Blank companion submission");
            draft.Clear();
            // At the old 3,000 UTF-16 unit limit, just the emoji fitted.
            // That prefix passed Live's 2,000 code point limit on its own.
            string pasted=String.Concat(Enumerable.Repeat("\U0001F680",1500))+"\r\nDo not click";
            draft.SelectAll();draft.SelectedText=pasted;
            if(draft.MaxLength!=0 || !draft.AcceptsReturn || draft.Text!=pasted || Prompt.Text!=pasted)
                throw new Exception("The companion lost the end of a pasted request");
            string previousError=lastError;
            await SubmitBar();
            if(Busy || draft.Text!=pasted || !draftWarning.IsVisible || !draftWarning.Text.Contains("3,000") || lastError!=previousError)
                throw new Exception("A long task did not stay editable");
            draft.Text="scroll down";
            if(draftWarning.IsVisible)throw new Exception("A replacement warning survived an edit");
            await SubmitBar();
            if(!finished || failed || !response.Contains("Would scroll down."))throw new Exception("Companion submission failed: "+response);
            await Settle();
            if(!openReply.IsVisible || !openReply.Focus())throw new Exception("Reply is not keyboard accessible");
            NewChat();
        }
        Restore();

        // The first-time dialog for an app, as Run builds it for Notepad in Background with OpenAI:
        // the app as the title, one sentence, Esc twice, two buttons.
        if(full){
            if(ServiceWords(1)!="OpenAI" || ServiceWords(3)!="Google Gemini" || ServiceWords(5)!="a model on this PC")
                throw new Exception("The first-time dialog names a service by more than its plain name");
            if(!ConsentSentence("Notepad",false,false,"OpenAI").Contains("It will not click or type") ||
               !ConsentSentence("Notepad",true,true,"Google Gemini").Contains("hears and sees goes to Google Gemini") ||
               !ConsentSentence("Notepad",true,false,null).Contains("Nothing it sees leaves this PC"))
                throw new Exception("The first-time dialog does not say what Jump Master does and who receives it");
        }
        Button accept;
        string consent=ConsentSentence("Notepad",Acting(2),false,ServiceWords(1));
        var review=Approval("Notepad",null,consent,"Share Notepad",out accept);
        review.Show();
        await Settle();
        Look("approval",review,ConsentWords,true);
        if(!FindAll<Button>(review).Any(b=>b.IsDefault && b.IsCancel && b.Tag as string==Ui.RoleSecondary))
            throw new Exception("The safe choice in the approval dialog is not the default bordered button");
        if(System.Windows.Automation.AutomationProperties.GetName(review)!="Notepad. "+consent)throw new Exception("A screen reader is not told what is asked: "+System.Windows.Automation.AutomationProperties.GetName(review));
        // The same two choices as before; no process number and no model id on show.
        int choices=FindAll<Button>(review).Count(b=>b.IsVisible);
        var shown=FindAll<TextBlock>(review).Where(t=>t.IsVisible).Select(t=>t.Text??"").ToList();
        if(choices!=2)throw new Exception("The first-time dialog has "+choices+" buttons, want 2");
        if(shown.Any(t=>System.Text.RegularExpressions.Regex.IsMatch(t,@"(^|\s)\d+(\s|$)")) || shown.Any(t=>t.Contains(Models[1])))
            throw new Exception("The first-time dialog shows a process number or a model id: "+String.Join(" | ",shown));
        review.Close();

        // The single-use review of one action (Session.cs): one filled button, and declining closes it.
        var region=json.Deserialize<Dictionary<string,object>>("{\"region\":[110.0,120.0,440.0,200.0]}");
        ReviewAction("Fixture","Send draft\n\nVisible fields\nTo: recipient@example.test","test",(System.Collections.IList)region["region"],seconds:600);
        await Settle();
        string reviewName=Theme.Look+"-"+Theme.Current.Name+"-review";
        Snapshot(reviewName,actionReview);
        int reviewFilled=FindAll<Button>(actionReview).Count(b=>b.IsVisible && Ui.Filled(b));
        if(reviewFilled!=1)throw new Exception(reviewName+": "+reviewFilled+" filled buttons in view, want 1");
        if(FindAll<Button>(actionReview).Single(b=>b.IsDefault).Content as string!="Decline")throw new Exception("Enter does not decline a review");
        // The heading is the step as a question; the fields stay under it; the note says what doing nothing does.
        var reviewTexts=FindAll<TextBlock>(actionReview).Where(t=>t.IsVisible).Select(t=>t.Text??"").ToList();
        if(!reviewTexts.Contains("Send draft?") || !reviewTexts.Contains("Visible fields\nTo: recipient@example.test") ||
           !reviewTexts.Any(t=>t.EndsWith("If you do nothing, this is declined in 10 minutes.")) ||
           FindAll<Button>(actionReview).Count(b=>b.IsVisible)!=3 ||
           new[]{"Stop task","Decline","Allow once"}.Any(label=>!reviewTexts.Contains(label)))
            throw new Exception(reviewName+": the review does not ask the step as a question with the same three buttons: "+String.Join(" | ",reviewTexts));
        string saidReview=System.Windows.Automation.AutomationProperties.GetName(actionReview);
        if(!saidReview.StartsWith("Send draft? Fixture. Visible fields") || !saidReview.EndsWith("declined in 10 minutes."))throw new Exception("A screen reader is not told what the review asks: "+saidReview);
        Decide(false);
        if(reviewing || challenge!=null || actionReview!=null)throw new Exception("Review did not close.");

        if(full){Mark(120,120,"Name");ClearMark();}

        if(full){
            // Pause stops the worker and keeps the task; Stop then discards it (Session.cs).
            var running=Run();PauseOrResume();await running;
            if(!paused || Busy)throw new Exception("Pause did not stop worker.");
            Stop();
            if(paused)throw new Exception("Paused stop failed.");
        }

        await LookLive();

        if(full){
            await Run();
            if(!finished || failed)throw new Exception("Demo failed");
            await Settle();
            DemoResultShown();
            Look("home-done",win,0,true);
            SameHeight("home-done");
            // Running: caught before the worker's first line, so it is the same every time.
            var pending=Run();
            Look("home-running",win,0,false);
            SameHeight("home-running");
            RunningHasNoField();
            if(KeyBlock.IsVisible)throw new Exception("home-running: the key screen stays above the running demo");
            Stop();await pending;
            if(!cancelled || Busy)throw new Exception("Stop failed");
            await Run();
            if(!finished || failed)throw new Exception("Demo failed after a stop");
            // Add your key goes back to the first screen.
            Go.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await Settle();
            if(!KeyBlock.IsVisible || GoText.Text!="Get a free key" || activity)throw new Exception("Add your key after the demo did not go back to the first screen");
            await LookPillStates();
        }else{
            var pending=Run();
            Look("home-running",win,0,false);
            SameHeight("home-running");
            RunningHasNoField();
            await pending;
            if(!finished || failed)throw new Exception("Demo failed in the "+palette+" palette");
            await Settle();
            DemoResultShown();
            Look("home-done",win,0,true);
            SameHeight("home-done");
        }
    }

    // The footer under a typed task is one short line: the app in words, no process number,
    // no mode or service words.
    async Task Check_HomeFooter(){
        int savedVendor=cfg.Vendor;string savedScope=cfg.ScopeIdentity;
        try{
            cfg.Vendor=1;
            Restore();Back();
            Scope.Items.Add("notepad   ·   4312 · administrator");identities.Add("4312-1");
            Scope.SelectedIndex=Scope.Items.Count-1;
            await Settle();
            var words=FindAll<TextBlock>(Foot).Where(t=>t.IsVisible).Select(t=>t.Text??"").ToList();
            if((AppMenu.Content as string)!="notepad" || !AppMenu.IsVisible || ModeMenu.IsVisible || Provider.IsVisible)
                throw new Exception("Home footer: the app is not named in words alone: "+String.Join(" | ",words));
            if(words.Any(t=>t.Any(Char.IsDigit) || t.Contains(ModeNames[mode]) || t.Contains(Names[1])))
                throw new Exception("Home footer: a process number, the mode or the service is shown: "+String.Join(" | ",words));
        }finally{cfg.Vendor=savedVendor;cfg.ScopeIdentity=savedScope;Back();}
    }

    // A finished demo replaces the key screen: its heading, button and field are gone, the
    // task field too (adding a key is the next step), and the activity reads from its first rows:
    // at least the first two are whole inside the visible part of the list.
    void DemoResultShown(){
        if(KeyBlock.IsVisible || Headline.Text!="Demo finished" || GoText.Text!="Add your key" || !Scroll.IsVisible || Clear.IsVisible)
            throw new Exception("home-done: the key screen stays above the demo's result ("+Headline.Text+", "+GoText.Text+")");
        if(TaskField.Visibility==Visibility.Visible)throw new Exception("home-done: the task field is shown under the demo's result");
        win.UpdateLayout();
        var rows=Feed.Children.OfType<FrameworkElement>().Where(r=>r.Visibility==Visibility.Visible).Take(2).ToList();
        if(rows.Count<2)throw new Exception("home-done: the demo left fewer than two activity rows");
        if(resultLine.IsVisible)throw new Exception("home-done: a line repeats what the heading and the rows say: "+resultLine.Text);
        double end=rows[0].TranslatePoint(new Point(rows[0].ActualWidth,0),Scroll).X;
        if(Scroll.ComputedVerticalScrollBarVisibility==Visibility.Visible && end>Scroll.ViewportWidth-Theme.S2+0.5)
            throw new Exception("home-done: the rows end at "+end+", against the scroll bar at "+Scroll.ViewportWidth);
        foreach(var row in rows){
            double top=row.TranslatePoint(new Point(),Scroll).Y, bottom=top+row.ActualHeight;
            if(top<-0.5 || bottom>Scroll.ViewportHeight+0.5)
                throw new Exception("home-done: an activity row is cut off ("+top.ToString("0.#")+" to "+bottom.ToString("0.#")+" in a list "+Scroll.ViewportHeight.ToString("0.#")+" high)");
        }
    }
    // While the demo runs nothing can be typed: the task field gives its room to the activity.
    void RunningHasNoField(){
        if(TaskField.Visibility==Visibility.Visible)throw new Exception("home-running: the disabled task field is shown while the demo runs");
    }
    // The main window keeps the height it had before anything ran (DESIGN.md: controls keep
    // their size and place between screens).
    double homeHeight;
    void SameHeight(string state){
        if(Math.Abs(win.ActualHeight-homeHeight)>1)throw new Exception(state+": the window is "+win.ActualHeight+" px tall, "+homeHeight+" before anything ran");
    }

    static async Task Settle(){await Dispatcher.Yield(DispatcherPriority.ApplicationIdle);}

    // Live on the home screen and in the companion's working bar, with no session and no
    // worker: a silent WAV microphone and a null speaker (the seams Check_Live uses), what
    // was heard and said as the worker sends it, two steps, and fixed meter levels.
    async Task LookLive(){
        Restore();Back();
        var savedMic=newLiveMicrophone;var savedSpeaker=newLiveSpeaker;
        bool savedTried=cfg.LiveTried, savedSpeak=cfg.LiveSpeak;
        try{
            cfg.LiveTried=false;cfg.LiveSpeak=true;
            newLiveMicrophone=delegate{return new WavMicrophone(new byte[0],false);};
            newLiveSpeaker=delegate{return new NullSpeaker();};
            OpenLive();
            if(!liveOn || liveWord!="Listening")throw new Exception("The Live look did not open Live");
            if(Hotkey.Text!="Starting Live")throw new Exception("Missing Live startup feedback");
            Dispatch(new Dictionary<string,object>{{"kind","live_timing"},{"stage","worker_ready"}});
            if(Hotkey.Text!="Connecting to the screen")throw new Exception("Missing screen connection feedback");
            Dispatch(new Dictionary<string,object>{{"kind","live_timing"},{"stage","client_connected"}});
            if(Hotkey.Text!="Connecting to "+LiveName)throw new Exception("Missing provider connection feedback");
            Dispatch(new Dictionary<string,object>{{"kind","live_timing"},{"stage","live_on"}});
            if(ConnectionStep!="")throw new Exception("Stale connection feedback");
            Dispatch(new Dictionary<string,object>{{"kind","live_text"},{"role","user"},{"text","Open Notepad and write a shopping list"},{"final",true}});
            Dispatch(new Dictionary<string,object>{{"kind","live_text"},{"role","agent"},{"text","Opening Notepad."},{"final",true}});
            Add("Action","Opened Notepad");Add("Action","Typed \u201Cshopping list\u201D");
            double[] levels={.3,.75,1,.45,.8};
            for(int i=0;i<levels.Length;i++)liveLevels[i]=levels[i];
            LiveMeterDraw(LiveMeter);
            Status.Text=LiveSharing(0,"");
            // The first session says how to stop; later ones do not, and a spoken reply is not shown.
            ShowHome();
            if(Hotkey.Text!="Esc twice stops everything")throw new Exception("Live: the first session does not say how to stop");
            cfg.LiveTried=true;liveFirstSession=false;
            ShowHome();
            await Settle();
            if(SaidYou.Text!="\u201COpen Notepad and write a shopping list\u201D" || SaidReply.Text!="Opening Notepad." || !Said.IsVisible)throw new Exception("Live: what was heard and said is not on the home screen");
            if(!SaidYou.IsVisible || SaidReply.IsVisible || Hotkey.Text!="")throw new Exception("Live: the home screen says more than the last thing heard");
            LiveOneEdge();
            if(TaskField.IsVisible || TryBlock.IsVisible || !MuteLive.IsVisible || GoText.Text!="Stop" || (string)Go.ToolTip!="Stop" || System.Windows.Automation.AutomationProperties.GetName(Go)!="Stop")throw new Exception("Live: the home screen is not in its Live state");
            Look("home-live",win,0,false,new FrameworkElement[]{Status,Dot,Go,LiveMeter});
            SameHeight("home-live");
            cfg.LiveSpeak=false;ShowHome();
            if(!SaidReply.IsVisible)throw new Exception("Live: a reply that is not spoken is not shown");
            cfg.LiveSpeak=true;ShowHome();

            Compact();
            SetBarAside(true);
            LiveMeterDraw(workMeter);
            await PillSettled();
            if(!workBar.IsVisible || barBody.IsVisible || workState.Text!="Listening")throw new Exception("Live: the companion does not show the pill");
            if(!workApp.IsVisible || workApp.Text!=SharedName() || workApp.Text=="")throw new Exception("Live: the pill does not name what is shared: "+workApp.Text);
            if(!workLine.Text.Contains("shopping list"))throw new Exception("Live: the pill does not show what was heard: "+workLine.Text);
            if(!workMute.IsVisible || !workEnd.IsVisible || (string)workEnd.Content!="Stop" || (string)workEnd.ToolTip!="Stop live voice" ||
               System.Windows.Automation.AutomationProperties.GetName(workEnd)!="Stop live voice" || workResume.IsVisible)
                throw new Exception("Live: the pill's controls are not the microphone and Stop");
            LookPill("companion-live",true);
            CheckPillPlace(false);
            // Mute with the pointer on the pill: nothing moves under it.
            pillHeld=true;
            double muteX=workMute.TranslatePoint(new Point(),bubble).X;
            try{ToggleLiveMute();await PillSettled();}finally{pillHeld=false;}
            if(Math.Abs(muteX-workMute.TranslatePoint(new Point(),bubble).X)>1)throw new Exception("Mute moved under the pointer");
            if(workState.Text!="Muted" || workMeter.IsVisible || workApp.Text!=SharedName()+" still shared" ||
               !Status.Text.Contains("Mic off") || Headline.Text!="Muted" ||
               System.Windows.Automation.AutomationProperties.GetName(workMute)!="Unmute microphone")
                throw new Exception("Muting must update both windows before the next meter tick");
            ShowWorkBar();await PillSettled();
            LookPill("companion-muted",true);
            ToggleLiveMute();await PillSettled();
            if(workState.Text!="Listening" || !workMeter.IsVisible || !Status.Text.Contains("your voice") ||
               !workLine.Text.Contains("shopping list"))throw new Exception("Unmuting did not restore the conversation");
            await CheckPillClear();
            SetBarAside(false);
            Restore();
        }finally{
            CloseLive();
            newLiveMicrophone=savedMic;newLiveSpeaker=savedSpeaker;
            cfg.LiveTried=savedTried;cfg.LiveSpeak=savedSpeak;liveFirstSession=false;
            Back();
        }
        if(liveOn || LiveMeter.IsVisible || Said.IsVisible || !TryBlock.IsVisible)throw new Exception("Live: the home screen did not go back to its first state");
    }

    // During Live the home screen has one left edge: what you said (quoted, muted) and every
    // step start where the heading starts, with no label column and no rule between them.
    // The labels stay as accessible names.
    void LiveOneEdge(){
        var heading=(FrameworkElement)VisualTreeHelper.GetParent(Headline);
        double edge=heading.TranslatePoint(new Point(),win).X;
        var lines=new List<FrameworkElement>{SaidYou};
        foreach(var row in Feed.Children.OfType<Border>()){
            if(row.BorderThickness!=Theme.NoBorder)throw new Exception("Live: an activity row still has a rule");
            var g=(Grid)row.Child;
            if(g.Children[0].IsVisible)throw new Exception("Live: an activity row still shows its label");
            lines.Add((FrameworkElement)g.Children[1]);
        }
        foreach(var line in lines){
            double x=line.TranslatePoint(new Point(),win).X;
            if(Math.Abs(x-edge)>1)throw new Exception("Live: \""+((TextBlock)line).Text+"\" starts at "+x+", the heading at "+edge);
        }
        if(lines.Count<3 || !System.Windows.Automation.AutomationProperties.GetName(lines[1]).StartsWith("Step: "))
            throw new Exception("Live: a step line lost its label as its accessible name");
        if(System.Windows.Automation.AutomationProperties.GetName(SaidYou)!="You: "+SaidYou.Text ||
           ((SolidColorBrush)SaidYou.Foreground).Color!=Theme.Current.InkSoft.Color)
            throw new Exception("Live: what you said is not muted or not named as yours");
    }

    // Working and done on the pill. A demo task stands in for Drive: SetBarAside gives it the
    // pill, as TaskStarting does for a Drive task. Caught before the worker's first line.
    async Task LookPillStates(){
        Compact();
        await Settle();
        var running=Run();
        SetBarAside(true);
        GlideFinish();
        if(!Busy || workState.Text!="Working" || workApp.Text!=SharedName() || workApp.Text=="" ||
           workMute.IsVisible || workResume.IsVisible || !workEnd.IsVisible || (string)workEnd.Content!="Stop")
            throw new Exception("While working, the pill does not show the state, what is shared and one stop control: "+workState.Text+" · "+workApp.Text);
        LookPill("companion-working",true);
        Stop();await running;
        if(barAside || workBar.IsVisible)throw new Exception("After Stop the pill did not give way to the idle bar at once");
        // Done: the result line in the pill's own place and height, then the idle bar.
        SetBarAside(true);
        EndPill(new TaskResult{Task="t",Outcome="done",Answer="Saved the shopping list in Notepad."});
        await PillSettled();
        if(!workBar.IsVisible || workState.Text!="Done" || workLine.Text!="Saved the shopping list in Notepad." ||
           workEnd.IsVisible || !pillLinger.IsEnabled)
            throw new Exception("Done, the pill does not show the result for a few seconds");
        LookPill("companion-done",false);
        PillLingerEnd();
        if(barAside || pillDone || workBar.IsVisible || !barBody.IsVisible)throw new Exception("After a finished task the idle bar did not come back");
        Restore();
        await Settle();
    }

    // Snapshot a state and check its looks: one filled button, the word budget,
    // and where the signal colour is allowed.
    void Look(string state,Window window,int budget,bool idle){Look(state,window,budget,idle,null);}
    // live: the elements allowed the signal colour while live (the main window: the status
    // line, its dot and Go). One of them must be a filled button in the signal colour.
    void Look(string state,Window window,int budget,bool idle,FrameworkElement[] live){
        string name=Theme.Look+"-"+Theme.Current.Name+"-"+state;
        Snapshot(name,window);
        int filled=FindAll<Button>(window).Count(b=>b.IsVisible && Ui.Filled(b));
        if(filled!=1)throw new Exception(name+": "+filled+" filled buttons in view, want 1");
        int words=Words(window);
        CheckLog(name+": "+words+" words"+(budget>0?" (budget "+budget+")":""));
        if(budget>0 && words>budget)throw new Exception(name+": "+words+" words, over the budget of "+budget);
        var signal=SignalUsers(window);
        if(idle && signal.Count>0)throw new Exception(name+": the signal colour is used with nothing live, by "+Describe(signal));
        if(!idle){
            var allowed=live??new FrameworkElement[]{Status,Dot,Go};
            var stray=signal.Where(e=>!allowed.Any(a=>a==e || a.IsAncestorOf(e))).ToList();
            if(stray.Count>0)throw new Exception(name+": the signal colour is used by more than the status line, the meter and Stop: "+Describe(stray));
            bool stop=allowed.OfType<Button>().Any(b=>b.IsVisible && b.Tag as string==Ui.RoleLive);
            if(!stop || (allowed.Contains(Status) && !signal.Contains(Status)))throw new Exception(name+": the status line and Stop do not show the signal colour while live");
        }
    }

    // The same state in the dark and the light palette, for windows the two passes do not open.
    async Task LookBoth(string state,Window window,int budget,bool idle,FrameworkElement[] live){
        string first=Theme.Current.Name;
        try{
            foreach(var palette in new[]{"dark","light"}){
                Theme.Use(palette);await Settle();
                Look(state,window,budget,idle,live);
            }
        }finally{Theme.Use(first);}
    }

    // The pill (Companion.cs ShowWorkBar): a capsule 48 high and 240 to 420 wide, no filled
    // button (Stop and End are quiet outlined buttons at least 32 high), the word budget, and
    // the signal colour only on the meter or the state dot, and only while something is live.
    void LookPill(string state,bool live){
        GlideFinish();
        string name=Theme.Look+"-"+Theme.Current.Name+"-"+state;
        Snapshot(name,bubble);
        int filled=FindAll<Button>(bubble).Count(b=>b.IsVisible && Ui.Filled(b));
        if(filled!=0)throw new Exception(name+": "+filled+" filled buttons on the pill, want none");
        int words=Words(bubble);
        CheckLog(name+": "+words+" words (budget "+CompanionWords+"), "+card.ActualWidth.ToString("0")+" wide");
        if(words>CompanionWords)throw new Exception(name+": "+words+" words, over the budget of "+CompanionWords);
        if(card.ActualWidth<Theme.PillMinWidth-0.5 || card.ActualWidth>Theme.PillMaxWidth+0.5)
            throw new Exception(name+": the pill is "+card.ActualWidth+" wide, not "+Theme.PillMinWidth+" to "+Theme.PillMaxWidth);
        if(Math.Abs(card.ActualHeight-Theme.PillHeight)>0.5 || Math.Abs(card.CornerRadius.TopLeft-card.ActualHeight/2)>0.5)
            throw new Exception(name+": the pill is not a capsule "+Theme.PillHeight+" high: "+card.ActualHeight);
        // The line has the whole width its text needs: nothing that would fit ends in an ellipsis.
        if(workLine.IsVisible){
            var whole=new TextBlock{Text=workLine.Text,FontFamily=workLine.FontFamily,FontSize=workLine.FontSize,FontWeight=workLine.FontWeight};
            whole.Measure(new Size(Double.PositiveInfinity,Double.PositiveInfinity));
            double given=System.Windows.Controls.Primitives.LayoutInformation.GetLayoutSlot(workWords).Width-workWords.Margin.Left-workWords.Margin.Right;
            if(given<whole.DesiredSize.Width)throw new Exception(name+": the pill gives \""+workLine.Text+"\" "+given+" of the "+whole.DesiredSize.Width+" it needs");
        }
        double middle=card.TranslatePoint(new Point(card.ActualWidth/2,0),bubble).X;
        if(Math.Abs(middle-bubble.ActualWidth/2)>1)throw new Exception(name+": the pill is not centred in its window");
        foreach(var b in new[]{workEnd,workMute,workUndo,workResume})
            if(b.IsVisible && b.ActualHeight<Theme.PillButton-0.5)throw new Exception(name+": a pill button is under "+Theme.PillButton+" high");
        var signal=SignalUsers(bubble);
        var stray=signal.Where(e=>e!=workDot && !workMeter.IsAncestorOf(e) && e!=workMeter).ToList();
        if(stray.Count>0)throw new Exception(name+": the signal colour is used by more than the meter and the dot: "+Describe(stray));
        if(live!=(signal.Count>0))throw new Exception(name+(live?": nothing on the pill shows the signal colour while live":": the signal colour shows with nothing live"));
    }
    // The pill's window sits centred on its work area, at the bottom or the top (DisplayLayout.Pill).
    void CheckPillPlace(bool top){
        if(pillTop!=top)throw new Exception("The pill is "+(pillTop?"at the top":"at the bottom")+", want the "+(top?"top":"bottom"));
        var want=DockAt(bubble.Width,bubble.ActualHeight);
        if(Math.Abs(bubble.Left-want.X)>1 || Math.Abs(bubble.Top-want.Y)>1)
            throw new Exception("The pill is at "+bubble.Left+", "+bubble.Top+", want "+want);
    }
    // A planned click under the pill: it slides to the top centre and says it is clear only
    // once it has stopped there; a click elsewhere brings it back to the bottom.
    async Task CheckPillClear(){
        var box=Overlay.Rect(new System.Windows.Interop.WindowInteropHelper(bubble).Handle);
        if(box==null)return;
        var under=new List<object>{new List<object>{box.CenterX,box.CenterY}};
        var answers=new List<bool>();
        MoveBarClear(under,answers.Add);
        for(int i=0;i<60 && answers.Count==0;i++)await Task.Delay(16);
        if(answers.Count!=1 || !answers[0])throw new Exception("The pill did not clear a click under it");
        await PillSettled();
        CheckPillPlace(true);
        var after=Overlay.Rect(new System.Windows.Interop.WindowInteropHelper(bubble).Handle);
        if(after!=null && after.Contains(box.CenterX,box.CenterY))throw new Exception("The pill still covers the click");
        answers.Clear();
        MoveBarClear(new List<object>{new List<object>{after==null?0:after.CenterX,after==null?0:after.CenterY}},answers.Add);
        for(int i=0;i<60 && answers.Count==0;i++)await Task.Delay(16);
        if(answers.Count!=1 || !answers[0])throw new Exception("The pill did not go back to the bottom");
        await PillSettled();
        CheckPillPlace(false);
    }
    // The idle bar: one line, 58 high, the fact line only when it says more than Ready.
    void CheckIdleBar(){
        if(optionsRule.IsVisible!=(caption.Text!="" && caption.Text!="Ready"))throw new Exception("The companion's fact line shows with "+caption.Text);
        bool empty=!openReply.IsVisible && !companionHost.Children.OfType<UIElement>().Any(c=>c.IsVisible) && !draftWarning.IsVisible;
        if(empty && !optionsRule.IsVisible && Math.Abs(card.ActualHeight-Theme.CompanionBarHeight)>1)
            throw new Exception("The idle companion is "+card.ActualHeight+" high, want "+Theme.CompanionBarHeight);
        if(listen.IsVisible==liveBar.IsVisible && !liveOn && !recording)throw new Exception("The idle companion shows two voice buttons or none");
        if(bubble.ShowInTaskbar)throw new Exception("The companion has a taskbar button beside the tray icon");
    }

    // Every token is a resource, and every text colour reads on its background.
    void CheckTokens(){
        foreach(var t in Theme.Current.Tokens())
            if(!(Application.Current.Resources[t.Key] is SolidColorBrush))throw new Exception("Token "+t.Key+" is not a resource");
        for(int i=0;i<Theme.TextOn.GetLength(0);i++){
            double c=Theme.Contrast(Theme.Current.Get(Theme.TextOn[i,0]).Color,Theme.Current.Get(Theme.TextOn[i,1]).Color);
            if(c<Theme.MinContrast)throw new Exception(Theme.Current.Name+": "+Theme.TextOn[i,0]+" on "+Theme.TextOn[i,1]+" is "+c.ToString("0.00")+" to 1");
        }
        for(int i=0;i<Theme.EdgeOn.GetLength(0);i++){
            double c=Theme.Contrast(Theme.Current.Get(Theme.EdgeOn[i,0]).Color,Theme.Current.Get(Theme.EdgeOn[i,1]).Color);
            if(c<Theme.MinEdgeContrast)throw new Exception(Theme.Current.Name+": the field edge on "+Theme.EdgeOn[i,1]+" is "+c.ToString("0.00")+" to 1");
        }
    }
    // Fields are drawn with the edge, not the weak rule colour (unless focused: then Ink).
    void FieldEdges(){
        var edge=Theme.Current.Edge.Color;
        var frames=new List<Tuple<string,Brush,bool>>{
            Tuple.Create("the settings search",SettingsQuery.BorderBrush,SettingsQuery.IsKeyboardFocused),
            Tuple.Create("the task field",TaskField.BorderBrush,TaskField.IsKeyboardFocusWithin)};
        var key=KeyBlock.Children[0] as Border;
        if(key!=null)frames.Add(Tuple.Create("the key field",key.BorderBrush,key.IsKeyboardFocusWithin));
        foreach(var f in frames){
            var b=f.Item2 as SolidColorBrush;
            if(!f.Item3 && (b==null || b.Color!=edge))throw new Exception(Theme.Current.Name+": "+f.Item1+" has no visible edge");
        }
    }

    // The space between two stacked elements of one window: the top of `lower` less the bottom of `upper`.
    static double GapBelow(FrameworkElement upper,FrameworkElement lower){
        var root=Window.GetWindow(upper);
        return lower.TranslatePoint(new Point(),root).Y-upper.TranslatePoint(new Point(0,upper.ActualHeight),root).Y;
    }
    // Text, or a field that follows text, has at least the row gap above it (DESIGN.md: 12 between rows).
    static void ExpectRowGap(FrameworkElement upper,FrameworkElement lower,string what){
        double gap=GapBelow(upper,lower);
        if(gap<Theme.S3-0.5)throw new Exception(what+" is "+gap.ToString("0.#")+" below the line above it, want "+Theme.S3);
    }
    // Two controls on one line, the second 8 or more to the right of the first.
    static void ExpectBeside(FrameworkElement left,FrameworkElement right,string what){
        double gap=right.TranslatePoint(new Point(),left).X-left.ActualWidth;
        if(gap<Theme.S2-0.5)throw new Exception(what+" is "+gap.ToString("0.#")+" to the right of the control before it, want "+Theme.S2);
    }
    // The visible text block with these words, or the field it labels.
    static TextBlock TextIn(DependencyObject root,Func<string,bool> words){
        var found=FindAll<TextBlock>(root).FirstOrDefault(t=>t.IsVisible && words(t.Text??""));
        if(found==null)throw new Exception("No text to measure in "+root.GetType().Name);
        return found;
    }
    static FrameworkElement ButtonIn(DependencyObject root,string words){
        var found=FindAll<Button>(root).FirstOrDefault(b=>b.IsVisible && (b.Content as string)==words);
        if(found==null)throw new Exception("No button "+words+" in "+root.GetType().Name);
        return found;
    }

    static List<T> FindAll<T>(DependencyObject root) where T:DependencyObject{
        var found=new List<T>();
        var stack=new Stack<DependencyObject>();stack.Push(root);
        while(stack.Count>0){
            var node=stack.Pop();
            if(node is T)found.Add((T)node);
            if(node is Visual)for(int i=0;i<VisualTreeHelper.GetChildrenCount(node);i++)stack.Push(VisualTreeHelper.GetChild(node,i));
        }
        return found;
    }
    // Visible words: text on screen, not what the person typed (text boxes are skipped).
    static int Words(Window window){
        int n=0;
        foreach(var t in FindAll<TextBlock>(window)){
            if(!t.IsVisible || IsInside<TextBoxBase>(t) || IsInside<PasswordBox>(t))continue;
            n+=(t.Text??"").Split((char[])null,StringSplitOptions.RemoveEmptyEntries).Count(w=>w.Any(Char.IsLetterOrDigit));
        }
        return n;
    }
    static bool IsInside<T>(DependencyObject e) where T:DependencyObject{
        for(var p=VisualTreeHelper.GetParent(e);p!=null;p=VisualTreeHelper.GetParent(p))if(p is T)return true;
        return false;
    }
    // Visible elements drawn with the signal colour.
    static List<FrameworkElement> SignalUsers(Window window){
        var signal=Theme.Current.Signal.Color;
        Func<Brush,bool> isSignal=b=>b is SolidColorBrush && ((SolidColorBrush)b).Color==signal;
        var users=new List<FrameworkElement>();
        foreach(var e in FindAll<FrameworkElement>(window)){
            if(!e.IsVisible)continue;
            var brushes=new List<Brush>();
            var c=e as Control; if(c!=null){brushes.Add(c.Foreground);brushes.Add(c.Background);brushes.Add(c.BorderBrush);}
            var t=e as TextBlock; if(t!=null){brushes.Add(t.Foreground);brushes.Add(t.Background);}
            var b=e as Border; if(b!=null){brushes.Add(b.Background);brushes.Add(b.BorderBrush);}
            var p=e as Panel; if(p!=null)brushes.Add(p.Background);
            var s=e as Shape; if(s!=null){brushes.Add(s.Fill);brushes.Add(s.Stroke);}
            if(brushes.Any(isSignal))users.Add(e);
        }
        return users;
    }
    static string Describe(IEnumerable<FrameworkElement> elements){
        return String.Join(", ",elements.Take(6).Select(e=>e.GetType().Name+(String.IsNullOrEmpty(e.Name)?"":" "+e.Name)));
    }
}
