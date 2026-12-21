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
        ScopeChanged+=ClearLiveDraft;
        SettingsSaved+=ClearLiveDraft;
        Prefs.IsVisibleChanged+=delegate{if(Prefs.IsVisible)ClearLiveDraft();};
        AppClosing+=ClearLiveDraft;
        if(!testing){
            SessionSwitchEventHandler switched=(s,e)=>win.Dispatcher.BeginInvoke(new Action(delegate{
                InvalidateUpdateReview();
                ClearLiveDraft();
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

    void ClearLiveDraft(){
        if(updateNotesWindow!=null)updateNotesWindow.Close();
        liveDraftSession=false;
        liveDraft=null;
        foreach(var card in liveDraftCards)card.Visibility=Visibility.Collapsed;
        if(liveDraftEditor!=null)liveDraftEditor.Window.Close();
    }

    Task Check_LiveDraft(){
        const string sample="Project\tProgress\nWebsite\t85%";
        var table=ReadLiveDraft(sample);
        if(table==null || table.LocalOrigin!=LiveDraftOrigin || table.Rows[0].Cells[0]!="85%" ||
            ReadLiveDraft("Project\tProgress\tNotes\nWebsite\t85%\thidden")!=null ||
            ReadLiveDraft("Project\tProgress\nWebsite\t\"85%\nextra\"")!=null)
            throw new InvalidOperationException("Live must only propose fully visible cells.");
        Dispatch(new Dictionary<string,object>{{"kind","live_draft"},{"text",sample}});
        if(liveDraft!=null || liveDraftCards.Any(card=>card.Visibility==Visibility.Visible))
            throw new InvalidOperationException("A draft was accepted outside Live.");
        return Task.FromResult(true);
    }
}
