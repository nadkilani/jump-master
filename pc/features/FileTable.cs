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

// "Put the table in this PDF into Excel": the person picks the file and a worker of its own (OwnWorker.cs, freefall_pc/
// features/view_table.py) asks the model once. A window shows the table, whether its amounts add up to the total in the
// file, and copies it or saves it as a new workbook. The words are in FileTableRules.cs.
partial class Desktop {
    Window fileTable;
    List<string[]> fileRows=new List<string[]>();   // header first
    List<string[]> fileValues=new List<string[]>();   // the number each cell below the header is, or ""
    List<string> fileNotes=new List<string>();
    bool fileTableDone;           // saved or copied
    Process fileTableWorker;
    bool fileTableStopped,fileTableLimit;
    string fileTablePath,fileTableTask,fileTableProblem;
    TextBlock fileTableSaid,fileTableFacts;
    Button fileTableStop;

    void Init_FileTable(){AppClosing+=delegate{if(fileTable!=null)fileTable.Close();};}

    // From TryScreenTable (ScreenTable.cs): true when the words were taken.
    bool TryFileTable(string task){
        if(live || mcpTaskId>0 || (handoffRunIdentity!=null && task==(handoffRunTask??"").Trim()))return false;
        int index=Scope.SelectedIndex,v=cfg.Vendor;
        if(index>=identities.Count || !FileTableRules.Match(task,index>=0 && !ScreenAt(index)) || RoutineRules.Match(task,routineList.Select(r=>SavedOf(r.Name,PlanOf(r))))!=null)return false;
        if(v==0 || v==7){Add("Issue","Making a table needs a model. Choose one in Settings, then ask again.");return true;}
        if(NeedsKey(v) && String.IsNullOrWhiteSpace(RunKey(v))){Restore();Edit();Secret.Focus();return true;}
        if(fileTableWorker!=null){
            if(fileTable==null)Add("Issue","The last table is ending. Ask again in a moment.");
            else{fileTableSaid.Text="This table is not ready yet. Stop it first, or ask again afterwards.";fileTable.Activate();}
            return true;
        }
        if(fileTable!=null && fileRows.Count>0 && !fileTableDone){
            fileTableSaid.Text="This table is not saved. Open it in Excel, copy it or close this window, then ask again.";fileTable.Activate();
            return true;
        }
        string not=OwnProblem(v,task);
        if(not!=null){Add("Issue",not);return true;}
        string file=ChosenFile(index,task,"Choose the file with the table","no table was made");
        if(file==null)return true;
        Prompt.Clear();
        FileTableShow(file,task);
        var t=FileTableRead();
        return true;
    }

    void FileTableShow(string file,string task){
        if(fileTable!=null)fileTable.Close();
        fileTablePath=file;fileTableTask=task;fileTableStopped=fileTableLimit=false;fileTableProblem=null;fileTableDone=false;fileRows=new List<string[]>();
        var view=fileTable=new Window{Title="Table from "+Path.GetFileName(file),Width=Math.Min(Theme.PageWidth,SystemParameters.WorkArea.Width),
            MinWidth=Theme.PracticeWidth,WindowStartupLocation=WindowStartupLocation.CenterScreen,UseLayoutRounding=true};
        DeskStyle(view);FitPage(view);
        // No screen capture holds the words of the file, as with the table from the screen.
        view.SourceInitialized+=delegate{SetWindowDisplayAffinity(new WindowInteropHelper(view).Handle,0x11);};
        view.Closed+=delegate{FileTableStop();if(fileTable==view){fileTable=null;fileRows=new List<string[]>();}};
        var pane=new StackPanel{Margin=Theme.WindowPad};
        pane.Children.Add(Ui.Text(view.Title,Theme.SayLarge,Token.Ink));
        fileTableSaid=Ui.Note("Reading the file. A long table can take a few minutes.");fileTableSaid.Margin=Theme.NoteGap;pane.Children.Add(fileTableSaid);
        fileTableStop=Ui.Secondary("Stop","Stop reading the file",delegate{FileTableStop();});
        fileTableStop.HorizontalAlignment=HorizontalAlignment.Left;fileTableStop.Margin=Theme.Above;pane.Children.Add(fileTableStop);
        view.Content=pane;view.Show();
    }
    void FileTableStop(){fileTableStopped=true;if(fileTableWorker!=null)Kill(fileTableWorker);}
    Dictionary<string,object> FileTableRequest(){
        var fields=OwnRequest(cfg.Vendor,"Make a table");
        fields["file_table"]=new Dictionary<string,object>{{"ask",fileTableTask},{"file",fileTablePath}};
        return fields;
    }
    async Task FileTableRead(){
        var view=fileTable;
        string problem=await OwnWork(FileTableRequest(),w=>{fileTableWorker=w;},()=>fileTableStopped,data=>{if(fileTable==view)FileTableEvent(data);});
        if(fileTable!=view || closing || fileRows.Count>0)return;
        fileTableStop.Visibility=Visibility.Collapsed;
        fileTableSaid.Text=fileTableStopped?"You stopped it. No table was made.":fileTableProblem??(fileTableLimit?"It stopped at your usage limit.":problem??"It ended early. Ask again.");
    }
    void FileTableEvent(Dictionary<string,object> data){
        // One request was allowed, and so is its answer: the worker ends by itself.
        if(OwnUsage(data,stop=>{fileTableLimit=true;}))return;
        string kind=DeskWord(data,"kind");
        if(kind=="error")fileTableProblem=fileTableProblem??DeskWord(data,"text");
        if(kind!="file_table")return;
        fileTableProblem=DeskWord(data,"problem");
        if(!String.IsNullOrEmpty(fileTableProblem))return;
        fileTableProblem=null;
        object value;
        data.TryGetValue("columns",out value);var columns=TableTexts(value);
        data.TryGetValue("rows",out value);
        var rows=(value as IEnumerable??new object[0]).Cast<object>().Select(TableTexts).ToList();
        data.TryGetValue("check",out value);
        var doubt=new HashSet<string>((value as IEnumerable??new object[0]).Cast<object>().OfType<IEnumerable>().Select(p=>String.Join(",",p.Cast<object>())));
        if(columns.Count==0 || rows.Count==0 || rows.Any(r=>r.Count!=columns.Count))return;
        data.TryGetValue("values",out value);
        fileValues=(value as IEnumerable??new object[0]).Cast<object>().Select(TableTexts).Select(r=>r.ToArray()).ToList();
        if(fileValues.Count!=rows.Count || fileValues.Any(r=>r.Length!=columns.Count))return;
        foreach(string at in doubt){var p=at.Split(',');fileValues[Int32.Parse(p[0])][Int32.Parse(p[1])]="";}   // marked "check", it stays text
        // Excel shows the bare number, so its heading names the currency.
        data.TryGetValue("units",out value);
        var units=TableTexts(value);
        for(int c=0;c<columns.Count && c<units.Count;c++)columns[c]=DeskRules.Named(columns[c],units[c]);
        fileRows=new[]{columns.ToArray()}.Concat(rows.Select((r,i)=>r.Select((text,c)=>doubt.Contains(i+","+c)?text+TableRules.Check:text).ToArray())).ToList();
        data.TryGetValue("sums",out value);
        var sums=(value as IEnumerable??new object[0]).Cast<object>().OfType<Dictionary<string,object>>().Select(d=>
            new FileTableRules.Sum{Column=Field(d,"column")??"",Added=Field(d,"sum")??"",Said=Field(d,"said")??"",Agrees=Flag(d,"agrees")}).ToList();
        var odd=FileTableRules.Odd(sums);
        data.TryGetValue("texts",out value);
        foreach(var d in (value as IEnumerable??new object[0]).Cast<object>().OfType<Dictionary<string,object>>())odd.Add(FileTableRules.Texts(Field(d,"column")??"",(int)(UsageInt(d,"count")??0)));
        data.TryGetValue("unchecked",out value);
        odd.AddRange(TableTexts(value).Select(FileTableRules.Unchecked));
        var notes=FileTableRules.Notes(sums,rows.Count,FileTableRules.Seen(columns.Count),doubt.Count,(int)(UsageInt(data,"left")??0),Flag(data,"cut"),rows.Last().FirstOrDefault(c=>c!="")??"",
            (int)(UsageInt(data,"others")??0),(int)(UsageInt(data,"pages")??0),Flag(data,"more"),Flag(data,"aimed"));
        fileNotes=odd.Concat(notes).ToList();
        FileTableFill(odd,notes);
    }
    void FileTableFill(List<string> odd,List<string> notes){
        var pane=new DockPanel{Margin=Theme.WindowPad};
        var head=new StackPanel();DeskDock(pane,head,Theme.Below);
        head.Children.Add(Ui.Text(fileTable.Title,Theme.SayLarge,Token.Ink));
        fileTableFacts=Ui.FactLine(FileTableRules.Rows(fileRows.Count-1),"Nothing is saved yet");head.Children.Add(DeskGap(fileTableFacts,Theme.NoteGap));
        foreach(string line in odd){var look=Ui.Note(line);Ui.Paint(look,TextBlock.ForegroundProperty,Token.Signal);head.Children.Add(look);}
        foreach(string line in notes)head.Children.Add(Ui.Note(line));
        var foot=new StackPanel{Margin=Theme.Above};DockPanel.SetDock(foot,Dock.Bottom);pane.Children.Add(foot);
        var actions=new WrapPanel();foot.Children.Add(actions);
        var open=Ui.Primary("Open in Excel","Save the table as a new workbook and open it",delegate{FileTableSave();});open.Margin=Theme.After;actions.Children.Add(open);
        actions.Children.Add(Ui.Secondary("Copy table","Copy the table to paste into a spreadsheet",delegate{fileTableDone|=TableCopy(DeskRules.Pasted(fileRows,fileValues,System.Globalization.CultureInfo.CurrentCulture.NumberFormat.NumberDecimalSeparator),fileTableSaid);}));
        fileTableSaid=Ui.Note("");foot.Children.Add(fileTableSaid);
        pane.Children.Add(TableGrid(fileRows.Take(FileTableRules.Seen(fileRows[0].Length)+1).ToList()));
        if(fileRows[0].Length>3)fileTable.Width=Math.Min(Theme.DeskWidth,SystemParameters.WorkArea.Width);
        fileTable.Content=pane;FitMore(fileTable);
    }
    string FileTableSave(string folder=null){
        string path=TableSave(fileTableTask,Path.GetFileName(fileTablePath),fileRows,fileNotes,fileTableSaid,folder,fileValues);
        if(path!=null){fileTableDone=true;fileTableFacts.Text=FileTableRules.Rows(fileRows.Count-1);}
        return path;
    }

    // ---- self-test: the worker's words as they come. No model, no dialog, no other app.
    async Task Check_FileTable(){
        int vendor=cfg.Vendor,scope=Scope.SelectedIndex,picked=0;string palette=Theme.Current.Name,key=cfg.Keys[1];
        string folder=Path.Combine(Path.GetTempPath(),"jm-filetable-"+Guid.NewGuid().ToString("N")),path=Path.Combine(folder,"statement.pdf");
        checkPick=delegate{picked++;return null;};
        try{
            Restore();Back();
            const string words="Put the table in this PDF into Excel";
            Scope.SelectedIndex=-1;   // no app is needed
            cfg.Vendor=7;
            if(!TryScreenTable(words) || picked>0 || fileTable!=null)throw new Exception("A file is asked for without a model");
            cfg.Vendor=1;cfg.Keys[1]="sk-test";
            if(!TryScreenTable(words) || picked!=1 || fileTable!=null)throw new Exception("With no file chosen something began");
            Directory.CreateDirectory(folder);File.WriteAllText(path,"x");
            Dictionary<string,object> asked=null;
            checkPick=delegate{return path;};
            ownCheck=async delegate(Dictionary<string,object> fields,Action<Dictionary<string,object>> heard){
                asked=fields;await Settle();
                if(!fileTableStop.IsVisible || !fileTableSaid.Text.StartsWith("Reading the file"))throw new Exception("While it reads: "+fileTableSaid.Text);
                heard(json.Deserialize<Dictionary<string,object>>("{\"kind\":\"file_table\",\"columns\":[\"Date\",\"Description\",\"Amount\",\"Fee\"],\"rows\":[[\"03/02/2026\",\"Coffee beans\",\"18,40\",\"1.00\"],[\"03/05/2026\",\"=1+1\",\"-7,00\",\"\"]],\"values\":[[\"\",\"\",\"18.40\",\"1.00\"],[\"\",\"\",\"-7.00\",\"\"]],\"units\":[\"\",\"\",\"CHF\",\"\"],"+
                    "\"check\":[[0,1]],\"sums\":[{\"column\":\"Amount\",\"sum\":\"11.40\",\"said\":\"11.40\",\"agrees\":true},{\"column\":\"Fee\",\"sum\":\"1.00\",\"said\":\"2.00\",\"agrees\":false}],\"texts\":[{\"column\":\"Fee\",\"count\":1}],\"unchecked\":[\"Balance\"],\"left\":1,\"cut\":false,\"others\":2,\"pages\":20,\"more\":true,\"aimed\":false}"));
            };
            Prompt.Text=words;
            if(!TryScreenTable(words))throw new Exception("The words are not taken");
            await Settle();await Settle();
            var wish=asked==null?null:(Dictionary<string,object>)asked["file_table"];
            if(wish==null || wish.Count!=2 || (string)wish["file"]!=path || (string)wish["ask"]!=words || Prompt.Text!="" || fileTable==null)throw new Exception("From the words to the table: "+lastError);
            string all=String.Join(" | ",FindAll<TextBlock>(fileTable).Where(t=>t.IsVisible).Select(t=>t.Text).Reverse());   // it finds the last first
            foreach(string part in new[]{"Table from statement.pdf","2 rows \u00b7 Nothing is saved yet","\u201cFee\u201d adds up to 1.00, but the file says 2.00","\u201cAmount\u201d adds up to 11.40, the total","first 20 pages","1 row could not be read","\u201cFee\u201d is no plain number, so","\u201cBalance\u201d could not be checked","Amount (CHF)","1 value is marked","2 other tables","Coffee beans (check) | 18,40 | 1.00"})
                if(!all.Contains(part))throw new Exception("The table does not say \""+part+"\": "+all);
            foreach(string p in new[]{"dark","light"}){Theme.Use(p);await Settle();Snapshot(Theme.Look+"-"+p+"-file-table",fileTable);}
            Prompt.Text=words;
            if(!TryScreenTable(words) || fileRows.Count!=3 || !fileTableSaid.Text.StartsWith("This table is not saved"))throw new Exception("A second wish throws the table away: "+fileTableSaid.Text);
            string made=FileTableSave(folder);
            if(made==null || !made.EndsWith(".xlsx") || new FileInfo(made).Length<2000 || !fileTableSaid.Text.Contains(made) || fileTableFacts.Text!="2 rows")throw new Exception("The workbook was not saved: "+fileTableSaid.Text);
            // A fault is said in the window, and there is nothing to save.
            ownCheck=async delegate(Dictionary<string,object> fields,Action<Dictionary<string,object>> heard){
                await Settle();heard(new Dictionary<string,object>{{"kind","file_table"},{"text",""},{"problem","No table was found in that file."}});
            };
            Prompt.Text=words;
            if(!TryScreenTable(words))throw new Exception("A second wish is not taken");
            await Settle();await Settle();
            if(fileRows.Count>0 || fileTableStop.IsVisible || fileTableSaid.Text!="No table was found in that file.")throw new Exception("A fault is not said: "+fileTableSaid.Text);
        }finally{
            checkPick=null;ownCheck=null;cfg.Vendor=vendor;cfg.Keys[1]=key;Theme.Use(palette);if(fileTable!=null)fileTable.Close();Scope.SelectedIndex=scope;Prompt.Clear();Back();
            if(Directory.Exists(folder))Directory.Delete(folder,true);
        }
    }
}
