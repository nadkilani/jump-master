using System;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows;

enum UpdateIntent { None, FromFile, FromResearch, FromCells, Revise, Recall, Correct }

// Narrow intent matching and state gate for local update commands.
// Only explicit phrases match; generic tasks and blocked states never run them.
static class UpdateCommand {
    static readonly Regex FileRequest=new Regex(
        @"\A(?:please )?create (?:an )?update from (?:a )?file(?: please)?[.!?]?\z",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    static readonly Regex CellsRequest=new Regex(
        @"\A(?:please )?create (?:an )?update from (?:Excel|pasted cells|(?:my )?spreadsheet cells)(?: please)?[.!?]?\z",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    static readonly Regex ResearchRequest=new Regex(
        @"\A(?:please )?create (?:an )?update from (?:my )?research(?: please)?[.!?]?\z",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    static readonly Regex RevisionRequest=new Regex(
        @"\A(?:please )?(?:edit|revise) (?:my |the )?last update(?: please)?[.!?]?\z",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    static readonly Regex RecallRequest=new Regex(
        @"\Awhat (?:changed|did I change) in (?:my|the) last update[.?!]?\z",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);

    public static UpdateIntent Match(string text){
        if(String.IsNullOrWhiteSpace(text))return UpdateIntent.None;
        if(UpdateCorrection.Matches(text))return UpdateIntent.Correct;
        string clean=String.Join(" ",text.Trim().Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        if(clean.Length>80)return UpdateIntent.None;
        if(FileRequest.IsMatch(clean))return UpdateIntent.FromFile;
        if(CellsRequest.IsMatch(clean))return UpdateIntent.FromCells;
        if(ResearchRequest.IsMatch(clean))return UpdateIntent.FromResearch;
        if(RevisionRequest.IsMatch(clean))return UpdateIntent.Revise;
        if(RecallRequest.IsMatch(clean))return UpdateIntent.Recall;
        return UpdateIntent.None;
    }

    public static bool Allowed(bool fromVoice,bool voiceActive,bool muted,bool playback,
        bool busy,bool locked,bool reviewing,bool saving,bool external){
        if(busy || locked || reviewing || saving || external)return false;
        if(fromVoice && (!voiceActive || muted || playback))return false;
        return true;
    }
}

partial class Desktop {
    bool UpdateCommandBusy(){
        return closing || Busy || paused || liveOn || livePending || recording || speech!=null ||
            speechPending || arranging || replacing || previewCancel!=null || chartCancel!=null ||
            guideActRun!=null || workspaceOpen || replaying;
    }

    bool UpdateCommandReviewing(){
        return reviewing || actionReview!=null || consentWindow!=null;
    }

    bool TryUpdateCommand(string text,bool fromVoice){
        var intent=UpdateCommand.Match(text);
        // With no update to correct, the words are an ordinary task.
        if(intent==UpdateIntent.None || (intent==UpdateIntent.Correct && recentUpdate==null))return false;
        bool playback=fromVoice && !closing && (overlap || DateTime.UtcNow<quietAfter ||
            (speaker!=null && speaker.State==System.Speech.Synthesis.SynthesizerState.Speaking));
        if(!UpdateCommand.Allowed(fromVoice,live && ScopeAlive(),muted,playback,
            UpdateCommandBusy(),sessionLocked,UpdateCommandReviewing(),
            savingUpdate || (intent==UpdateIntent.Correct && updateEditor!=null && updateEditor.Saving),mcpTaskId>0)){
            // Say why, except to a locked screen or to words that were not meant for the app.
            if(!closing && !sessionLocked && !(fromVoice && (muted || playback)))
                Add("Issue","Wait for the current task or review to finish, then try again.");
            return true;
        }
        if(!fromVoice)Prompt.Clear();
        if(intent==UpdateIntent.FromFile)PickUpdateFile(UpdatePickerOwner());
        else if(intent==UpdateIntent.FromCells)OpenUpdatePaste();
        else if(intent==UpdateIntent.Revise)ReviseLastUpdate();
        else if(intent==UpdateIntent.Recall)RecallLastUpdate();
        else if(intent==UpdateIntent.Correct){
            if(updateEditor!=null){
                // The words stay in the field unless the change is in the open table.
                if(!CorrectOpenUpdate(text) && !fromVoice)Prompt.Text=text;
                return true;
            }
            OpenDesks();
            ReviewUpdateCorrection(text,recentUpdateTitle,recentUpdate);
        }
        else ShowResearchUpdate();
        return true;
    }

    Window UpdatePickerOwner(){
        if(deskWindow!=null && deskWindow.IsVisible)return deskWindow;
        if(Floating && bubble!=null && bubble.IsVisible)return bubble;
        return win!=null && win.IsVisible?win:null;
    }

    void ShowResearchUpdate(){
        bool working=desks.Any(d=>d.Active || d.State==DeskWaiting);
        bool hasResults=desks.Any(d=>d.Ended && !d.Plan);
        if(!working && hasResults)deskEditing=false;
        OpenDesks();
        DesksShow();
        if(working){
            DeskSay("Desks are still working. Wait for them to finish before creating an update.");
            return;
        }
        if(!hasResults){
            DeskSay("No finished research results yet. Run desks first, or choose a CSV or TSV file.");
            return;
        }
        DeskSay(null);
        if(deskUpdate!=null && deskUpdate.IsVisible)deskUpdate.Focus();
    }

    async Task Check_UpdateCommand(){
        if(UpdateCommand.Match("create an update from a file")!=UpdateIntent.FromFile ||
           UpdateCommand.Match("Create an update from a file.")!=UpdateIntent.FromFile ||
           UpdateCommand.Match("create an update from my research")!=UpdateIntent.FromResearch ||
           UpdateCommand.Match("Create an update from my research.")!=UpdateIntent.FromResearch ||
           UpdateCommand.Match("Edit my last update.")!=UpdateIntent.Revise ||
           UpdateCommand.Match("Create an update from Excel.")!=UpdateIntent.FromCells ||
           UpdateCommand.Match("Create an update from Excel and send it")!=UpdateIntent.None ||
           UpdateCommand.Match("What changed in my last update?")!=UpdateIntent.Recall ||
           UpdateCommand.Match("Revise the last update and send it")!=UpdateIntent.None ||
           UpdateCommand.Match("scroll down")!=UpdateIntent.None ||
           UpdateCommand.Match("create an update")!=UpdateIntent.None ||
           UpdateCommand.Match("don't create an update from a file")!=UpdateIntent.None ||
           UpdateCommand.Match("create an update from a file and send it")!=UpdateIntent.None ||
           UpdateCommand.Match("she said create an update from a file")!=UpdateIntent.None ||
           UpdateCommand.Match("Jump Master: create an update from a file")!=UpdateIntent.None ||
           UpdateCommand.Allowed(true,true,true,false,false,false,false,false,false) ||
           UpdateCommand.Allowed(true,true,false,true,false,false,false,false,false) ||
           UpdateCommand.Allowed(false,false,false,false,true,false,false,false,false) ||
           UpdateCommand.Allowed(false,false,false,false,false,true,false,false,false) ||
           UpdateCommand.Allowed(false,false,false,false,false,false,true,false,false))
            throw new InvalidOperationException("Update command matching or state guard failed");

        string dir=Path.Combine(Path.GetTempPath(),"jm-update-cmd-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(dir);
        string savedOut=deskOutFolder, savedTopic=deskTopic, savedLiveKey=cfg.LiveKey;
        string[] savedCols=deskCols;
        var savedDesks=desks.ToList();
        bool savedEditing=deskEditing, savedLocked=sessionLocked, savedReviewing=reviewing;
        int pickerCalls=0;
        try{
            deskOutFolder=dir;
            Restore();Back();

            // With no update in this chat a correction stays in the task box for the agent.
            Prompt.Text="Change website progress to 92 percent in my last update";
            if(recentUpdate!=null || TryUpdateCommand(Prompt.Text,false) || Prompt.Text=="")
                throw new InvalidOperationException("A correction with no update did not stay a task");

            // Regular task box: picker cancel must not save or fall back to a model.
            updateFilePicker=delegate{pickerCalls++;return null;};
            Prompt.Text="create an update from a file";
            await Run();
            if(pickerCalls!=1 || Prompt.Text!="" || Busy || finished || failed || savingUpdate ||
               Directory.GetDirectories(dir).Length!=0)
                throw new InvalidOperationException("Picker cancel did not stay local");

            // Voice pipeline with a Live key configured: opens picker and uses CreateDeskUpdate without Live or model calls.
            string file=Path.Combine(dir,"weekly.csv");
            const string data="team,progress,notes\r\nalpha,75%,ready\r\n";
            File.WriteAllText(file,data);
            // Scope may change while the file picker pumps messages.
            updateFilePicker=delegate{InvalidateUpdateReview();return file;};
            PickUpdateFile(UpdatePickerOwner());
            if(updateSaveTask!=null)await updateSaveTask;
            if(Directory.GetDirectories(dir).Length!=0 || recentUpdate!=null)
                throw new InvalidOperationException("A revoked file selection created an update.");
            updateFilePicker=delegate{pickerCalls++;return file;};
            cfg.LiveKey="own-live";
            Compact();StartCheckSession();
            await Hear("Jump Master create an update from a file",1f);
            if(updateSaveTask!=null)await updateSaveTask;
            var created=Directory.GetDirectories(dir);
            if(pickerCalls!=2 || liveOn || livePending || Busy || finished || created.Length!=1 ||
               recentUpdateTitle!="weekly" || recentUpdate==null || recentUpdate.Rows[0].Cells[0]!="75%" ||
               !File.Exists(Path.Combine(created[0],"Update.xlsx")) ||
               !File.Exists(Path.Combine(created[0],"Update.pptx")) ||
               !File.ReadAllText(Path.Combine(created[0],"Draft.txt")).Contains("75%") ||
               File.ReadAllText(file)!=data)
                throw new InvalidOperationException("Voice file update did not save the files");

            // Blocked states and background/playback speech must never trigger the picker.
            Prompt.Clear();
            await Hear("create an update from a file",1f);
            await Hear("She said jump master create an update from a file",1f);
            quietAfter=DateTime.UtcNow.AddSeconds(30);
            await Hear("Jump Master create an update from a file",1f);
            quietAfter=DateTime.MinValue;
            muted=true;
            await Hear("Jump Master create an update from a file",1f);
            muted=false;
            sessionLocked=true;
            await Hear("Jump Master create an update from a file",1f);
            Prompt.Text="create an update from a file";
            await Run();
            Prompt.Clear();
            sessionLocked=false;
            reviewing=true;
            await Hear("Jump Master create an update from a file",1f);
            Prompt.Text="create an update from a file";
            await Run();
            Prompt.Clear();
            reviewing=false;
            lastError="";
            savingUpdate=true;
            Prompt.Text="create an update from a file";
            await Run();
            savingUpdate=false;
            if(!lastError.StartsWith("Wait for the current task",StringComparison.Ordinal) || Prompt.Text=="")
                throw new InvalidOperationException("A blocked update command said nothing");
            Prompt.Clear();
            if(pickerCalls!=2 || Busy || finished)
                throw new InvalidOperationException("Blocked state triggered an update command");

            // Research command: opens completed Desks results and explicit update button without saving or starting a model.
            desks.Clear();
            deskTopic="vendor check";
            deskCols=new[]{"status"};
            deskEditing=true;
            desks.Add(new Desk{Number=1,Line="alpha",State=DeskFinished,Finished=true,Result="status: ready"});
            await Hear("Jump Master create an update from my research",1f);
            if(deskWindow==null || !deskWindow.IsVisible || deskEditing || deskGrid==null || !deskGrid.IsVisible ||
               deskUpdate==null || !deskUpdate.IsVisible ||
               savingUpdate || updateSaveTask!=null || Busy || Directory.GetDirectories(dir).Length!=1)
                throw new InvalidOperationException("Research command did not show results and the update button");
        }finally{
            ClearRecentUpdate();
            updateFilePicker=null;
            if(deskWindow!=null)deskWindow.Close();
            desks.Clear();desks.AddRange(savedDesks);
            deskCols=savedCols;deskTopic=savedTopic;deskEditing=savedEditing;deskOutFolder=savedOut;
            cfg.LiveKey=savedLiveKey;
            sessionLocked=savedLocked;reviewing=savedReviewing;
            Disconnect("");
            disconnected=false;lastError=response="";currentTask="";Prompt.Clear();
            Restore();Back();
            try{if(Directory.Exists(dir))Directory.Delete(dir,true);}catch(IOException){}
        }
    }
}
