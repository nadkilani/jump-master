using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;

// "Rename the scans in my Downloads by what they are". The words, the files and the names are in NameRules.cs. A window
// lists the files; the ones the person ticks are read, one by one, by a worker of its own (freefall_pc/features/
// view_files.py), which shares nothing on the screen. The new names stand in the list before anything is renamed, and
// Undo gives the old ones back.
partial class Desktop {
    class NameRow {public TidyFile File;public CheckBox Box;public TextBlock Note;public string Given;public ReceiptRules.Row Bill;}   // Given: what the row says once it is read
    Window nameWindow;
    TidyPlan namePlan;
    readonly List<NameRow> nameRows=new List<NameRow>();
    List<NameRow> nameAsked=new List<NameRow>();   // in the order the worker was given them
    Process nameWorker;
    bool nameBusy,nameListing,nameMoving,nameStopped;   // files are read or renamed; the folder is listed; files are renamed; Stop was pressed
    bool nameLimit;                                 // the usage limit ended the reading
    int nameVendor;                                 // the service the window names: only that one gets the files
    string nameEnd;                                 // why the reading ended, "" when it is through
    TextBlock nameSaid;
    Button nameGo,nameStop,nameUndo;

    void Init_FileNames(){AppClosing+=delegate{if(nameWindow!=null)nameWindow.Close();};}

    // From Run (App.cs): true when the words were taken.
    bool TryFileNames(string task){return TryNames(task,NameRules.Match(task),false);}
    bool TryNames(string task,TidyAsk ask,bool bills){
        if(ask==null || Floating || live || mcpTaskId>0 || RoutineRules.Match(task,routineList.Select(r=>SavedOf(r.Name,PlanOf(r))))!=null)return false;
        int v=cfg.Vendor;
        if(v==0 || v==7){Add("Issue",(bills?"Reading receipts":"Naming files by what is in them")+" needs a model. Choose one in Settings, then ask again.");return true;}
        if(NeedsKey(v) && String.IsNullOrWhiteSpace(RunKey(v))){Restore();Edit();Secret.Focus();return true;}
        Prompt.Clear();
        var t=NamesOpen(ask,bills);
        return true;
    }
    async Task NamesOpen(TidyAsk ask,bool bills){
        if(nameListing || NamesHeld())return;
        nameListing=true;
        TidyPlan plan=null;string problem=null;
        try{
            plan=await Task.Run(delegate{
                string root=tidyPlace(ask.Place);
                if(String.IsNullOrEmpty(root) || !Directory.Exists(root)){problem="There is no "+ask.Place+" folder on this PC.";return null;}
                if(!bills && TidyRules.Project(root)){problem="Your "+ask.Place+" folder holds a project, whose files need their names. Nothing was renamed.";return null;}
                return NameRules.Find(ask,root,bills?(Func<string,bool>)ReceiptRules.Likely:null);
            });
        }catch(UnauthorizedAccessException){problem="Windows does not let Jump Master read your "+ask.Place+" folder.";}
        catch(Exception){problem="Your "+ask.Place+" folder could not be read.";}
        finally{nameListing=false;}
        if(closing || NamesHeld())return;
        if(problem==null && plan.Files.Count==0)problem="No PDF, picture or Word file in your "+ask.Place+" folder can be read. Files in folders inside it are left alone.";
        if(problem!=null){Add("Issue",problem);return;}
        nameBills=bills;
        NamesShow(ask,plan);
    }

    // The window that is open still has work or an Undo to lose.
    bool NamesHeld(){
        if(nameBusy && nameWindow==null){Add("Issue","The last reading is ending. Ask again in a moment.");return true;}
        if(nameWindow==null || !(nameBusy || namePlan.Files.Any(f=>f.Moved!=null)))return false;
        if(!nameBusy)nameSaid.Text="Close this window first if the names are right. Then ask again.";
        nameWindow.Activate();
        return true;
    }

    // ---- the window
    void NamesShow(TidyAsk ask,TidyPlan plan){
        if(nameWindow!=null)nameWindow.Close();
        namePlan=plan;nameRows.Clear();nameVendor=cfg.Vendor;
        string title=(nameBills?"Receipts":"Name the files")+" in your "+ask.Place+" folder";
        var view=nameWindow=new Window{Title=title,Width=Math.Min(Theme.PageWidth,SystemParameters.WorkArea.Width),Height=Math.Min(Theme.PageWidth,SystemParameters.WorkArea.Height),
            MinWidth=Theme.PracticeWidth,MinHeight=Theme.DialogWidth,WindowStartupLocation=WindowStartupLocation.CenterScreen,UseLayoutRounding=true};
        DeskStyle(view);
        // No screen capture holds the file names either, as with Due this week.
        view.SourceInitialized+=delegate{SetWindowDisplayAffinity(new WindowInteropHelper(view).Handle,0x11);};
        view.Closing+=(s,e)=>{if(nameMoving && !closing)e.Cancel=true;};
        view.Closed+=delegate{NamesStop();if(nameWindow==view){nameWindow=null;namePlan=null;}};
        var pane=new DockPanel{Margin=Theme.WindowPad};
        var head=new StackPanel();DeskDock(pane,head,Theme.Below);
        head.Children.Add(Ui.Text(title,Theme.SayLarge,Token.Ink));
        head.Children.Add(DeskGap(Ui.FactLine(TidyRules.Count(plan.Files.Count),"PDFs, pictures and Word files",plan.Left>0?TidyRules.Count(plan.Left)+" left out":""),Theme.NoteGap));
        head.Children.Add(Ui.Note("Choose the files to read. The first page of each PDF, the picture itself or the first words of a Word file go to "+ServiceWords(nameVendor)+
            ", with everything in them. "+(nameBills?"You see each amount before the spreadsheet is made, and no file is changed.":"You see each new name before a file is renamed.")+
            (!plan.More?"":nameBills?" Only "+NameRules.Most+" files fit here: move those you are done with to another folder to reach the rest.":" There are more than these "+NameRules.Most+": rename them, close this window and ask again for the rest.")+
            (plan.Used!=null?" Pictures are left out, because "+plan.Used+" may use them.":"")));
        var foot=new StackPanel{Margin=Theme.Above};DockPanel.SetDock(foot,Dock.Bottom);pane.Children.Add(foot);
        var actions=new WrapPanel();foot.Children.Add(actions);
        nameGo=Ui.Primary("Read","Read the chosen files",delegate{if(nameEnd!=null && nameBills)ReceiptsSave();else{var t=nameEnd==null?NamesRead():NamesWork(false);}});nameGo.Margin=Theme.After;actions.Children.Add(nameGo);
        nameStop=Ui.Secondary("Stop","Stop reading",delegate{NamesStop();});actions.Children.Add(nameStop);
        nameUndo=Ui.Secondary("Undo","Give the files their old names back",delegate{var t=NamesWork(true);});actions.Children.Add(nameUndo);
        nameSaid=Ui.Note("");foot.Children.Add(nameSaid);
        var rows=new StackPanel();
        foreach(var f in plan.Files){
            var row=new NameRow{File=f,Box=Ui.Toggle(""),Note=DueText(Theme.Small)};
            NamesLabel(row,f.Name);
            row.Box.IsChecked=nameBills?ReceiptRules.Likely(f.Name):NameRules.Vague(f.Name);row.Box.Margin=Theme.Above;row.Note.Margin=Theme.NoteGap;DueSay(row.Note,"");
            row.Box.Click+=delegate{NamesClick();};
            nameRows.Add(row);rows.Children.Add(row.Box);rows.Children.Add(row.Note);
        }
        pane.Children.Add(new ScrollViewer{Content=rows,VerticalScrollBarVisibility=ScrollBarVisibility.Auto});
        view.Content=pane;
        nameEnd=null;NamesCount();
        nameSaid.Text=nameBills?(nameRows.All(r=>r.Box.IsChecked!=true)?"No name says it is a receipt, so none is chosen. Choose the ones to read.":"The files whose name says receipt or bill are chosen."):
            nameRows.All(r=>r.Box.IsChecked!=true)?"These names already seem to say what the files are, so none is chosen.":
            nameRows.Any(r=>r.Box.IsChecked!=true)?"The files whose name says nothing are chosen.":"";
        view.Show();
    }
    // In a text of its own: a box takes the first _ of plain words for a key to press.
    static void NamesLabel(NameRow row,string name){
        var words=DueText(Theme.Body);words.Text=name;row.Box.Content=words;
        System.Windows.Automation.AutomationProperties.SetName(row.Box,name);
    }
    void NamesClick(){
        NamesCount();
        if(nameBills && nameEnd!=null)ReceiptsSay(nameEnd);
    }
    void NamesCount(){
        bool read=nameEnd!=null,renamed=namePlan.Files.Any(f=>f.Moved!=null);
        int count=nameRows.Count(r=>r.Box.IsChecked==true && r.File.Moved==null && (!read || r.Given!=null));
        nameGo.Content=(!read?"Read ":nameBills?"Make a spreadsheet of ":"Rename ")+TidyRules.Count(count);nameGo.IsEnabled=count>0 && !nameBusy;
        System.Windows.Automation.AutomationProperties.SetName(nameGo,(string)nameGo.Content);
        nameStop.Visibility=Show(nameWorker!=null);
        nameUndo.Visibility=Show(renamed);nameUndo.IsEnabled=!nameBusy;
        foreach(var r in nameRows)r.Box.IsEnabled=!nameBusy && r.File.Moved==null && (!read || r.Given!=null);
    }
    void NamesStop(){nameStopped=true;if(nameWorker!=null)Kill(nameWorker);}

    // ---- reading: a worker of its own
    Dictionary<string,object> NamesRequest(){
        int v=nameVendor;
        var fields=new Dictionary<string,object>{{"vendor",Vendors[v]},{"model",RunModel(v)},{"key",RunKey(v)},{"task","Name files"},{"context",""},
            {"instructions",""},{"desktop",true},{"mode","dry-run"},{"app",""},{"identity",""},{"approved",true},
            {"view_for",nameBills?"receipts":"names"},{"view_files",nameAsked.Select(r=>Path.Combine(namePlan.Root,r.File.Name)).ToArray()}};
        // As a desk: the model's address and the usage limit. The rest is about an app or the screen.
        var extra=DeskFeatureFields(new RunPlan{Task="Name files",Scope="",App="",Identity="",Mode=0,Vendor=v});
        foreach(var name in new[]{"base_url","key_for","usage_budget"})if(extra.ContainsKey(name))fields[name]=extra[name];
        return fields;
    }
    async Task NamesRead(){
        if(nameBusy || nameWindow==null)return;
        UsageMeasure();
        if(usage.Check()!=null){UsagePause(false);nameSaid.Text=usage.PauseText();return;}
        int v=nameVendor;
        string address=v==VendorCustom && !String.IsNullOrEmpty(cfg.Keys[v]) && Normal(cfg.KeyAddresses[v])!=AddressFor(v)?"The key was saved for another address. Enter the key for this address in Settings.":
            v==VendorCustom && AddressFor(v)==""?"Enter the server address in Settings.":null;
        if(v!=cfg.Vendor)address="You chose another model service since. Close this window and ask again.";   // the window names the old one
        if(address!=null){nameSaid.Text=address;return;}
        var view=nameWindow;
        nameAsked=nameRows.Where(r=>r.Box.IsChecked==true).ToList();
        foreach(var r in nameAsked){r.Given=null;r.Bill=null;DueSay(r.Note,"");}
        nameBusy=true;nameStopped=nameLimit=false;
        string problem=null,request=json.Serialize(NamesRequest());
        workspaceCalls++;UsageMeasure();   // time in use, as a working desk is (features/Usage.cs)
        try{
            using(var w=nameWorker=Process.Start(WorkerStart(false))){
                try{
                    NamesProgress();
                    var errors=w.StandardError.ReadToEndAsync();
                    var bytes=Encoding.UTF8.GetBytes(request+"\n");
                    w.StandardInput.BaseStream.Write(bytes,0,bytes.Length);w.StandardInput.BaseStream.Flush();
                    string line;
                    while((line=await w.StandardOutput.ReadLineAsync())!=null){
                        Dictionary<string,object> data;
                        try{data=json.Deserialize<Dictionary<string,object>>(line);}catch(ArgumentException){continue;}catch(InvalidOperationException){continue;}
                        if(data!=null && nameWindow==view)NamesEvent(data);
                    }
                    await errors;w.WaitForExit();
                }catch(Exception){Kill(w);throw;}   // never on its own, with files still to send
            }
        }catch(Exception e){if(!nameStopped)problem=e.Message;}
        finally{nameWorker=null;nameBusy=false;workspaceCalls--;UsageMeasure();UsageShow();}
        if(nameWindow!=view || closing)return;
        NamesReady(nameLimit?"It stopped at your usage limit.":nameStopped?"You stopped the reading.":nameEnd??problem??"The reading ended early. Ask again.");
    }
    void NamesEvent(Dictionary<string,object> data){
        string kind=DeskWord(data,"kind");
        if(kind=="usage"){
            // Counted as a task's. The limit on requests holds in the worker; one on cost or time ends the reading here.
            Dispatch(data);UsageMeasure();
            string reached=usage.Check();
            if(reached!=null && reached!="requests"){nameLimit=true;NamesStop();UsagePause(true);}
        }
        else if(kind=="usage_limit"){nameLimit=true;if(usage.Check()!=null)UsagePause(true);}
        else if(kind=="error" && nameEnd==null)nameEnd=DeskWord(data,"text");
        else if(kind=="view_files_end")nameEnd=DeskWord(data,"text")??"";
        else if(kind=="view_file"){
            object n;
            if(!data.TryGetValue("n",out n) || !(n is int) || (int)n<0 || (int)n>=nameAsked.Count)return;
            var row=nameAsked[(int)n];
            string problem=DeskWord(data,"problem");
            if(nameBills){
                row.Bill=problem!=null?null:ReceiptRow(data,row.File.Name);
                row.Given=row.Bill==null?null:ReceiptRules.Line(row.Bill);
                if(problem==null && row.Bill==null)problem="does not look like a receipt";
            }else row.Given=problem!=null?null:NameRules.Name(DeskWord(data,"date"),DeskWord(data,"from"),DeskWord(data,"what"),row.File.Name,DateTime.Now);
            if(!nameBills && String.Equals(row.Given,row.File.Name,StringComparison.OrdinalIgnoreCase)){row.Given=null;problem="has the right name already";}
            row.Box.IsChecked=row.Given!=null;
            NamesLabel(row,row.Given??row.File.Name);
            DueSay(row.Note,row.Given!=null?(nameBills?row.File.Name:"Now "+row.File.Name):(nameBills?"Left out: it ":"Keeps its name: it ")+(problem??"does not show what it is")+".");
            NamesProgress();
        }
    }
    void NamesProgress(){
        int done=nameAsked.Count(r=>r.Note.Text!="");
        nameSaid.Text="Reading "+Math.Min(done+1,nameAsked.Count)+" of "+TidyRules.Count(nameAsked.Count)+".";
        NamesCount();
    }
    void NamesReady(string why){
        int named=nameRows.Count(r=>r.Given!=null);
        // Without one name there is nothing to rename, and the files can be read again.
        nameEnd=named>0?why:null;
        // The names as they will be, with a number where two are alike.
        if(!nameBills)NameRules.Give(namePlan,nameRows.Where(r=>r.Given!=null).ToDictionary(r=>r.File,r=>r.Given));
        if(!nameBills)foreach(var r in nameRows.Where(r=>r.Given!=null)){r.Given=r.File.As;NamesLabel(r,r.Given);}
        if(named>0)foreach(var r in nameRows.Where(r=>r.Given==null))r.Box.IsChecked=false;
        NamesCount();
        if(nameBills){ReceiptsSay(why);return;}
        nameSaid.Text=(why==""?"":why+" ")+(named>0?"Check the names against the files. Clear the ones that are wrong.":why==""?"No name was found.":"");
    }

    // ---- renaming and the way back
    async Task NamesWork(bool undo){
        var plan=namePlan;
        if(plan==null || nameBusy)return;
        var wanted=nameRows.Where(r=>r.Box.IsChecked==true && r.Given!=null && r.File.Moved==null).ToDictionary(r=>r.File,r=>r.Given);
        int before=plan.Files.Count(f=>f.Moved!=null);
        nameBusy=nameMoving=true;NamesCount();
        string problem=null;
        try{await Task.Run(delegate{if(undo)TidyRules.Undo(plan);else{NameRules.Give(plan,wanted);TidyRules.Move(plan,new[]{""});}});}
        catch(Exception e){problem=e.Message;}
        nameBusy=nameMoving=false;
        if(nameWindow==null || namePlan!=plan)return;
        foreach(var r in nameRows.Where(r=>r.Given!=null)){
            NamesLabel(r,r.File.Moved!=null?Path.GetFileName(r.File.Moved):r.Given);
            DueSay(r.Note,(r.File.Moved!=null?"Was ":"Now ")+r.File.Name);
        }
        NamesCount();
        nameSaid.Text=NameRules.Done(plan,Math.Abs(plan.Files.Count(f=>f.Moved!=null)-before),undo)+
            (problem==null?"":" It stopped early: "+problem)+(undo || plan.Files.All(f=>f.Moved==null)?"":" Undo works until you close this window or quit Jump Master.");
    }

    // ---- self-test: a folder of its own, and the worker's words as they come
    async Task Check_FileNames(){
        var place=tidyPlace;string palette=Theme.Current.Name;int vendor=cfg.Vendor;string key=cfg.Keys[1];
        string root=Path.Combine(Path.GetTempPath(),"jm-names-"+Guid.NewGuid().ToString("N"));
        Action<int,string,string,string,string> say=(n,date,from,what,problem)=>{
            var e=new Dictionary<string,object>{{"kind","view_file"},{"text",""},{"n",n}};
            if(problem!=null)e["problem"]=problem;else{e["date"]=date;e["from"]=from;e["what"]=what;}
            NamesEvent(e);
        };
        try{
            Directory.CreateDirectory(root);
            foreach(var name in new[]{"scan_0001.pdf","scan_0002.pdf","IMG_20240512_101500.png","Lease.pdf","notes.txt"})File.WriteAllText(Path.Combine(root,name),name);
            // The client draws a file in the installed app: a picture made here comes back as a JPEG.
            string shown=Path.Combine(root,"IMG_20240512_101500.png");
            var bits=System.Windows.Media.Imaging.BitmapSource.Create(40,20,96,96,System.Windows.Media.PixelFormats.Bgr24,null,new byte[40*20*3],40*3);
            var png=new System.Windows.Media.Imaging.PngBitmapEncoder();png.Frames.Add(System.Windows.Media.Imaging.BitmapFrame.Create(bits));
            using(var file=File.Create(shown))png.Save(file);
            var drawn=await Task.Run(delegate{
                using(var p=Process.Start(new ProcessStartInfo(Path.Combine(Root,"freefall-windows.exe"),"--picture \""+shown+"\""){UseShellExecute=false,CreateNoWindow=true,RedirectStandardOutput=true})){
                    var all=new MemoryStream();p.StandardOutput.BaseStream.CopyTo(all);p.WaitForExit();return all.ToArray();
                }
            });
            if(drawn.Length<100 || drawn[0]!=0xff || drawn[1]!=0xd8)throw new Exception("The client drew no picture: "+drawn.Length+" bytes");

            tidyPlace=delegate{return root;};
            Restore();Back();
            cfg.Vendor=0;
            if(!TryFileNames("rename the files in my downloads") || nameWindow!=null)throw new Exception("Files are named without a model");
            cfg.Vendor=1;cfg.Keys[1]="sk-test";
            if(!TryFileNames("rename the files in my downloads by what they are"))throw new Exception("The words were not taken");
            for(int i=0;i<250 && nameWindow==null;i++)await Task.Delay(20);
            await Settle();
            if(nameWindow==null || !Equals(nameGo.Content,"Read 3 files") || nameRows.Count!=4 || nameUndo.IsVisible)throw new Exception("The files to read are not as expected: "+(nameGo==null?"no window":nameGo.Content));
            foreach(string p in new[]{"dark","light"}){Theme.Use(p);await Settle();Snapshot(Theme.Look+"-"+p+"-name-files",nameWindow);}
            nameAsked=nameRows.Where(r=>r.Box.IsChecked==true).OrderBy(r=>r.File.Name,StringComparer.Ordinal).ToList();
            var asks=(string[])NamesRequest()["view_files"];
            if(asks.Length!=3 || asks[0]!=shown || asks.Any(a=>a.EndsWith("Lease.pdf")))throw new Exception("A file that was not chosen would be read");
            nameBusy=true;NamesProgress();
            if(nameSaid.Text!="Reading 1 of 3 files.")throw new Exception(nameSaid.Text);
            say(0,"","","Dog on a beach",null);say(1,"2026-03-14","PG&E","electricity bill",null);say(2,"","","","could not be opened");
            say(7,"","","Nothing",null);
            nameBusy=false;NamesReady("");await Settle();
            if(!Equals(nameGo.Content,"Rename 2 files") || !Directory.GetFiles(root).Any(f=>f.EndsWith("scan_0001.pdf")))throw new Exception("The names are not shown first: "+nameGo.Content);
            Snapshot(Theme.Look+"-name-files-ready",nameWindow);
            await NamesWork(false);await Settle();
            if(!File.Exists(Path.Combine(root,"2026-03-14 PG&E electricity bill.pdf")) || !File.Exists(Path.Combine(root,"2024-05-12 Dog on a beach.png")) || !File.Exists(Path.Combine(root,"scan_0002.pdf")) || !nameUndo.IsVisible)
                throw new Exception("The files are not renamed: "+nameSaid.Text);
            Snapshot(Theme.Look+"-name-files-done",nameWindow);
            await NamesWork(true);
            if(!File.Exists(Path.Combine(root,"scan_0001.pdf")) || Directory.GetFiles(root).Length!=5 || nameUndo.IsVisible)throw new Exception("Undo did not give the old names back: "+nameSaid.Text);
        }finally{
            nameBusy=false;tidyPlace=place;cfg.Vendor=vendor;cfg.Keys[1]=key;Theme.Use(palette);if(nameWindow!=null)nameWindow.Close();Prompt.Clear();Back();
            if(Directory.Exists(root))Directory.Delete(root,true);
        }
    }
}
