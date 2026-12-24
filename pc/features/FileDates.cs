using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

// "Add the deadlines in this PDF to my calendar": the person picks the file and a worker of its own (OwnWorker.cs,
// freefall_pc/features/view_dates.py) asks the model once. The dates come into the same window as those on the screen
// (Dates.cs), where the person ticks and saves them. The words that ask for it are in DateRules.cs.
partial class Desktop {
    Process fileDatesWorker;
    bool fileDatesStopped,fileDatesLimit;
    string fileDatesPath,fileDatesProblem;
    Button fileDatesStop;

    // From TryDates (Dates.cs): true when the words were taken.
    bool TryFileDates(string task){
        if(live || mcpTaskId>0 || (handoffRunIdentity!=null && task==(handoffRunTask??"").Trim()))return false;
        int index=Scope.SelectedIndex,v=cfg.Vendor;
        if(index>=identities.Count || !DateRules.FromFile(task) || RoutineRules.Match(task,routineList.Select(r=>SavedOf(r.Name,PlanOf(r))))!=null)return false;
        if(v==0 || v==7){Add("Issue","Finding dates needs a model. Choose one in Settings, then ask again.");return true;}
        if(NeedsKey(v) && String.IsNullOrWhiteSpace(RunKey(v))){Restore();Edit();Secret.Focus();return true;}
        if(FileDatesHeld())return true;
        string not=OwnProblem(v,task);
        if(not!=null){Add("Issue",not);return true;}
        string file=ChosenFile(index,task,"Choose the file with the dates","nothing was read");
        if(file==null)return true;
        Prompt.Clear();
        FileDatesShow(file);
        var t=FileDatesFind(task);
        return true;
    }

    // The open window still reads a file, or has dates of one that are not saved.
    bool FileDatesHeld(){
        if(fileDatesWorker!=null && !dateFromFile){Add("Issue","The last reading is ending. Ask again in a moment.");return true;}
        if(!dateFromFile || (fileDatesWorker==null && (dateItems.Count==0 || dateDone)))return false;
        dateSaid.Text=fileDatesWorker!=null?"This file is not read yet. Stop it first, or ask again afterwards.":"These dates are not saved yet. Save them or close this window, then ask again.";
        dateWindow.Activate();
        return true;
    }

    // The window while the file is read.
    void FileDatesShow(string file){
        DatesClose();
        fileDatesPath=file;fileDatesStopped=fileDatesLimit=false;fileDatesProblem=null;
        var view=DatesWindow();dateFromFile=true;dateDone=false;
        var pane=new StackPanel{Margin=Theme.WindowPad};
        pane.Children.Add(Ui.Text("Dates for your calendar",Theme.SayLarge,Token.Ink));
        pane.Children.Add(DeskGap(Ui.FactLine(Path.GetFileName(file)),Theme.NoteGap));
        dateSaid=Ui.Note("Reading the file and looking for dates. This can take a minute.");pane.Children.Add(dateSaid);
        fileDatesStop=Ui.Secondary("Stop","Stop looking for dates",delegate{FileDatesStop();});
        fileDatesStop.HorizontalAlignment=HorizontalAlignment.Left;fileDatesStop.Margin=Theme.Above;pane.Children.Add(fileDatesStop);
        view.Content=pane;view.Show();
    }
    void FileDatesStop(){fileDatesStopped=true;if(fileDatesWorker!=null)Kill(fileDatesWorker);}
    Dictionary<string,object> FileDatesRequest(string task){
        var fields=OwnRequest(cfg.Vendor,"Find dates");
        fields["file_dates"]=new Dictionary<string,object>{{"ask",task},{"file",fileDatesPath},{"today",DateTime.Now.ToString("yyyy-MM-dd",CultureInfo.InvariantCulture)}};
        return fields;
    }
    async Task FileDatesFind(string task){
        var view=dateWindow;
        string problem=await OwnWork(FileDatesRequest(task),w=>{fileDatesWorker=w;},()=>fileDatesStopped,data=>{if(dateWindow==view)FileDatesEvent(data);});
        if(dateWindow!=view || closing)return;
        fileDatesStop.Visibility=Visibility.Collapsed;
        if(dateItems.Count>0)return;
        dateSaid.Text=fileDatesStopped?"You stopped it. Nothing was found yet.":fileDatesProblem??(fileDatesLimit?"It stopped at your usage limit.":problem??"It ended early. Ask again.");
    }
    void FileDatesEvent(Dictionary<string,object> data){
        // One request was allowed, and so is its answer: the worker ends by itself.
        if(OwnUsage(data,stop=>{fileDatesLimit=true;}))return;
        string kind=DeskWord(data,"kind");
        if(kind=="error")fileDatesProblem=fileDatesProblem??DeskWord(data,"text");
        if(kind!="file_dates")return;
        fileDatesProblem=DeskWord(data,"problem");
        if(String.IsNullOrEmpty(fileDatesProblem)){DatesShow(data,Path.GetFileName(fileDatesPath));if(dateItems.Count==0)fileDatesProblem=dateSaid.Text;}
    }
    // How much of the file was read, when not all of it.
    string FileDatesRead(Dictionary<string,object> data,bool file){
        if(!file || !Flag(data,"more"))return "";
        int pages=(int)(UsageInt(data,"pages")??0);
        return pages>0?"Only the first "+pages+" pages of the file were read. ":"Only the first part of the file was read. ";
    }

    // ---- self-test: the worker's words as they come. No model, no dialog, no other app.
    async Task Check_FileDates(){
        int vendor=cfg.Vendor,scope=Scope.SelectedIndex,picked=0;string palette=Theme.Current.Name,key=cfg.Keys[1];
        string path=Path.Combine(Path.GetTempPath(),"jm-dates-"+Guid.NewGuid().ToString("N")+".pdf");
        checkPick=delegate{picked++;return null;};
        try{
            Restore();Back();
            const string words="Add the deadlines in this PDF to my calendar";
            Scope.SelectedIndex=-1;   // no app is needed
            cfg.Vendor=7;
            if(!TryDates(words) || picked>0 || dateWindow!=null)throw new Exception("A file is asked for without a model");
            cfg.Vendor=1;cfg.Keys[1]="sk-test";
            if(!TryDates(words) || picked!=1 || dateWindow!=null)throw new Exception("With no file chosen something began");
            FileDatesShow(@"C:\x\Syllabus.pdf");await Settle();
            var asks=(Dictionary<string,object>)FileDatesRequest(words)["file_dates"];
            if((string)asks["file"]!=@"C:\x\Syllabus.pdf" || (string)asks["ask"]!=words || ((string)asks["today"]).Length!=10 || asks.Count!=3)throw new Exception("What the worker is asked");
            if(!fileDatesStop.IsVisible || !dateSaid.Text.StartsWith("Reading the file"))throw new Exception("While it reads: "+dateSaid.Text);
            int year=DateTime.Now.Year+1;var view=dateWindow;
            FileDatesEvent(json.Deserialize<Dictionary<string,object>>("{\"kind\":\"file_dates\",\"pages\":20,\"more\":true,\"left\":1,\"aimed\":false,\"items\":["+
                "{\"what\":\"Reading quiz\",\"place\":\"\",\"start\":\"2020-02-03\",\"end\":\"\",\"zone\":\"\",\"end_zone\":\"\",\"check\":[]},"+
                "{\"what\":\"Essay 1 due\",\"place\":\"\",\"start\":\""+year+"-02-12 23:59\",\"end\":\"\",\"zone\":\"\",\"end_zone\":\"\",\"check\":[]},"+
                "{\"what\":\"Midterm\",\"place\":\"Room 120\",\"start\":\""+year+"-03-04 10:00\",\"end\":\""+year+"-03-04 11:30\",\"zone\":\"\",\"end_zone\":\"\",\"check\":[\"The file says Fri Mar 4, but that day is a Thursday.\"]}]}"));
            await Settle();
            string all=String.Join(" | ",FindAll<TextBlock>(dateWindow).Where(t=>t.IsVisible).Select(t=>t.Text).Reverse());   // it finds the last first
            foreach(string part in new[]{"Syllabus.pdf \u00b7 3 dates","Only the first 20 pages","1 is in the past and not ticked","those count as this PC","1 more date could not be read. Look for it in the file.","Compare each one with the file","Room 120","Check: The file says "})
                if(!all.Contains(part))throw new Exception("The dates do not say \""+part+"\": "+all);
            if(dateWindow!=view || all.Contains("window does not") || dateItems.Count(d=>d.Take)!=2 || !dateImport.IsVisible)throw new Exception("The dates of a file: "+all);
            foreach(string p in new[]{"dark","light"}){Theme.Use(p);await Settle();Snapshot(Theme.Look+"-"+p+"-file-dates",dateWindow);}
            // Neither another wish, a new task nor a task on the whole screen throws them away.
            if(!TryDates(words) || !TryDates("Add this to my calendar") || picked!=1 || dateWindow!=view || !dateSaid.Text.StartsWith("These dates are not saved yet"))throw new Exception("Dates that are not saved are thrown away: "+dateSaid.Text);
            DatesLeave();
            if(dateWindow!=view)throw new Exception("The dates of a file close with a task");
            FileDatesShow(@"C:\x\Notes.pdf");FileDatesEvent(new Dictionary<string,object>{{"kind","file_dates"},{"text",""},{"problem","No date was found in that file."}});
            if(dateItems.Count>0 || fileDatesProblem!="No date was found in that file.")throw new Exception("A fault is not kept: "+fileDatesProblem);
            // The whole way, from the words to the list, with a worker made up here.
            Dictionary<string,object> asked=null;
            File.WriteAllText(path,"x");
            checkPick=delegate{return path;};
            ownCheck=async delegate(Dictionary<string,object> fields,Action<Dictionary<string,object>> heard){
                asked=fields;await Settle();
                heard(json.Deserialize<Dictionary<string,object>>("{\"kind\":\"file_dates\",\"pages\":1,\"more\":false,\"full\":true,\"left\":0,\"aimed\":false,\"items\":[{\"what\":\"Lab report\",\"place\":\"\",\"start\":\""+year+"-05-02\",\"end\":\"\",\"zone\":\"\",\"end_zone\":\"\",\"check\":[]}]}"));
            };
            Prompt.Text=words;
            if(!TryDates(words))throw new Exception("The words are not taken");
            await Settle();await Settle();
            all=dateWindow==null?"":String.Join(" | ",FindAll<TextBlock>(dateWindow).Where(t=>t.IsVisible).Select(t=>t.Text));
            if(asked==null || (string)((Dictionary<string,object>)asked["file_dates"])["file"]!=path || Prompt.Text!="" || dateItems.Count!=1 || !all.Contains("At most 60 dates") || !all.Contains("Lab report"))throw new Exception("From the words to the dates: "+lastError+" "+all);
        }finally{
            ownCheck=null;if(File.Exists(path))File.Delete(path);
            checkPick=null;cfg.Vendor=vendor;cfg.Keys[1]=key;Theme.Use(palette);DatesClose();Scope.SelectedIndex=scope;Prompt.Clear();Back();
        }
    }
}
