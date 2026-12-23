using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;

// Due this week, opened from the home screen (DueHome.cs) or the Workspace's Today page: the list
// read from the person's own calendar link (DueLink.cs keeps the link, CalendarFeed.cs reads what
// it answers). The list is held in memory only, so removing the link or closing the app ends it.
// Nothing here goes to a model or to the worker's tasks.
partial class Desktop {
    CalendarFeed dueFeed;
    DateTime dueRead, dueTried;   // the last good read, and the last try
    string dueProblem;
    bool dueReading;
    // Stand-ins for the self-test, which has no network, no browser and one fixed day.
    Func<string,Task<string>> dueFetch;
    Action<string> dueOpen=delegate(string url){using(Process.Start(new ProcessStartInfo(url){UseShellExecute=true})){}};
    Func<DateTime> dueNow=delegate{return DateTime.Now;};

    Window dueWindow;
    Button dueAdd, dueAgain, dueRemove;
    TextBlock dueFacts, dueWhy, dueSetupSays, dueSays;
    PasswordBox dueBox;
    StackPanel dueSetup, dueRows, dueFoot;
    string dueShown;

    void Init_Due(){
        dueFetch=FetchCalendar;
        TaskStarting+=HideDue;
        AppClosing+=delegate{if(dueWindow!=null)dueWindow.Close();};
    }

    // A model that is shown a whole screen is not shown the list on it.
    void HideDue(RunPlan plan){
        if(dueWindow!=null && plan.Vendor!=0 && plan.Vendor!=7 && ScreenAt(Scope.SelectedIndex))dueWindow.Close();
    }

    // ---- reading
    // The link was saved or removed: what the old one gave goes at once.
    void DueChanged(){
        dueFeed=null;dueProblem=null;
        ShowDue();
        var t=ReadDue();
    }
    async Task ReadDue(){
        string link=DueLinkNow;
        if(dueReading || closing || link=="")return;
        dueReading=true;dueTried=dueNow();
        ShowDue();
        CalendarFeed feed=null;string problem=null;
        try{
            string text=await dueFetch(link);
            TimeZoneInfo.ClearCachedData();   // the PC may have travelled
            DateTime today=dueNow();
            feed=await Task.Run(delegate{return CalendarFeed.Read(text,today,TimeZoneInfo.Local);});
        }catch(FeedException e){problem=e.Message;}
        catch(Exception){problem="The read could not start. Check that the runtime folder is intact.";}
        dueReading=false;
        if(closing)return;
        // The link changed meanwhile: this answer is not for it.
        if(link!=DueLinkNow){ShowDue();await ReadDue();return;}
        dueProblem=problem;
        if(feed!=null){dueFeed=feed;dueRead=dueNow();}
        ShowDue();
    }
    // The list to show. One that is a week old says nothing about this week.
    CalendarFeed DueList{get{return dueFeed!=null && (dueNow()-dueRead).Duration()<TimeSpan.FromDays(CalendarFeed.Days)?dueFeed:null;}}
    string DueReadAt(){
        return (dueRead.Date==dueNow().Date?"":dueRead.ToString("dddd",CultureInfo.InvariantCulture)+" at ")+dueRead.ToString("t");
    }

    // ---- the window
    // owner: the window that waits for this one (the Workspace's Today page), or null.
    void OpenDue(Window owner){
        if(owner==null && dueWindow!=null){
            if(dueWindow.WindowState==WindowState.Minimized)dueWindow.WindowState=WindowState.Normal;
            dueWindow.Activate();
            var again=ReadDue();
            return;
        }
        var view=DueWindow();
        if(owner==null){
            view.Show();
            var first=ReadDue();
            return;
        }
        view.Owner=owner;view.ShowInTaskbar=false;view.WindowStartupLocation=WindowStartupLocation.CenterOwner;
        var read=ReadDue();
        view.ShowDialog();
    }
    Window DueWindow(){
        if(dueWindow!=null)dueWindow.Close();
        var view=dueWindow=new Window{Title="Due this week",Width=Theme.PageWidth,Height=Math.Min(Theme.PageWidth,SystemParameters.WorkArea.Height),
            MinWidth=Theme.PracticeWidth,MinHeight=Theme.DialogWidth,WindowStartupLocation=WindowStartupLocation.CenterScreen,UseLayoutRounding=true};
        DeskStyle(view);
        // No screen capture holds the list either, as with the companion.
        view.SourceInitialized+=delegate{SetWindowDisplayAffinity(new WindowInteropHelper(view).Handle,0x11);};
        view.Content=DueView();
        view.Loaded+=delegate{if(DueLinkNow=="")dueBox.Focus();};
        view.Closed+=delegate{dueBox.Clear();dueWindow=null;};
        ShowDue();
        return view;
    }
    FrameworkElement DueView(){
        var pane=new DockPanel{Margin=Theme.WindowPad};
        var head=new StackPanel();DeskDock(pane,head,Theme.Below);
        head.Children.Add(Ui.Text("Due this week",Theme.SayLarge,Token.Ink));
        dueFacts=Ui.FactLine();dueFacts.Margin=Theme.NoteGap;head.Children.Add(dueFacts);
        dueWhy=DueText(Theme.Body);dueWhy.Margin=Theme.NoteGap;head.Children.Add(dueWhy);

        dueSetup=new StackPanel();DeskDock(pane,dueSetup,Theme.NoBorder);
        dueBox=Ui.SecretField("Calendar link",DueLinkRules.Longest);
        dueSetup.Children.Add(Ui.Field("Calendar link",dueBox,Ui.Note(DueLinkRules.About)));
        dueSetupSays=DueText(Theme.Body);dueSetupSays.Margin=Theme.NoteGap;dueSetup.Children.Add(dueSetupSays);
        dueAdd=Ui.Primary("Show what is due","Save the link and show what is due",AddDueLink);
        dueAdd.IsDefault=true;dueAdd.HorizontalAlignment=HorizontalAlignment.Left;dueAdd.Margin=Theme.Above;
        dueSetup.Children.Add(dueAdd);

        dueFoot=new StackPanel{Margin=Theme.Above};DockPanel.SetDock(dueFoot,Dock.Bottom);pane.Children.Add(dueFoot);
        dueFoot.Children.Add(Ui.Note("Your course decides what its calendar lists. Work without a due date is not in it, and the list does not know what you have handed in."));
        dueSays=DueText(Theme.Body);dueSays.Margin=Theme.NoteGap;dueFoot.Children.Add(dueSays);
        dueAgain=Ui.Secondary("Read again","Read the calendar again",delegate{var t=ReadDue();});dueAgain.Margin=Theme.After;
        dueRemove=Ui.Plain("Remove link","Remove the link and what was read from it",RemoveDueLink);
        var buttons=new StackPanel{Orientation=Orientation.Horizontal,Margin=Theme.Above};
        buttons.Children.Add(dueAgain);buttons.Children.Add(dueRemove);dueFoot.Children.Add(buttons);

        dueRows=new StackPanel();dueShown=null;
        pane.Children.Add(new ScrollViewer{Content=dueRows,VerticalScrollBarVisibility=ScrollBarVisibility.Auto});
        DueSay(dueSetupSays,"");DueSay(dueSays,"");
        return pane;
    }
    static TextBlock DueText(TextStyle style){
        var t=Ui.Text("",style,Token.Ink);
        t.TextWrapping=TextWrapping.Wrap;t.TextTrimming=TextTrimming.None;
        return t;
    }
    static void DueSay(TextBlock line,string words){line.Text=words;line.Visibility=Show(words!="");}

    void AddDueLink(){
        string link=DueLinkRules.Clean(dueBox.Password);
        string problem=link==""?"Paste the link first.":DueLinkRules.Problem(link);
        if(problem==null && !SaveDueLink(link))problem="The link could not be saved. Nothing was read.";
        DueSay(dueSetupSays,problem??"");
        if(problem!=null){dueBox.Focus();return;}
        dueBox.Clear();
        DueChanged();
    }
    void RemoveDueLink(){
        if(!SaveDueLink("")){DueSay(dueSays,"The link could not be removed. Try again.");return;}
        DueSay(dueSays,"");
        DueChanged();
        DueSay(dueSetupSays,"The link and what was read from it are gone from this PC.");
    }

    // Everything that shows the list, from what is known now.
    void ShowDue(){
        ShowDueHome();
        if(dueWindow==null)return;
        bool linked=DueLinkNow!="";
        dueSetup.Visibility=Show(!linked);
        dueFacts.Visibility=dueRows.Visibility=dueFoot.Visibility=Show(linked);
        var now=dueNow();
        var list=linked?DueList:null;
        var last=now.Date.AddDays(CalendarFeed.Days-1);
        dueFacts.Text=Ui.Facts("Today to "+last.ToString("dddd",CultureInfo.InvariantCulture)+", "+last.ToString("M"),DueLinkRules.Site(DueLinkNow),
            list==null?"":"Read "+(dueRead.Date==now.Date?"at ":"")+DueReadAt(),dueReading?"Reading the calendar":"");
        DueSay(dueWhy,!linked || dueProblem==null?"":list==null?
            "The calendar could not be read. "+dueProblem+(dueFeed==null?" It has not been read since Jump Master started.":" It was last read more than a week ago."):
            "The calendar could not be read again. "+dueProblem+" This list may have changed since.");
        dueAgain.IsEnabled=!dueReading;
        var week=list==null?new List<DueItem>():list.Week(now);
        // The rows are built again only when they say something else, so a press or a scroll is not lost.
        string shown=list==null?"":String.Join("\n",week.Select(i=>i.When(now)+i.Course+i.Title+i.Link))+"\n"+list.NextDue(now)+"\n"+list.Gaps();
        if(shown==dueShown)return;
        dueShown=shown;
        dueRows.Children.Clear();
        if(list==null)return;
        foreach(var item in week)dueRows.Children.Add(DueRow(item,now));
        if(week.Count==0)dueRows.Children.Add(Ui.Text(list.Gaps()==""?"Nothing on the calendar for these 7 days.":"Nothing that could be read is in these 7 days.",Theme.Say,Token.Ink));
        if(list.NextDue(now)!=""){
            var next=DueText(Theme.Body);next.Text=list.NextDue(now);next.Margin=Theme.NoteGap;dueRows.Children.Add(next);
        }
        if(list.Gaps()!="")dueRows.Children.Add(Ui.Note(list.Gaps()));
    }
    FrameworkElement DueRow(DueItem item,DateTime now){
        var row=new DockPanel();
        if(item.Link!=null){
            var open=Ui.Secondary("Open","Open "+item.Title+" in your browser",delegate{
                try{dueOpen(item.Link);DueSay(dueSays,"");}
                catch(Exception){DueSay(dueSays,"The browser could not be opened.");}
            });
            open.Margin=Theme.Before;DockPanel.SetDock(open,Dock.Right);row.Children.Add(open);
        }
        var words=new StackPanel{VerticalAlignment=VerticalAlignment.Center};
        words.Children.Add(Ui.FactLine(item.When(now),item.Course));
        var title=DueText(Theme.BodyStrong);title.Text=item.Title;words.Children.Add(title);
        row.Children.Add(words);
        return Ui.Card(row);
    }

    // ---- self-test: made-up feeds, a stand-in for the read, and nothing saved
    async Task Check_Due(){
        const string secret="made-up-secret", link="https://canvas.example.edu/feeds/calendars/"+secret+".ics";
        const string feed="BEGIN:VCALENDAR\n"+
            "BEGIN:VEVENT\nUID:event-assignment-1\nDTSTART:20270113T150000\nSUMMARY:Problem set 4 [BIO 101]\nURL:https://canvas.example.edu/courses/1#assignment_1\nEND:VEVENT\n"+
            "BEGIN:VEVENT\nUID:event-assignment-2\nDTSTART;VALUE=DATE:20270114\nSUMMARY:Lab report [BIO 101]\nURL:file:///C:/x\nEND:VEVENT\n"+
            "BEGIN:VEVENT\nUID:event-calendar-event-3\nDTSTART:20270115T100000\nSUMMARY:office hours [BIO 101]\nEND:VEVENT\nEND:VCALENDAR\n";
        string savedLink=cfg.DueLink,savedProblem=dueProblem;
        var savedFetch=dueFetch;var savedOpen=dueOpen;var savedNow=dueNow;
        var savedFeed=dueFeed;var savedRead=dueRead;int savedScope=Scope.SelectedIndex;
        var asked=new List<string>();string opened=null;
        var now=new DateTime(2027,1,12,9,0,0);   // a Tuesday
        Func<string> onList=delegate{return String.Join(" | ",FindAll<TextBlock>(dueWindow).Where(t=>t.IsVisible).Select(t=>t.Text));};
        Action<Button> press=b=>b.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        Func<Task> readEnds=async delegate{
            for(int i=0;i<250 && dueReading;i++)await Task.Delay(20);
            if(dueReading)throw new Exception("The made-up calendar was not read in 5 seconds");
            await Settle();
        };
        try{
            cfg.DueLink="";dueFeed=null;dueProblem=null;
            dueNow=delegate{return now;};
            dueOpen=delegate(string url){opened=url;};
            dueFetch=delegate(string from){asked.Add(from);return Task.FromResult(feed);};

            // With no link the window asks for one, and reads nothing.
            DueWindow().Show();
            await ReadDue();await Settle();
            if(!dueBox.IsVisible || dueRows.IsVisible || asked.Count!=0)throw new Exception("With no link the window does not ask for one, or something was read");
            await LookBoth("due-link",dueWindow,0,true,null);
            dueBox.Password="http"+link.Substring(5);press(dueAdd);
            if(cfg.DueLink!="" || asked.Count!=0 || !dueSetupSays.Text.StartsWith("This link is not secure"))throw new Exception("A link that is not secure was taken: "+dueSetupSays.Text);

            dueBox.Password=" webcal"+link.Substring(5)+" ";press(dueAdd);
            await readEnds();
            if(cfg.DueLink!=link || asked.Count!=1 || asked[0]!=link || dueBox.Password!="" || dueBox.IsVisible)throw new Exception("The pasted link was not saved and read once");
            string list=onList();
            foreach(string part in new[]{"Due tomorrow at "+new DateTime(2027,1,13,15,0,0).ToString("t")+" · BIO 101","Problem set 4","Due Thursday · BIO 101","Event Friday at "})
                if(!list.Contains(part))throw new Exception("The list does not say \""+part+"\": "+list);
            if(list.Contains(secret) || !list.Contains("canvas.example.edu"))throw new Exception("The list shows the link, or not its site");
            // One of the three has a web address. The file address never gets a button.
            var opens=FindAll<Button>(dueWindow).Where(b=>b.IsVisible && (b.Content as string)=="Open").ToList();
            if(opens.Count!=1)throw new Exception(opens.Count+" items can be opened, want 1");
            press(opens[0]);
            if(opened!="https://canvas.example.edu/courses/1#assignment_1")throw new Exception("Open went to "+opened);
            string palette=Theme.Current.Name;
            try{
                foreach(string p in new[]{"dark","light"}){Theme.Use(p);await Settle();Snapshot(Theme.Look+"-"+p+"-due-list",dueWindow);}
            }finally{Theme.Use(palette);}

            // With nothing left due in the seven days, the next deadline after them is named under the list.
            var later=new DateTime(2027,3,2);
            if(list.Contains("Next due"))throw new Exception("The list names a later deadline while something is due: "+list);
            dueFetch=delegate{return Task.FromResult("BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:event-assignment-9\nDTSTART;VALUE=DATE:20270302\nSUMMARY:Essay [ENG 210]\nEND:VEVENT\nEND:VCALENDAR\n");};
            press(dueAgain);await readEnds();
            list=onList();
            if(!list.Contains("Nothing on the calendar for these 7 days.") || !list.Contains("Next due: Essay, "+later.ToString("dddd",CultureInfo.InvariantCulture)+", "+later.ToString("M")))throw new Exception("The list does not name the next deadline: "+list);
            dueFetch=delegate(string from){asked.Add(from);return Task.FromResult(feed);};
            press(dueAgain);await readEnds();
            // A read that fails keeps the list and says how old it is.
            now=now.AddDays(1);
            dueFetch=delegate{throw new FeedException("The site could not be reached.");};
            press(dueAgain);await readEnds();
            list=onList();
            if(!list.Contains("The calendar could not be read again. The site could not be reached.") || !list.Contains("Read Tuesday at ") || !list.Contains("Due today at "))
                throw new Exception("An old list does not say it is old: "+list);
            now=now.AddDays(CalendarFeed.Days);ShowDue();
            if(dueRows.Children.Count!=0 || !onList().Contains("It was last read more than a week ago."))throw new Exception("A list a week old still shows");

            // A model that is shown the whole screen is not shown the list.
            HideDue(new RunPlan{Vendor=7});HideDue(new RunPlan{Vendor=0});
            if(dueWindow==null)throw new Exception("The list closed for a task that shares nothing with a model");
            Scope.SelectedIndex=0;HideDue(new RunPlan{Vendor=1});
            if(dueWindow!=null)throw new Exception("The list stayed on a screen shared with a model");
            DueWindow().Show();await Settle();

            // Removed while a read is under way: its answer is dropped, and nothing is left.
            var late=new TaskCompletionSource<string>();
            dueFetch=delegate{return late.Task;};
            press(dueAgain);
            if(!dueReading)throw new Exception("Read again did not read");
            press(dueRemove);
            late.SetResult(feed);
            await readEnds();
            if(cfg.DueLink!="" || dueFeed!=null || dueRows.Children.Count!=0 || !dueBox.IsVisible)
                throw new Exception("Removing the link left something of it");
        }finally{
            if(dueWindow!=null)dueWindow.Close();
            dueFetch=savedFetch;dueOpen=savedOpen;dueNow=savedNow;
            dueFeed=savedFeed;dueRead=savedRead;dueProblem=savedProblem;
            cfg.DueLink=savedLink;Scope.SelectedIndex=savedScope;
        }
    }
}
