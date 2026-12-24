using System;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;

partial class Desktop {
    // Off by default (Settings, "Check drafts for passwords before sending"). While off,
    // nothing here reviews, blocks or delays a draft, a task, an answer or Live.
    public partial class Profile {
        public bool DraftCheck, LocalTasksOnly;
    }
    // Bounded token patterns. A timeout blocks submission. Never send a
    // shortened or rewritten command without the user explicitly resubmitting.
    static readonly Regex CredentialText=new Regex(
        @"(?<![\w-])(?:sk-[\w-]{16,}|AIza[\w-]{25,}|AQ\.[\w-]{20,}|gh[pousr]_[\w-]{20,}|github_pat_[\w-]{20,})"+
        @"|\bBearer[ \t]+[A-Za-z0-9._~+/=-]{8,}"+
        @"|\b(?:password|passcode|api[_ -]?key|access[_ -]?token|client[_ -]?secret)[""']?[ \t]*[:=][ \t]*\S[^\r\n]*",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant,TimeSpan.FromMilliseconds(150));
    static readonly Regex EmailText=new Regex(@"(?<![\w.+-])[\w.+-]{1,100}@[\w.-]{1,200}\.[a-z]{2,24}\b",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant,TimeSpan.FromMilliseconds(150));

    string MaskDraft(string text,bool emails=false){
        string value=text??"";
        if(value.Length>65536)return null;
        try{
            foreach(string key in (cfg.Keys??new string[0]).Concat(new[]{cfg.LiveKey,cfg.DueLink}))
                if(!String.IsNullOrWhiteSpace(key) && key.Trim().Length>=8)
                    value=value.Replace(key.Trim(),"[hidden]");
            value=CredentialText.Replace(value,"[hidden]");
            return emails?EmailText.Replace(value,"[email]"):value;
        }catch(RegexMatchTimeoutException){return null;}
    }
    bool SensitiveText(string value){return !String.IsNullOrEmpty(value) && value!=MaskDraft(value);}

    // Why these words may not go to this service, or null. For a job that sends nothing else the person wrote.
    string PrivateWords(int vendor,params string[] sent){
        if(!cfg.DraftCheck || vendor==0 || vendor==7)return null;
        if(cfg.LocalTasksOnly)return "Only the offline demo and Local commands are allowed for desktop tasks. Check Settings.";
        return sent.Any(SensitiveText)?"Possible key or password in the request. Nothing sent."+PrivateHint:null;
    }
    const string PrivateHint=" Press Ctrl + Shift + H to review a hidden copy.";   // for words in the task field
    string PrivateTask(RunPlan plan){
        // Never stops a Live session from starting: only a typed draft in it can be held.
        if(!cfg.DraftCheck || plan.Live)return null;
        if(plan.Vendor==0 || plan.Vendor==7)return null;
        string held=PrivateWords(plan.Vendor,plan.Task);
        if(held!=null)return held;
        var notes=NotesToSend(plan);
        if(SensitiveText(cfg.Instructions) || (notes!=null && notes.Value.Value.Any(SensitiveText)))
            return "Possible key or password in the instructions or app notes. Remove it in Settings.";
        if(SensitiveText(previous))return "Possible key or password in recent activity. Clear the conversation before starting.";
        return null;
    }
    bool HoldPrivateReply(string text){
        if(!cfg.DraftCheck)return false;
        if(!liveOn && (Demo || cfg.Vendor==7))return false;
        if(!SensitiveText(text))return false;
        const string warning="Possible key or password. Nothing sent. The current task may continue. Use Stop to end it.";
        if(Floating && draftWarning!=null){
            workTyping=true;
            draftWarning.Text=warning;
            draftWarning.Visibility=Visibility.Visible;
            ShowWorkBar();
            Expand(true);
        }else Add("Privacy",warning);
        return true;
    }
    void Init_PrivateDraft(){
        CheckBox check=null, restrict=null;
        AddSettingsSection("Request privacy",325,delegate{
            check=Ui.Toggle("Check drafts for passwords before sending");
            restrict=Ui.Toggle("Limit desktop tasks to the offline demo and Local commands");
            check.Checked+=delegate{restrict.IsEnabled=true;};
            check.Unchecked+=delegate{restrict.IsEnabled=false;};
            return Ui.Rows(check,restrict,Ui.Note("Off by default. When on, Jump Master looks at what you typed or said on this PC and stops a request that looks like it holds a password or key. Press Ctrl + Shift + H in the task field to review a copy with likely keys and emails hidden. This checks text only. Screen images can still contain secrets."));
        },p=>{check.IsChecked=p.DraftCheck;restrict.IsChecked=p.LocalTasksOnly;restrict.IsEnabled=p.DraftCheck;},
        p=>{p.DraftCheck=check.IsChecked==true;p.LocalTasksOnly=restrict.IsChecked==true;},null);
        AddRunCheck(PrivateTask);
        Prompt.PreviewKeyDown+=ReviewPrivateDraft;
    }
    void ReviewPrivateDraft(object sender,KeyEventArgs e){
        if(!cfg.DraftCheck || e.Handled || e.IsRepeat || e.Key!=Key.H || Keyboard.Modifiers!=(ModifierKeys.Control|ModifierKeys.Shift))return;
        e.Handled=true;
        var box=(TextBox)sender;
        if(Busy || reviewing || live || recording || paused || String.IsNullOrWhiteSpace(box.Text))return;
        string original=box.Text,masked=MaskDraft(original,true);
        if(masked==null){
            Add("Issue","Could not check this draft. Nothing changed or sent.");
            return;
        }
        reviewing=true;
        try{
            bool replace=ApproveTask(masked,"Local preview of the request only",
                "Review this text for anything else you want to remove. Replacing the draft does not start a task or change what is visible on screen.",
                "Replace draft");
            if(replace && box.Text==original && !Busy && !closing)box.Text=masked;
        }finally{reviewing=false;}
    }

    Task Check_PrivateDraft(){
        if(new Profile().DraftCheck || new Profile().LocalTasksOnly)throw new Exception("The draft check is on by default");
        var plan=new RunPlan{Task="Review password = sample",Vendor=3,Mode=1};
        bool saved=cfg.LocalTasksOnly, savedCheck=cfg.DraftCheck;
        try{
            // Off: nothing is reviewed, held or blocked, whatever the text.
            cfg.DraftCheck=false;cfg.LocalTasksOnly=true;
            if(PrivateTask(plan)!=null || HoldPrivateReply("password = sample"))throw new Exception("The draft check ran while off");
            cfg.DraftCheck=true;
            cfg.LocalTasksOnly=false;
            if((Demo || cfg.Vendor==7) && HoldPrivateReply("password = sample"))
                throw new Exception("Offline draft was blocked");
            string tooLong=new string('x',65537);
            if(MaskDraft(tooLong,true)!=null || !SensitiveText(tooLong))throw new Exception("Unchecked draft was accepted");
            foreach(var token in new[]{"sk-"+new string('x',24),"AQ."+new string('Y',28),"password = two words",
                "Bearer abcdefghijkl","api_key: sample-value"}){
                plan.Task="Review "+token;
                if(PrivateTask(plan)==null || MaskDraft(plan.Task)!="Review [hidden]")throw new Exception("Private draft was missed");
            }
            if(MaskDraft("Write to sample@example.test",true)!="Write to [email]" ||
               SensitiveText("Show me the password field"))throw new Exception("Private draft wording");
            cfg.LocalTasksOnly=true;
            plan.Task="Find a button";
            if(PrivateTask(plan)==null)throw new Exception("A model task passed the local limit");
            plan.Vendor=7;
            if(PrivateTask(plan)!=null)throw new Exception("Local commands were blocked");
            plan.Live=true;plan.Vendor=3;plan.Task="Review password = sample";
            if(PrivateTask(plan)!=null)throw new Exception("The draft check stopped Live from starting");
        }finally{cfg.LocalTasksOnly=saved;cfg.DraftCheck=savedCheck;}
        return Task.FromResult(true);
    }
}
