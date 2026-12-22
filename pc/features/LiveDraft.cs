using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using Microsoft.Win32;

partial class Desktop {
    const string LiveDraftOrigin="AI draft from Live";
    readonly List<FrameworkElement> liveDraftCards=new List<FrameworkElement>();
    DeskSheet.Table liveDraft;
    UpdateEditorDialog liveDraftEditor;
    bool liveDraftSession;

    void Init_LiveDraft(){
        AddDashboardCard(450,BuildLiveDraftCard);
        AddCompanionCard(450,BuildLiveDraftCard);
        TaskStarting+=plan=>{
            ClearLiveDraft();
            CloseDraftEditor();
            liveDraftSession=plan.Live && mcpTaskId<=0 && !sessionLocked;
        };
        On("live_draft",e=>{
            if(!liveDraftSession || !liveRunActive || !liveOn || !liveConnected || liveMuted ||
                !Busy || cancelled || failed || closing || sessionLocked || mcpTaskId>0 || UpdateCommandReviewing())return;
            var table=ReadLiveDraft(e.Text);
            if(table!=null)liveDraft=table;
        });
        // Live ends with "stopped" when the person presses Stop. No review during worker shutdown.
        TaskEnded+=result=>{
            if(!liveDraftSession || liveDraft==null || result.Outcome=="failed" || Busy || liveOn ||
                closing || sessionLocked || mcpTaskId>0 || replacing){ClearLiveDraft();return;}
            liveDraftSession=false;
            foreach(var card in liveDraftCards)card.Visibility=Visibility.Visible;
        };
        HomeReset+=ClearLiveDraft;
        ConversationCleared+=ClearLiveDraft;
        ConversationCleared+=CloseDraftEditor;
        ScopeChanged+=ClearLiveDraft;
        SettingsSaved+=ClearLiveDraft;
        Prefs.IsVisibleChanged+=delegate{if(Prefs.IsVisible)ClearLiveDraft();};
        AppClosing+=ClearLiveDraft;
        if(!testing){
            SessionSwitchEventHandler switched=(s,e)=>win.Dispatcher.BeginInvoke(new Action(delegate{
                InvalidateUpdateReview();
                ClearLiveDraft();
                if(e.Reason==SessionSwitchReason.SessionLock)HideDraftEditor(true);
                else if(e.Reason==SessionSwitchReason.SessionUnlock)HideDraftEditor(false);
            }));
            SystemEvents.SessionSwitch+=switched;
            AppClosing+=delegate{SystemEvents.SessionSwitch-=switched;};
        }
    }

    static DeskSheet.Table ReadLiveDraft(string text,string origin=LiveDraftOrigin){
        try{
            var table=UpdateInput.LoadPasted(text);
            // The editor hides reserved Source and Notes fields. Never accept unseen model content.
            if(text.Split('\r','\n')[0].Split('\t').Length!=table.Columns.Length+1 ||
                table.ItemHeading.Any(Char.IsControl) || table.Columns.Any(value=>value.Any(Char.IsControl)))return null;
            foreach(var row in table.Rows){
                if(row.Item.Any(Char.IsControl) || row.Cells.Any(value=>value.Any(Char.IsControl)))return null;
                row.Outcome=origin;
            }
            table.LocalOrigin=origin;
            return table;
        }catch(InvalidDataException){return null;}
    }

    FrameworkElement BuildLiveDraftCard(){
        var actions=new WrapPanel();
        var review=Ui.Secondary("Review live draft","Review the AI draft before saving",ReviewLiveDraft);
        review.Margin=Theme.After;
        actions.Children.Add(review);
        actions.Children.Add(Ui.Plain("Discard","Discard the unsaved live draft",ClearLiveDraft));
        var card=Ui.Card(actions);
        card.Visibility=Show(liveDraft!=null && !liveDraftSession);
        liveDraftCards.Add(card);
        return card;
    }

    void ReviewLiveDraft(){
        if(liveDraft==null || liveDraftSession || UpdateCommandBusy() || UpdateCommandReviewing() ||
            savingUpdate || mcpTaskId>0 || sessionLocked)return;
        if(updateEditor!=null){updateEditor.Window.Activate();return;}
        OpenDraftEditor("Live draft",liveDraft);
        if(updateEditor==null)return;
        liveDraft=null;
        foreach(var card in liveDraftCards)card.Visibility=Visibility.Collapsed;
    }

    void OpenDraftEditor(string title,DeskSheet.Table table){
        OpenUpdateEditor(title,table);
        if(updateEditor==null)return;
        liveDraftEditor=updateEditor;
        liveDraftEditor.Window.Closed+=delegate{liveDraftEditor=null;};
    }

    // The draft nobody has opened yet. One being edited stays until the person saves or discards it.
    void ClearLiveDraft(){
        if(updateNotesWindow!=null)updateNotesWindow.Close();
        liveDraftSession=false;
        liveDraft=null;
        foreach(var card in liveDraftCards)card.Visibility=Visibility.Collapsed;
    }

    void CloseDraftEditor(){if(liveDraftEditor!=null)liveDraftEditor.Window.Close();}

    // Its figures are private: off the screen while Windows is locked, back with the edits after.
    void HideDraftEditor(bool locked){
        if(liveDraftEditor==null)return;
        if(locked)liveDraftEditor.Window.Hide();
        else liveDraftEditor.Window.Show();
    }

    Task Check_LiveDraft(){
        const string sample="Project\tprogress\nWebsite\t85%";
        var table=ReadLiveDraft(sample);
        if(table==null || table.LocalOrigin!=LiveDraftOrigin || table.Rows[0].Cells[0]!="85%" ||
            ReadLiveDraft("Project\tprogress\tnotes\nWebsite\t85%\thidden")!=null ||
            ReadLiveDraft("Project\tprogress\nWebsite\t\"85%\nextra\"")!=null)
            throw new InvalidOperationException("Live must only propose fully visible cells.");
        Dispatch(new Dictionary<string,object>{{"kind","live_draft"},{"text",sample}});
        if(liveDraft!=null || liveDraftCards.Any(card=>card.Visibility==Visibility.Visible))
            throw new InvalidOperationException("A draft was accepted outside Live.");

        // Edits outlive a scope change, saved settings and a lock. A new conversation closes them.
        OpenDraftEditor("Live draft",table);
        if(liveDraftEditor==null)throw new InvalidOperationException("The draft editor did not open.");
        try{
            var editor=liveDraftEditor;
            editor.InputAt(0,0).Text="92%";
            Raise(ScopeChanged);Raise(SettingsSaved);Raise(HomeReset);
            if(liveDraftEditor!=editor || !editor.Window.IsVisible || editor.InputAt(0,0).Text!="92%")
                throw new InvalidOperationException("A scope or settings change lost the edited draft.");
            HideDraftEditor(true);
            if(liveDraftEditor!=editor || editor.Window.IsVisible)
                throw new InvalidOperationException("The draft stayed on screen while Windows was locked.");
            HideDraftEditor(false);
            if(!editor.Window.IsVisible || editor.InputAt(0,0).Text!="92%")
                throw new InvalidOperationException("The edited draft was missing after Windows was opened again.");
            Raise(ConversationCleared);
            if(liveDraftEditor!=null || !editor.Cleared)throw new InvalidOperationException("A draft outlived its conversation.");
        }finally{CloseDraftEditor();}

        // Once saved, the same table opens as an update to revise, not as an unsaved draft.
        UpdateEditorDialog saved=null;
        try{
            RememberUpdate("Live draft",table);
            saved=CreateUpdateEditor("Live draft",table);
            saved.Window.ShowInTaskbar=false;saved.Window.ShowActivated=false;saved.Window.Show();saved.Window.UpdateLayout();
            if(saved.Window.Title!="Revise update" || FindAll<TextBlock>(saved.Window).Any(t=>(t.Text??"").Contains("Unsaved")) ||
                FindAll<Button>(saved.Window).Any(b=>b.Content as string=="Discard"))
                throw new InvalidOperationException("A saved draft reopened as unsaved.");
        }finally{
            if(saved!=null)saved.Window.Close();
            ClearRecentUpdate();
        }
        return Task.FromResult(true);
    }
}
