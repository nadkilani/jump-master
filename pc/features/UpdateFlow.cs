using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

partial class Desktop {
    Button deskUpdate,deskImport,editRecent;
    DeskSheet.Table recentResearch;
    bool savingUpdate;
    Func<Window,string> updateFilePicker;
    Task updateSaveTask;
    DeskSheet.Table recentUpdate;
    string recentUpdateTitle;
    string recentEdits;
    FrameworkElement editSummary;

    int updateReviewVersion;

    void Init_RecentUpdate(){
        // Exit takes an open update table along, so that table's question comes first.
        win.Closing+=(s,e)=>{if(updateEditor!=null && updateEditor.HoldsClose(win.Close))e.Cancel=true;};
        HomeReset+=ClearRecentUpdate;
        ConversationCleared+=ClearRecentUpdate;
        ScopeChanged+=InvalidateUpdateReview;
        SettingsSaved+=InvalidateUpdateReview;
        TaskStarting+=delegate{InvalidateUpdateReview();};
        // The revision window is modeless. A new task must not see or
        // interact with its private contents, even during a save.
        AddRunCheck(plan=>updateEditor==null?null:"Finish reviewing the update before starting a task.");
    }

    // Modal pickers pump the dispatcher. A selection from an old scope
    // cannot authorize reading or saving after control returns to us.
    void InvalidateUpdateReview(){
        updateReviewVersion++;
        if(updatePasteWindow!=null)updatePasteWindow.Close();
        if(updateEditor!=null)updateEditor.KeepOpen();
    }

    bool UpdateReviewAllowed(){
        return !sessionLocked && !UpdateCommandBusy() && !UpdateCommandReviewing() && mcpTaskId<=0;
    }

    // Why an update cannot start or save now, or null.
    string UpdateWaitWords(){
        return UpdateWait.Words(liveOn || livePending,paused,savingUpdate || !UpdateReviewAllowed(),false,false,false);
    }
    // For the buttons in Desks: true, with the reason under them, when an update has to wait.
    bool UpdateMustWait(){
        string why=UpdateWaitWords();
        if(why!=null)DeskSay(why);
        return why!=null;
    }

    void ClearRecentUpdate(){
        InvalidateUpdateReview();
        HideEditSummary();
        recentUpdate=null;
        recentResearch=null;
        recentUpdateTitle=null;
        EditRecentShow();
        // Saving settings can reset the home screen. LiveDraft.cs decides when a draft closes.
        if(updateEditor!=null && updateEditor!=liveDraftEditor)updateEditor.CloseNow();
    }

    void HideEditSummary(){
        if(editSummary!=null && editSummary==deskProblem)DeskSay(null);
        editSummary=null;
        recentEdits=null;
    }

    void RecallLastUpdate(){
        OpenDesks();
        if(recentUpdate==null){
            DeskSay("Last update","No update saved in this chat yet.");
            return;
        }
        DeskSay("Last update",DeskShort(recentUpdateTitle,70)+"\n"+
            (recentEdits??"You created this update and haven’t revised it yet."));
        editSummary=deskProblem;
    }

    void RememberUpdate(string title,DeskSheet.Table table,string edits=null,DeskSheet.Table research=null){
        HideEditSummary();
        recentUpdateTitle=title;
        recentUpdate=table;
        recentResearch=research;
        recentEdits=edits;
        EditRecentShow();
    }

    // A button of its own until there are results; then it is under More (Desks.cs DeskMoreMenu).
    void EditRecentShow(){
        if(editRecent!=null)editRecent.Visibility=Show(recentUpdate!=null && !DeskHasResults());
    }

    void ReviseLastUpdate(){
        if(closing || sessionLocked)return;
        OpenDesks();
        if(UpdateMustWait())return;
        if(recentUpdate==null){
            DeskSay("Create an update in this chat first, or choose a file to edit.");
            return;
        }
        OpenUpdateEditor(recentUpdateTitle,recentUpdate);
    }

    void ShowUpdateSources(){
        if(closing || sessionLocked || UpdateMustWait())return;
        var menu=new ContextMenu{
            PlacementTarget=deskImport,
            Placement=System.Windows.Controls.Primitives.PlacementMode.Bottom
        };
        var file=new MenuItem{Header="From a CSV or TSV file"};
        file.Click+=delegate{PickUpdateFile(deskWindow);};
        var cells=new MenuItem{Header="From Excel or pasted cells"};
        cells.Click+=delegate{OpenUpdatePaste();};
        var notes=new MenuItem{Header="From notes"};
        notes.Click+=delegate{OpenNotesDraft();};
        var edit=new MenuItem{Header="Edit a file first"};
        edit.Click+=delegate{PickUpdateToEdit();};
        menu.Items.Add(file);
        menu.Items.Add(cells);
        menu.Items.Add(notes);
        menu.Items.Add(edit);
        menu.IsOpen=true;
    }

    void PickUpdateFile(Window owner){
        if(UpdateMustWait())return;
        int version=updateReviewVersion;
        string picked=null;
        reviewing=true;
        try{
            if(updateFilePicker!=null)picked=updateFilePicker(owner);
            else{
                var picker=new Microsoft.Win32.OpenFileDialog{
                    Title="Create a workbook, slides and email draft from a table",
                    Filter="Tables (*.csv, *.tsv)|*.csv;*.tsv",
                    CheckFileExists=true,Multiselect=false,DereferenceLinks=false
                };
                if(picker.ShowDialog(owner)==true)picked=picker.FileName;
            }
        }finally{reviewing=false;}
        if(version!=updateReviewVersion || !UpdateReviewAllowed())return;
        if(!String.IsNullOrEmpty(picked))CreateDeskUpdate(picked);
        else if(deskWindow==null && Status!=null && !Busy && !liveOn)Status.Text=IdleStatus;
    }

    void SetUpdateButtons(bool enabled){
        if(deskImport!=null)deskImport.IsEnabled=enabled;
        if(deskUpdate!=null)deskUpdate.IsEnabled=enabled;
        if(editRecent!=null)editRecent.IsEnabled=enabled;
    }

    void ReportUpdate(Window view,string label,string text,bool error){
        if(view!=null){
            if(view==deskWindow)DeskSay(label,text);
            return;
        }
        if(closing)return;
        if(error){
            if(Status!=null && !Busy && !liveOn)Status.Text=Ui.Facts("Problem","Nothing shared");
            Add("Issue",text);
        }else if(label=="Saving"){
            if(Status!=null && !Busy && !liveOn)Status.Text="Creating your workbook, slides and email draft";
        }else{
            if(Status!=null && !Busy && !liveOn)Status.Text=Ui.Facts(label,"Nothing shared");
            Add("Jump Master",label+" in "+text);
        }
    }

    async void CreateDeskUpdate(string path){
        if(UpdateMustWait())return;
        var work=SaveDeskUpdate(path);
        updateSaveTask=work;
        try{await work;}
        finally{if(updateSaveTask==work)updateSaveTask=null;}
    }

    async Task SaveDeskUpdate(string path){
        if(savingUpdate)return;
        var view=deskWindow;
        int startedIn=epoch;
        var source=path==null?DeskResults():null;
        string title=path==null?deskTopic:Path.GetFileNameWithoutExtension(path);
        savingUpdate=true;
        SetUpdateButtons(false);
        ReportUpdate(view,"Saving","Creating your workbook, slides and email draft.",false);
        try{
            string parent=deskOutFolder??JumpMasterDocuments();
            string folder=await Task.Run(delegate{
                if(source==null)source=UpdateInput.Load(path);
                return UpdateFiles.Save(parent,title,source);
            });
            if(closing || epoch!=startedIn || sessionLocked)return;
            RememberUpdate(title,source);
            if(view!=null && view!=deskWindow)return;
            ReportUpdate(view,"Update saved",folder+"\nThe email is a text draft. Nothing was sent.",false);
            if(!testing){
                try{using(Process.Start(new ProcessStartInfo(folder){UseShellExecute=true})){}}
                catch(System.ComponentModel.Win32Exception){}
                catch(InvalidOperationException){}
            }
        }catch(InvalidDataException e){
            ReportUpdate(view,"Problem",e.Message,true);
        }catch(Exception){
            ReportUpdate(view,"Problem","Couldn’t save the update. Check the source file and your documents folder.",true);
        }finally{
            savingUpdate=false;
            SetUpdateButtons(true);
        }
    }

    // While something else has the app, each button for an update says what to wait for or end.
    async Task Check_UpdateWait(){
        int savedTask=mcpTaskId,savedVendor=cfg.Vendor;
        bool savedPaused=paused,savedLive=live,savedLocal=cfg.LocalTasksOnly;
        Restore();Back();
        try{
            OpenDesks();
            Func<string> said=delegate{
                deskWindow.UpdateLayout();
                return deskProblem==null?"":String.Join(" ",FindAll<TextBlock>(deskProblem).Select(t=>t.Text));
            };
            updateFilePicker=delegate{throw new InvalidOperationException("A blocked button opened the file picker");};
            var buttons=new Dictionary<string,Action>{
                {"Create update from a source",delegate{deskImport.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));}},
                {"Create update from results",delegate{deskUpdate.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));}},
                {"From a file",delegate{PickUpdateFile(deskWindow);}},
                {"From cells",OpenUpdatePaste},
                {"Edit last update",ReviseLastUpdate},
                {"Combine",delegate{CombineWithDesks(false);}}
            };
            foreach(var button in buttons){
                DeskSay(null);
                paused=true;
                try{button.Value();}finally{paused=savedPaused;}
                if(!said().Contains("paused"))throw new InvalidOperationException(button.Key+" said nothing true about a paused task: "+said());
                DeskSay(null);
                mcpTaskId=7;
                try{button.Value();}finally{mcpTaskId=savedTask;}
                if(!said().Contains(UpdateWait.Busy))throw new InvalidOperationException(button.Key+" said nothing while a task ran: "+said());
            }
            if(savingUpdate || updateSaveTask!=null)throw new InvalidOperationException("A blocked button started an update");

            // No task runs: hands-free alone is why notes have to wait. Asked first, so a fault cannot open the page.
            cfg.Vendor=VendorChatGpt;cfg.LocalTasksOnly=false;
            live=true;
            string why=NotesDraftWait();
            if(why==null || !why.Contains("Hands-free"))throw new InvalidOperationException("Notes did not name hands-free: "+why);
            DeskSay(null);
            OpenNotesDraft();
            if(!said().Contains(why))throw new InvalidOperationException("From notes did not say why: "+said());
        }finally{
            mcpTaskId=savedTask;paused=savedPaused;live=savedLive;
            cfg.Vendor=savedVendor;cfg.LocalTasksOnly=savedLocal;
            updateFilePicker=null;
            if(deskWindow!=null)deskWindow.Close();
            Restore();Back();
        }
        await Settle();
    }

    Task Check_UpdateFromTable(){
        string dir=Path.Combine(Path.GetTempPath(),"jm-update-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(dir);
        try{
            string file=Path.Combine(dir,"Weekly update.csv");
            const string data="Team,progress,notes\r\n\"Design, engineering\",75%,review this week\r\n";
            File.WriteAllText(file,data);
            var table=UpdateInput.Load(file);
            string folder=UpdateFiles.Save(dir,"Weekly update",table);
            if(!table.FromFile || table.ItemHeading!="Team" || table.Rows[0].Item!="Design, engineering" ||
                !File.Exists(Path.Combine(folder,"Update.xlsx")) || !File.Exists(Path.Combine(folder,"Update.pptx")) ||
                !File.ReadAllText(Path.Combine(folder,"Draft.txt")).Contains("75%") || File.ReadAllText(file)!=data)
                throw new InvalidOperationException("Incomplete update from a local table");
        }finally{Directory.Delete(dir,true);}
        return Task.FromResult(true);
    }
}
