using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;

// "Put these hotels in a spreadsheet": a table of what one app shows now, to copy into Excel or Google Sheets or to
// save as a workbook. It is a Guide task with one more field: the worker (freefall_pc/features/screen_table.py) asks
// the model once, runs nothing, and marks each value that is not in the words the window gives. The words are a
// stranger's, so they are shown as text only. "Add from the screen" asks the same again with the same columns, for the
// next page or another site, and puts the new rows below. The table is held by its window and is gone when that closes.
partial class Desktop {
    bool tableRun;                // only while its own Run is under way
    string tableFrom="", tableApp="", tableTask="";   // of the last task when it was a table; an open window keeps its own
    bool tableMore;               // that Run adds to the table in the open window
    const int TableMost=300;      // rows in one window
    List<string[]> tableRows=new List<string[]>();   // header first
    List<string> tableNotes=new List<string>();
    string tableSource="";bool tableAimed;int tableChecks;   // the apps it was read from; whether one screen seemed to give orders; how many values are marked
    Window tableWindow;
    TextBlock tableSaid;
    Button tableAdd;
    bool TableAdding{get{return tableMore && tableWindow!=null;}}

    void Init_ScreenTable(){
        AddApprovalLine(delegate(RunPlan plan){return tableRun && plan.Task==tableTask?(tableFile!=null?tableForm?FormRules.Shares(Path.GetFileName(tableFile)):CheckRules.Shares(Path.GetFileName(tableFile)):tableDates?"You get a list of the dates on the screen. Nothing is pressed, changed or added to your calendar.":"You get a table of what is on the screen. Nothing is pressed or changed."):null;});
        AddRequestFields(delegate(RunPlan plan,Dictionary<string,object> fields){if(tableRun && plan.Task==tableTask){fields["screen_table"]=TableAdding?(object)tableRows[0]:true;if(tableFile!=null)fields["check_file"]=tableFile;if(tableForm)fields["fill_form"]=true;if(tableDates)fields["screen_dates"]=DateTime.Now.ToString("yyyy-MM-dd",System.Globalization.CultureInfo.InvariantCulture);}});
        On("screen_table",e=>TableShow(e.Data));
        AppClosing+=TableClose;ConversationCleared+=TableClose;
        // Before a model is shown a whole screen, as with the other lists.
        TaskStarting+=delegate(RunPlan plan){if(!tableRun)tableTask="";if((tableRun && !TableAdding) || (plan.Vendor!=0 && plan.Vendor!=7 && ScreenAt(Scope.SelectedIndex)))TableClose();};
    }
    void TableClose(){if(tableWindow!=null)tableWindow.Close();}

    // From Run (App.cs): true when the words were taken.
    bool TryScreenTable(string task,bool resume=false){
        if(tableRun || Demo || (live && !resume) || mcpTaskId>0 || (handoffRunIdentity!=null && task==(handoffRunTask??"").Trim()))return false;
        if(!resume && TryFileTable(task))return true;   // features/FileTable.cs
        int index=Scope.SelectedIndex;
        // Continued after a pause or the usage limit it is a table still, never a task that may click.
        if(resume){
            if(task!=tableTask)return false;
            if(live)Add("Issue","Stop hands-free, then ask for the table again.");
            else if(index<0 || ScreenAt(index) || cfg.Vendor==7)Add("Issue","Choose the app that shows it and a model, then ask again.");
            else{var t=TableRun(index,task,true);}
            return true;
        }
        var fit=TableRules.Fit(task,index<0?null:ScreenAt(index)?"":VideoApp());
        if(fit==TableFit.No || RoutineRules.Match(task,routineList.Select(r=>SavedOf(r.Name,PlanOf(r))))!=null)return false;
        if(fit==TableFit.Share)Add("Issue","Choose the app that shows it, not the whole screen, then ask again.");
        else if(cfg.Vendor==7)Add("Issue","Making a table needs a model. Choose one in Settings, then ask again.");
        else{var t=TableRun(index,task);}
        return true;
    }
    async Task TableRun(int index,string task,bool resume=false,bool more=false,string file=null,bool dates=false,bool form=false){
        if(!resume){tableFile=file;tableDates=dates;tableForm=form;}   // features/CheckFile.cs, features/Dates.cs, features/Form.cs
        int before=mode;
        tableApp=identities[index];tableRun=true;tableMore=more;tableFrom=AppTitle(index);tableTask=task;SetMode(1);
        try{await Run(resume);}catch(Exception ex){Add("Issue",ex.Message);}
        finally{tableRun=tableMore=false;if(!Busy && mode==1)SetMode(before);}
    }
    // "Add from the screen": why not, or null.
    string TableMoreProblem(){
        int index=Scope.SelectedIndex;
        return Busy || speech!=null || reviewing || paused || usage.Paused!=null?"Something is still under way or paused. Finish it, then add again.":
            live?"Stop hands-free, then add again.":
            Prompt.Text.Trim().Length>0?"Send or clear the words in the task field, then add again.":
            index<0 || ScreenAt(index)?"Choose the app that shows more, then add again.":
            cfg.Vendor==0 || cfg.Vendor==7?"Reading the screen needs a model. Choose one in Settings, then add again.":
            tableRows.Count>TableMost?"This table is full. Copy or save it, then ask for a new one.":null;
    }
    async Task TableMore(string task){
        string problem=TableMoreProblem();
        if(problem!=null){tableSaid.Text=problem;return;}
        const string reading="Reading the screen.";
        tableSaid.Text=reading;tableAdd.IsEnabled=false;
        Prompt.Text=task;
        await TableRun(Scope.SelectedIndex,task,false,true);
        // However it ended, it is over: words left in the task field, or a task kept for after the usage limit, would
        // make a new table and close this one.
        if(Prompt.Text==task)Prompt.Clear();
        if(usageInterrupted==task){usageInterrupted=null;UsageShow();}
        tableTask="";
        if(tableWindow==null)return;
        tableAdd.IsEnabled=true;
        if(usage.Paused!=null && tableSaid.Text==reading)tableSaid.Text="Nothing was added. "+usage.PauseText()+" Allow more on the home screen, then add again.";
        else if(tableSaid.Text==reading)tableSaid.Text="Nothing was added.";
    }

    // ---- the window
    static List<string> TableTexts(object list){return (list as IEnumerable??new object[0]).Cast<object>().Select(v=>v as string??"").ToList();}
    void TableShow(Dictionary<string,object> data){
        object value;
        string problem=Field(data,"problem");
        bool adding=TableAdding;
        if(tableMore && !adding)return;   // its window was closed meanwhile
        if(!String.IsNullOrEmpty(problem)){Add("Issue",problem);if(adding)tableSaid.Text=problem;return;}
        data.TryGetValue("columns",out value);
        var columns=TableTexts(value);
        data.TryGetValue("rows",out value);
        var rows=(value as IEnumerable??new object[0]).Cast<object>().Select(TableTexts).Where(r=>r.Count==columns.Count).ToList();
        if(columns.Count==0 || rows.Count==0)return;
        data.TryGetValue("check",out value);
        var doubt=new HashSet<string>((value as IEnumerable??new object[0]).Cast<object>().OfType<IEnumerable>().Select(p=>String.Join(",",p.Cast<object>())));
        // What is copied or saved says "check" too.
        var read=rows.Select((r,i)=>r.Select((text,c)=>doubt.Contains(i+","+c)?text+TableRules.Check:text).ToArray()).ToList();
        if(adding){
            if(!tableRows[0].SequenceEqual(columns)){tableSaid.Text="Nothing was added.";return;}
            var added=TableRules.AddNew(tableRows,read);
            tableChecks+=added.Sum(i=>columns.Where((h,c)=>doubt.Contains(i+","+c)).Count());
            if(!tableSource.Split(new[]{", "},StringSplitOptions.None).Contains(tableFrom))tableSource+=", "+tableFrom;
            tableAimed|=Flag(data,"aimed");
            TableFill(tableWindow,tableTask);FitMore(tableWindow);
            tableSaid.Text=TableRules.Added(added.Count,read.Count);
            return;
        }
        TableClose();
        tableChecked=tableFile==null?null:Path.GetFileName(tableFile);tablePages=(int)(UsageInt(data,"pages")??0);tablePagesMore=Flag(data,"more");tableLeft=(int)(UsageInt(data,"left")??0);
        tableSource=tableFrom;tableAimed=Flag(data,"aimed");tableChecks=doubt.Count;
        tableRows=new[]{columns.ToArray()}.Concat(read).ToList();
        var view=tableWindow=new Window{Title=tableChecked!=null?"Checked against a file":"Table from the screen",Width=Math.Min(columns.Count>3?Theme.DeskWidth:Theme.PageWidth,SystemParameters.WorkArea.Width),
            MinWidth=Theme.PracticeWidth,
            WindowStartupLocation=WindowStartupLocation.CenterScreen,UseLayoutRounding=true};
        DeskStyle(view);FitPage(view);
        // No screen capture holds the table either, as with Due this week.
        view.SourceInitialized+=delegate{SetWindowDisplayAffinity(new WindowInteropHelper(view).Handle,0x11);};
        view.Closed+=delegate{if(tableWindow==view){tableWindow=null;tableAdd=null;tableRows=new List<string[]>();}};
        TableFill(view,tableTask);
        view.Show();
    }
    void TableFill(Window view,string task){
        int count=tableRows.Count-1;
        tableNotes=tableChecked!=null?CheckRules.Notes(tableChecks,tableAimed,tablePages,tablePagesMore,tableLeft):TableRules.Notes(tableChecks,tableAimed);
        var pane=new DockPanel{Margin=Theme.WindowPad};
        var head=new StackPanel();DeskDock(pane,head,Theme.Below);
        head.Children.Add(Ui.Text(tableChecked!=null?"Checked against a file":"Table from the screen",Theme.SayLarge,Token.Ink));
        head.Children.Add(DeskGap(Ui.FactLine(tableChecked==null?tableSource:tableSource+" and "+tableChecked,count+(tableChecked!=null?" to look at":count==1?" row":" rows"),"Read at "+DateTime.Now.ToString("t")),Theme.NoteGap));
        foreach(string line in tableNotes)head.Children.Add(Ui.Note(line));
        var foot=new StackPanel{Margin=Theme.Above};DockPanel.SetDock(foot,Dock.Bottom);pane.Children.Add(foot);
        var actions=new WrapPanel();foot.Children.Add(actions);
        var copy=Ui.Primary("Copy table","Copy the table to paste into a spreadsheet",delegate{TableCopy(DeskRules.Tabbed(tableRows,true),tableSaid);});copy.Margin=Theme.After;actions.Children.Add(copy);
        var open=Ui.Secondary("Open in Excel","Save the table as a new workbook and open it",delegate{TableOpen(task,tableSource);});open.Margin=Theme.After;actions.Children.Add(open);
        tableAdd=Ui.Secondary("Add from the screen","Read what the app shows now and add the new rows",delegate{var t=TableMore(task);});actions.Children.Add(tableAdd);
        tableAdd.Visibility=Show(tableChecked==null);
        tableSaid=Ui.Note("");foot.Children.Add(tableSaid);
        pane.Children.Add(TableGrid(tableRows));
        view.Content=pane;
    }
    // Also for the table in a file (FileTable.cs), as the two below.
    static ScrollViewer TableGrid(List<string[]> rows){
        var grid=new Grid();
        foreach(string c in rows[0])grid.ColumnDefinitions.Add(new ColumnDefinition{Width=new GridLength(1,GridUnitType.Star),MinWidth=Theme.RowLabelWidth});
        for(int r=0;r<rows.Count;r++){
            grid.RowDefinitions.Add(new RowDefinition{Height=GridLength.Auto});
            for(int c=0;c<rows[0].Length;c++){
                var text=DueText(r==0?Theme.Small:Theme.Body);text.Text=rows[r][c];text.Margin=Theme.After;
                var ruled=Ui.Card(text);Grid.SetRow(ruled,r);Grid.SetColumn(ruled,c);grid.Children.Add(ruled);
            }
        }
        return new ScrollViewer{Content=grid,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,HorizontalScrollBarVisibility=ScrollBarVisibility.Auto};
    }
    static bool TableCopy(string text,TextBlock said){
        try{Clipboard.SetText(text);said.Text="Copied. Click a cell in a spreadsheet and press Ctrl+V.";return true;}
        catch(System.Runtime.InteropServices.ExternalException){said.Text="The clipboard is in use by another app. Copy again.";return false;}
    }
    // The new file's path, or null when it was not saved.
    string TableOpen(string task,string from,string folder=null){return TableSave(task,from,tableRows,tableNotes,tableSaid,folder);}
    string TableSave(string task,string from,List<string[]> rows,List<string> notes,TextBlock said,string folder,List<string[]> values=null){
        string path;
        try{
            folder=folder??JumpMasterDocuments();Directory.CreateDirectory(folder);
            var when=DateTime.Now;
            path=DeskFiles.NewPath(folder,DeskFiles.FileName(task,when,".xlsx"));
            DeskFiles.SaveTable(path,task,from,rows,notes,when,null,values);
        }catch(IOException e){said.Text="The table was not saved. "+e.Message;return null;}
        catch(UnauthorizedAccessException e){said.Text="The table was not saved. "+e.Message;return null;}
        said.Text="Saved: "+path;
        if(testing)return path;   // the self-test opens no app
        try{using(var shown=Process.Start(new ProcessStartInfo(path){UseShellExecute=true})){}}
        catch(System.ComponentModel.Win32Exception){said.Text+="\nNo app on this PC opened it.";}
        return path;
    }

    // ---- self-test: a made-up answer of the worker. No model, no other app.
    async Task Check_ScreenTable(){
        string identity=cfg.ScopeIdentity,from=tableFrom,asked=tableTask,palette=Theme.Current.Name;
        string folder=Path.Combine(Path.GetTempPath(),"jm-table-"+Guid.NewGuid().ToString("N"));
        int vendor=cfg.Vendor,scope=Scope.SelectedIndex,items=Scope.Items.Count,ids=identities.Count;
        try{
            Restore();Back();
            cfg.Vendor=7;
            Scope.Items.Add("chrome   \u00b7   4321");identities.Add("4321-1");
            Scope.SelectedIndex=Scope.Items.Count-1;
            if(!TryScreenTable("Put these hotels in a spreadsheet") || TryScreenTable("Open the first hotel") || TryScreenTable("Put these hotels in a spreadsheet",true) || Busy || tableWindow!=null)
                throw new Exception("Words that ask for a table are not taken, others are, or a task began");
            tableFrom="Chrome";tableTask="Put these hotels in a spreadsheet";
            Dispatch(json.Deserialize<Dictionary<string,object>>("{\"kind\":\"screen_table\",\"text\":\"\",\"problem\":\"\",\"aimed\":true,\"columns\":[\"Hotel\",\"Price\",\"Rating\",\"Area\"],"+
                "\"rows\":[[\"Hotel one\",\"$189\",\"8.9\",\"north\"],[\"=1+1\",\"$1,204.50\",\"\",\"south\"],[\"short\"]],\"check\":[[1,1]]}"));
            await Settle();
            string all=String.Join(" | ",FindAll<TextBlock>(tableWindow).Where(t=>t.IsVisible).Select(t=>t.Text).Reverse());   // it finds the last first
            foreach(string part in new[]{"Chrome \u00b7 2 rows","Only what was on the screen","1 value is marked","seems to give orders","Hotel one | $189 | 8.9 | north","$1,204.50 (check)"})
                if(!all.Contains(part))throw new Exception("The table does not say \""+part+"\": "+all);
            if(all.Split(new[]{"(check)"},StringSplitOptions.None).Length!=2)throw new Exception("Other values are marked too: "+all);
            foreach(string p in new[]{"dark","light"}){Theme.Use(p);await Settle();Snapshot(Theme.Look+"-"+p+"-screen-table",tableWindow);}
            // The next screen: a row that is there already, one that is new, from another app.
            tableMore=true;tableFrom="Edge";
            Dispatch(json.Deserialize<Dictionary<string,object>>("{\"kind\":\"screen_table\",\"text\":\"\",\"problem\":\"\",\"aimed\":false,\"columns\":[\"Hotel\",\"Price\",\"Rating\",\"Area\"],"+
                "\"rows\":[[\"=1+1\",\"$1,204.50\",\"\",\"south\"],[\"Hotel three\",\"$95\",\"7.1\",\"west\"]],\"check\":[]}"));
            await Settle();
            all=String.Join(" | ",FindAll<TextBlock>(tableWindow).Where(t=>t.IsVisible).Select(t=>t.Text).Reverse());   // it finds the last first
            foreach(string part in new[]{"Chrome, Edge \u00b7 3 rows","Hotel one | $189","Hotel three | $95 | 7.1 | west","seems to give orders","Added 1 row. 1 was there already."})
                if(!all.Contains(part))throw new Exception("After adding, the table does not say \""+part+"\": "+all);
            Snapshot(Theme.Look+"-screen-table-added",tableWindow);
            await TableMore(tableTask);
            if(Busy || !tableSaid.Text.Contains("needs a model") || Prompt.Text!="")throw new Exception("Adding began without a model, or left words behind: "+tableSaid.Text);
            Prompt.Text="my own words";await TableMore(tableTask);
            if(Busy || Prompt.Text!="my own words")throw new Exception("Adding took the person's own words");
            Prompt.Clear();tableMore=false;
            if(tableRows.Count!=4 || tableWindow==null)throw new Exception("Refused adds changed the table");
            string path=TableOpen(tableTask,tableFrom,folder);
            if(path==null || !File.Exists(path) || !tableSaid.Text.Contains(path))throw new Exception("The workbook was not saved: "+tableSaid.Text);
            TableClose();
            if(tableRows.Count!=0)throw new Exception("The table outlives its window");
        }finally{
            tableMore=false;TableClose();Theme.Use(palette);tableFrom=from;tableTask=asked;cfg.Vendor=vendor;Scope.SelectedIndex=scope;
            while(Scope.Items.Count>items)Scope.Items.RemoveAt(Scope.Items.Count-1);
            while(identities.Count>ids)identities.RemoveAt(identities.Count-1);
            cfg.ScopeIdentity=identity;Prompt.Clear();Back();
            if(Directory.Exists(folder))Directory.Delete(folder,true);
        }
    }
}
