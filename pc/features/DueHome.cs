using System;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Threading;

// Due this week on the home screen: one line, there only with a calendar link saved, and the
// words that open the list. The list itself is in Due.cs.
partial class Desktop {
    static readonly TimeSpan DueEvery=TimeSpan.FromMinutes(30), DueFresh=TimeSpan.FromHours(1);
    Button dueHome;
    TextBlock dueHomeText;

    void Init_DueHome(){
        dueHomeText=Ui.Text("",Theme.Body,Token.InkSoft);
        dueHome=Ui.Plain("","Due this week",delegate{OpenDue(null);});
        dueHome.Content=dueHomeText;dueHome.Padding=Theme.LinkPad;dueHome.MinHeight=0;
        dueHome.HorizontalAlignment=HorizontalAlignment.Left;dueHome.Visibility=Visibility.Collapsed;
        AddDashboardCard(90,delegate{return dueHome;});
        if(testing)return;
        var clock=new DispatcherTimer{Interval=TimeSpan.FromSeconds(5)};
        clock.Tick+=delegate{
            clock.Interval=TimeSpan.FromMinutes(1);
            if(DueLinkNow=="")return;
            ShowDue();   // the day turned, or something's time passed
            if((dueNow()-dueTried).Duration()>=DueEvery){var t=ReadDue();}
        };
        clock.Start();
    }

    // A typed task that asks for the list opens it: no model, no key and no app to choose. With
    // no link saved the words go where any other task goes.
    bool TryDueCommand(string text){
        if(DueLinkNow=="" || mcpTaskId>0 || live || !DueCommand.Matches(text))return false;
        Prompt.Clear();
        OpenDue(null);
        return true;
    }

    // ---- the home screen's line
    string DueLine(){
        if(DueLinkNow=="")return "";
        var list=DueList;
        if(list==null)return dueProblem==null?"":"Due this week could not be read";
        string line=list.Line(dueNow());
        // An old list says how old it is.
        return dueProblem!=null || dueNow()-dueRead>DueFresh?"As of "+DueReadAt()+": "+line:line;
    }
    void ShowDueHome(){
        if(dueHome==null)return;
        string line=liveOn || Busy || paused || taskLive || previewCancel!=null?"":DueLine();
        dueHomeText.Text=line;
        dueHome.ToolTip=line==""?null:line;
        AutomationProperties.SetName(dueHome,line==""?"Due this week":line);
        dueHome.Visibility=Show(line!="");
        // The window keeps its height: the line takes the second example's place, and the first moves up to it.
        TrySecond.Visibility=Show(line=="" || OfflineStart);
        TryBlock.Margin=line==""?Theme.TryGap:Theme.NoteGap;
        // The list is read in the background, when nothing else on the home screen may be showing.
        Dashboard.Visibility=Show(Dashboard.Children.OfType<UIElement>().Any(c=>c.Visibility==Visibility.Visible));
    }

    // ---- self-test: a made-up feed, a stand-in for the read, and nothing saved
    async Task Check_DueHome(){
        const string feed="BEGIN:VCALENDAR\n"+
            "BEGIN:VEVENT\nUID:event-assignment-1\nDTSTART:20270113T150000\nSUMMARY:problem set 4 [BIO 101]\nEND:VEVENT\n"+
            "BEGIN:VEVENT\nUID:event-assignment-2\nDTSTART;VALUE=DATE:20270114\nSUMMARY:Lab report [BIO 101]\nEND:VEVENT\n@END:VCALENDAR\n";
        string savedLink=cfg.DueLink,savedKey=cfg.LiveKey,savedProblem=dueProblem;
        var savedFetch=dueFetch;var savedNow=dueNow;var savedFeed=dueFeed;var savedRead=dueRead;var savedTried=dueTried;
        int asked=0;
        var now=new DateTime(2027,1,12,9,0,0);   // a Tuesday
        Func<Task> read=async delegate{
            for(int i=0;i<250 && dueReading;i++)await Task.Delay(20);
            if(dueReading)throw new Exception("The made-up calendar was not read in 5 seconds");
            await Settle();
        };
        try{
            cfg.DueLink="";cfg.LiveKey="own-live";dueFeed=null;dueProblem=null;
            dueNow=delegate{return now;};
            dueFetch=delegate{asked++;return Task.FromResult(feed.Replace("@",""));};
            Restore();Back();await Settle();
            if(dueHome.IsVisible || !TrySecond.IsVisible)throw new Exception("With no link the home screen says something about due work");
            double room=GapBelow(TrySecond,Foot);
            if(TryDueCommand("What is due this week?") || dueWindow!=null)throw new Exception("With no link the words no longer go to a task");

            // With a link the words open the list, with no task, and the home screen has one
            // line in no more room than before.
            cfg.DueLink="https://canvas.example.edu/feeds/calendars/made-up.ics";
            Prompt.Text="What is due this week?";
            await Run();await read();
            if(dueWindow==null || !dueWindow.IsVisible || Busy || Prompt.Text!="" || asked!=1 || dueRows.Children.Count!=2)throw new Exception("The words did not open the list");
            string at=new DateTime(2027,1,13,15,0,0).ToString("t");
            if(!dueHome.IsVisible)throw new Exception("The home line is read and does not show");
            if(dueHomeText.Text!="2 due this week. Next: problem set 4, tomorrow at "+at)throw new Exception("The home line is: "+dueHomeText.Text);
            if(TrySecond.IsVisible || GapBelow(TryFirst,Foot)<room-2)throw new Exception("The home line pushes the examples into the footer: "+GapBelow(TryFirst,Foot)+", was "+room);
            Snapshot(Theme.Look+"-"+Theme.Current.Name+"-home-due");
            // With a web search offered as well, both stand above the footer.
            int vendor=cfg.Vendor;string address=cfg.Addresses[VendorCustom],model=cfg.Models[VendorCustom];
            try{
                cfg.Vendor=VendorCustom;cfg.Addresses[VendorCustom]="http://127.0.0.1:9/v1";cfg.Models[VendorCustom]="m";
                Prompt.Text=WebCheckSentence;await Settle();
                if(!webCard.IsVisible || !dueHome.IsVisible || GapBelow(webCard,Foot)<0)throw new Exception("What is due and a web search do not fit on the home screen: "+GapBelow(webCard,Foot));
            }finally{cfg.Vendor=vendor;cfg.Addresses[VendorCustom]=address;cfg.Models[VendorCustom]=model;Prompt.Clear();}
            await Settle();
            // Asked again, the window that is open reads again.
            var open=dueWindow;OpenDue(null);await read();
            if(dueWindow!=open || asked!=2)throw new Exception("A second window opened, or nothing was read");

            // With nothing due this week the line names the next deadline.
            dueFetch=delegate{return Task.FromResult(feed.Replace("@","").Replace("202701","202702"));};
            await ReadDue();
            var later=new DateTime(2027,2,13);
            if(dueHomeText.Text!="Nothing due this week. Next: problem set 4, "+later.ToString("dddd",System.Globalization.CultureInfo.InvariantCulture)+", "+later.ToString("M")+" at "+at)throw new Exception("The home line does not name the next deadline: "+dueHomeText.Text);

            // The line does not sound complete when something is missing, nor new when it is old.
            dueFetch=delegate{return Task.FromResult(feed.Replace("@","BEGIN:VEVENT\nDTSTART:soon\nSUMMARY:x\nEND:VEVENT\n"));};
            await ReadDue();
            if(!dueHomeText.Text.StartsWith("At least 2 due this week (some items could not be read)"))throw new Exception("The home line hides a gap: "+dueHomeText.Text);
            now=now.AddDays(1);
            dueFetch=delegate{throw new FeedException("The site could not be reached.");};
            await ReadDue();
            if(!dueHomeText.Text.StartsWith("As of Tuesday at "))throw new Exception("The home line shows an old list as new: "+dueHomeText.Text);
            now=now.AddDays(CalendarFeed.Days);ShowDue();
            if(dueHomeText.Text!="Due this week could not be read")throw new Exception("The home line still shows a list a week old: "+dueHomeText.Text);
            RemoveDueLink();
            if(dueHome.IsVisible || !TrySecond.IsVisible)throw new Exception("The home line stayed without a link");
        }finally{
            if(dueWindow!=null)dueWindow.Close();
            dueFetch=savedFetch;dueNow=savedNow;dueFeed=savedFeed;dueRead=savedRead;dueTried=savedTried;dueProblem=savedProblem;
            cfg.DueLink=savedLink;cfg.LiveKey=savedKey;
            Prompt.Clear();Back();
        }
    }
}
