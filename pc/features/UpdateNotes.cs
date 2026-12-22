using System;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

partial class Desktop {
    const string NotesDraftOrigin="AI draft from notes";
    const int NotesDraftLimit=4000;
    Window updateNotesWindow;

    string NotesDraftProblem(string text){
        if(cfg.LocalTasksOnly)return "Only local tasks are allowed. Check Settings.";
        if(cfg.Vendor!=VendorChatGpt)return "Choose ChatGPT plan in Settings to draft an update from notes.";
        if(text!=null){
            if(String.IsNullOrWhiteSpace(text))return "Add notes to draft an update.";
            if(text.Length>NotesDraftLimit)return "Shorten your notes to 4,000 characters.";
            if(cfg.DraftCheck && SensitiveText(text))return "Possible key or password. Remove it before sending.";
        }
        return null;
    }

    bool NotesDraftBusy(){return NotesDraftWait()!=null;}
    // The notes page has a microphone of its own, so hands-free has to end first.
    string NotesDraftWait(){
        return UpdateWait.Words(liveOn || livePending,paused,
            UpdateCommandBusy() || sessionLocked || mcpTaskId>0 || savingUpdate || actionReview!=null || consentWindow!=null,
            desks.Any(d=>d.Active || d.State==DeskWaiting),updateEditor!=null,live);
    }

    void OpenNotesDraft(){
        if(reviewing || deskWindow==null)return;
        string problem=NotesDraftProblem(null);
        if(problem!=null){DeskSay(problem);return;}
        string wait=NotesDraftWait();
        if(wait!=null){DeskSay(wait);return;}
        DeskSay(null);
        int startedIn=epoch;
        var page=new Window{
            Owner=deskWindow,Title="Create an update from notes",Width=Theme.PageWidth,
            WindowStartupLocation=WindowStartupLocation.CenterOwner,SizeToContent=SizeToContent.Height,
            ResizeMode=ResizeMode.NoResize,ShowInTaskbar=false,UseLayoutRounding=true
        };
        DeskStyle(page);
        var pane=new StackPanel{Margin=Theme.WindowPad};
        var notes=Ui.TextArea("Notes",NotesDraftLimit+1);
        notes.Height=Theme.FeedMinHeight;
        pane.Children.Add(Ui.Field("Notes",notes,Ui.Note(
            "Only these notes go to OpenAI through your ChatGPT plan. Your screen stays private. Review the draft before saving.")));
        var status=Ui.Note("");
        pane.Children.Add(status);
        var actions=new WrapPanel{Margin=Theme.Above};
        var cancel=Ui.Secondary("Cancel","Cancel draft",page.Close);
        cancel.IsCancel=true;
        cancel.Margin=Theme.After;
        actions.Children.Add(cancel);
        DeskSheet.Table proposal=null;
        using(var stop=new CancellationTokenSource()){
            var token=stop.Token;
            Button draft=null;
            draft=Ui.Primary("Draft update","Send notes to OpenAI and draft an update",async delegate{
                if(!draft.IsEnabled || token.IsCancellationRequested || startedIn!=epoch)return;
                string text=notes.Text;
                string issue=NotesDraftWait()??NotesDraftProblem(text);
                if(issue!=null){status.Text=issue;return;}
                draft.IsEnabled=false;
                notes.IsReadOnly=true;
                status.Text="Organizing notes into a table.";
                try{
                    string table=await ProposeNotesAsync(text,token);
                    if(token.IsCancellationRequested || startedIn!=epoch || NotesDraftProblem(text)!=null)return;
                    string late=NotesDraftWait();
                    if(late!=null){status.Text=late;return;}
                    proposal=ReadLiveDraft(table,NotesDraftOrigin);
                    if(proposal!=null){page.DialogResult=true;return;}
                    status.Text="Could not read the table. Try shorter notes.";
                }catch(OperationCanceledException){
                    if(!token.IsCancellationRequested)status.Text="Draft stopped. Try again.";
                }catch(InvalidOperationException e){
                    if(!token.IsCancellationRequested)status.Text=e.Message;
                }catch(Exception){
                    if(!token.IsCancellationRequested)status.Text="Could not draft the update. Try again.";
                }finally{
                    if(!token.IsCancellationRequested){notes.IsReadOnly=false;draft.IsEnabled=true;}
                }
            });
            actions.Children.Add(draft);
            var voice=new QuestionVoice(page,notes,draft,status,
                ()=>draft.IsEnabled && !notes.IsReadOnly && !NotesDraftBusy() && epoch==startedIn,
                appendNotes:true);
            actions.Children.Add(voice.Button);
            pane.Children.Add(actions);
            page.Content=pane;
            page.Loaded+=delegate{notes.Focus();};
            page.Closed+=delegate{stop.Cancel();notes.Clear();};
            updateNotesWindow=page;
            reviewing=true;
            try{if(page.ShowDialog()!=true)return;}
            finally{reviewing=false;updateNotesWindow=null;}
        }
        if(proposal!=null && startedIn==epoch && !NotesDraftBusy() && NotesDraftProblem(null)==null)
            OpenDraftEditor("Notes update",proposal);
    }

    Task Check_UpdateNotes(){
        int vendor=cfg.Vendor;
        bool local=cfg.LocalTasksOnly,check=cfg.DraftCheck;
        try{
            cfg.Vendor=VendorChatGpt;
            cfg.DraftCheck=true;
            cfg.LocalTasksOnly=true;
            if(NotesDraftProblem("Draft")==null)throw new Exception("Local notes could leave the PC.");
            cfg.LocalTasksOnly=false;
            if(NotesDraftProblem("Project progress 85%")!=null || NotesDraftProblem("password = sample")==null ||
                NotesDraftProblem(new string('x',NotesDraftLimit+1))==null)
                throw new Exception("Notes privacy or length check failed.");
            cfg.Vendor=0;
            if(NotesDraftProblem("Draft")==null)throw new Exception("Notes require a ChatGPT plan.");
            var table=ReadLiveDraft("Project\tprogress\nWebsite\t85%",NotesDraftOrigin);
            if(table==null || table.LocalOrigin!=NotesDraftOrigin || table.Rows[0].Outcome!=NotesDraftOrigin)
                throw new Exception("The proposal lost its source.");
        }finally{cfg.Vendor=vendor;cfg.LocalTasksOnly=local;cfg.DraftCheck=check;}
        return Task.FromResult(true);
    }
}
