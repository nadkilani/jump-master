using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Interop;
using System.Windows.Media.Imaging;

// "Sort my Downloads into folders" (TidyRules.cs), done by the app itself: no model, no key, nothing is sent. The
// window shows every file and where it would go. Nothing moves before "Move" is pressed, and Undo puts it back.
partial class Desktop {
    [DllImport("shell32.dll",CharSet=CharSet.Unicode)] static extern int SHGetKnownFolderPath([MarshalAs(UnmanagedType.LPStruct)] Guid id,uint flags,IntPtr token,out IntPtr path);
    [StructLayout(LayoutKind.Sequential,CharSet=CharSet.Unicode)] struct FoundFile {
        public uint Attributes;public long Created,Read,Written;public uint SizeHigh,SizeLow,Tag,Other;
        [MarshalAs(UnmanagedType.ByValTStr,SizeConst=260)] public string Name;
        [MarshalAs(UnmanagedType.ByValTStr,SizeConst=14)] public string Short;
    }
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode)] static extern IntPtr FindFirstFileW(string path,out FoundFile found);
    [DllImport("kernel32.dll")] static extern bool FindClose(IntPtr search);
    // A junction or a symbolic link. A folder or file of OneDrive has a mark of the same kind and is none.
    static bool TidyLinked(string path){
        FoundFile found;
        var search=FindFirstFileW(path,out found);
        if(search==new IntPtr(-1))return true;   // it cannot be asked, so it stays
        FindClose(search);
        return (found.Attributes&0x400)!=0 && (found.Tag==0xA0000003 || found.Tag==0xA000000C);
    }
    static readonly Guid DownloadsFolder=new Guid("374DE290-123F-4565-9164-39C4925E467B");
    Func<string,string> tidyPlace=TidyPlaceOf;   // the self-test uses a folder of its own
    Window tidyWindow;
    TidyPlan tidyPlan;
    bool tidyBusy;
    const int TidyShown=4;   // names under a group before "Show all"
    TextBlock tidySaid;
    Button tidyGo,tidyUndo;
    List<CheckBox> tidyFolders=new List<CheckBox>();

    void Init_Tidy(){TidyRules.Linked=TidyLinked;AppClosing+=delegate{if(tidyWindow!=null)tidyWindow.Close();};}
    static string TidyPlaceOf(string place){
        switch(place){
            case "Downloads":
                IntPtr at;
                int failed=SHGetKnownFolderPath(DownloadsFolder,0,IntPtr.Zero,out at);
                try{return failed==0?Marshal.PtrToStringUni(at):"";}finally{Marshal.FreeCoTaskMem(at);}
            case "Desktop": return Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
            case "Documents": return Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
            case "Videos": return Environment.GetFolderPath(Environment.SpecialFolder.MyVideos);
        }
        string pictures=Environment.GetFolderPath(Environment.SpecialFolder.MyPictures);
        return place=="Screenshots" && pictures!=""?Path.Combine(pictures,"Screenshots"):pictures;
    }

    // From Run (App.cs): true when the words were taken.
    bool TryTidy(string task){
        if(Floating || live || mcpTaskId>0 || RoutineRules.Match(task,routineList.Select(r=>SavedOf(r.Name,PlanOf(r))))!=null)return false;
        var ask=TidyRules.Match(task);
        if(ask==null)return false;
        Prompt.Clear();
        var t=TidyOpen(ask);
        return true;
    }
    // `say`: where a sentence goes when no window opens, else the activity.
    async Task TidyOpen(TidyAsk ask,Action<string> say=null){
        Action<string,string> tell=(label,words)=>{if(say!=null)say(words);else Add(label,words);};
        if(tidyBusy){tell("Issue","Files are still being sorted. Wait for that, then ask again.");return;}
        if(tidyWindow!=null && tidyPlan.Files.Any(f=>f.Moved!=null)){
            // Its Undo would be gone.
            tidySaid.Text="Close this window first if everything is where you want it. Then ask again.";
            tidyWindow.Activate();
            return;
        }
        tidyBusy=true;
        TidyPlan plan=null;string problem=null;
        try{
            plan=await Task.Run(delegate{
                string root=tidyPlace(ask.Place);
                if(String.IsNullOrEmpty(root) || !Directory.Exists(root)){problem="There is no "+ask.Place+" folder on this PC.";return null;}
                if(TidyRules.Project(root)){problem="Your "+ask.Place+" folder holds a project, whose files belong together. Nothing was moved.";return null;}
                return TidyRules.Plan(ask,root,DateTime.Now,TidyTaken);
            });
        }catch(UnauthorizedAccessException){problem="Windows does not let Jump Master read your "+ask.Place+" folder.";}
        catch(Exception){problem="Your "+ask.Place+" folder could not be read.";}
        finally{tidyBusy=false;}
        if(closing)return;
        if(problem==null && plan.Files.Count==0 && plan.Left==0){tell("Done","There are no loose files in your "+ask.Place+" folder. Nothing to sort.");return;}
        if(problem==null && plan.Files.Count==0)problem="Nothing in your "+ask.Place+" folder fits. Files in folders inside it are left alone.";
        if(problem!=null){tell("Issue",problem);return;}
        TidyShow(ask,plan);
    }
    // The day a picture was taken, from the picture. One that is only in the cloud is not fetched for it.
    static DateTime? TidyTaken(string path){
        const int cloud=0x400000|0x40000|0x1000;   // recall on data access, recall on open, offline
        try{
            if(((int)File.GetAttributes(path)&cloud)!=0)return null;
            using(var file=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete)){
                var words=BitmapFrame.Create(file,BitmapCreateOptions.DelayCreation|BitmapCreateOptions.IgnoreColorProfile,BitmapCacheOption.None).Metadata as BitmapMetadata;
                DateTime day;
                return words!=null && DateTime.TryParse(words.DateTaken,out day) && day.Year>1980 && day<DateTime.Now.AddDays(1)?day:(DateTime?)null;
            }
        }catch(Exception){return null;}   // no picture, no such words in it, or a kind this PC cannot read
    }

    // ---- the window
    void TidyShow(TidyAsk ask,TidyPlan plan){
        if(tidyWindow!=null)tidyWindow.Close();
        tidyPlan=plan;tidyFolders.Clear();
        string title="Sort your "+ask.Place+" folder";
        var view=tidyWindow=new Window{Title=title,Width=Math.Min(Theme.PageWidth,SystemParameters.WorkArea.Width),
            MinWidth=Theme.PracticeWidth,WindowStartupLocation=WindowStartupLocation.CenterScreen,UseLayoutRounding=true};
        DeskStyle(view);FitPage(view);
        // No screen capture holds the file names either, as with Due this week.
        view.SourceInitialized+=delegate{SetWindowDisplayAffinity(new WindowInteropHelper(view).Handle,0x11);};
        view.Closing+=(s,e)=>{if(tidyBusy && !closing)e.Cancel=true;};
        view.Closed+=delegate{if(tidyWindow==view){tidyWindow=null;tidyPlan=null;}};
        var pane=new DockPanel{Margin=Theme.WindowPad};
        var head=new StackPanel();DeskDock(pane,head,Theme.Below);
        head.Children.Add(Ui.Text(title,Theme.SayLarge,Token.Ink));
        head.Children.Add(DeskGap(Ui.FactLine(TidyRules.Count(plan.Files.Count),"Nothing leaves this PC",plan.Left>0?TidyRules.Count(plan.Left)+(plan.Left==1?" stays where it is":" stay where they are"):""),Theme.NoteGap));
        var how=Ui.Note("Each group becomes a folder in "+ask.Place+". Nothing is deleted or replaced."+
            (plan.More?" These are the first "+TidyRules.Count(TidyRules.Most)+". Move them, close this window and ask again for the rest.":"")+
            (plan.Used!=null?" Pictures, videos and audio stay, because "+plan.Used+" may use them.":""));
        how.ToolTip=plan.Root;head.Children.Add(how);
        var foot=new StackPanel{Margin=Theme.Above};DockPanel.SetDock(foot,Dock.Bottom);pane.Children.Add(foot);
        var actions=new WrapPanel();foot.Children.Add(actions);
        tidyGo=Ui.Primary("Move","Move the files of the chosen groups",delegate{var t=TidyWork(false);});tidyGo.Margin=Theme.After;actions.Children.Add(tidyGo);
        tidyUndo=Ui.Secondary("Undo","Put the files back where they were",delegate{var t=TidyWork(true);});tidyUndo.Visibility=Visibility.Collapsed;actions.Children.Add(tidyUndo);
        tidySaid=Ui.Note("");foot.Children.Add(tidySaid);
        var rows=new StackPanel();
        foreach(var group in plan.Files.GroupBy(f=>f.Folder).OrderBy(g=>g.Key,StringComparer.OrdinalIgnoreCase)){
            var box=Ui.Toggle(group.Key+": "+TidyRules.Count(group.Count()));
            box.Tag=group.Key;box.IsChecked=true;box.Margin=Theme.Above;
            box.Click+=delegate{TidyCount();};
            tidyFolders.Add(box);rows.Children.Add(box);
            var names=DueText(Theme.Small);names.Margin=Theme.NoteGap;
            var lines=group.Select(f=>f.As==f.Name?f.Name:f.Name+", as "+f.As).ToList();
            // A folder of hundreds is read group by group: the first few, and the rest on a press.
            bool cut=lines.Count>TidyShown+2;
            names.Text=String.Join("\n",cut?lines.Take(TidyShown):lines);
            rows.Children.Add(names);
            if(cut){
                Button rest=null;
                rest=Ui.Plain("Show all "+lines.Count,"Show every file in "+group.Key,delegate{names.Text=String.Join("\n",lines);rest.Visibility=Visibility.Collapsed;});
                rest.HorizontalAlignment=HorizontalAlignment.Left;rest.Padding=Theme.NoBorder;rest.MinHeight=0;rest.Margin=Theme.NoteGap;
                rows.Children.Add(rest);
            }
        }
        pane.Children.Add(new ScrollViewer{Content=rows,VerticalScrollBarVisibility=ScrollBarVisibility.Auto});
        view.Content=pane;
        TidyCount();
        view.Show();
    }
    HashSet<string> TidyChosen(){return new HashSet<string>(tidyFolders.Where(b=>b.IsChecked==true).Select(b=>(string)b.Tag),StringComparer.OrdinalIgnoreCase);}
    void TidyCount(){
        var chosen=TidyChosen();
        int count=tidyPlan.Files.Count(f=>f.Moved==null && chosen.Contains(f.Folder));
        tidyGo.Content="Move "+TidyRules.Count(count);tidyGo.IsEnabled=count>0 && !tidyBusy;
        System.Windows.Automation.AutomationProperties.SetName(tidyGo,(string)tidyGo.Content);
        tidyUndo.Visibility=Show(tidyPlan.Files.Any(f=>f.Moved!=null));tidyUndo.IsEnabled=!tidyBusy;
        foreach(var b in tidyFolders)b.IsEnabled=!tidyBusy;
    }
    async Task TidyWork(bool undo){
        var plan=tidyPlan;
        if(plan==null || tidyBusy)return;
        var chosen=TidyChosen();
        int before=plan.Files.Count(f=>f.Moved!=null);
        tidyBusy=true;tidySaid.Text=undo?"Putting the files back.":"Moving the files.";TidyCount();
        string problem=null;
        try{await Task.Run(delegate{if(undo)TidyRules.Undo(plan);else TidyRules.Move(plan,chosen);});}
        catch(Exception e){problem=e.Message;}
        tidyBusy=false;
        if(tidyWindow==null || tidyPlan!=plan)return;
        TidyCount();
        tidySaid.Text=TidyRules.Done(plan,Math.Abs(plan.Files.Count(f=>f.Moved!=null)-before),undo)+
            (problem==null?"":" It stopped early: "+problem)+(undo || plan.Files.All(f=>f.Moved==null)?"":" Undo works until you close this window or quit Jump Master.");
    }

    // ---- self-test: a folder of its own in the temporary folder
    async Task Check_Tidy(){
        var place=tidyPlace;string palette=Theme.Current.Name;
        string root=Path.Combine(Path.GetTempPath(),"jm-tidy-"+Guid.NewGuid().ToString("N"));
        Func<Func<bool>,Task> wait=async delegate(Func<bool> ready){for(int i=0;i<250 && !ready();i++)await Task.Delay(20);if(!ready())throw new Exception("Sorting files took more than 5 seconds");await Settle();};
        try{
            if(!Directory.Exists(TidyPlaceOf("Downloads")))throw new Exception("No folder for downloads was found: "+TidyPlaceOf("Downloads"));
            Directory.CreateDirectory(root);
            foreach(var name in new[]{"Lease.pdf","Receipt march.pdf","Budget.xlsx","IMG_20240512_101500.jpg","setup.exe","movie.mp4.crdownload"})File.WriteAllText(Path.Combine(root,name),name);
            tidyPlace=delegate{return root;};
            Restore();Back();
            Prompt.Text="Sort my downloads into folders";
            await Run();await wait(()=>tidyWindow!=null);
            if(Busy || Prompt.Text!="" || !Equals(tidyGo.Content,"Move 5 files") || tidyFolders.Count!=4 || Directory.GetDirectories(root).Length!=0)throw new Exception("The plan is not as expected, or something moved: "+tidyGo.Content);
            // The window is as high as its list, with the button right under it (FitPage.cs).
            await Settle();
            if(tidyWindow.ActualHeight>=Theme.PageWidth-1 || tidyWindow.SizeToContent!=SizeToContent.Manual || !Double.IsPositiveInfinity(tidyWindow.MaxHeight))
                throw new Exception("The window for five files is "+tidyWindow.ActualHeight+" high, or cannot be resized");
            foreach(string p in new[]{"dark","light"}){Theme.Use(p);await Settle();Snapshot(Theme.Look+"-"+p+"-sort-files",tidyWindow);}
            tidyFolders.Single(b=>(string)b.Tag=="Installers").IsChecked=false;TidyCount();
            using(new FileStream(Path.Combine(root,"Budget.xlsx"),FileMode.Open,FileAccess.Read,FileShare.Read)){await TidyWork(false);}
            if(!File.Exists(Path.Combine(root,"PDFs","Lease.pdf")) || !File.Exists(Path.Combine(root,"setup.exe")) || !File.Exists(Path.Combine(root,"Budget.xlsx")) ||
                !tidySaid.Text.Contains("Moved 3 files. Budget.xlsx is open in another app."))throw new Exception("The files are not where they should be: "+tidySaid.Text);
            await Settle();Snapshot(Theme.Look+"-sort-files-done",tidyWindow);
            await TidyWork(true);
            if(TidyLinked(root) || TidyLinked(Path.Combine(root,"Lease.pdf")) || !TidyLinked(Path.Combine(root,"nothing.pdf")))throw new Exception("What is a link is not told right");
            if(Directory.GetFiles(root).Length!=6 || Directory.GetDirectories(root).Length!=0 || tidyUndo.IsVisible)throw new Exception("Undo did not put everything back: "+tidySaid.Text);
            // A long group shows its first names and a way to the rest.
            for(int i=0;i<8;i++)File.WriteAllText(Path.Combine(root,"Letter "+i+".pdf"),"x");
            tidyWindow.Close();
            Prompt.Text="Sort my downloads into folders";
            await Run();await wait(()=>tidyWindow!=null);
            var all=FindAll<Button>(tidyWindow).Where(b=>b.IsVisible && ((b.Content as string)??"").StartsWith("Show all")).ToList();
            Func<string,bool> says=words=>FindAll<TextBlock>(tidyWindow).Any(t=>t.IsVisible && t.Text.Contains(words));
            if(all.Count!=1 || (string)all[0].Content!="Show all 10" || says("Receipt march.pdf"))throw new Exception("Ten files of one kind are not cut to the first few");
            Snapshot(Theme.Look+"-sort-files-many",tidyWindow);
            all[0].RaiseEvent(new RoutedEventArgs(ButtonBase.ClickEvent));await Settle();
            // Asked again with more to show, an open window grows and keeps its place on the screen (FitPage.cs).
            var grows=new Window{Width=Theme.PageWidth,WindowStartupLocation=WindowStartupLocation.CenterScreen};
            var more=new StackPanel();grows.Content=more;DeskStyle(grows);FitPage(grows);grows.Show();await Settle();
            double small=grows.ActualHeight;
            for(int i=0;i<60;i++)more.Children.Add(Ui.Note("A line"));
            FitMore(grows);await Settle();
            double tall=grows.ActualHeight,end=grows.Top+tall;
            grows.Close();
            if(small>Theme.PracticeHeight+1 || tall<=small || tall>Theme.PageWidth+1 || end>SystemParameters.WorkArea.Bottom+1)throw new Exception("A list that grows went from "+small+" to "+tall+" high and ends at "+end);
            if(all[0].IsVisible || !says("Receipt march.pdf") || !Equals(tidyGo.Content,"Move 13 files"))throw new Exception("Show all does not show the rest: "+tidyGo.Content);
        }finally{
            tidyPlace=place;Theme.Use(palette);if(tidyWindow!=null)tidyWindow.Close();Prompt.Clear();Back();
            if(Directory.Exists(root))Directory.Delete(root,true);
        }
    }
}
