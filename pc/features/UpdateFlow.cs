using System;
using System.Diagnostics;
using System.IO;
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
        if(savingUpdate || closing || sessionLocked || reviewing)return;
        OpenDesks();
        if(recentUpdate==null){
            DeskSay("Create an update in this chat first, or choose a file to edit.");
            return;
        }
        OpenUpdateEditor(recentUpdateTitle,recentUpdate);
    }

    void ShowUpdateSources(){
        if(savingUpdate || reviewing || closing || sessionLocked)return;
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
        if(savingUpdate || !UpdateReviewAllowed())return;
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
        if(savingUpdate || !UpdateReviewAllowed())return;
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
