using System;
using System.Collections.Generic;
using System.Collections.Specialized;
using System.Data.OleDb;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;

// "Find the PDF I downloaded yesterday" (FindRules.cs), done by the app itself: no model, no key, nothing is sent and
// nothing is changed. Names and dates are read from the person's own folders; the words inside files come from the
// index Windows keeps on this PC.
partial class Desktop {
    static readonly string[] FindPlaces={"Downloads","Desktop","Documents","Pictures","Videos"};
    const string FindNothing="No file fits. Try fewer words, or leave out the day.";
    Window findWindow;
    bool findSkip;                 // the person meant a task and not a file
    TextBlock findSaid;
    StackPanel findRows;
    Task findWork;
    Func<FindAsk,List<string>,List<string>> findInside=FindIndexed;   // the self-test asks no index

    void Init_FindFile(){AppClosing+=delegate{if(findWindow!=null)findWindow.Close();};}
    // From Run (App.cs): true when the words were taken.
    bool TryFindFile(string task){
        if(findSkip)return false;
        if(Floating || live || mcpTaskId>0 || RoutineRules.Match(task,routineList.Select(r=>SavedOf(r.Name,PlanOf(r))))!=null)return false;
        var ask=FindRules.Match(task,DateTime.Now);
        if(ask==null)return false;
        Prompt.Clear();
        findWork=FindOpen(ask,task);
        return true;
    }
    // The paths of files under the folders whose words fit, from Windows' index. Null: it is off or did not answer.
    static List<string> FindIndexed(FindAsk ask,List<string> roots){
        var paths=new List<string>();
        try{
            using(var index=new OleDbConnection("Provider=Search.CollatorDSO;Extended Properties='Application=Windows'")){
                index.Open();
                using(var ask1=new OleDbCommand(FindRules.Query(ask,roots),index){CommandTimeout=10})
                using(var rows=ask1.ExecuteReader())
                    while(rows.Read()){var path=FindRules.PathOf(rows[0] as string);if(!String.IsNullOrEmpty(path))paths.Add(path);}
            }
        }catch(OleDbException){return null;}
        catch(InvalidOperationException){return null;}
        catch(COMException){return null;}
        return paths;
    }
    class FindResult {public List<FindHit> Hits=new List<FindHit>(); public bool Stopped,NoIndex,NoPlace;}
    static FindResult FindNow(FindAsk ask,Func<string,string> place,Func<FindAsk,List<string>,List<string>> inside,Func<bool> stop){
        var result=new FindResult();
        var roots=(ask.Place==""?FindPlaces:new[]{ask.Place}).Select(place).Where(p=>!String.IsNullOrEmpty(p) && Directory.Exists(p)).Select(p=>p.TrimEnd('\\')).Distinct(StringComparer.OrdinalIgnoreCase).ToList();
        // A folder inside another one is read with it.
        roots=roots.Where(r=>!roots.Any(o=>o!=r && r.StartsWith(o+"\\",StringComparison.OrdinalIgnoreCase))).ToList();
        result.NoPlace=roots.Count==0;
        foreach(var root in roots){
            int left=FindRules.Files;
            result.Hits.AddRange(FindRules.Walk(ask,root,ref left,stop));
            if(left<0)result.Stopped=true;
        }
        if(ask.Words.Count>0 && roots.Count>0 && !stop()){
            var paths=inside(ask,roots);
            result.NoIndex=paths==null;
            foreach(var path in paths??new List<string>()){
                var hit=FindRules.Read(path,roots);
                if(hit!=null && FindRules.Fits(ask,hit))result.Hits.Add(hit);
            }
        }
        result.Hits=FindRules.Order(ask,result.Hits);
        return result;
    }

    async Task FindOpen(FindAsk ask,string task){
        if(findWindow!=null)findWindow.Close();
        var view=findWindow=new Window{Title="Files on this PC",Width=Math.Min(Theme.PageWidth,SystemParameters.WorkArea.Width),
            MinWidth=Theme.PracticeWidth,WindowStartupLocation=WindowStartupLocation.CenterScreen,UseLayoutRounding=true};
        DeskStyle(view);FitPage(view);
        // No screen capture holds the file names either, as with sorting files.
        view.SourceInitialized+=delegate{SetWindowDisplayAffinity(new WindowInteropHelper(view).Handle,0x11);};
        bool gone=false;
        view.Closed+=delegate{gone=true;if(findWindow==view)findWindow=null;};
        var pane=new DockPanel{Margin=Theme.WindowPad};
        var head=new StackPanel();DeskDock(pane,head,Theme.Below);
        head.Children.Add(Ui.Text("Files on this PC",Theme.SayLarge,Token.Ink));
        var facts=FindRules.Said(ask).Concat(new[]{ask.Place==""?"":"in "+ask.Place,"Nothing leaves this PC"}).Where(f=>f!="").ToArray();
        head.Children.Add(DeskGap(Ui.FactLine(facts),Theme.NoteGap));
        var said=findSaid=Ui.Note("Looking.");head.Children.Add(said);
        // The words may have meant something else: back to a task, with the same words.
        if(!OfflineStart){
            var other=Ui.Plain("Do it on screen instead","Do this as a task in the shared app, not as a search for a file",async delegate{
                view.Close();
                if(Busy || paused || Prompt.Text.Trim()!="")return;
                Restore();Prompt.Text=task;findSkip=true;
                try{await Run();}finally{findSkip=false;}
            });
            other.HorizontalAlignment=HorizontalAlignment.Left;other.Padding=Theme.LinkPad;
            var foot=new StackPanel{Margin=Theme.Above};DockPanel.SetDock(foot,Dock.Bottom);pane.Children.Add(foot);foot.Children.Add(other);
        }
        var rows=findRows=new StackPanel();
        pane.Children.Add(new ScrollViewer{Content=rows,VerticalScrollBarVisibility=ScrollBarVisibility.Auto});
        view.Content=pane;view.Show();
        var place=tidyPlace;var inside=findInside;
        FindResult result=null;
        try{result=await Task.Run(()=>FindNow(ask,place,inside,()=>gone));}
        catch(Exception e){if(!gone)said.Text="The search stopped: "+e.Message;return;}
        if(gone || closing)return;
        if(result.NoPlace){said.Text="There is no "+(ask.Place==""?"such":ask.Place)+" folder on this PC.";return;}
        int count=result.Hits.Count;
        said.Text=(count==0?FindNothing:count>FindRules.Most?"The best "+FindRules.Most+" of "+count.ToString("N0")+". Add a word or a day to see fewer.":count==1?"One file fits.":count+" files fit.")+
            (result.NoIndex?" The Windows index did not answer, so only file names were compared.":"")+
            (result.Stopped?" Not every folder was read, because there are very many files.":"");
        foreach(var hit in result.Hits.Take(FindRules.Most))rows.Children.Add(FindRow(ask,hit));
        FitMore(view);
    }
    FrameworkElement FindRow(FindAsk ask,FindHit hit){
        var row=new StackPanel();
        string name=Path.GetFileName(hit.Path);
        var title=DueText(Theme.Body);title.Text=name;title.ToolTip=hit.Path;row.Children.Add(title);
        row.Children.Add(DeskGap(Ui.FactLine(hit.Path.Split('\\').Reverse().Skip(1).FirstOrDefault(),FindDay(FindRules.Day(ask,hit),DateTime.Now),FindRules.Size(hit.Size),hit.Inside?"The words are inside":""),Theme.NoteGap));
        var links=new WrapPanel();row.Children.Add(links);
        Action<string,string,Action> link=(text,what,click)=>{var b=Ui.Plain(text,what,click);b.Padding=Theme.LinkPad;b.Margin=Theme.After;links.Children.Add(b);};
        if(FindRules.Opens(hit.Path))link("Open","Open "+name,()=>FindStart(hit.Path,true));
        link("Show in folder","Show "+name+" in its folder",()=>FindStart(hit.Path,false));
        link("Copy","Copy "+name+", to paste it into a mail or a folder",()=>FindCopy(hit.Path));
        return Ui.Card(row);
    }
    static string FindDay(DateTime day,DateTime now){
        int back=(now.Date-day.Date).Days;
        return back==0?"today, "+day.ToString("t"):back==1?"yesterday":back>1 && back<7?day.ToString("dddd"):day.ToString("d MMM yyyy");
    }
    void FindStart(string path,bool open){
        if(!File.Exists(path)){findSaid.Text="“"+Path.GetFileName(path)+"” is not there any more.";return;}
        if(testing)return;
        try{
            using(var shown=open?Process.Start(new ProcessStartInfo(path){UseShellExecute=true}):Process.Start(new ProcessStartInfo("explorer.exe","/select,\""+path+"\""){UseShellExecute=false})){}
            return;
        }catch(System.ComponentModel.Win32Exception){}
        catch(InvalidOperationException){}
        findSaid.Text=open?"No app on this PC opened it. It can be shown in its folder.":"The folder did not open.";
    }
    void FindCopy(string path){
        if(!File.Exists(path)){findSaid.Text="“"+Path.GetFileName(path)+"” is not there any more.";return;}
        try{Clipboard.SetFileDropList(new StringCollection{path});findSaid.Text="Copied “"+Path.GetFileName(path)+"”. Press Ctrl+V in a mail or a folder.";}
        catch(ExternalException){findSaid.Text="The clipboard is in use by another app. Copy it again.";}
    }

    // ---- self-test: folders of its own in the temporary folder, and no index
    async Task Check_FindFile(){
        var place=tidyPlace;var inside=findInside;string palette=Theme.Current.Name;
        string root=Path.Combine(Path.GetTempPath(),"jm-find-"+Guid.NewGuid().ToString("N"));
        Func<string,string[]> shown=type=>FindAll<Button>(findWindow).Where(b=>b.IsVisible && Equals(b.Content,type)).Select(b=>System.Windows.Automation.AutomationProperties.GetName(b)).Reverse().ToArray();   // it finds the last first
        try{
            foreach(var folder in new[]{"Downloads","Documents\\Flat"})Directory.CreateDirectory(Path.Combine(root,folder));
            Action<string,int> put=(name,days)=>{string at=Path.Combine(root,name);File.WriteAllText(at,name);File.SetCreationTime(at,DateTime.Now.AddDays(-days));File.SetLastWriteTime(at,DateTime.Now.AddDays(-days));};
            put("Downloads\\boarding pass.pdf",1);put("Downloads\\Course reader.pdf",9);put("Downloads\\setup.exe",1);
            put("elsewhere.pdf",1);put("Documents\\Flat\\lease 2026.pdf",40);put("Documents\\Flat\\letter to the landlord.docx",30);
            tidyPlace=p=>Path.Combine(root,p);findInside=(ask,at)=>new List<string>{Path.Combine(root,"Documents\\Flat\\letter to the landlord.docx"),Path.Combine(root,"Documents\\Flat\\lease 2026.pdf"),Path.Combine(root,"Downloads\\gone.pdf"),Path.Combine(root,"elsewhere.pdf")};
            Restore();Back();
            Prompt.Text="Find the PDF I downloaded yesterday";
            await Run();await findWork;await Settle();
            if(Busy || Prompt.Text!="" || findSaid.Text!="One file fits." || String.Join("|",shown("Open"))!="Open boarding pass.pdf")throw new Exception("The PDF of yesterday: "+findSaid.Text+" "+String.Join("|",shown("Open")));
            Prompt.Text="Find my files about the lease";
            await Run();await findWork;await Settle();
            // The name first, then the one that only has the word inside; the index cannot add a file from elsewhere.
            if(findSaid.Text!="2 files fit." || String.Join("|",shown("Open"))!="Open lease 2026.pdf|"+"Open letter to the landlord.docx" || FindAll<TextBlock>(findWindow).Count(t=>t.IsVisible && t.Text.Contains("The words are inside"))!=1)throw new Exception("The lease: "+findSaid.Text+" "+String.Join("|",shown("Open")));
            // The words can go to the model after all.
            if(FindAll<Button>(findWindow).Count(b=>b.IsVisible && Equals(b.Content,"Do it on screen instead"))!=(OfflineStart?0:1))throw new Exception("No way back from the search for a file");
            findSkip=true;try{if(TryFindFile("Find my files about the lease"))throw new Exception("The words were searched again");}finally{findSkip=false;}
            if(findWindow.ActualHeight>=Theme.PageWidth-1)throw new Exception("The window for two files is "+findWindow.ActualHeight+" high");
            foreach(string p in new[]{"dark","light"}){Theme.Use(p);await Settle();Snapshot(Theme.Look+"-"+p+"-find-file",findWindow);}
            File.Delete(Path.Combine(root,"Documents\\Flat\\lease 2026.pdf"));
            FindStart(Path.Combine(root,"Documents\\Flat\\lease 2026.pdf"),true);
            if(!findSaid.Text.Contains("is not there any more"))throw new Exception("A file that is gone: "+findSaid.Text);
            // An accent in the name is no other word (only Windows' own .NET takes it apart, so it is checked here).
            if(FindRules.Bare("R\u00e9sum\u00e9.PDF")!="resume pdf")throw new Exception("An accent makes another word: "+FindRules.Bare("R\u00e9sum\u00e9.PDF"));
            // A program is shown, not started; and an index that is off is said.
            findInside=(ask,at)=>null;
            Prompt.Text="Where did I save the setup file";
            await Run();await findWork;await Settle();
            if(shown("Open").Length!=0 || shown("Show in folder").Length!=1 || !findSaid.Text.Contains("index did not answer"))throw new Exception("A program: "+findSaid.Text);
            Prompt.Text="Find my presentations from last week";
            await Run();await findWork;await Settle();
            if(!findSaid.Text.StartsWith(FindNothing) || findRows.Children.Count!=0)throw new Exception("Nothing fits: "+findSaid.Text);
        }finally{
            tidyPlace=place;findInside=inside;Theme.Use(palette);if(findWindow!=null)findWindow.Close();Prompt.Clear();Back();
            if(Directory.Exists(root))Directory.Delete(root,true);
        }
    }
}
