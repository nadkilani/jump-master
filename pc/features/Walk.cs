using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Data;
using System.Windows.Threading;

// "Walk me through turning on dark mode": Guide, one step at a time. Each step is an ordinary Guide task with its own
// words for the model (WalkRules.cs): one short answer and one mark. When the person clicks the marked control, presses
// Next step or types, the next one is asked. Jump Master never clicks, and asks nothing without one of the three.
// The mode is Guide from the first step to the end, so that no words typed meanwhile can act; it is not saved, and the
// person's own mode comes back. The mouse is read only while a marked step waits, and only to see whether its control
// was clicked.
partial class Desktop {
    string walkGoal, walkText="";          // null: no walk. The words of the step's own task, as Run gets them
    string walkSays, walkSaid;             // the person's words for this step; the answer of the step under way
    string walkScope;                      // the app or screen it is in
    readonly List<string> walkTold=new List<string>();
    int walkBack=-1;                       // the mode to go back to, -1: none
    bool walkRun, walkStarted, walkLooking, walkDown;   // its Run is under way; that began a task; that task is under way
    bool walkBegun;                        // one of its steps ever began
    ScreenMark walkMark;                   // the control to click, while the step waits
    DateTime walkClicked=DateTime.MaxValue;                  // when it was clicked; the app gets a moment to change
    static readonly TimeSpan WalkSettle=TimeSpan.FromMilliseconds(1500);
    readonly DispatcherTimer walkWatch=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(30)};
    readonly DispatcherTimer walkIdle=new DispatcherTimer{Interval=TimeSpan.FromMinutes(20)};
    TextBlock walkFacts;
    Button walkNext;
    FrameworkElement walkCard;

    bool WalkStep(RunPlan plan){return walkGoal!=null && plan.Mode==1 && !plan.Live && plan.Task==walkText;}

    void Init_Walk(){
        walkFacts=Ui.FactLine();
        walkNext=WalkButton();
        walkCard=Ui.Card(WalkRow(walkFacts,walkNext,WalkStop()));walkCard.Visibility=Visibility.Collapsed;
        AddDashboardCard(535,delegate{return walkCard;});
        AddCompanionCard(535,delegate{
            var facts=Ui.FactLine();facts.SetBinding(TextBlock.TextProperty,new Binding("Text"){Source=walkFacts});
            var next=WalkButton();next.SetBinding(UIElement.IsEnabledProperty,new Binding("IsEnabled"){Source=walkNext});
            var row=WalkRow(facts,next,WalkStop());row.SetBinding(UIElement.VisibilityProperty,new Binding("Visibility"){Source=walkCard});
            return row;
        });
        AddRequestFields(delegate(RunPlan plan,Dictionary<string,object> fields){if(WalkStep(plan))fields["task"]=WalkRules.Ask(walkGoal,walkTold,walkSays,cfg.Marks);});
        AddApprovalLine(delegate(RunPlan plan){return WalkStep(plan)?"You do every step yourself. After each one, when you click what is marked or ask for the next step, a new picture is sent.":null;});
        TaskStarting+=delegate(RunPlan plan){
            if(walkGoal==null)return;
            if(!WalkStep(plan)){WalkForget();return;}   // something else began; the mode comes back after it
            walkStarted=walkBegun=walkLooking=true;walkSaid=null;WalkWait(null);walkIdle.Stop();WalkShow();
        };
        On("reply",e=>{if(walkLooking)walkSaid=(walkSaid==null?"":walkSaid+" ")+e.Text;});
        // After Marks.cs has drawn it: a quick click counts while the answer still comes in.
        On("mark",e=>{if(walkLooking)WalkWait(WalkTarget());});
        TaskEnded+=delegate(TaskResult r){WalkEnded(r);WalkRestore();};
        // The list of apps is read again each time it opens: the same app is no change.
        ScopeChanged+=delegate{if(!listing && WalkScope()!=walkScope)WalkOver("another app or screen was chosen");};
        SettingsSaved+=delegate{WalkOver("the settings were changed");};
        ConversationCleared+=WalkEnd;HomeReset+=WalkEnd;AppClosing+=WalkForget;
        MarksCleared+=delegate{if(!walkRun && WalkUnmarked()){WalkWait(null);WalkShow();}};
        walkIdle.Tick+=delegate{if(Prompt.Text.Trim()=="")WalkOver("nothing was done for 20 minutes");};
        walkWatch.Tick+=async delegate{
            if(WalkUnmarked()){WalkWait(null);WalkShow();return;}   // dismissed, or its app changed size
            bool down=Overlay.MouseDown();
            bool began=down && !walkDown;walkDown=down;
            if(began){var at=Overlay.Cursor();if(at!=null)WalkPress(at.X,at.Y,DateTime.UtcNow);}
            if(WalkDue(DateTime.UtcNow))await WalkGo();
        };
    }
    static FrameworkElement WalkRow(TextBlock facts,Button next,Button stop){
        var row=new DockPanel();
        DockPanel.SetDock(stop,Dock.Right);row.Children.Add(stop);
        DockPanel.SetDock(next,Dock.Right);next.Margin=Theme.After;row.Children.Add(next);
        row.Children.Add(facts);
        return row;
    }
    Button WalkButton(){return Ui.Secondary("Next step","Look at the app again and show the next step",async delegate{await WalkGo();});}
    Button WalkStop(){return Ui.Secondary("End","End the walkthrough",delegate{if(!walkLooking)WalkEnd();});}

    // From Run (App.cs): true when the words were taken. While a walk is under way it takes all of them.
    bool TryWalk(string task){
        if(walkRun)return false;
        // The mode comes back when that task has ended, never in the middle of a Run.
        if(Demo || live || liveOn || mcpTaskId>0 || replaying){WalkForget();return false;}
        if(walkGoal!=null && WalkRules.IsEnd(task)){Prompt.Clear();WalkEnd();Add("Jump Master","The walkthrough is over.");return true;}
        string goal=WalkRules.Goal(task);
        if(goal!=null && RoutineRules.Match(task,routineList.Select(r=>SavedOf(r.Name,PlanOf(r))))!=null)goal=null;
        if(goal==null && walkGoal==null)return false;
        if(goal==null){var step=WalkAsk(task,WalkRules.IsNext(task)?null:task);return true;}
        if(cfg.Vendor==0 || cfg.Vendor==7){Add("Issue","A walkthrough needs a model. Choose one in Settings, then ask again.");return true;}
        if(Scope.SelectedIndex<0){Add("Issue","Choose the app or screen where you want to do this, then ask again.");return true;}
        if(McpOpen){Add("Issue","Close the connection of the other program first, then ask again.");return true;}
        WalkEnd();
        walkGoal=goal;walkScope=WalkScope();walkBegun=false;walkBack=mode;SetMode(1,false);
        var first=WalkAsk(task,null);
        return true;
    }
    // One step. `typed`: what goes back into the task field when it does not begin. `says`: words for the model.
    async Task WalkAsk(string typed,string says){
        // Its app has closed, and the list fell back to the whole desktop: that was not chosen.
        if(WalkScope()!=walkScope){Prompt.Text=typed;WalkOver("its app is not the chosen one any more");return;}
        if(walkTold.Count>=WalkRules.MostSteps){Add("Jump Master","That was "+WalkRules.MostSteps+" steps. Ask again to go on from here.");WalkEnd();return;}
        // Words of its own, which no other feature takes.
        walkText=says!=null?WalkRules.NextWords+": "+says:walkTold.Count==0?"Step 1: "+walkGoal:WalkRules.NextWords;
        string words=Prompt.Text=walkText;
        walkSays=says;walkRun=true;walkStarted=false;
        try{await Run();}catch(Exception e){Add("Issue",e.Message);}
        finally{walkRun=false;}
        if(Prompt.Text==words)Prompt.Text=walkStarted?"":typed;   // Next step asks again, not these words
        // Declined, or refused by another check. Without a first step there is no walk.
        if(!walkBegun)WalkEnd();
        else WalkShow();
    }
    async Task WalkGo(){
        if(walkGoal==null || walkRun || Busy || paused || reviewing || speech!=null || live || liveOn){WalkShow();return;}
        string draft=Prompt.Text;
        if(draft.Trim()!="" && !WalkRules.IsNext(draft)){WalkShow();Add("Jump Master","Send or clear the words in the task field, then ask for the next step.");return;}
        await WalkAsk("",null);
    }
    void WalkEnded(TaskResult r){
        if(!walkLooking)return;
        walkLooking=false;
        if(walkGoal==null)return;
        ForgetGuideTargets();   // no offer to press it
        walkIdle.Start();
        var target=WalkTarget();
        // `replacing`: words typed in the companion stopped the step, and come next (Companion.cs SubmitBar).
        var turn=WalkRules.After(r.Outcome,walkSaid,screenMarks.Count>0,usage.Paused!=null || replacing);
        if(turn==WalkTurn.Over){WalkEnd();return;}
        if(turn==WalkTurn.Again){WalkWait(null);WalkShow();return;}
        if(String.IsNullOrWhiteSpace(walkSaid)){
            walkSaid="(no words were shown)";
            Add("Jump Master","This step came without words. Steps that ask for a password or a code are not shown. Do that in the app yourself, then ask for the next step.");
        }
        walkTold.Add(walkSaid);
        foreach(var m in screenMarks)m.Keep=true;   // until the step is done
        if(target!=walkMark && walkClicked==DateTime.MaxValue)WalkWait(target);
        WalkShow();
    }
    void WalkEnd(){WalkForget();WalkRestore();}
    // It ends by itself: said, because the next words typed are an ordinary task again.
    void WalkOver(string why){
        if(walkGoal==null)return;
        WalkEnd();
        Add("Jump Master","The walkthrough is over: "+why+". The mode is "+ModeNames[mode]+" again.");
    }
    string WalkScope(){int i=Scope.SelectedIndex;return i>=0 && i<identities.Count?identities[i]:"";}
    void WalkForget(){
        if(walkGoal==null)return;
        if(usageInterrupted==walkText)usageInterrupted=null;
        if(Prompt.Text==walkText)Prompt.Clear();
        walkGoal=null;walkText="";walkTold.Clear();WalkWait(null);walkIdle.Stop();
        if(!walkLooking)RemoveMarks();
        WalkShow();
    }
    void WalkRestore(){
        if(walkGoal!=null || walkBack<0 || Busy)return;
        int back=walkBack;walkBack=-1;
        if(mode==1)SetMode(back,false);
    }
    // From SetMode: true for a mode that is not to be saved. Another mode is the person's own choice, and ends the walk.
    bool WalkMode(int n){
        if(walkBack<0)return false;
        if(n==1)return true;
        walkBack=-1;WalkForget();
        return false;
    }
    // From the mode menu: Guide chosen during a walk stays.
    void WalkKeepGuide(){if(walkBack>=0 && !Demo){walkBack=1;cfg.Mode=1;SaveProfile();}}

    // ---- the click that says a step is done
    ScreenMark WalkTarget(){return screenMarks.Count(m=>m.Shape=="step")==1?screenMarks.First(m=>m.Shape=="step"):null;}
    void WalkWait(ScreenMark mark){
        walkMark=mark;walkClicked=DateTime.MaxValue;
        if(mark==null){walkWatch.Stop();return;}
        walkDown=Overlay.MouseDown();walkWatch.Start();
    }
    // The mark is gone and was not clicked. A click can close its window or move it, and still counts.
    bool WalkUnmarked(){return walkMark!=null && walkClicked==DateTime.MaxValue && !screenMarks.Contains(walkMark);}
    void WalkPress(double x,double y,DateTime now){
        if(walkMark==null)return;
        // Another click while the app changes, such as the second of two: wait again.
        if(walkClicked!=DateTime.MaxValue){walkClicked=now;return;}
        if(!screenMarks.Contains(walkMark) || !walkMark.View.IsVisible)return;   // hidden under another app
        // The companion, or on a whole screen Jump Master itself, can lie over the control.
        int under=Overlay.ProcessOf(Overlay.RootAt((int)x,(int)y));
        if(walkMark.Hwnd==IntPtr.Zero?under==SelfPid:under!=walkMark.Pid)return;
        var window=walkMark.Hwnd==IntPtr.Zero?walkMark.Window:Overlay.Rect(walkMark.Hwnd);
        double scale=MonitorMap.ScaleAt(MonitorsNow(),window);
        if(WalkRules.On(MarkGeometry.Follow(walkMark.At,walkMark.Window,walkMark.Scale,window,scale),x,y,Theme.S6*scale))walkClicked=now;
    }
    bool WalkDue(DateTime now){
        if(walkMark==null || Busy || walkRun || walkClicked==DateTime.MaxValue || now-walkClicked<WalkSettle)return false;
        WalkWait(null);
        return true;
    }
    void WalkShow(){
        if(walkCard==null)return;
        if(walkGoal!=null){
            int n=Math.Max(1,walkTold.Count+(walkLooking?1:0));
            walkFacts.Text=Ui.Facts("Step "+n,walkGoal,walkLooking?"looking at the app":walkMark!=null?"click what is marked":"ask for the next step when it is done");
        }
        walkNext.IsEnabled=!walkLooking;
        walkCard.Visibility=Show(walkGoal!=null);
        Fill(Dashboard,dashboardSlots);
        Dashboard.Visibility=Show(Dashboard.Children.OfType<UIElement>().Any(c=>c.Visibility==Visibility.Visible));
    }

    // ---- self-test: made-up answers over the practice window. No model, and the mouse is not read.
    async Task Check_Walk(){
        int vendor=cfg.Vendor,saved=cfg.Mode,was=mode;string palette=Theme.Current.Name;bool marks=cfg.Marks;
        try{
            Restore();Back();
            cfg.Vendor=7;cfg.Marks=true;
            if(TryWalk("Turn on dark mode") || !TryWalk("Walk me through turning on dark mode") || walkGoal!=null || Busy)throw new Exception("A walkthrough began without a model, or other words were taken");
            cfg.Vendor=vendor;
            SetMode(3,false);
            // As TryWalk begins it: Guide until the end, never saved.
            walkGoal="making the chart blue";walkText=WalkRules.NextWords;walkScope=WalkScope();walkBack=mode;
            cfg.Vendor=1;cfg.Mode=3;SetMode(1);   // the offline demo saves no mode
            int kept=cfg.Mode;cfg.Mode=saved;cfg.Vendor=vendor;
            if(mode!=1 || kept!=3)throw new Exception("The walkthrough's mode was saved: "+kept);
            Raise(ScopeChanged);
            if(walkGoal==null)throw new Exception("Reading the list of apps again ended the walkthrough");
            var region=await PracticeUp();
            var plan=new RunPlan{Task=walkText,Mode=1,Vendor=1,App="",Identity=markScope==null?"":markScope.Identity,Scope=""};
            var fields=new Dictionary<string,object>{{"task",walkText}};
            foreach(var fill in requestHooks)fill(plan,fields);
            if(!((string)fields["task"]).Contains("What I want: making the chart blue\nThis is step 1."))throw new Exception("The step's own words are not sent: "+fields["task"]);
            Action<string,string> said=delegate(string text,string outcome){walkLooking=true;walkSaid=text;WalkEnded(new TaskResult{Task=walkText,Mode=1,Answer=text,Outcome=outcome});WalkRestore();walkWatch.Stop();};
            SendMark("step",InFrame(practiceStyle,region),1,"Click here",null);
            said("Click the chart style button.","done");
            await Pause();
            if(walkMark==null || walkCard.Visibility!=Visibility.Visible || !walkFacts.Text.Contains("Step 1") || !walkFacts.Text.Contains("click what is marked") || mode!=1)throw new Exception("The first step does not wait for its click: "+walkFacts.Text);
            foreach(string p in new[]{"dark","light"}){Theme.Use(p);await Settle();Snapshot(Theme.Look+"-"+p+"-walk",win);}
            practice.Activate();await Pause();
            var other=practiceInsert.PointToScreen(new Point(practiceInsert.ActualWidth/2,practiceInsert.ActualHeight/2));
            var on=practiceStyle.PointToScreen(new Point(practiceStyle.ActualWidth/2,practiceStyle.ActualHeight/2));
            var now=DateTime.UtcNow;
            WalkPress(other.X,other.Y,now);
            if(WalkDue(now+WalkSettle))throw new Exception("A click beside the mark counts as the step");
            WalkPress(on.X,on.Y,now);WalkPress(on.X,on.Y,now+TimeSpan.FromSeconds(1));   // a double click
            if(WalkDue(now+WalkSettle) || !WalkDue(now+TimeSpan.FromSeconds(1)+WalkSettle) || WalkDue(now+WalkSettle+WalkSettle))throw new Exception("The next step does not wait for the app, or comes twice");
            // Its click closes the dialog the control is in.
            WalkWait(walkMark??WalkTarget());WalkPress(on.X,on.Y,now);walkWatch.Stop();RemoveMarks();
            if(walkMark==null || !WalkDue(now+WalkSettle))throw new Exception("A click that closes the window is lost");
            // A box is a place to type: its click says nothing.
            SendMark("box",InFrame(practiceFormat,region),0,"Type here",null);
            said("Type a name.","done");
            if(walkMark!=null || !walkFacts.Text.Contains("Step 2") || !walkFacts.Text.Contains("ask for the next step"))throw new Exception("A click in a text field counts as the step: "+walkFacts.Text);
            Prompt.Text="my own words";await WalkGo();
            if(Busy || Prompt.Text!="my own words")throw new Exception("Next step took the person's own words");
            Prompt.Clear();
            // Refused before it began: the words stay, and the walk only when it had begun.
            walkScope="closed";await WalkAsk("try again","try again");
            if(walkGoal!=null || mode!=3 || Busy || Prompt.Text!="try again")throw new Exception("The walkthrough went on in another app: "+Prompt.Text+", mode "+mode);
            Prompt.Clear();
            foreach(bool begun in new[]{true,false}){
                walkGoal="making the chart blue";walkScope=WalkScope();walkBack=3;SetMode(1);
                walkBegun=begun;replacing=true;
                try{await WalkAsk("try again","try again");}finally{replacing=false;}
                if(Prompt.Text!="try again" || Busy || (walkGoal!=null)!=begun || mode!=(begun?1:3))throw new Exception("A step that did not begin: "+Prompt.Text+", mode "+mode);
                Prompt.Clear();
            }
            walkGoal="making the chart blue";walkText=WalkRules.NextWords;walkTold.AddRange(new[]{"a","b"});walkBack=mode;SetMode(1);
            // Other words in the companion stop the step: they are its answer, still in Guide.
            replacing=true;try{said(null,"stopped");}finally{replacing=false;}
            if(walkGoal==null || mode!=1)throw new Exception("Words typed while a step loads ended the walkthrough");
            // A failure keeps the walk, and Guide with it.
            said(null,"failed");
            if(walkGoal==null || mode!=1 || walkTold.Count!=2)throw new Exception("A step that failed ended the walkthrough, or counts");
            RemoveMarks();said("Done: the chart is blue.","done");
            if(walkGoal!=null || walkCard.Visibility==Visibility.Visible || screenMarks.Count!=0 || mode!=3 || cfg.Mode!=saved)throw new Exception("The walkthrough did not end, or the mode did not come back: "+mode);
            // Stop between two steps ends it too, and so does choosing another mode.
            walkGoal="a";walkBack=mode;SetMode(1);Stop();
            if(walkGoal!=null || mode!=3)throw new Exception("Stop between two steps leaves the walkthrough on");
            walkGoal="a";walkBack=mode;SetMode(1);SetMode(2,false);
            if(walkGoal!=null || mode!=2 || walkBack!=-1)throw new Exception("Another mode leaves the walkthrough on");
        }finally{cfg.Vendor=vendor;cfg.Mode=saved;cfg.Marks=marks;walkLooking=false;WalkEnd();SetMode(was,false);Theme.Use(palette);Prompt.Clear();PracticeDown();Back();}
    }
}
