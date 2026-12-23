using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;

// The first minute: the home screen with no key saved. One button opens Google AI
// Studio's key page. The key is pasted, or read from the clipboard when the person
// comes back from the browser. The worker checks it with Google, it is saved, and
// the home screen is ready for Start Live. App.cs ShowHome shows this state while
// OfflineStart is true. It is one action: the heading, Get a free key and
// what the key is for, the field and
// one quiet link to other services. Below them stands one useful thing the app does with no
// key at all, so the first minute can end with something done. The demo is in the tray menu (App.cs).
//
// What it is built on (Google's pages, read on 18 December 2026):
// - aistudio.google.com/apikey is the page Google's own documents link to. A new
//   account gets a project and a key when it accepts the terms, and copies it there.
// - Keys made since 28 May 2026 start "AQ." and older ones "AIza". No length is
//   stated, so the shape only decides what is read from the clipboard unasked.
//   Whether a key works is decided by a real request (setup_check.py).
// - A key made a moment ago can be refused for up to a minute, so the check keeps
//   trying for a minute before it says Google does not know the key.
// - With no billing set up, Google may use what it receives to improve its
//   products. The dialog before the first session says so (the approval line).
static class FirstKeyRules {
    public const string KeyPage="https://aistudio.google.com/apikey";
    static readonly Regex shape=new Regex(@"^(AIza[0-9A-Za-z_\-]{35}|AQ\.[0-9A-Za-z_\-\.]{20,300})$");

    // Text with the shape of a Gemini key: the only text taken from the clipboard without a press on Paste.
    public static bool LooksLikeKey(string text){
        return text!=null && shape.IsMatch(KeyRules.Clean(text));
    }
    // Text worth a check when the person pasted or typed it themselves: one word, long enough to be a key.
    public static bool WorthChecking(string text){
        if(text==null)return false;
        text=KeyRules.Clean(text);
        return text.Length>=20 && text.Length<=1024 && text.IndexOfAny(new[]{' ','\t','\r','\n'})<0;
    }
    // Why the microphone did not open, with what to do. Live goes on muted: requests can still be typed.
    public static string MicProblem(bool connected,bool allowed,string why){
        if(!connected)return "No microphone is connected. Plug one in, then unmute. Until then you can type what you want done.";
        if(!allowed)return "Windows blocks desktop apps from the microphone. Turn on microphone access for desktop apps in Windows Settings, under privacy, then unmute.";
        return "The microphone is off. "+why;
    }
    // The key is real: the model answered, or Google knows the key and is limiting it for now,
    // or Google knows the key and not the model name saved for typed tasks (Live has its own model).
    public static bool Accepts(SetupResult r){
        return r!=null && (r.State=="ready" || (r.State=="problem" && (r.Reason=="quota" || r.Reason=="model")));
    }
    // What the first screen says under the field after a check that did not accept the key.
    public static string Problem(SetupResult r){
        const string again="The check did not finish. Paste the key again.";
        if(r==null)return again;
        if(r.Reason=="key")return "Google does not know this key. Copy it again from Google AI Studio and paste it here.";
        if(r.Reason=="network")return "Could not reach Google. Check that this PC is online, then paste the key again.";
        if(r.Reason=="location")return "Google does not offer Gemini from this location. A VPN can cause this.";
        if(r.Reason=="billing")return "Google offers no free use for this account. Set up billing in Google AI Studio, or use another service.";
        if(r.Reason=="access")return "Google refused this key. Check the account in Google AI Studio, or make a new key there.";
        return String.IsNullOrWhiteSpace(r.Text)?again:r.Text;
    }
}

partial class Desktop {
    public partial class Profile {
        // A Live session has started at least once. The first one shows something to say.
        public bool LiveTried;
    }

    const int VendorGemini=3;
    bool liveFirstSession;        // the Live session running now is the first one ever
    bool LiveFirstSession{get{return !cfg.LiveTried || liveFirstSession;}}
    bool keyAsked, keyChecking;   // the key page was opened; a check is running
    bool keyReady;                // a key was just found to work, and nothing has been asked yet
    bool keySetting;              // the field is being filled by PutKey, which starts the check itself
    string keyTried="";           // the last text checked: the same text is not checked twice in a row
    int keyLength;                // the field's length before its last change (a paste arrives at once)
    // The check, the browser, the clipboard and the save. The self-test swaps all four.
    System.Threading.CancellationTokenSource keyAttempt;
    Func<string,System.Threading.CancellationToken,Task<SetupResult>> keyCheck;
    Action<string> openLink=delegate(string url){Process.Start(new ProcessStartInfo(url){UseShellExecute=true}).Dispose();};
    Func<bool> saveKey;
    Func<string> copiedText=delegate{return Clipboard.ContainsText()?Clipboard.GetText():"";};

    // Nothing under the field until there is something to say: the first screen stays one action.
    const string KeyIdle="";
    const int FirstRunWords=31, FirstRunControls=7;   // the whole window, header included
    // Beside Get a free key: before the press, and from the press on (the browser opened). The
    // last sentence is true because TakeCopiedKey reads a copied Gemini key when the window
    // comes back to the front. Under the field after the press: only what the line beside it does not say.
    const string KeyFree="Google\u2019s Gemini does the thinking.";   // what the key is for; the button's tooltip says that it opens the browser
    const string NoKeyTask="Sort my Downloads into folders";
    const string KeyReady="Ready. What do you want done?";   // once, right after the key works; until the first task
    const string KeyOpened="Opened in your browser. Copy the key and come back.";   // short enough to fit beside the button at the smallest window width
    const string KeyComeBack="Google may ask you to sign in and accept its terms first.";
    const string KeyNoBrowser="Could not open the browser. Go to aistudio.google.com/apikey, copy the key and paste it here.";
    const string FreeUse="With no billing set up on the key, Google may read and use what it receives to improve its products.";

    void Init_FirstKey(){
        keyCheck=delegate(string key,System.Threading.CancellationToken token){return Ping(KeyRequest(key),100000,token);};
        saveKey=SaveProfile;
        KeyBlock.IsVisibleChanged+=delegate{if(!KeyBlock.IsVisible)CancelKeyCheck();};
        AppClosing+=CancelKeyCheck;
        SettingsSaved+=ForgetTypedKey;
        // Sorting needs no model and sends nothing (Tidy.cs). The window it opens shows every move first.
        NoKeyFirst.Content=Quoted(NoKeyTask);
        NoKeyFirst.ToolTip="Shows where each file would go. Nothing leaves this PC";
        NoKeyFirst.Click+=async delegate{if(!PracticeBusy())await SortWithNoKey();};
        Ui.Role(KeyPaste,Ui.RolePlain);
        KeyPaste.ToolTip="Paste the key you copied";
        KeyBox.Resources["RadiusControl"]=Theme.RadiusSurface;
        SayKey(KeyIdle,false);
        KeyPaste.Click+=delegate{PasteKey();};
        KeyBox.PasswordChanged+=delegate{
            int before=keyLength;
            keyLength=KeyBox.Password.Length;
            KeyHint.Visibility=Show(keyLength==0);
            if(keySetting)return;
            if(keyLength-before<=8){
                if(!keyChecking)SayKey(keyLength==0?KeyIdle:"Press Enter to check this key.",false);
                return;
            }
            // A whole key arriving at once is a paste: it is checked without another press.
            if(FirstKeyRules.LooksLikeKey(KeyBox.Password))CheckKey(KeyBox.Password);
            else if(FirstKeyRules.WorthChecking(KeyBox.Password)){
                string why=KeyRules.NotForGoogle(KeyBox.Password,Names);
                SayKey(why??"Press Enter to check this key.",why!=null);
            }
        };
        KeyBox.KeyDown+=delegate(object s,System.Windows.Input.KeyEventArgs e){
            if(e.Key!=System.Windows.Input.Key.Enter)return;
            e.Handled=true;
            if(FirstKeyRules.WorthChecking(KeyBox.Password)){keyTried="";CheckKey(KeyBox.Password);}
        };
        // Use another service (App.cs opened Settings just now): a key for another service goes
        // along, and the key field in Settings selects its service.
        TrySecond.Click+=delegate{
            string key=KeyBox.Password;
            if(Prefs.Visibility!=Visibility.Visible || !KeyRules.ForAnother(key))return;
            KeyBox.Clear();
            Secret.Password=key;
        };
        // Back from the browser with a key copied: it is read and checked, once.
        win.Activated+=delegate{if(keyAsked)TakeCopiedKey();};
        AddApprovalLine(delegate(RunPlan plan){
            bool gemini=plan.Vendor==VendorGemini || (plan.Live && LiveRules.KeyVendor[LiveRules.ProviderIndex(cfg.LiveProvider)]==VendorGemini);
            return gemini?FreeUse:null;
        });
        // The first Live session ever: one thing to say, so it ends with something done.
        TaskStarting+=delegate(RunPlan plan){
            if(!plan.Live)return;
            liveFirstSession=!cfg.LiveTried;
            if(cfg.LiveTried)return;
            cfg.LiveTried=true;SaveProfile();
            Add("Try saying","Open Notepad and type hello");
        };
    }

    // What it says when there is nothing to show stands under the key field: the screen keeps its two ways on.
    async Task SortWithNoKey(){
        NoKeyFirst.IsEnabled=false;
        try{await TidyOpen(TidyRules.Match(NoKeyTask),words=>SayKey(words,false));}
        finally{NoKeyFirst.IsEnabled=true;}
    }

    // The request for the worker's model check, for a Gemini key that is not saved yet.
    Dictionary<string,object> KeyRequest(string key){
        string model=String.IsNullOrWhiteSpace(cfg.Models[VendorGemini])?Models[VendorGemini]:cfg.Models[VendorGemini];
        return new Dictionary<string,object>{{"vendor",Vendors[VendorGemini]},{"model",model},{"key",key},
            {"task","Check the model connection"},{"context",""},{"instructions",""},{"desktop",true},{"mode","dry-run"},
            {"app",""},{"identity",""},{"approved",true},{"setup_ping",true},{"setup_ping_wait",60}};
    }
    // Fill the field and check what it holds.
    void PutKey(string text){
        keySetting=true;
        try{KeyBox.Password=text;}
        finally{keySetting=false;}
        CheckKey(text);
    }
    void SayKey(string text,bool problem){
        KeyStatus.Text=text;
        KeyStatus.Visibility=Show(!String.IsNullOrEmpty(text));
        NoKeyBlock.Margin=String.IsNullOrEmpty(text)?Theme.TryGap:Theme.NoteGap;   // room for two lines above it
        Ui.Paint(KeyStatus,TextBlock.ForegroundProperty,problem?Token.Ink:Token.InkSoft);
    }

    // The first screen's one filled button: Google AI Studio's key page in the browser.
    void OpenKeyPage(){
        // Only an opened page is "opened": without one the key is pasted by hand (KeyNoBrowser).
        try{openLink(FirstKeyRules.KeyPage);keyAsked=true;SayKey(KeyComeBack,false);}
        catch(Exception){SayKey(KeyNoBrowser,true);}
        ShowHome();
        KeyBox.Focus();
    }
    // Settings saved: a key still in this hidden field has no use any more. keyTried stays, or a
    // refused key that is still copied would go to Google again when the window comes back.
    void ForgetTypedKey(){KeyBox.Clear();}
    // Back in the window after the key page was opened: a copied Gemini key is taken as it is.
    // Anything else on the clipboard is left alone and never shown.
    void TakeCopiedKey(){
        if(keyChecking || Busy || !OfflineStart || !Home.IsVisible)return;
        string text;
        try{text=KeyRules.Clean(copiedText());}
        catch(Exception){return;}   // another program holds the clipboard: Paste still works
        if(!FirstKeyRules.LooksLikeKey(text) || text==keyTried)return;
        PutKey(text);
    }
    void PasteKey(){
        if(keyChecking)return;
        string text;
        try{text=KeyRules.Clean(copiedText());}
        catch(Exception){text="";}
        if(text==""){SayKey("Nothing is copied yet. Copy the key in Google AI Studio first.",true);KeyBox.Focus();return;}
        if(!FirstKeyRules.WorthChecking(text)){SayKey("What is copied does not look like a key. Copy the key in Google AI Studio and try again.",true);KeyBox.Focus();return;}
        keyTried="";
        PutKey(text);
    }
    // Ask Google about the key: one short text request with it, tried again for a minute
    // while Google does not know the key yet. Nothing on screen is read or shared.
    void CancelKeyCheck(){
        var attempt=keyAttempt;
        if(attempt==null)return;
        keyAttempt=null;keyChecking=keyAsked=false;
        attempt.Cancel();
        KeyBox.IsEnabled=KeyPaste.IsEnabled=true;
        SayKey("Check stopped. Press Enter to retry.",false);
        if(closing)return;
        ShowHome();
        if(KeyBlock.IsVisible)KeyBox.Focus();
    }
    async void CheckKey(string key){
        key=KeyRules.Clean(key);
        if(keyChecking || key=="" || key==keyTried)return;
        // Another service's key never goes to Google. It stays in the field.
        string why=KeyRules.NotForGoogle(key,Names);
        if(why!=null){SayKey(why,true);KeyBox.Focus();return;}
        var attempt=keyAttempt=new System.Threading.CancellationTokenSource();
        keyChecking=true;keyTried=key;
        ShowHome();
        KeyBox.IsEnabled=KeyPaste.IsEnabled=false;
        SayKey("Google checks the key without seeing your screen.",false);
        var slow=new System.Windows.Threading.DispatcherTimer{Interval=TimeSpan.FromSeconds(8)};
        slow.Tick+=delegate{
            slow.Stop();
            if(keyAttempt==attempt)SayKey("Still checking. A key made a moment ago can take a minute to start working.",false);
        };
        slow.Start();
        SetupResult r=null;
        try{r=await keyCheck(key,attempt.Token);}
        catch(Exception e){r=SetupResult.NotChecked("The check could not run ("+e.GetType().Name+"). Paste the key again.");}
        finally{slow.Stop();attempt.Dispose();}
        if(keyAttempt!=attempt)return;
        keyAttempt=null;keyChecking=false;ShowHome();
        KeyBox.IsEnabled=KeyPaste.IsEnabled=true;
        if(FirstKeyRules.Accepts(r)){AcceptKey(key,r.State=="ready");return;}
        SayKey(FirstKeyRules.Problem(r),true);
        if(Home.IsVisible && KeyBlock.IsVisible){KeyBox.Focus();KeyBox.SelectAll();}
    }
    // The key works: it is the Gemini key for Live voice and for typed tasks, saved with the
    // other settings (protected by Windows for this user), and the home screen is ready.
    void AcceptKey(string key,bool ready){
        cfg.Keys[VendorGemini]=key;
        if(cfg.Vendor==0)cfg.Vendor=VendorGemini;
        if(LiveRules.KeyVendor[LiveRules.ProviderIndex(cfg.LiveProvider)]!=VendorGemini)cfg.LiveProvider=0;
        keyAsked=false;keyTried="";
        KeyBox.Clear();
        SayKey(KeyIdle,false);
        Back();
        // After Back, which empties the activity: what went wrong with the save must stay in sight.
        bool saved=saveKey();
        if(!saved)Add("Issue",KeyRules.NotSaved(saved));
        if(!testing){RegisterTalk();Raise(SettingsSaved);}
        if(saved && ready){keyReady=true;ShowHome();}
        Status.Text=KeyRules.SavedStatus(saved);
        Go.Focus();
    }

    // ---- self-test (--check): the first screen, the shapes, a refused key and an accepted one
    async Task Check_FirstKey(){
        if(!FirstKeyRules.LooksLikeKey("AIza"+new string('a',35)) || !FirstKeyRules.LooksLikeKey(" AQ.Ab8"+new string('x',40)+" "))
            throw new Exception("First key: a Gemini key was not recognised");
        foreach(var not in new[]{"","hello world","AIza"+new string('a',20),"sk-proj-"+new string('a',40),"AQ.short","AIza"+new string('a',34)+" b"})
            if(FirstKeyRules.LooksLikeKey(not))throw new Exception("First key: taken for a key: "+not);
        if(FirstKeyRules.WorthChecking("two words that are long enough") || FirstKeyRules.WorthChecking("short") || !FirstKeyRules.WorthChecking("sk-proj-"+new string('a',40)))
            throw new Exception("First key: what is worth a check");
        var limited=SetupResult.Problem("limited");limited.Reason="quota";
        var refused=SetupResult.Problem("refused");refused.Reason="key";
        if(!FirstKeyRules.Accepts(SetupResult.Ready("ok")) || !FirstKeyRules.Accepts(limited) || FirstKeyRules.Accepts(refused) || FirstKeyRules.Accepts(null))
            throw new Exception("First key: which answers accept a key");

        if(!FirstKeyRules.MicProblem(false,true,"x").StartsWith("No microphone") || !FirstKeyRules.MicProblem(true,false,"x").StartsWith("Windows blocks")
            || FirstKeyRules.MicProblem(true,true,"Device busy.")!="The microphone is off. Device busy.")
            throw new Exception("First key: why the microphone did not open");

        var savedCfg=cfg;
        var savedSave=saveKey;
        var savedCheck=keyCheck;var savedLink=openLink;var savedCopied=copiedText;
        try{
            cfg=json.Deserialize<Profile>(json.Serialize(savedCfg));
            cfg.Vendor=0;cfg.LiveKey="";cfg.LiveProvider=0;cfg.LiveTried=false;
            for(int i=0;i<cfg.Keys.Length;i++)cfg.Keys[i]="";
            Back();
            if(!OfflineStart || !KeyBlock.IsVisible || TaskField.IsVisible)throw new Exception("First key: the key field is not on the first screen");
            if(!Hotkey.IsVisible || !Hotkey.Text.Contains("Gemini does the thinking"))throw new Exception("First key: the first screen does not say what the key is for");
            if(GoText.Text!="Get a free key" || Headline.Text!="Add your Gemini key" || Go.Tag as string!=Ui.RolePrimary || Hotkey.Text!=KeyFree)
                throw new Exception("First key: the first screen's button or the note beside it ("+Hotkey.Text+")");
            // One filled action: no footer, no demo, one quiet link, one thing that needs no key, a short screen.
            Restore();
            await Settle();
            if(AskLocal.IsVisible || Foot.IsVisible || TryFirst.IsVisible || ExamplesTitle.IsVisible || KeyStatus.IsVisible || !TrySecond.IsVisible || (string)TrySecond.Content!="Use another service")
                throw new Exception("First key: the first screen shows more than one action");
            if(!NoKeyFirst.IsVisible || (string)NoKeyFirst.Content!=Quoted(NoKeyTask) || TidyRules.Match(NoKeyTask)==null || GapBelow(TrySecond,NoKeyFirst)<0 ||
                NoKeyFirst.TranslatePoint(new Point(0,NoKeyFirst.ActualHeight),Home).Y>Home.ActualHeight+0.5)throw new Exception("First key: what works without a key is missing or cut off");
            // Two lines under the key field leave it whole; and a folder with nothing to sort is no error.
            SayKey(KeyRules.NotForGoogle("sk-"+"ant-"+new string('x',40),Names)??new string('w',120),true);await Settle();
            if(NoKeyFirst.TranslatePoint(new Point(0,NoKeyFirst.ActualHeight),Home).Y>Home.ActualHeight+0.5)throw new Exception("First key: a message under the key field cuts off what works without a key");
            string empty=Path.Combine(Path.GetTempPath(),"jm-empty-"+Guid.NewGuid().ToString("N"));var place=tidyPlace;
            try{
                Directory.CreateDirectory(empty);
                File.WriteAllText(Path.Combine(empty,"desktop.ini"),"x");File.SetAttributes(Path.Combine(empty,"desktop.ini"),FileAttributes.Hidden|FileAttributes.System);
                tidyPlace=delegate{return empty;};
                await SortWithNoKey();await Settle();
                if(tidyWindow!=null || !KeyStatus.Text.StartsWith("There are no loose files") || !NoKeyFirst.IsVisible || !NoKeyFirst.IsEnabled || !TrySecond.IsVisible)throw new Exception("First key: an empty folder says "+KeyStatus.Text);
            }finally{tidyPlace=place;if(Directory.Exists(empty)){File.SetAttributes(Path.Combine(empty,"desktop.ini"),FileAttributes.Normal);Directory.Delete(empty,true);}}
            SayKey(KeyIdle,false);await Settle();
            int words=Words(win);
            int controls=FindAll<Control>(Home).Count(c=>c.IsVisible && (c is ButtonBase || c is TextBoxBase || c is PasswordBox || c is ComboBox));
            CheckLog("first screen: "+words+" words, "+controls+" controls");
            if(words>FirstRunWords || controls>FirstRunControls)
                throw new Exception("First key: the first screen has "+words+" words and "+controls+" controls, want at most "+FirstRunWords+" and "+FirstRunControls);

            string opened=null, copied="notes from a meeting";
            var answers=new Queue<SetupResult>();
            var asked=new List<string>();
            openLink=delegate(string url){opened=url;};
            copiedText=delegate{return copied;};
            keyCheck=delegate(string key,System.Threading.CancellationToken token){asked.Add(key);return Task.FromResult(answers.Dequeue());};

            // No browser: the note beside the button does not claim it opened.
            openLink=delegate{throw new InvalidOperationException("no browser");};
            OpenKeyPage();
            if(keyAsked || Hotkey.Text!=KeyFree || KeyStatus.Text!=KeyNoBrowser)throw new Exception("First key: a page that did not open reads as opened: "+Hotkey.Text);
            openLink=delegate(string url){opened=url;};
            // The press changes the note beside the button at once, in the same click.
            OpenKeyPage();
            if(opened!=FirstKeyRules.KeyPage || !keyAsked || KeyStatus.Text!=KeyComeBack || Hotkey.Text!=KeyOpened)throw new Exception("First key: the key page did not open, or the note beside the button did not say so");
            // Something else is copied: it is neither shown nor checked.
            TakeCopiedKey();
            if(asked.Count!=0 || KeyBox.Password!="")throw new Exception("First key: clipboard text that is no key was used");

            // A key Google does not know: said under the field, nothing saved.
            string bad="AIza"+new string('b',35);
            copied=bad;answers.Enqueue(refused);
            TakeCopiedKey();
            await Task.Yield();
            if(asked.Count!=1 || asked[0]!=bad || !OfflineStart || cfg.Keys[VendorGemini]!="" || !KeyStatus.Text.StartsWith("Google does not know this key"))
                throw new Exception("First key: a refused key");
            // The same refused key still on the clipboard is not checked again.
            TakeCopiedKey();
            if(asked.Count!=1)throw new Exception("First key: a refused key was checked twice");

            // Settings saved with that key still in the field: the field is empty, and the copied key is not checked again.
            ForgetTypedKey();
            if(KeyBox.Password!="")throw new Exception("First key: a refused key stayed after Settings was saved");
            TakeCopiedKey();
            if(asked.Count!=1 || KeyBox.Password!="")throw new Exception("First key: a refused key was checked again after Settings was saved");

            // A key for another service: nothing is sent, it is said, and Use another service takes it along.
            string other="sk-"+"proj-"+new string('x',40);
            copied=other;
            PasteKey();
            if(asked.Count!=1 || keyChecking || KeyBox.Password!=other || !KeyStatus.Text.StartsWith("This key is for OpenAI, not Google Gemini."))
                throw new Exception("First key: another service's key was sent to Google, or not named: "+asked.Count+" checks");
            TrySecond.RaiseEvent(new RoutedEventArgs(ButtonBase.ClickEvent));
            if(!Prefs.IsVisible || Vendor.SelectedIndex!=1 || Secret.Password!=other || KeyBox.Password!="")
                throw new Exception("First key: Use another service did not take the pasted key along");
            ReturnHome();

            // A key with a curly quote inside is not sent, and the line says what to do.
            copied="AIza"+new string('x',20)+"\u201D"+new string('x',14);
            PasteKey();
            if(asked.Count!=1 || KeyStatus.Text!=KeyRules.NotPlain)throw new Exception("First key: a key that is not plain text was sent");

            // A late success must never save a key or reset new settings.
            var normalCheck=keyCheck;
            var late=new TaskCompletionSource<SetupResult>();
            System.Threading.CancellationToken cancelledToken=default(System.Threading.CancellationToken);
            keyCheck=delegate(string key,System.Threading.CancellationToken token){cancelledToken=token;return late.Task;};
            PutKey("AIza"+new string('x',35));
            if(GoText.Text!="Stop check" || KeyPaste.IsEnabled)throw new Exception("No way to stop pending check");
            Edit();
            Instructions.Text="unsaved sample";
            late.SetResult(SetupResult.Ready("late"));
            await Settle();
            if(!cancelledToken.IsCancellationRequested || cfg.Keys[VendorGemini]!="" || Instructions.Text!="unsaved sample" || keyChecking)
                throw new Exception("Late check changed settings");
            ReturnHome();
            keyCheck=normalCheck;
            // A key that works: saved, Gemini becomes the service, and Start Live is the button.
            string good="AQ.Ab8"+new string('c',40);
            copied=" \u201C"+good+"\u201D\r\n";answers.Enqueue(SetupResult.Ready("Google Gemini answered in 0.4 s."));
            PasteKey();
            await Task.Yield();
            if(asked.Count!=2 || asked[1]!=good)throw new Exception("First key: the pasted key was not checked");
            if(cfg.Keys[VendorGemini]!=good || cfg.Vendor!=VendorGemini || !LiveReady || OfflineStart)throw new Exception("First key: the key was not saved");
            if(Headline.Text!=KeyReady || !TryFirst.IsVisible)throw new Exception("First key: the home screen does not say that it is ready: "+Headline.Text);
            await Settle();Snapshot(Theme.Look+"-"+Theme.Current.Name+"-home-ready");
            if(!AskLocal.IsVisible || !WorkspaceButton.IsVisible)throw new Exception("First key: the other pages do not come back after a key");
            Add("Issue","Something");await Settle();
            if(Headline.Text==KeyReady)throw new Exception("First key: Ready stands over a problem");
            Back();
            if(NoKeyFirst.IsVisible)throw new Exception("First key: the offer for no key stays after a key is saved");
            if(KeyBlock.IsVisible || !TaskField.IsVisible || GoText.Text!="Start Live" || KeyBox.Password!="")
                throw new Exception("First key: the home screen is not ready after the key");
            // The same key when the settings cannot be written: it works, and the screen says it was not saved.
            cfg.Vendor=0;cfg.Keys[VendorGemini]="";
            Back();
            saveKey=delegate{return false;};
            answers.Enqueue(SetupResult.Ready("Google Gemini answered in 0.4 s."));
            PasteKey();
            await Settle();
            if(!LiveReady || Status.Text!="Key not saved" || !Scroll.IsVisible || !FindAll<TextBlock>(Feed).Any(t=>t.IsVisible && t.Text==KeyRules.NotSaved(false)))
                throw new Exception("First key: a key that was not saved looks saved");
        }finally{
            saveKey=savedSave;
            keyCheck=savedCheck;openLink=savedLink;copiedText=savedCopied;
            keyAsked=keyChecking=false;keyTried="";KeyBox.Clear();SayKey(KeyIdle,false);
            cfg=savedCfg;Back();
        }
    }
}
