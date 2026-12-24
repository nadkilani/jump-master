using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;

// "Add this flight to my calendar": the dates one app shows now, for the person's own calendar. It is the task of a table
// from the screen (ScreenTable.cs) with another question (freefall_pc/dates.py). Each date is shown with what does not
// fit, and the person sends it to Google Calendar, as a filled-in form they save there, or to the calendar app of this
// PC, as one file. Nothing is added by Jump Master. The words and the formats are in DateRules.cs.
partial class Desktop {
    bool tableDates;              // the last such task was about dates
    List<DateItem> dateItems=new List<DateItem>();
    Window dateWindow;
    TextBlock dateSaid;
    Button dateSave,dateImport;
    bool dateFromFile,dateDone;    // the open window is of a file (FileDates.cs); its dates are saved or in the browser
    Action<string> dateOpen=delegate(string what){using(Process.Start(new ProcessStartInfo(what){UseShellExecute=true})){}};   // the self-test opens nothing

    void Init_Dates(){
        On("screen_dates",e=>DatesShow(e.Data));
        AppClosing+=DatesClose;ConversationCleared+=DatesLeave;
        // Before a model is shown a whole screen, as with the other lists.
        TaskStarting+=delegate(RunPlan plan){if(tableRun || (plan.Vendor!=0 && plan.Vendor!=7 && ScreenAt(Scope.SelectedIndex)))DatesLeave();};
    }
    void DatesClose(){if(dateWindow!=null)dateWindow.Close();}
    // Another task or a new one: what the screen showed is over. A file goes on being read, and its dates wait to be saved.
    void DatesLeave(){if(!dateFromFile)DatesClose();}

    // From Run (App.cs): true when the words were taken.
    bool TryDates(string task){
        if(TryFileDates(task))return true;   // features/FileDates.cs
        if(tableRun || Demo || live || mcpTaskId>0 || (handoffRunIdentity!=null && task==(handoffRunTask??"").Trim()))return false;
        int index=Scope.SelectedIndex;
        var fit=DateRules.Fit(task,index<0?null:ScreenAt(index)?"":VideoApp());
        if(fit==TableFit.No || RoutineRules.Match(task,routineList.Select(r=>SavedOf(r.Name,PlanOf(r))))!=null)return false;
        if(FileDatesHeld())return true;
        if(fit==TableFit.Share)Add("Issue","Choose the app that shows the dates, not the whole screen, then ask again. For dates in a file, type \u201cAdd the dates in a PDF to my calendar\u201d.");
        else if(cfg.Vendor==0 || cfg.Vendor==7)Add("Issue","Finding dates needs a model. Choose one in Settings, then ask again.");
        else{var t=TableRun(index,task,false,false,null,true);}
        return true;
    }

    // ---- time zones: a model knows a place by its name in the IANA list, Windows by one of its own.
    [DllImport("icu.dll",CharSet=CharSet.Unicode,CallingConvention=CallingConvention.Cdecl,ExactSpelling=true)]
    static extern int ucal_getWindowsTimeZoneID(string id,int length,StringBuilder name,int capacity,ref int error);
    static readonly Dictionary<string,TimeZoneInfo> dateZones=new Dictionary<string,TimeZoneInfo>();
    // Null for a name this PC does not know, and on a Windows without the list.
    static TimeZoneInfo DateZone(string id){
        TimeZoneInfo zone;
        if(dateZones.TryGetValue(id,out zone))return zone;
        if(id=="UTC" || id=="GMT" || id=="Etc/UTC")zone=TimeZoneInfo.Utc;
        else if(Regex.IsMatch(id,@"\A[A-Za-z][A-Za-z0-9_+-]*(?:/[A-Za-z0-9_+-]+){1,2}\z") && id.Length<=64)try{
            var name=new StringBuilder(128);int error=0;
            if(ucal_getWindowsTimeZoneID(id,id.Length,name,name.Capacity,ref error)>0 && error<=0)zone=TimeZoneInfo.FindSystemTimeZoneById(name.ToString());
        }catch(DllNotFoundException){}catch(EntryPointNotFoundException){}catch(TimeZoneNotFoundException){}catch(InvalidTimeZoneException){}
        return dateZones[id]=zone;
    }

    // ---- the window
    Window DatesWindow(){
        var view=dateWindow=new Window{Title="Dates for your calendar",Width=Math.Min(Theme.PageWidth,SystemParameters.WorkArea.Width),
            MinWidth=Theme.PracticeWidth,
            WindowStartupLocation=WindowStartupLocation.CenterScreen,UseLayoutRounding=true};
        DeskStyle(view);FitPage(view);
        // No screen capture holds the list, as with Due this week.
        view.SourceInitialized+=delegate{SetWindowDisplayAffinity(new WindowInteropHelper(view).Handle,0x11);};
        view.Closed+=delegate{FileDatesStop();if(dateWindow==view){dateWindow=null;dateFromFile=false;dateSave=dateImport=null;dateItems=new List<DateItem>();}};
        return view;
    }
    // What the worker found. file: the name of the file it is from, whose window is open already (FileDates.cs); null for an app.
    void DatesShow(Dictionary<string,object> data,string file=null){
        object value;
        string problem=Field(data,"problem");
        if(!String.IsNullOrEmpty(problem)){Add("Issue",problem);return;}
        data.TryGetValue("items",out value);
        var items=(value as IEnumerable??new object[0]).Cast<object>().OfType<Dictionary<string,object>>().Select(d=>{
            object check;d.TryGetValue("check",out check);
            return DateRules.Item(Field(d,"what"),Field(d,"place"),Field(d,"start"),Field(d,"end"),Field(d,"zone"),Field(d,"end_zone"),TableTexts(check));
        }).ToList();
        int found=items.Count;items.RemoveAll(i=>i==null);
        if(items.Count==0){if(found>0){if(file==null)Add("Issue","The dates could not be read. Ask again.");else dateSaid.Text="The dates could not be read. Ask again.";}return;}
        if(file==null)DatesClose();
        dateItems=items;
        TimeZoneInfo.ClearCachedData();dateZones.Clear();   // the PC may have travelled
        int left=(int)(UsageInt(data,"left")??0)+found-items.Count;
        var pc=TimeZoneInfo.Local;var way=CultureInfo.CurrentCulture;
        var view=file==null?DatesWindow():dateWindow;
        string where=file==null?"screen":"file";
        int over=0;
        if(file!=null)foreach(var i in items)if(DateRules.Over(i,DateTime.Now)){i.Take=false;over++;}
        var pane=new DockPanel{Margin=Theme.WindowPad};
        var head=new StackPanel();DeskDock(pane,head,Theme.Below);
        head.Children.Add(Ui.Text("Dates for your calendar",Theme.SayLarge,Token.Ink));
        head.Children.Add(DeskGap(Ui.FactLine(file??tableFrom,items.Count+(items.Count==1?" date":" dates"),"Nothing is in your calendar yet"),Theme.NoteGap));
        head.Children.Add(Ui.Note(FileDatesRead(data,file!=null)+"Compare each one with the "+where+". A model can miss a date or get one wrong."));
        if(over>0)head.Children.Add(Ui.Note((over==1?"1 is":over+" are")+" in the past and not ticked."));
        if(Flag(data,"full"))head.Children.Add(Ui.Note("At most 60 dates fit in one answer, so there can be more. Ask for the others by name, such as the exams."));
        if(file!=null && items.Any(DateRules.NoPlace))head.Children.Add(Ui.Note(DateRules.Placeless));
        if(left>0)head.Children.Add(Ui.Note((left==1?"1 more date":left+" more dates")+" could not be read. Look for "+(left==1?"it":"them")+(file==null?" on":" in")+" the "+where+"."));
        if(Flag(data,"aimed"))head.Children.Add(Ui.Note("Something "+(file==null?"on this ":"in this ")+where+" seems to give orders to an assistant. Compare the dates with the "+where+"."));
        var foot=new StackPanel{Margin=Theme.Above};DockPanel.SetDock(foot,Dock.Bottom);pane.Children.Add(foot);
        dateSave=Ui.Primary("Open in calendar app","Save the ticked dates as one calendar file and open it",delegate{DatesSave();});
        var actions=new WrapPanel();foot.Children.Add(actions);dateSave.Margin=Theme.After;actions.Children.Add(dateSave);
        dateImport=Ui.Secondary("Import into Google Calendar","Save the ticked dates as one calendar file and open the page where Google Calendar imports it",delegate{DatesSave(null,true);});
        dateImport.Visibility=Show(items.Count>1);actions.Children.Add(dateImport);
        foot.Children.Add(Ui.Note("For Outlook and other apps on this PC. An app may open several dates as a calendar of their own. To add them to yours, import the file there."));
        dateSaid=Ui.Note("");foot.Children.Add(dateSaid);
        var list=new StackPanel();
        foreach(var item in items){
            var i=item;
            var row=new StackPanel{Margin=Theme.After};
            var name=Ui.Text(i.What,Theme.BodyStrong,Token.Ink);name.TextWrapping=TextWrapping.Wrap;name.TextTrimming=TextTrimming.None;
            var box=new CheckBox{Content=name,IsChecked=i.Take};
            System.Windows.Automation.AutomationProperties.SetName(box,i.What);
            RoutedEventHandler changed=delegate{i.Take=box.IsChecked==true;dateDone=false;DatesCount();};
            box.Checked+=changed;box.Unchecked+=changed;
            row.Children.Add(box);
            var when=DueText(Theme.Body);when.Text=DateRules.Say(i,DateZone,pc,way);when.Margin=Theme.NoteGap;row.Children.Add(when);
            if(i.Place!=""){var place=DueText(Theme.Small);place.Text=i.Place;row.Children.Add(place);}
            foreach(string note in DateRules.Notes(i,DateZone,pc,file!=null)){var look=Ui.Note("Check: "+note);Ui.Paint(look,TextBlock.ForegroundProperty,Token.Signal);row.Children.Add(look);}
            var google=Ui.Secondary("Google Calendar","Open "+i.What+" as a new event in Google Calendar",delegate{DateOpen(DateRules.Google(i,DateZone,pc,way),"Your browser has it as a new event. Save it there.");});
            google.HorizontalAlignment=HorizontalAlignment.Left;google.Margin=Theme.NoteGap;row.Children.Add(google);
            list.Children.Add(Ui.Card(row));
        }
        pane.Children.Add(new ScrollViewer{Content=list,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,HorizontalScrollBarVisibility=ScrollBarVisibility.Disabled});
        view.Content=pane;DatesCount();
        if(file==null)view.Show();else FitMore(view);
    }
    void DatesCount(){if(dateSave!=null)dateSave.IsEnabled=dateImport.IsEnabled=dateItems.Any(d=>d.Take);}
    void DateOpen(string what,string said,string saved=null){
        dateDone=true;
        try{dateOpen(what);dateSaid.Text=said;}
        catch(System.ComponentModel.Win32Exception){dateSaid.Text=said.StartsWith("Saved")?said+"\nNo calendar app on this PC opened it.":"Windows did not open the browser."+(saved==null?"":" Saved: "+saved);}
    }
    // The new file's path, or null when it was not saved. google: the page that imports it opens, not the app for such files.
    string DatesSave(string folder=null,bool google=false){
        string path;
        try{
            folder=folder??JumpMasterDocuments();Directory.CreateDirectory(folder);
            path=DeskFiles.NewPath(folder,DeskFiles.FileName("Dates for your calendar",DateTime.Now,".ics"));
            File.WriteAllText(path,DateRules.File(dateItems.Where(d=>d.Take),DateZone,TimeZoneInfo.Local,CultureInfo.CurrentCulture,DateTime.UtcNow,()=>Guid.NewGuid().ToString("N")),new UTF8Encoding(false));
        }catch(IOException e){dateSaid.Text="The calendar file was not saved. "+e.Message;return null;}
        catch(UnauthorizedAccessException e){dateSaid.Text="The calendar file was not saved. "+e.Message;return null;}
        if(google)DateOpen(DateRules.Import,"Your browser has the import page of Google Calendar. Choose this file there: "+path,path);
        else DateOpen(path,"Saved: "+path);
        return path;
    }

    // ---- self-test: a made-up answer of the worker. No model, no other app, no browser.
    async Task Check_Dates(){
        string identity=cfg.ScopeIdentity,from=tableFrom,asked=tableTask,palette=Theme.Current.Name;
        string folder=Path.Combine(Path.GetTempPath(),"jm-dates-"+Guid.NewGuid().ToString("N"));
        int vendor=cfg.Vendor,scope=Scope.SelectedIndex,items=Scope.Items.Count,ids=identities.Count;
        var open=dateOpen;var opened=new List<string>();
        dateOpen=delegate(string what){opened.Add(what);};
        try{
            Restore();Back();
            if(DateZone("Europe/Lisbon")==null || DateZone("America/New_York")==null || DateZone("mars/base")!=null)throw new Exception("Windows does not know the zone of a place");
            if(DateZone("America/New_York").GetUtcOffset(new DateTime(2026,2,12))!=TimeSpan.FromHours(-5))throw new Exception("The wrong zone for a place");
            cfg.Vendor=7;
            Scope.Items.Add("chrome   \u00b7   4321");identities.Add("4321-1");
            Scope.SelectedIndex=Scope.Items.Count-1;
            if(!TryDates("Add this flight to my calendar") || TryDates("Add a meeting tomorrow at 3 to my calendar") || Busy || dateWindow!=null)
                throw new Exception("Words that ask for dates are not taken, others are, or a task began");
            tableFrom="Chrome";
            Dispatch(json.Deserialize<Dictionary<string,object>>("{\"kind\":\"screen_dates\",\"text\":\"\",\"problem\":\"\",\"aimed\":false,\"left\":1,\"items\":["+
                "{\"what\":\"Flight home\",\"place\":\"Lisbon Airport\",\"start\":\"2026-02-12 10:05\",\"end\":\"2026-02-12 13:20\",\"zone\":\"Europe/Lisbon\",\"end_zone\":\"America/New_York\",\"check\":[]},"+
                "{\"what\":\"Hotel stay\",\"place\":\"\",\"start\":\"2026-02-12\",\"end\":\"2026-02-15\",\"zone\":\"\",\"end_zone\":\"\",\"check\":[\"The window does not show a year. 2026 is a guess.\"]}]}"));
            await Settle();
            string all=String.Join(" | ",FindAll<TextBlock>(dateWindow).Where(t=>t.IsVisible).Select(t=>t.Text).Reverse());   // it finds the last first
            foreach(string part in new[]{"Nothing is in your calendar yet","1 more date could not be read","Flight home","(Lisbon time) to ","York time)","all day","Check: The window does not show a year."})
                if(!all.Contains(part))throw new Exception("The dates do not say \""+part+"\": "+all);
            foreach(string p in new[]{"dark","light"}){Theme.Use(p);await Settle();Snapshot(Theme.Look+"-"+p+"-dates",dateWindow);}
            FindAll<Button>(dateWindow).Last(b=>(b.Content as string)=="Google Calendar").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            if(opened.Count!=1 || !opened[0].StartsWith("https://calendar.google.com/calendar/render?action=TEMPLATE&text=") || !(opened[0].Contains("20260212T100500Z/20260212T182000Z") || opened[0].Contains("20260212/20260216")))
                throw new Exception("The form in Google Calendar: "+String.Join(" ",opened));
            FindAll<CheckBox>(dateWindow).First(b=>System.Windows.Automation.AutomationProperties.GetName(b)=="Hotel stay").IsChecked=false;
            string path=DatesSave(folder),file=path==null?"":File.ReadAllText(path);
            if(!file.Contains("DTSTART:20260212T100500Z") || file.Contains("Hotel stay") || opened.Last()!=path)throw new Exception("The calendar file: "+dateSaid.Text+file);
            path=DatesSave(folder,true);
            if(path==null || opened.Last()!=DateRules.Import || !dateSaid.Text.EndsWith(path) || !dateImport.IsVisible)throw new Exception("The import page of Google Calendar: "+dateSaid.Text);
            FindAll<CheckBox>(dateWindow).First(b=>System.Windows.Automation.AutomationProperties.GetName(b)=="Flight home").IsChecked=false;
            if(dateSave.IsEnabled || dateImport.IsEnabled)throw new Exception("An empty calendar file can be saved");
        }finally{
            dateOpen=open;DatesClose();Theme.Use(palette);tableFrom=from;tableTask=asked;cfg.Vendor=vendor;Scope.SelectedIndex=scope;
            while(Scope.Items.Count>items)Scope.Items.RemoveAt(Scope.Items.Count-1);
            while(identities.Count>ids)identities.RemoveAt(identities.Count-1);
            cfg.ScopeIdentity=identity;Back();
            if(Directory.Exists(folder))Directory.Delete(folder,true);
        }
    }
}
