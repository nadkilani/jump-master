using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using Microsoft.Win32;

// A time limit per task that the person sets and can extend (issue 28). Settings
// picks the limit (2 to 30 minutes or no limit, 2 by default; `time_limit` 0 is no
// limit, and a Live session always has none); the sharing review says how long
// the task may run and that the model gets screenshots all that time. While a task
// runs, the home screen and the companion show the time left as a figure. 30 seconds
// before the end they offer "Add 2 minutes"; at the end the next step waits 20
// seconds for it, then the task stops between steps and says which steps ran. No
// task runs past 30 minutes. The worker keeps the time (pc/freefall_pc/features/
// time_limit.py); this file shows it, asks for more, and also stops the task at once
// when the PC locks or the shared app closes.
partial class Desktop {
    public partial class Profile { public int TimeLimit=2; }   // minutes
    static readonly int[] TimeChoices={2,5,10,15,30,0};   // 0: no limit
    const int TimeCeiling=30;   // minutes, time_limit.CEILING_S
    ComboBox timeLimitBox;
    FrameworkElement timeCard, timeBarCard;
    TextBlock timeFacts, timeFigure, timeBarFacts, timeBarFigure;
    Button timeMore, timeBarMore;
    DateTime timeEnds;
    string timeState;
    bool timeCanContinue, timeShown;
    readonly DispatcherTimer timeClock=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(500)};

    // The saved limit, as one of the choices (an old or edited file gets the default).
    int TimeLimitMinutes(){return TimeChoices.Contains(cfg.TimeLimit)?cfg.TimeLimit:2;}

    void Init_TimeLimit(){
        AddSettingsSection("Time limit per task",430,delegate{
            timeLimitBox=Ui.Choice("Time limit per task",TimeChoices.Select(m=>m==0?"No limit":m+" minutes"));
            var panel=new StackPanel();panel.Children.Add(timeLimitBox);
            panel.Children.Add(Ui.Note("A longer limit sends more screenshots to the model. You can add time while a task runs, up to "+TimeCeiling+" minutes in all."));
            return panel;
        },delegate(Profile p){timeLimitBox.SelectedIndex=Math.Max(0,Array.IndexOf(TimeChoices,p.TimeLimit));},
        delegate(Profile p){p.TimeLimit=TimeChoices[Math.Max(0,timeLimitBox.SelectedIndex)];},
        delegate{return timeLimitBox.SelectedIndex>=0 && timeLimitBox.SelectedIndex<TimeChoices.Length?null:SettingProblem(timeLimitBox,"Choose a time limit per task.");});
        AddRequestFields(delegate(RunPlan plan,Dictionary<string,object> request){request["time_limit"]=plan.Live?0:TimeLimitMinutes()*60;});
        AddApprovalLine(TimeApprovalLine);
        timeCard=BuildTime(out timeFacts,out timeFigure,out timeMore);
        AddDashboardCard(480,delegate{return timeCard;});
        AddCompanionCard(480,delegate{
            timeBarCard=BuildTime(out timeBarFacts,out timeBarFigure,out timeBarMore);
            ShowTime();
            return timeBarCard;
        });
        On("time_left",TimeLeft);
        timeClock.Tick+=delegate{TimeTick();};
        TaskStarting+=delegate{timeShown=false;timeState=null;ShowTime();};
        TaskEnded+=delegate{timeShown=false;timeClock.Stop();ShowTime();};
        HomeReset+=delegate{timeShown=false;timeState=null;timeClock.Stop();ShowTime();};
        if(!testing){
            SystemEvents.SessionSwitch+=OnTimeLock;
            AppClosing+=delegate{SystemEvents.SessionSwitch-=OnTimeLock;};
        }
        ShowTime();
    }
    // In the sharing review: how long, and that screenshots go to the model all that time.
    string TimeApprovalLine(RunPlan plan){
        int m=TimeLimitMinutes();
        if(plan.Vendor==0)return null;
        if(m==0 || plan.Live)return plan.Vendor==7?"This task runs until it is done or you stop it.":
            "This task runs until it is done or you stop it, and "+Current+" receives screenshots for as long as it runs.";
        string longest=m<TimeCeiling?" You can add time while it runs, up to "+TimeCeiling+" minutes in all.":"";
        if(plan.Vendor==7)return "This task stops after "+m+" minutes."+longest;
        if(plan.Vendor==0)return null;
        return "This task can run for up to "+m+" minutes, and "+Current+" receives screenshots for as long as it runs."+longest;
    }
    FrameworkElement BuildTime(out TextBlock facts,out TextBlock figure,out Button more){
        var row=new DockPanel();
        more=Ui.Secondary("Add "+TimeLimitMinutes()+" minutes","Add time to this task",ContinueTask);more.Margin=Theme.Before;
        DockPanel.SetDock(more,Dock.Right);row.Children.Add(more);
        figure=Ui.Text("",Theme.Figure,Token.Ink);figure.Margin=Theme.Before;
        DockPanel.SetDock(figure,Dock.Right);row.Children.Add(figure);
        facts=Ui.FactLine();facts.VerticalAlignment=VerticalAlignment.Center;row.Children.Add(facts);
        return Ui.Card(row);
    }
    void TimeLeft(WorkerEvent e){
        if(!Busy)return;
        object v;
        double seconds=0;
        if(e.Data.TryGetValue("seconds",out v))try{seconds=Convert.ToDouble(v,System.Globalization.CultureInfo.InvariantCulture);}catch(Exception){}
        timeState=e.Data.TryGetValue("state",out v)?v as string:null;
        timeCanContinue=e.Data.TryGetValue("can_continue",out v) && v is bool && (bool)v;
        timeEnds=DateTime.UtcNow.AddSeconds(Math.Max(0,seconds));
        if(timeState=="ended"){
            timeShown=false;timeClock.Stop();
            if(e.Text.Length>0)Add("Time limit",e.Text);
        }else{
            timeShown=true;timeClock.Start();
        }
        ShowTime();
    }
    void ShowTime(){
        string facts=timeState=="holding"?Ui.Facts("Time is up","Steps paused until you add time"):
            timeState=="warning"?Ui.Facts("Time left","Add time or the task stops"):"Time left";
        string figure=TaskClock((timeEnds-DateTime.UtcNow).TotalSeconds);
        bool offer=timeCanContinue && (timeState=="warning" || timeState=="holding");
        string add="Add "+TimeLimitMinutes()+" minutes";
        if(timeCard!=null){
            timeFacts.Text=facts;timeFigure.Text=figure;
            timeMore.Visibility=Show(offer);timeMore.Content=add;
            timeCard.Visibility=Show(timeShown && Busy);
            Fill(Dashboard,dashboardSlots);
            Dashboard.Visibility=Show(Dashboard.Children.OfType<UIElement>().Any(c=>c.Visibility==Visibility.Visible));
        }
        if(timeBarCard!=null){
            timeBarFacts.Text=facts;timeBarFigure.Text=figure;
            timeBarMore.Visibility=Show(offer);timeBarMore.Content=add;
            timeBarCard.Visibility=Show(timeShown && Busy);
        }
    }
    void TimeTick(){
        if(!Busy || (!timeShown && !reviewing)){timeClock.Stop();return;}   // with no time limit it runs only while a step waits for an OK
        // A closed or replaced app ends the task at once, however much time is left.
        if(!TargetStillThere()){Add("Issue","The app closed, so the task stopped.");Stop();return;}
        if(reviewing)timeEnds+=timeClock.Interval;   // the time stands still while a step waits for an OK; the worker says the exact figure after it
        if(timeCard!=null){timeFigure.Text=TaskClock((timeEnds-DateTime.UtcNow).TotalSeconds);}
        if(timeBarCard!=null){timeBarFigure.Text=timeFigure.Text;}
    }
    // Add time: the same task, the same model, mode and app (none of them can change while
    // it runs), and only while the app is still the approved one.
    void ContinueTask(){
        if(!Busy || !timeCanContinue)return;
        if(!TargetStillThere()){Add("Issue","The app closed, so the task stopped.");Stop();return;}
        timeCanContinue=false;
        if(!Send("time_continue"))return;
        ShowTime();
    }
    void OnTimeLock(object sender,SessionSwitchEventArgs e){
        if(e.Reason==SessionSwitchReason.SessionLock || e.Reason==SessionSwitchReason.RemoteDisconnect ||
           e.Reason==SessionSwitchReason.ConsoleDisconnect || e.Reason==SessionSwitchReason.SessionLogoff)
            win.Dispatcher.BeginInvoke(new Action(delegate{if(Busy){Add("Issue","The PC locked, so the task stopped.");Stop();}}));
    }

    async Task Check_TimeLimit(){
        Restore();Back();
        var request=new Dictionary<string,object>();
        int saved=cfg.TimeLimit;
        try{
            cfg.TimeLimit=7;
            if(TimeLimitMinutes()!=2)throw new Exception("An unknown time limit was not replaced by the default");
            cfg.TimeLimit=10;
            foreach(var fill in requestHooks)fill(new RunPlan{Vendor=1,Mode=2},request);
            if(!request.ContainsKey("time_limit") || (int)request["time_limit"]!=600)throw new Exception("The request lacks the time limit");
            string line=TimeApprovalLine(new RunPlan{Vendor=1,Mode=2});
            if(!line.Contains("10 minutes") || !line.Contains("screenshots") || !line.Contains("30 minutes"))throw new Exception("The review does not say how long and what is sent: "+line);
            if(TimeApprovalLine(new RunPlan{Vendor=0})!=null)throw new Exception("The offline demo got a time line");
            cfg.TimeLimit=30;
            if(TimeApprovalLine(new RunPlan{Vendor=1}).Contains("add time"))throw new Exception("The longest limit offers more time");
            // No limit: offered, sent as 0, and said in the review. A Live session never has one.
            cfg.TimeLimit=0;
            if(TimeLimitMinutes()!=0)throw new Exception("No limit was not kept");
            request.Clear();
            foreach(var fill in requestHooks)fill(new RunPlan{Vendor=1,Mode=2},request);
            if(!request.ContainsKey("time_limit") || (int)request["time_limit"]!=0)throw new Exception("No limit was not sent as 0");
            if(!TimeApprovalLine(new RunPlan{Vendor=1}).Contains("until it is done"))throw new Exception("The review does not say there is no limit");
            cfg.TimeLimit=2;request.Clear();
            foreach(var fill in requestHooks)fill(new RunPlan{Vendor=1,Mode=3,Live=true},request);
            if(!request.ContainsKey("time_limit") || (int)request["time_limit"]!=0)throw new Exception("A live voice session got a time limit");
        }finally{cfg.TimeLimit=saved;}
        // Not running: no block. The figures are times, not a bar.
        TimeLeft(new WorkerEvent{Kind="time_left",Text="",Data=new Dictionary<string,object>{{"seconds",95},{"state","warning"},{"can_continue",true}}});
        if(timeCard.Visibility==Visibility.Visible)throw new Exception("The time block shows with no task");
        timeState="warning";timeCanContinue=true;timeShown=true;timeEnds=DateTime.UtcNow.AddSeconds(95);
        ShowTime();
        if(timeFigure.Text!="1:35" && timeFigure.Text!="1:34")throw new Exception("Bad time left: "+timeFigure.Text);
        if(timeMore.Visibility!=Visibility.Visible || !(timeMore.Content as string).StartsWith("Add "))throw new Exception("No way to add time in the warning");
        timeCanContinue=false;ShowTime();
        if(timeMore.Visibility==Visibility.Visible)throw new Exception("Add time offered past the ceiling");
        timeShown=false;timeState=null;ShowTime();
        await Task.Yield();
        Back();
    }
}
