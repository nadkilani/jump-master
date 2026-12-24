using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;

// Sorting (Tidy.cs) and naming files (FileNames.cs) can be undone after their window is closed too: by a line on the home
// screen until the next task, and by asking ("put my files back") until the app closes. Nothing is written for it.
partial class Desktop {
    readonly List<TidyPlan> undoPlans=new List<TidyPlan>();   // the last one done is the last here
    FrameworkElement undoCard; TextBlock undoNote; Button undoGo;
    bool undoOffered,undoBusy;

    void Init_FilesUndo(){
        undoNote=Ui.FactLine("");undoNote.VerticalAlignment=VerticalAlignment.Center;
        undoGo=Ui.Secondary("Undo","Put the files back as they were",delegate{var t=FilesBack();});
        var keep=Ui.Plain("Keep","Keep the files as they are now, and hide this",delegate{undoOffered=false;FilesUndoShow();});
        var row=new DockPanel();
        foreach(var b in new[]{keep,undoGo}){DockPanel.SetDock(b,Dock.Right);row.Children.Add(b);}
        row.Children.Add(undoNote);
        undoCard=Ui.Card(row);undoCard.Visibility=Visibility.Collapsed;
        AddDashboardCard(95,delegate{return undoCard;});
        TaskStarting+=delegate{undoOffered=false;FilesUndoShow();};
    }
    static string FilesDone(TidyPlan plan){
        var moved=plan.Files.Where(f=>f.Moved!=null).ToList();
        return (moved.All(f=>f.Folder=="")?"Renamed ":"Moved ")+TidyRules.Count(moved.Count)+" in "+Path.GetFileName(plan.Root.TrimEnd('\\'));
    }
    // A window that moved or renamed files was closed.
    void FilesUndoKeep(TidyPlan plan){
        if(closing || plan==null || plan.Files.All(f=>f.Moved==null))return;
        undoPlans.Add(plan);undoOffered=true;
        FilesUndoShow();
    }
    void FilesUndoShow(){
        bool on=undoOffered && undoPlans.Count>0;
        if(on)undoNote.Text=FilesDone(undoPlans.Last());
        undoCard.Visibility=Show(on);undoGo.IsEnabled=!undoBusy;
        Dashboard.Visibility=Show(Dashboard.Children.OfType<UIElement>().Any(c=>c.Visibility==Visibility.Visible));
        ShowHome();
    }
    // From Run (App.cs): true when the words were taken.
    bool TryFilesBack(string task){
        if(Floating || live || mcpTaskId>0 || !TidyRules.Back(task) || RoutineRules.Match(task,routineList.Select(r=>SavedOf(r.Name,PlanOf(r))))!=null)return false;
        if(undoPlans.Count==0 && !UndoOpen(tidyWindow,tidyPlan) && !UndoOpen(nameWindow,namePlan))return false;
        Prompt.Clear();
        var t=FilesBack();
        return true;
    }
    static bool UndoOpen(Window view,TidyPlan plan){return view!=null && plan!=null && plan.Files.Any(f=>f.Moved!=null);}
    async Task FilesBack(){
        // A window that is still open did its work last, and has an Undo of its own.
        if(UndoOpen(tidyWindow,tidyPlan)){tidyWindow.Activate();await TidyWork(true);return;}
        if(UndoOpen(nameWindow,namePlan)){nameWindow.Activate();await NamesWork(true);return;}
        if(undoBusy || undoPlans.Count==0)return;
        var plan=undoPlans.Last();
        int kept=undoPlans.Count,before=plan.Files.Count(f=>f.Moved!=null);
        undoBusy=true;FilesUndoShow();
        string problem=null;
        try{await Task.Run(delegate{TidyRules.Undo(plan);});}
        catch(Exception e){problem=e.Message;}
        undoBusy=false;
        if(closing)return;
        int left=plan.Files.Count(f=>f.Moved!=null);
        // One that could not go back is said. It is tried again after the others, so that it holds up none of them.
        bool more=undoPlans.Count>kept;   // another window was closed meanwhile
        undoPlans.Remove(plan);
        if(left>0)undoPlans.Insert(0,plan);
        undoOffered=left>0 || more;
        FilesUndoShow();
        string said=TidyRules.Done(plan,before-left,true)+(problem==null?"":" It stopped early: "+problem);
        if(OfflineStart)SayKey(said,left>0);else Add(left>0?"Issue":"Done",said);
    }

    // ---- self-test: a folder of its own in the temporary folder
    async Task Check_FilesUndo(){
        var place=tidyPlace;var kept=undoPlans.ToArray();bool offered=undoOffered;
        string root=Path.Combine(Path.GetTempPath(),"jm-undo-"+Guid.NewGuid().ToString("N"));
        Func<int> loose=()=>Directory.GetFiles(root).Length;
        Func<Func<bool>,Task> wait=async delegate(Func<bool> ready){for(int i=0;i<250 && !ready();i++)await Task.Delay(20);if(!ready())throw new Exception("Undo after closing took more than 5 seconds");await Settle();};
        try{
            undoPlans.Clear();undoOffered=false;FilesUndoShow();
            Directory.CreateDirectory(root);
            foreach(var name in new[]{"lease.pdf","budget.xlsx","photo.jpg"})File.WriteAllText(Path.Combine(root,name),name);
            tidyPlace=delegate{return root;};
            Restore();Back();
            if(undoCard.IsVisible || TryFilesBack("Put my files back"))throw new Exception("An undo is offered before anything moved");
            for(int round=0;round<2;round++){
                Prompt.Text="Sort my downloads into folders";
                await Run();await wait(()=>tidyWindow!=null);
                await TidyWork(false);
                if(loose()!=0)throw new Exception("The files did not move: "+tidySaid.Text);
                tidyWindow.Close();await Settle();
                if(!undoCard.IsVisible || !undoNote.Text.StartsWith("Moved 3 files in jm-undo-"))throw new Exception("No undo on the home screen: "+undoNote.Text);
                if(round==0){Snapshot(Theme.Look+"-files-undo",win);undoGo.RaiseEvent(new RoutedEventArgs(ButtonBase.ClickEvent));}
                else{
                    // After another task the line is gone, and the files still go back by asking.
                    undoOffered=false;FilesUndoShow();
                    if(undoCard.IsVisible || TryFilesBack("Undo the sort") || !TryFilesBack("Put my files back"))throw new Exception("Files are not put back by asking");
                }
                await wait(()=>!undoBusy);
                if(loose()!=3 || Directory.GetDirectories(root).Length!=0 || undoCard.IsVisible || undoPlans.Count!=0)throw new Exception("Undo after closing did not put the files back");
                Back();
            }
            // Of two that were done, a file that is gone from the last one does not hold up the first.
            for(int round=0;round<2;round++){
                if(round==1)File.WriteAllText(Path.Combine(root,"second.pdf"),"x");
                Prompt.Text="Sort my downloads into folders";
                await Run();await wait(()=>tidyWindow!=null);
                await TidyWork(false);tidyWindow.Close();await Settle();
            }
            File.Delete(Path.Combine(root,"PDFs","second.pdf"));
            await FilesBack();
            if(!undoCard.IsVisible || undoPlans.Count!=2)throw new Exception("A file that is gone is not said");
            await FilesBack();
            if(loose()!=3)throw new Exception("A file that is gone holds up an older undo");
        }finally{
            tidyPlace=place;if(tidyWindow!=null)tidyWindow.Close();
            undoPlans.Clear();undoPlans.AddRange(kept);undoOffered=offered;FilesUndoShow();SayKey(KeyIdle,false);Prompt.Clear();Back();
            if(Directory.Exists(root))Directory.Delete(root,true);
        }
    }
}
