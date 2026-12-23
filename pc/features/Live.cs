using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Shapes;

// Live voice: one realtime model hears the microphone, watches the screen and
// acts while you talk, and speaks its replies.
//
// A Live session is a run with no task text (App.cs Run, plan.Live) and the
// request fields `live {provider, model, speak}` and `live_key`. It uses the
// chosen mode and scope like any task. A Live key alone is enough: with the
// offline demo, local commands or a model service with no key, the request
// names the Live key's own service (LiveRules.Planner), which then serves only
// the Live model's `task` tool; from the demo it runs in the saved mode on the
// whole desktop. While it runs this app owns the microphone and the speaker
// (LiveAudio.cs): about 40 ms of PCM16 24 kHz mono per `audio` control line,
// and `voice` lines played as they come. The worker says what was said
// (`live_text`), whether Live is on (`live_state`), when the person talked
// over the reply (`live_activity` interrupted: queued voice is dropped at
// once) and when a step was not done (`declined`, one activity row). Text
// typed in the companion goes to the Live model as a typed request
// (`live_text` op), not down the task-change path.
//
// Start: Start Live on the home screen (the one filled button; with no Live
// key it opens Settings at the Live key and says why) or the Live control in
// the companion, the talk shortcut when a Live key is set (also from the tray), or the
// wake word in a hands-free session. The microphone opens on the press and the
// companion says "Listening" at once; what is said while the worker and the
// Live session start is kept in order (EarlyAudio: the newest 15 s here until
// the worker says worker_ready, then in the worker until the session is up)
// and heard first. Only when the first-time dialog about what is shared will
// ask does the microphone wait for it. A worker is started ahead when a Live
// key is saved (WarmWorker.cs), and again after every run.
// End: Stop, Esc twice or the worker ending. A press of Stop (or Esc
// twice) while the session still starts ends the start: what was
// heard goes, the worker stops. Esc twice is watched here until the native
// client is up, then the client does it. No time limit and no dialog per
// session: what is shared is shown once (App.cs). No Pause: Mute and Stop are
// the Live controls (Session.cs).
//
// Out of the way: the main window goes and the companion shows the Live state
// (from the tray too), without taking focus. While Live or Drive acts the
// companion sits in the bottom-right corner above the taskbar, its buttons
// do not activate it, replies never open its panel, and when the companion
// had focus it goes back to the window below. A click in its text box still
// takes focus, so the person can type to Live.
//
// Echo: with Headphones on the microphone is always sent, so the person can
// talk over the reply. With speakers it is held back while the reply plays
// (and 250 ms after); when the person clearly talks over it (BargeIn in
// LiveAudio.cs) the reply stops and what they said goes out.
//
// Also here, for Drive: the pointer marker that shows where the next click
// goes (`cursor`), the review window that does not take focus from the app
// being driven (Session.cs asks ReviewTakesFocus), and the stuck-key guard
// when a Drive or Live worker ends.
partial class Desktop {
    public partial class Profile {
        public int LiveProvider;              // LiveRules.Providers: 0 Gemini live
        public string LiveKey="";             // "" uses the saved Gemini or OpenAI key
        public bool LiveSpeak=true, LiveHeadphones;
        public bool LiveVisualChanges;
        public int LiveSilence=1;             // LiveRules.SilenceMs: 1 Balanced (400 ms) unless chosen
        public bool LiveSemantic;
    }

    bool liveStarting;                        // the next Run is a Live session
    ILiveMicrophone liveMic;
    LiveVoice liveVoice;
    BargeIn liveBarge=new BargeIn();
    bool liveBargeNext;                       // the next audio line is the first after a barge-in
    bool liveOn, liveMuted;                   // a Live session runs (from the press); its microphone is muted
    bool livePending;                         // from the press until the worker runs (or the start is given up)
    bool liveWorkerReady;                     // the worker takes audio (live_timing worker_ready)
    bool liveClientUp;                        // the native client connected: it watches Esc twice from now
    bool liveConnected;
    string ConnectionStep{
        get{
            if(!liveOn)return livePending?"Waiting for approval":"";
            if(liveConnected || liveMuted || !String.IsNullOrWhiteSpace(liveHeard))return "";
            if(!liveWorkerReady)return "Starting Live";
            if(!liveClientUp)return "Connecting to the screen";
            return "Connecting to "+LiveName;
        }
    }
    bool liveRunActive;                       // the running worker is a Live session (for the stuck-key guard)
    readonly EarlyAudio liveEarly=new EarlyAudio();
    readonly List<string> liveEarlyText=new List<string>();
    long liveSeq;
    readonly Stopwatch liveClock=Stopwatch.StartNew();
    // The start's stages in ms after the press (LiveRules.StartSummary).
    readonly Stopwatch liveStart=new Stopwatch();
    readonly Dictionary<string,double> liveStages=new Dictionary<string,double>();
    // Esc twice while the start is under way, before the native client watches it.
    readonly System.Windows.Threading.DispatcherTimer liveEsc=new System.Windows.Threading.DispatcherTimer{Interval=TimeSpan.FromMilliseconds(35)};
    DateTime liveLastEsc;
    bool liveEscDown;
    // Seams: the self-test gives a WAV microphone and a null speaker, and sees the audio lines.
    Func<ILiveMicrophone> newLiveMicrophone=delegate{return new WaveInMicrophone();};
    Func<ILiveSpeaker> newLiveSpeaker=delegate{return new WaveOutSpeaker();};
    Func<Dictionary<string,object>,bool> sendLiveAudio;
    Func<Dictionary<string,object>,bool> sendLiveText;
    Func<bool> sendLiveUndo;
    int liveUndoCount;                        // undoable Live steps reported by the worker

    ComboBox liveProviderBox, liveSilenceBox;
    PasswordBox liveKeyBox;
    CheckBox liveVisualBox, liveSpeakBox, liveHeadphonesBox, liveSemanticBox;
    TextBlock liveKeyWhy;
    Button liveHome, liveBar, liveMuteBar;   // liveHome is Go, the home screen's Start Live and End

    // What the home screen and the companion bar show during Live: the state word, the
    // last thing heard, and a level meter from the microphone (the same chunks BargeIn hears).
    string liveWord="Listening", liveHeard="";
    bool liveShowReply;                       // true when the newest Live turn was Jump Master's reply
    double livePeak;                          // the loudest chunk since the meter last drew
    readonly double[] liveLevels=new double[5];
    DateTime liveStepAt=DateTime.MinValue;    // the last step or pointer move: "Working"
    readonly System.Windows.Threading.DispatcherTimer liveMeter=new System.Windows.Threading.DispatcherTimer{Interval=Theme.MeterTick};

    string LiveName{get{return LiveRules.ProviderNames[LiveRules.ProviderIndex(cfg.LiveProvider)];}}
    string LiveKeyNow{get{return LiveRules.KeyFor(cfg.LiveProvider,cfg.LiveKey,cfg.Keys);}}
    bool LivePictures{get{return cfg.LiveProvider==0 && cfg.LiveVisualChanges;}}
    bool LiveReady{get{return LiveKeyNow!="";}}

    void Init_Live(){
        AddSettingsSection("Live voice",140,delegate{
            liveProviderBox=Ui.Choice("Live model service",LiveRules.ProviderNames);
            liveKeyBox=Ui.SecretField("Live key",1024);
            liveSpeakBox=Ui.Toggle("Speak replies");
            liveVisualBox=Ui.Toggle("Follow visual changes");
            var visual=Ui.Rows(liveVisualBox,Ui.Note("Gemini gets pictures of changes in the area you share, even between turns. This can cost more and slow replies."));
            liveKeyWhy=Ui.Note(LiveRules.KeyNeeded);
            Ui.Paint(liveKeyWhy,TextBlock.ForegroundProperty,Token.Ink);
            liveKeyWhy.Visibility=Visibility.Collapsed;
            int keyVendor=-1;
            liveProviderBox.SelectionChanged+=delegate{
                int next=liveProviderBox.SelectedIndex;
                visual.Visibility=Show(next==0);
                UpdateTurnChoice();
                int vendor=next<0?-1:LiveRules.KeyVendor[next];
                if(vendor!=keyVendor){
                    liveKeyBox.Clear();
                    keyVendor=vendor;
                    liveKeyWhy.Visibility=Visibility.Collapsed;
                }
            };
            var key=Ui.Field("Live key",liveKeyBox,Ui.Note("Switching between Gemini and OpenAI clears this field. Leave it empty to use the selected service’s saved key."));
            key.Children.Add(liveKeyWhy);
            return Ui.Rows(Ui.Field("Live model service",liveProviderBox),key,liveSpeakBox,visual);
        },delegate(Profile p){
            liveProviderBox.SelectedIndex=LiveRules.ProviderIndex(p.LiveProvider);
            liveKeyBox.Password=p.LiveKey??"";
            liveSpeakBox.IsChecked=p.LiveSpeak;
            liveVisualBox.IsChecked=p.LiveVisualChanges;
            liveKeyWhy.Visibility=Visibility.Collapsed;
        },delegate(Profile p){
            p.LiveProvider=Math.Max(0,liveProviderBox.SelectedIndex);
            p.LiveKey=KeyRules.Clean(liveKeyBox.Password);
            p.LiveSpeak=liveSpeakBox.IsChecked==true;
            p.LiveVisualChanges=liveVisualBox.IsChecked==true;
        },delegate{return KeyRules.Plain(KeyRules.Clean(liveKeyBox.Password))?null:SettingProblem(liveKeyBox,KeyRules.NotPlain);});
        // When a turn ends and who may talk over whom: behind More settings (SettingsMore.cs).
        // After Live voice in order, so the service is loaded before the turn choice reads it.
        AddSettingsSection("Live voice timing",141,delegate{
            liveSilenceBox=Ui.Choice("Pause before acting",LiveRules.SilenceNames);
            liveSemanticBox=Ui.Toggle("Let OpenAI judge when I finish speaking");
            liveSemanticBox.Visibility=Visibility.Collapsed;
            liveSemanticBox.Checked+=delegate{UpdateTurnChoice();};
            liveSemanticBox.Unchecked+=delegate{UpdateTurnChoice();};
            liveHeadphonesBox=Ui.Toggle("Headphones: talk over the reply");
            var pause=Ui.Field("Pause before acting",liveSilenceBox,Ui.Note("Longer pauses avoid cutting you off mid-sentence, but each reply starts that much later."));
            return Ui.Rows(liveSemanticBox,pause,liveHeadphonesBox);
        },delegate(Profile p){
            liveSilenceBox.SelectedIndex=LiveRules.SilenceIndex(p.LiveSilence);
            liveSemanticBox.IsChecked=p.LiveSemantic;
            UpdateTurnChoice();
            liveHeadphonesBox.IsChecked=p.LiveHeadphones;
        },delegate(Profile p){
            p.LiveSilence=LiveRules.SilenceIndex(liveSilenceBox.SelectedIndex);
            p.LiveSemantic=liveSemanticBox.IsChecked==true;
            p.LiveHeadphones=liveHeadphonesBox.IsChecked==true;
        },null);

        AddRequestFields(delegate(RunPlan plan,Dictionary<string,object> request){
            if(plan.Mode==3)request["avoid_toolbar"]=true;
            if(plan.Live)LiveRules.AddLive(request,cfg.LiveProvider,"",cfg.LiveSpeak,LiveKeyNow,LiveRules.SilenceValue(cfg.LiveSilence),cfg.LiveSemantic,cfg.LiveVisualChanges);
        });
        // A mode that cannot use the scope says so before anything starts, without a dialog.
        AddRunCheck(delegate(RunPlan plan){return LiveRules.ScopeProblem(plan.Mode,!String.IsNullOrEmpty(plan.App),plan.Vendor);});
        sendLiveAudio=fields=>Send("audio",fields);
        sendLiveText=fields=>Send("live_text",fields);
        sendLiveUndo=delegate{return Send("live_undo");};
        TaskStarting+=delegate(RunPlan plan){
            if(plan.Live){livePending=false;liveRunActive=true;OpenLive();}
            pillStep="";
            if(plan.Live || plan.Mode==3)SetBarAside(true);
            lentTo=null;lent=false;
            if(NeedsKeyboard(plan) && !testing){var lending=LendKeyboard(plan.Identity);}
        };
        TaskEnded+=delegate(TaskResult r){
            bool wasLive=liveRunActive || liveOn;
            liveRunActive=false;
            CloseLive();
            HideCursorMark();
            if(lent && !TakeKeyboardBack() && InFront(lentTo))Add("Keyboard","Word still has it. Click here before you type.");
            lentTo=null;
            if(wasLive || r.Mode==3)ReleaseStuckKeys();
            if(!livePending)EndPill(r);   // the pill shows the result, then the idle bar (Companion.cs)
        };
        // The pill slides clear of the batch's points first; the answer goes once it has stopped.
        On("toolbar_check",e=>{
            object id=e.Data["id"];
            bool answered=false;
            Action<bool> reply=delegate(bool clear){
                if(answered)return;
                answered=true;
                Send("toolbar_ready",new Dictionary<string,object>{{"id",id},{"clear",clear}});
            };
            try{MoveBarClear((System.Collections.IList)e.Data["points"],reply);}
            catch(Exception){reply(false);throw;}
        });
        On("voice",e=>LiveVoiceIn(e.Data));
        On("live_activity",e=>{if(Flag(e.Data,"interrupted") && liveVoice!=null)liveVoice.Interrupt();});
        // Why Live ended is one line from the worker at the end (`error`), not here.
        On("live_state",e=>LiveShow());
        On("live_text",e=>LiveText(e.Data));
        On("live_timing",e=>LiveTiming(e.Data));
        On("live_undo",e=>LiveUndoEvent(e.Data,e.Text));
        // A step the gate, the person or the app did not let run, at the moment it happens.
        On("declined",e=>{if(e.Text.Trim()!="")Add("Not done",e.Text.Trim());});
        On("cursor",e=>{liveStepAt=DateTime.UtcNow;CursorMark(e.Data);});
        On("step",e=>{liveStepAt=DateTime.UtcNow;CursorLabelForStep(e.Text);PillStep(e.Text);});

        // Start Live on the home screen is Go (App.cs ShowHome); Mute beside it during Live.
        liveHome=Go;
        Go.ToolTip="Start or stop live voice";
        MuteLive.MinWidth=Theme.VoiceToggleWidth;
        MuteLive.Click+=delegate{ToggleLiveMute();};
        LiveMeterBars(LiveMeter,liveLevels.Length,Theme.MeterHeight);
        liveMeter.Tick+=delegate{LiveMeterTick();};
        SettingsSaved+=LiveShow;HomeReset+=LiveShow;ScopeChanged+=LiveShow;
        TaskStarting+=delegate{LiveShow();};TaskEnded+=delegate{LiveShow();};
        liveEsc.Tick+=delegate{LiveEscTick();};
        LiveShow();
    }
    // The companion bar's Live and Mute buttons (Companion.cs CreateCompanion places them).
    void LiveBarSetup(){
        liveBar=Ui.Plain("Live","Start or stop live voice",delegate{StartOrEndLive();});
        liveMuteBar=Ui.Plain("Mute","Mute or unmute the microphone",ToggleLiveMute);
        // Aside, it stays anchored to its edge as it grows and shrinks.
        bubble.SizeChanged+=delegate{if(barAside && bubble.IsVisible)PositionBar();};
        // Its buttons never take focus from the app being driven; its text box does, on a click.
        bubble.PreviewMouseLeftButtonDown+=(s,e)=>{
            var at=e.OriginalSource as DependencyObject;
            if(barQuiet && draft!=null && at!=null && (at==draft || draft.IsAncestorOf(at))){QuietBar(false);bubble.Activate();draft.Focus();}
        };
    }
    static bool Flag(Dictionary<string,object> data,string name){
        object v;return data!=null && data.TryGetValue(name,out v) && v is bool && (bool)v;
    }

    async void StartOrEndLive(){
        if(WorkspaceHolds(StartOrEndLive))return;   // features/workspace/Workspace.cs
        try{await StartLiveVoice();}catch(Exception e){Add("Issue",e.Message);}
    }
    // Start a Live session, or end the one running or starting.
    async Task StartLiveVoice(){
        if(LiveRules.Press(liveOn,livePending)==LiveRules.End){EndLiveVoice();return;}
        if(Busy || paused || reviewing || speech!=null || recording)return;
        if(!LiveReady){LiveKeyMissing();return;}
        WalkEnd();   // features/Walk.cs
        if(live)Disconnect("");   // hands-free gives the microphone to Live
        livePending=true;
        liveStages.Clear();liveStart.Restart();
        try{
            // The person's own app stays in front; the companion shows the Live state.
            LiveCompact();
            // The microphone opens now, unless the first-time dialog will ask first:
            // then it opens when the person allows it (TaskStarting).
            if(!LiveAsksFirst())OpenLive();
            liveStarting=true;
            await Run();
        }finally{
            livePending=liveStarting=false;
            // The session is over, or it never started (the dialog was declined,
            // a check refused it): the microphone closes and what was kept goes.
            CloseLive();
            if(!Busy){if(!pillDone)SetBarAside(false);if(Demo)SetMode(0);}   // the demo runs only dry runs
            LiveShow();
        }
    }
    // End, Stop or Esc twice: the microphone closes and what it kept goes at
    // once, the companion shows the idle state, and the worker is asked to
    // stop (App.cs StopWorker kills it if it has not ended 1.5 s later).
    void EndLiveVoice(){
        if(!liveOn && !livePending)return;
        bool running=Busy;
        CloseLive();LiveShow();
        if(running){Send("live_stop");Stop();}
    }
    // No Live key it can use: Settings at the Live key, with one line that says why.
    void LiveKeyMissing(){
        Restore();Edit();
        if(Prefs.Visibility!=Visibility.Visible || liveKeyBox==null)return;
        liveKeyWhy.Visibility=Visibility.Visible;
        ShowSetting(liveKeyBox);
        liveKeyBox.Focus();
        win.Dispatcher.BeginInvoke(new Action(delegate{ShowSetting(liveKeyBox);}),System.Windows.Threading.DispatcherPriority.Loaded);
    }
    // Would Run show the dialog about what is shared before this Live session?
    bool LiveAsksFirst(){
        int index=Scope.SelectedIndex;
        if(index<0 || index>=identities.Count)return true;
        return !LiveRules.Seen(cfg.SharedSeen,SharedKeyFor(index,true,LivePlanner()));
    }
    // The model service a Live session's request names, its model and its key (App.cs Run).
    int LivePlanner(){
        int v=cfg.Vendor;
        return LiveRules.Planner(v,!NeedsKey(v) || !String.IsNullOrWhiteSpace(cfg.Keys[v]),cfg.LiveProvider);
    }
    string RunModel(int v){return v==cfg.Vendor || !String.IsNullOrWhiteSpace(cfg.Models[v])?cfg.Models[v]:Models[v];}
    string RunKey(int v){return v==cfg.Vendor || !String.IsNullOrWhiteSpace(cfg.Keys[v])?cfg.Keys[v]:LiveKeyNow;}

    // ---- devices
    // Open the session's devices: on the press, or when the run starts. Opening twice keeps the first.
    void OpenLive(){
        if(!liveOn){
            liveOn=true;liveMuted=false;liveSeq=0;liveUndoCount=0;liveWorkerReady=liveClientUp=liveBargeNext=false;liveEarly.Clear();liveEarlyText.Clear();
            liveUsedLast=null;liveRestTold=false;   // LiveRest.cs
            liveBarge=new BargeIn();
            ILiveSpeaker speaker;
            try{speaker=newLiveSpeaker();}
            catch(Exception e){speaker=new NullSpeaker();Add("Voice","Replies are not spoken: "+e.Message);}
            liveVoice=new LiveVoice(speaker,()=>liveClock.Elapsed.TotalMilliseconds);
            liveEscDown=GetAsyncKeyState(27)<0;liveLastEsc=DateTime.MinValue;
            // A new session: nothing heard or said yet, a flat meter.
            liveHeard="";liveShowReply=false;SaidYou.Text=SaidReply.Text="";liveWord="Listening";livePeak=0;liveStepAt=DateTime.MinValue;
            Array.Clear(liveLevels,0,liveLevels.Length);
            if(!testing){liveEsc.Start();liveMeter.Start();}
        }
        OpenLiveMic();
        if(liveMic!=null && liveMic.Open)LiveStage("listening");
        LiveShow();
    }
    void OpenLiveMic(){
        if(!liveOn || liveMuted || (liveMic!=null && liveMic.Open))return;
        try{
            liveMic=newLiveMicrophone();
            var mic=liveMic;
            liveMic.Start(chunk=>win.Dispatcher.BeginInvoke(new Action(delegate{if(liveMic==mic)LiveAudioOut(chunk);})),
                why=>win.Dispatcher.BeginInvoke(new Action(delegate{if(liveMic==mic)LiveMicFailed(why);})));
        }catch(Exception e){LiveMicFailed(e.Message);}
    }
    void LiveMicFailed(string why){
        SetLiveMuted(true);
        // The two causes a first session meets most, said with their fix (features/FirstKey.cs).
        Add("Voice",FirstKeyRules.MicProblem(testing || SetupNative.waveInGetNumDevs()>0,testing || MicrophoneAllowed(),why));
        LiveShow();
    }
    void CloseLiveMic(){
        var mic=liveMic;liveMic=null;
        if(mic!=null)try{mic.Dispose();}catch(Exception){}
    }
    // When a Live session ends or its start is given up, for any reason: the
    // microphone and the speaker close and what was kept goes.
    void CloseLive(){
        liveOn=liveMuted=liveWorkerReady=liveClientUp=liveConnected=liveShowReply=false;
        liveUndoCount=0;liveRestTold=false;
        liveSharedView="";
        liveEsc.Stop();liveMeter.Stop();livePeak=0;
        liveEarly.Clear();liveEarlyText.Clear();
        CloseLiveMic();
        var v=liveVoice;liveVoice=null;
        if(v!=null)try{v.Dispose();}catch(Exception){}
        ClearState("live");
    }
    void UndoLiveStep(){
        if(!liveOn || liveUndoCount<=0 || (!Busy && !testing))return;
        sendLiveUndo();
    }
    void LiveUndoEvent(Dictionary<string,object> data,string text){
        object rem;
        if(data!=null && data.TryGetValue("remaining",out rem)){
            try{liveUndoCount=Math.Max(0,Convert.ToInt32(rem));}catch(Exception){}
        }
        if(data!=null && data.ContainsKey("ok") && !String.IsNullOrWhiteSpace(text)){
            Add(Flag(data,"ok")?"Undo":"Not done",text.Trim());
        }
        UpdateFloat();
    }
    void ToggleLiveMute(){
        if(liveOn)SetLiveMuted(!liveMuted);
    }
    void SetLiveMuted(bool muted){
        liveMuted=muted;
        if(muted){
            liveEarly.Clear();
            liveBarge=new BargeIn();liveBargeNext=false;livePeak=0;
            Array.Clear(liveLevels,0,liveLevels.Length);
            CloseLiveMic();
        }
        if(liveWorkerReady && !SyncLiveMute())return;
        if(!muted)OpenLiveMic();
        LiveShow();
    }
    bool SyncLiveMute(){
        if(!Busy || Send("live_mute",new Dictionary<string,object>{{"muted",liveMuted}}))return true;
        EndLiveVoice();
        Add("Issue","Live ended because the microphone change could not reach the worker.");
        return false;
    }
    // Esc twice (within a second) while the start is under way ends it.
    void LiveEscTick(){
        if(!liveOn || liveClientUp){liveEsc.Stop();return;}
        bool down=GetAsyncKeyState(27)<0;
        if(down && !liveEscDown){
            if((DateTime.UtcNow-liveLastEsc).TotalMilliseconds<=1000){liveEscDown=down;EndLiveVoice();return;}
            liveLastEsc=DateTime.UtcNow;
        }
        liveEscDown=down;
    }
    // One microphone chunk to the worker, unless muted or held back while the
    // reply plays on speakers (BargeIn). Before the worker takes audio it is
    // kept here, in order. True when something went out (or was kept to go).
    bool LiveAudioOut(byte[] pcm){
        if(!liveOn || liveVoice==null || liveMuted)return false;
        livePeak=Math.Max(livePeak,BargeIn.Rms(pcm));   // the level meter (LiveMeterTick)
        List<byte[]> send;
        if(cfg.LiveHeadphones)send=new List<byte[]>{pcm};
        else{
            send=liveBarge.Hear(pcm,liveVoice.Playing,liveVoice.Clock.Began);
            if(liveBarge.Fired){liveVoice.Cut();liveBargeNext=true;}
        }
        foreach(var c in send){
            if(!liveWorkerReady)liveEarly.Add(c);
            else LiveAudioLine(c);
        }
        return send.Count>0;
    }
    bool LiveAudioLine(byte[] pcm){
        var fields=new Dictionary<string,object>{{"pcm",Convert.ToBase64String(pcm)},{"seq",++liveSeq}};
        if(liveBargeNext){fields["barge"]=true;liveBargeNext=false;}   // counted in the Live usage line
        return sendLiveAudio(fields);
    }
    // `live_timing`: one stage of the start. At worker_ready the worker reads
    // audio lines, so what was kept goes first, oldest first.
    void LiveTiming(Dictionary<string,object> data){
        object stage;
        if(!data.TryGetValue("stage",out stage) || !(stage is string))return;
        if(!liveOn)return;
        if((string)stage=="client_connected"){liveClientUp=true;liveEsc.Stop();}
        if((string)stage=="live_on" || (string)stage=="first_audio")liveConnected=true;
        bool start=(string)stage=="worker_ready" && !liveWorkerReady;
        if(start)liveWorkerReady=true;
        LiveShow();
        LiveStage((string)stage);
        if(!start)return;
        if(liveEarlyText.Count>0){
            var queued=liveEarlyText.ToArray();liveEarlyText.Clear();
            foreach(var t in queued)sendLiveText(new Dictionary<string,object>{{"text",t}});
        }
        if(liveMuted){liveEarly.Clear();SyncLiveMute();return;}
        foreach(var line in liveEarly.Drain(LivePcm.MaxChunkBytes))LiveAudioLine(line);
    }
    void LiveStage(string stage){
        if(!liveStart.IsRunning || liveStages.ContainsKey(stage))return;
        liveStages[stage]=liveStart.Elapsed.TotalMilliseconds;
        string summary=LiveRules.StartSummary(liveStages);
        if(summary==null)return;
        string tip="Start or stop live voice. "+summary;
        if(liveHome!=null)liveHome.ToolTip=tip;
        if(liveBar!=null)liveBar.ToolTip=tip;
    }
    void LiveVoiceIn(Dictionary<string,object> data){
        object pcm;
        if(liveVoice==null || !data.TryGetValue("pcm",out pcm) || !(pcm is string))return;
        byte[] bytes;
        try{bytes=Convert.FromBase64String((string)pcm);}catch(FormatException){return;}
        liveVoice.Play(bytes);
    }
    void LiveText(Dictionary<string,object> data){
        object role,text;
        if(!data.TryGetValue("text",out text) || !(text is string) || ((string)text).Trim()=="")return;
        data.TryGetValue("role",out role);
        string words=((string)text).Trim();
        bool user=(role as string)=="user";
        // During Live the home screen shows the last thing heard and the last reply
        // (You, Jump Master); the activity rows are the steps.
        if(liveOn){
            if(user)SetHeard(words);else{SaidReply.Text=words;liveShowReply=true;}
            if(!user || !Flag(data,"final"))response=words;
            if(!user && Flag(data,"final"))answer=words;
            ShowHome();UpdateFloat();
            return;
        }
        if(Flag(data,"final"))Add(user?"You":"Jump Master",words);
        else{response=words;UpdateFloat();}
    }
    void SetHeard(string words){liveHeard=words;liveShowReply=false;SaidYou.Text=Quoted(words);}
    // Match Python's len(text) in the Live worker. A UTF-16 surrogate pair
    // represents one code point, including emoji outside the basic plane.
    static bool LiveRequestTooLong(string text){
        int count=0;
        for(int i=0;i<text.Length;i++){
            if(++count>2000)return true;
            if(Char.IsSurrogatePair(text,i))i++;
        }
        return false;
    }
    // Text typed in the companion while Live is on: a typed request to the Live
    // model (worker op `live_text`). Queued until worker_ready if Live is still
    // starting, just like EarlyAudio queues voice. True: it was taken (or why not).
    bool LiveTyped(string text){
        text=(text??"").Trim();
        if(!liveOn || text.Length==0)return false;
        if(HoldPrivateReply(text))return true;
        // Never turn a qualified instruction into a shorter, different command.
        bool tooLong=LiveRequestTooLong(text);
        if(tooLong || text.IndexOf('\0')>=0){
            workTyping=true;
            Add("Issue",tooLong?"Nothing sent. Shorten your request to 2,000 characters or fewer.":"Nothing sent. Remove the null character from your request.");
            return true;
        }
        if(!liveWorkerReady){
            if(liveEarlyText.Count<20)liveEarlyText.Add(text);
        }else if(!Busy || !sendLiveText(new Dictionary<string,object>{{"text",text}})){
            workTyping=true;
            Add("Issue","Live is still starting. Send it again in a moment.");return true;
        }
        lastError="";
        Prompt.Clear();
        SetHeard(text);ShowHome();
        workTyping=false;UpdateFloat();
        // Back to the app Live works in.
        if(barAside){QuietBar(true);GiveFocusBack();}
        return true;
    }

    // ---- what the person sees
    string liveSharedView="";
    string LiveWordNow(){
        return LiveRules.LiveWord(liveMic!=null && liveMic.Open,liveMuted,liveVoice!=null && liveVoice.Playing,
            DateTime.UtcNow-liveStepAt<Theme.WorkingFor);
    }
    void LiveShow(){
        if(liveOn){
            liveWord=LiveWordNow();
            if(liveSharedView.Length>0)Status.Text=LiveShareLabel();
            LiveMeterDraw(LiveMeter);LiveMeterDraw(workMeter);
        }
        ShowHome();
        if(liveOn)SetState("live",LiveRules.MicState(liveMic!=null && liveMic.Open,liveMuted),StateBusy+50);
        else ClearState("live");
        LiveBarShow();
    }
    // The status line during Live: what is shared, in words ("Sharing your voice and screen").
    string LiveSharing(int index,string app){
        liveSharedView=!ScreenAt(index)?app:index<=0?"screen":ShareWords(index,3);
        return LiveShareLabel();
    }
    string LiveViewLabel(){
        return liveSharedView=="screen"?"Screen still shared":"Still sharing "+liveSharedView;
    }
    string LiveShareLabel(){
        return liveMuted?"Mic off. "+LiveViewLabel():"Sharing your voice and "+liveSharedView;
    }

    // ---- the level meter and the state word
    // `count` signal-coloured bars, `height` tall at the most (Main.xaml LiveMeter, the companion bar).
    void LiveMeterBars(Panel host,int count,double height){
        host.Children.Clear();
        for(int i=0;i<count;i++){
            var bar=new Rectangle{Width=Theme.MeterBar,Height=Theme.MeterMin,RadiusX=Theme.MeterBar/2,RadiusY=Theme.MeterBar/2,
                VerticalAlignment=VerticalAlignment.Center,Tag=height};
            if(i<count-1)bar.Margin=Theme.MeterBarGap;
            Ui.Paint(bar,Shape.FillProperty,Token.Signal);
            host.Children.Add(bar);
        }
    }
    // Bars from the newest levels, oldest on the left; a meter with fewer bars shows the newest.
    void LiveMeterDraw(Panel host){
        if(host==null)return;
        int n=host.Children.Count;
        for(int i=0;i<n;i++){
            var bar=host.Children[i] as Rectangle;
            if(bar==null)continue;
            double level=liveLevels[liveLevels.Length-n+i];
            bar.Height=LiveRules.BarHeight(level,Theme.MeterMin,(double)bar.Tag);
        }
    }
    // About 15 times a second while Live is on: the loudest chunk since the last tick becomes
    // the newest bar, and the state word follows the microphone, the reply and the steps.
    void LiveMeterTick(){
        if(!liveOn){liveMeter.Stop();return;}
        LiveRules.Push(liveLevels,liveMuted?0:LiveRules.MeterFraction(livePeak));
        livePeak=0;
        LiveMeterDraw(LiveMeter);LiveMeterDraw(workMeter);
        string word=LiveWordNow();
        if(word==liveWord)return;
        liveWord=word;
        ShowHome();UpdateFloat();
    }

    void LiveBarShow(){
        if(liveBar==null)return;
        liveBar.Content=liveOn?"Stop":"Live";
        // The idle bar's one voice button: Live with a Live key, else the microphone (UpdateFloat).
        liveBar.Visibility=Show(liveOn || (LiveReady && !Busy && !paused && speech==null));
        liveMuteBar.Visibility=Show(liveOn);
        liveMuteBar.Content=liveMuted?"Unmute":"Mute";
        NameMicButton(liveMuteBar);
    }
    void NameMicButton(Button button){
        string action=liveMuted?"Unmute microphone":"Mute microphone";
        System.Windows.Automation.AutomationProperties.SetName(button,action);
        button.ToolTip=action;
    }

    // ---- out of the way of the app being driven
    bool barAside;   // Live or Drive acts: the companion is the pill (Companion.cs ShowWorkBar)
    bool barQuiet;   // ...and a click on its buttons does not activate it (WS_EX_NOACTIVATE)
    [DllImport("user32.dll")] static extern IntPtr GetWindow(IntPtr h,uint cmd);
    [DllImport("user32.dll")] static extern IntPtr GetTopWindow(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern int GetWindowTextLength(IntPtr h);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h,out uint pid);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);

    // Live starts: the companion shows with the Live state (from the tray too),
    // the main window goes, and nothing here keeps focus.
    void LiveCompact(){
        if(testing)return;
        if(bubble==null)CreateCompanion();
        bool ours=OursInFront();
        SetBarAside(true);
        if(!bubble.IsVisible){
            // In place before it shows, then it fades in (at once with Windows animations off).
            PositionBar();bubble.Opacity=SystemParameters.ClientAreaAnimation?0:1;
            bubble.ShowActivated=false;bubble.Show();QuietBar(true);PositionBar();
        }
        SetWindowDisplayAffinity(new WindowInteropHelper(bubble).Handle,0x11);
        if(win.IsVisible)win.Hide();
        UpdateFloat();
        if(ours)GiveFocusBack();
    }
    void SetBarAside(bool on){
        bool lingered=pillDone;
        pillLinger.Stop();pillDone=false;
        if(barAside==on){if(lingered)UpdateFloat();return;}
        barAside=on;workTyping=false;pillTop=false;
        QuietBar(on);
        UpdateFloat();   // the working bar (Companion.cs ShowWorkBar)
        if(bubble!=null && bubble.IsVisible)PositionBar();
    }
    void QuietBar(bool on){
        barQuiet=on;
        if(bubble==null || testing)return;
        var h=new WindowInteropHelper(bubble).Handle;
        if(h==IntPtr.Zero)return;
        int style=GetWindowLong(h,-20);
        SetWindowLong(h,-20,on?style|0x08000000:style&~0x08000000);
    }
    bool OursInFront(){
        uint pid;
        var front=Overlay.GetForegroundWindow();
        if(front==IntPtr.Zero)return false;
        GetWindowThreadProcessId(front,out pid);
        return pid==(uint)Process.GetCurrentProcess().Id;
    }
    // When this app has focus: give it to the top window a person works in
    // (visible, not minimized, titled, not a tool window, not this app's).
    void GiveFocusBack(){
        if(testing || !OursInFront())return;
        var h=WorkWindow(0);
        if(h!=IntPtr.Zero)SetForegroundWindow(h);
    }
    // The top one of those windows, of the process `only` or, with 0, of any.
    static IntPtr WorkWindow(uint only){
        uint self=(uint)Process.GetCurrentProcess().Id;
        for(IntPtr h=GetTopWindow(IntPtr.Zero);h!=IntPtr.Zero;h=GetWindow(h,2)){
            uint pid;
            GetWindowThreadProcessId(h,out pid);
            if(pid==self || (only!=0 && pid!=only) || !IsWindowVisible(h) || IsIconic(h) || GetWindow(h,4)!=IntPtr.Zero || GetWindowTextLength(h)==0)continue;
            int ex=GetWindowLong(h,-20);
            if((ex&0x80)!=0 || (ex&0x08000000)!=0)continue;   // tool windows and windows that never take focus
            return h;
        }
        return IntPtr.Zero;
    }
    // A Background task posts its keys to its app. Word says where its cursor is only while it is in front;
    // otherwise typed text is lost or asked about each time. So a task in Word lends it the keyboard. Only Word:
    // in a chat or a mail page a key that was meant for this app could send something.
    string lentTo;   // the Word this task lends the keyboard to, or null
    bool lent;       // it has it now: only what was lent is taken back
    static bool NeedsKeyboard(RunPlan plan){return plan.Mode==2 && String.Equals(plan.App,"winword",StringComparison.OrdinalIgnoreCase);}
    // Only from this app: the person may have gone on in another one. Not while they answer, decide or write here,
    // and not before the keys are up: the Enter that started the task belongs to this app.
    async Task LendKeyboard(string identity){
        lentTo=identity;
        for(int i=0;i<40 && AnyKeyDown();i++)await Task.Delay(50);
        if(lentTo!=identity || AnyKeyDown() || questionId!=null || actionReview!=null || (draft!=null && draft.Text!="") ||
            !OursInFront() || !InstanceAlive(identity))return;
        var h=WorkWindow(UInt32.Parse(identity.Split('-')[0]));
        if(h==IntPtr.Zero || !IsWindowEnabled(h))return;   // a dialog of the app is open: it has the keyboard there
        SetForegroundWindow(h);
        lent=true;
        for(int i=0;i<20 && !InFront(identity);i++)await Task.Delay(50);
        // The home screen, when it is open, stays above that app: Stop, the steps and a question are on it.
        // On and off again: above the others without the focus.
        if(lentTo==identity && win.IsVisible && InFront(identity)){win.Topmost=true;win.Topmost=false;}
    }
    // For a question and at the end: what the person types next is for this app. Windows refuses when they
    // work in the other app themselves. True when the keyboard is here.
    bool TakeKeyboardBack(){
        if(lent && InFront(lentTo) && (Floating || win.IsVisible))(Floating?bubble:win).Activate();
        lent=false;
        return OursInFront();
    }
    static bool AnyKeyDown(){
        for(int key=8;key<255;key++)if(GetAsyncKeyState(key)<0)return true;
        return false;
    }
    static bool InFront(string identity){
        return InstanceAlive(identity) && identity.StartsWith(Overlay.ProcessOf(Overlay.GetForegroundWindow())+"-",StringComparison.Ordinal);
    }

    // ---- the review window does not take focus from the app being driven, nor from the
    // Word a Background task lent the keyboard to: the step was judged by the field that has the focus there
    bool ReviewTakesFocus{get{return mode!=3 && !liveOn && !(lentTo!=null && InFront(lentTo));}}

    // ---- Drive: where the next click goes (`cursor {x, y, state}`, physical pixels)
    Window cursorMark;
    void CursorMark(Dictionary<string,object> data){
        object x,y,state;
        if(Demo || !cfg.Marks || !data.TryGetValue("x",out x) || !data.TryGetValue("y",out y))return;
        data.TryGetValue("state",out state);
        double px,py;
        try{px=Convert.ToDouble(x);py=Convert.ToDouble(y);}catch(Exception){return;}
        if((state as string)=="done" || (state as string)=="idle"){HideCursorMark();return;}
        var at=LiveRules.MarkerAt(MonitorsNow(),px,py,Theme.MarkRing);
        if(at==null){HideCursorMark();return;}
        if(cursorMark==null){
            var ring=new Ellipse{Width=Theme.MarkRing,Height=Theme.MarkRing,StrokeThickness=Theme.MarkStroke,IsHitTestVisible=false,VerticalAlignment=VerticalAlignment.Top};
            Ui.Paint(ring,Shape.StrokeProperty,Token.Signal);
            // The label beside the ring: what the step does, in two or three words ("Clicking in Notepad").
            cursorLabel=Ui.Text("",Theme.Pill,Token.Ground);cursorLabel.MaxWidth=Theme.MarkLabelMax;
            cursorPill=new Border{Child=cursorLabel,CornerRadius=Theme.RadiusControl,Padding=Theme.PillPad,Margin=Theme.PillAt,VerticalAlignment=VerticalAlignment.Top};
            Ui.Paint(cursorPill,Border.BackgroundProperty,Token.Ink);
            var content=new StackPanel{Orientation=Orientation.Horizontal,IsHitTestVisible=false};
            content.Children.Add(ring);content.Children.Add(cursorPill);
            var w=cursorMark=new Window{WindowStyle=WindowStyle.None,AllowsTransparency=true,Background=Brushes.Transparent,
                SizeToContent=SizeToContent.WidthAndHeight,ShowInTaskbar=false,Topmost=true,ShowActivated=false,
                ResizeMode=ResizeMode.NoResize,Content=content,Title="Pointer"};
            w.SetResourceReference(Window.FontFamilyProperty,"FontSans");
            // Click-through, never activated, and left out of screen captures.
            w.SourceInitialized+=delegate{
                var hw=new WindowInteropHelper(w).Handle;SetWindowLong(hw,-20,GetWindowLong(hw,-20)|0x08000020);
                SetWindowDisplayAffinity(hw,0x11);
            };
        }
        cursorMark.Left=at.X;cursorMark.Top=at.Y;
        CursorLabel(LiveRules.PointerLabel(state as string,AppAt((int)px,(int)py)));
        if(!cursorMark.IsVisible)cursorMark.Show();
    }
    TextBlock cursorLabel;
    Border cursorPill;
    void CursorLabel(string text){
        if(cursorMark==null)return;
        cursorLabel.Text=text??"";
        cursorPill.Visibility=Show(!String.IsNullOrEmpty(text));
    }
    // Typing and keys move no pointer: the label where it is says so, with the app in front.
    void CursorLabelForStep(string line){
        if(cursorMark==null || String.IsNullOrWhiteSpace(line))return;
        string verb=line.Trim().Split(' ')[0];
        if(verb!="type" && verb!="el_type" && verb!="press" && verb!="hold")return;
        CursorLabel(LiveRules.PointerLabel(verb,AppName(Overlay.GetForegroundWindow())));
    }
    // The pill's second line in Drive: the step in plain words ("Typing"), never its coordinates
    // or what is typed. A step that is not input keeps the line as it was.
    void PillStep(string line){
        if(String.IsNullOrWhiteSpace(line))return;
        string words=LiveRules.PointerLabel(line.Trim().Split(' ')[0],"");
        if(words==null || words==pillStep)return;
        pillStep=words;
        if(barAside)ShowWorkBar();
    }
    // The app under a point (physical pixels), by its product name ("Notepad"), or "" for
    // this app, the desktop or one it cannot read. Names are kept per process.
    readonly Dictionary<int,string> appNames=new Dictionary<int,string>();
    string AppAt(int x,int y){
        if(testing)return "";
        try{return AppName(Overlay.RootAt(x,y));}catch(Exception){return "";}
    }
    string AppName(IntPtr window){
        if(window==IntPtr.Zero)return "";
        int pid=Overlay.ProcessOf(window);
        if(pid==0)return "";
        string name;
        if(appNames.TryGetValue(pid,out name))return name;
        name="";
        try{
            using(var p=Process.GetProcessById(pid)){
                if(pid!=Process.GetCurrentProcess().Id && p.ProcessName!="explorer"){
                    try{name=(p.MainModule.FileVersionInfo.FileDescription??"").Trim();}catch(Exception){name="";}
                    if(name.Length==0)name=DisplayLayout.Title(p.MainWindowTitle);   // never the process name
                }
            }
        }catch(Exception){name="";}
        if(appNames.Count>200)appNames.Clear();
        appNames[pid]=name;
        return name;
    }
    void HideCursorMark(){
        var w=cursorMark;cursorMark=null;
        if(w!=null)w.Close();
    }

    // ---- the stuck-key guard
    [StructLayout(LayoutKind.Explicit,Size=40)]
    struct Input {
        [FieldOffset(0)] public int Type;
        [FieldOffset(8)] public MouseInput Mouse;
        [FieldOffset(8)] public KeyInput Key;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct MouseInput {public int X, Y, Data, Flags, Time; public IntPtr Extra;}
    [StructLayout(LayoutKind.Sequential)]
    struct KeyInput {public ushort Vk, Scan; public int Flags, Time; public IntPtr Extra;}
    [DllImport("user32.dll",SetLastError=true)] static extern uint SendInput(uint count,Input[] inputs,int size);
    [DllImport("user32.dll")] static extern int GetSystemMetrics(int index);
    // The native client's tag on its own input (clients/core safety.rs EVENT_TAG): a client still
    // running elsewhere does not take these key-ups for the person's own input.
    static readonly IntPtr InjectedTag=new IntPtr(0x05C7D1FE);

    // When a Drive or Live worker ends, for any reason: send the up for every modifier and
    // mouse button Windows still reports down. A killed client cannot release what it held.
    List<int> ReleaseStuckKeys(){
        var keys=StuckKeys.ToRelease(vk=>GetAsyncKeyState(vk)<0,GetSystemMetrics(23)!=0);
        if(keys.Count==0 || testing)return keys;
        var inputs=new List<Input>();
        foreach(int vk in keys){
            if(StuckKeys.IsButton(vk)){
                int data;int flag=StuckKeys.UpFlag(vk,out data);
                inputs.Add(new Input{Type=0,Mouse=new MouseInput{Data=data,Flags=flag,Extra=InjectedTag}});
            }else{
                inputs.Add(new Input{Type=1,Key=new KeyInput{Vk=(ushort)vk,Flags=2|(StuckKeys.Extended(vk)?1:0),Extra=InjectedTag}});
            }
        }
        SendInput((uint)inputs.Count,inputs.ToArray(),Marshal.SizeOf(typeof(Input)));
        return keys;
    }

    // ---- self-test (JumpMaster.exe --check): no microphone, speaker or worker needed
    void UpdateTurnChoice(){
        if(liveProviderBox==null || liveSemanticBox==null)return;   // the two sections are built one after the other
        bool supported=liveProviderBox.SelectedIndex==2;
        liveSemanticBox.Visibility=Show(supported);
        liveSilenceBox.IsEnabled=!supported || liveSemanticBox.IsChecked!=true;
    }

    async Task Check_Live(){
        var failures=new List<string>();
        Action<bool,string> expect=(ok,what)=>{if(!ok)failures.Add(what);};
        LiveRuleChecks.Run(expect);
        int priorProvider=liveProviderBox.SelectedIndex;
        string priorKey=liveKeyBox.Password;
        var priorHint=liveKeyWhy.Visibility;
        try{
            liveProviderBox.SelectedIndex=0;liveKeyBox.Password="sample-one";
            liveProviderBox.SelectedIndex=1;
            expect(liveKeyBox.Password=="sample-one","both Gemini modes keep the same key");
            liveProviderBox.SelectedIndex=2;
            expect(liveKeyBox.Password=="","switching to OpenAI clears the previous key");
            liveKeyBox.Password="sample-two";liveProviderBox.SelectedIndex=0;
            expect(liveKeyBox.Password=="","switching to Gemini clears the previous key");
        }finally{
            liveProviderBox.SelectedIndex=priorProvider;liveKeyBox.Password=priorKey;liveKeyWhy.Visibility=priorHint;
        }
        int vendor=cfg.Vendor, priorService=cfg.LiveProvider;
        bool priorPictures=cfg.LiveVisualChanges;
        identities.Add("123-456");
        try{
            cfg.Vendor=7;
            // Live with Local commands selected plans with a voice service, so the
            // offline Local commands consent never covers the microphone.
            int slot=identities.Count-1,planner=LivePlanner();
            expect(planner!=7 && planner!=0,"Live with Local commands names a voice service");
            expect(SharedKeyFor(slot,true,planner)!=SharedKeyFor(slot,false,7),"Local commands consent must not open the microphone");
            cfg.LiveProvider=0;cfg.LiveVisualChanges=false;
            string plain=SharedKeyFor(slot,true,planner);
            cfg.LiveVisualChanges=true;
            expect(SharedKeyFor(slot,true,planner)!=plain,"following visual changes asks again before sharing");
        }finally{
            cfg.Vendor=vendor;cfg.LiveProvider=priorService;cfg.LiveVisualChanges=priorPictures;
            identities.RemoveAt(identities.Count-1);
        }
        if(Marshal.SizeOf(typeof(Input))!=40)failures.Add("SendInput's INPUT is "+Marshal.SizeOf(typeof(Input))+" bytes, want 40 on x64");

        // The request a Live session sends, through the same hooks as a task.
        int savedProvider=cfg.LiveProvider;bool savedSpeak=cfg.LiveSpeak;string savedKey=cfg.LiveKey,savedGemini=cfg.Keys[3];
        var savedMic=newLiveMicrophone;var savedSpeaker=newLiveSpeaker;bool savedHeadphones=cfg.LiveHeadphones;
        var savedSend=sendLiveAudio;
        var sink=new NullSpeaker();
        try{
            cfg.LiveProvider=0;cfg.LiveSpeak=true;cfg.LiveKey="";cfg.Keys[3]="gem-check";
            var request=new Dictionary<string,object>{{"task",""},{"mode","drive"}};
            foreach(var fill in requestHooks)fill(new RunPlan{Task="",Scope="Whole desktop",App="",Identity="",Mode=3,Vendor=3,Live=true},request);
            var live=request.ContainsKey("live")?request["live"] as Dictionary<string,object>:null;
            expect(live!=null && (string)live["provider"]=="gemini-live" && (bool)live["speak"],"a live run sends live");
            expect(request.ContainsKey("live_key") && (string)request["live_key"]=="gem-check","a live run reuses the saved Gemini key");
            expect(request.ContainsKey("whole") && (bool)request["whole"],"Live on the whole desktop sends whole");
            var typed=new Dictionary<string,object>();
            foreach(var fill in requestHooks)fill(new RunPlan{Task="scroll down",Scope="notepad   \u00B7   1",App="notepad",Identity="1-1",Mode=3,Vendor=3},typed);
            expect(!typed.ContainsKey("live") && !typed.ContainsKey("live_key") && !typed.ContainsKey("whole"),"a typed task in one app sends no live and no whole");

            // What is said before the worker takes audio: kept, then sent first, in order.
            var heard=LivePcm.FromWav(LiveRuleChecks.Tone(16000,1,400));
            var sent=new List<Dictionary<string,object>>();
            sendLiveAudio=fields=>{sent.Add(fields);return true;};
            newLiveMicrophone=delegate{return new WavMicrophone(heard,false);};
            newLiveSpeaker=delegate{return sink;};
            liveStages.Clear();liveStart.Restart();
            OpenLive();
            expect(liveOn && liveMic!=null && liveMic.Open && liveVoice!=null,"Live opened its devices");
            expect(states.ContainsKey("live") && states["live"].Item1=="Listening","the companion says it is listening as soon as the microphone is open");
            await Settle();   // the WAV source gave all its chunks at once; they reach LiveAudioOut on the dispatcher
            expect(sent.Count==0 && liveEarly.Bytes==heard.Length,"before the worker takes audio it is kept: "+liveEarly.Bytes+" of "+heard.Length);
            OpenLive();
            expect(liveEarly.Bytes==heard.Length,"opening again keeps the session and what it heard");
            Dispatch(new Dictionary<string,object>{{"kind","live_timing"},{"stage","worker_ready"},{"ms",1.5}});
            var joined=new System.IO.MemoryStream();long lastSeq=0;bool ordered=true;
            foreach(var line in sent){
                var b=Convert.FromBase64String((string)line["pcm"]);joined.Write(b,0,b.Length);
                long seq=Convert.ToInt64(line["seq"]);ordered&=seq==lastSeq+1;lastSeq=seq;
            }
            expect(joined.ToArray().SequenceEqual(heard) && ordered,"at worker_ready what was heard goes first, in order: "+sent.Count+" lines");
            expect(sent.All(l=>Convert.FromBase64String((string)l["pcm"]).Length<=LivePcm.MaxChunkBytes),"every line fits the worker's limit");
            int before=sent.Count;
            expect(LiveAudioOut(new byte[LivePcm.ChunkBytes]) && sent.Count==before+1 && liveEarly.Bytes==0,"after worker_ready audio goes straight to the worker");
            expect(liveStages.ContainsKey("listening") && liveStages.ContainsKey("worker_ready") && liveHome.ToolTip is string && ((string)liveHome.ToolTip).Contains("worker ready"),"the start's stages are on the Live control");
            sendLiveAudio=savedSend;
            for(int i=0;i<10;i++)Dispatch(new Dictionary<string,object>{{"kind","voice"},{"pcm",Convert.ToBase64String(new byte[LivePcm.ChunkBytes])},{"seq",i}});
            expect(sink.Chunks==10 && liveVoice.Playing,"voice lines play");
            cfg.LiveHeadphones=false;
            expect(!LiveAudioOut(new byte[LivePcm.ChunkBytes]),"with speakers the microphone is held back while the reply plays");
            Dispatch(new Dictionary<string,object>{{"kind","live_activity"},{"who","user"},{"active",true},{"interrupted",true}});
            expect(sink.Drops==1 && liveVoice.Clock.Queued==0 && liveVoice.Clock.Dropped==10,"an interrupt drops the queued voice");
            Dispatch(new Dictionary<string,object>{{"kind","voice"},{"pcm","not base64"},{"seq",11}});
            expect(sink.Chunks==10,"a bad voice line is skipped");
            ToggleLiveMute();
            expect(liveMuted && liveMic==null && states["live"].Item1=="Muted","Mute closes the microphone");
            ToggleLiveMute();
            expect(!liveMuted && liveMic!=null && liveMic.Open,"Unmute opens it again");
            response="";
            Dispatch(new Dictionary<string,object>{{"kind","live_text"},{"role","user"},{"text","What is the zoom level?"},{"final",true}});
            expect(!liveShowReply && liveHeard=="What is the zoom level?","user speech shows in liveHeard");
            Dispatch(new Dictionary<string,object>{{"kind","live_text"},{"role","agent"},{"text","Opening the file menu"},{"final",false}});
            expect(response=="Opening the file menu" && liveShowReply,"what the live model says shows in the companion");
            if(workBar!=null){
                bool savedAside0=barAside;bool savedConn0=liveConnected;bool savedSpeak0=cfg.LiveSpeak;
                try{
                    barAside=true;liveConnected=true;cfg.LiveSpeak=false;ShowWorkBar();
                    expect(workLine.Text=="Opening the file menu","the pill shows the reply unquoted when replies are muted");
                    Dispatch(new Dictionary<string,object>{{"kind","live_text"},{"role","user"},{"text","Thanks"},{"final",true}});
                    ShowWorkBar();
                    expect(!liveShowReply && workLine.Text.Contains("Thanks"),"user speech switches the pill back to the quoted request");
                    // A long request keeps its newest words and loses its start, inside the widest pill.
                    Dispatch(new Dictionary<string,object>{{"kind","live_text"},{"role","user"},{"text","Open the quarterly sales workbook and add a chart of the totals by region"},{"final",true}});
                    ShowWorkBar();
                    expect(workLine.Text.StartsWith("\u201C\u2026") && workLine.Text.EndsWith("by region\u201D") && pillWidth<=Theme.PillMaxWidth,
                        "a long request shows its newest words: "+workLine.Text+" in "+pillWidth);
                    expect(workMute.Visibility==Visibility.Visible && workEnd.Visibility==Visibility.Visible && workResume.Visibility!=Visibility.Visible &&
                        !Ui.Filled(workEnd) && System.Windows.Automation.AutomationProperties.GetName(workMute)=="Mute microphone",
                        "listening, the pill has a named microphone icon and a Stop control, neither filled");
                }finally{barAside=savedAside0;liveConnected=savedConn0;cfg.LiveSpeak=savedSpeak0;ShowWorkBar();}
            }
            // Typed text goes to Live, never down the task-change path; a step not done is one row.
            expect(!LiveTyped("  "),"nothing typed, nothing sent");
            var savedDraft=Prompt.Text;
            var typing=workTyping;
            Prompt.Text=new string('x',2000)+" do not click";
            expect(CorrectTask(Prompt.Text) && Prompt.Text.EndsWith(" do not click") && workTyping &&
                lastError.Contains("2,000"),"long requests stay intact for review");
            Prompt.Text=new string('x',1999)+"\U0001F680";
            expect(CorrectTask(Prompt.Text) && lastError=="Live is still starting. Send it again in a moment.",
                "a final emoji fits the worker limit");
            Prompt.Text+="!";
            expect(CorrectTask(Prompt.Text) && lastError.Contains("2,000") && Prompt.Text.Length==2002 && Prompt.Text.EndsWith("!"),
                "one extra character keeps the entire draft");
            Prompt.Text=savedDraft;
            lastError="";
            expect(CorrectTask("open the inbox") && lastError=="Live is still starting. Send it again in a moment.","typed text while Live starts is not taken as a change of a task: "+lastError);
            workTyping=typing;
            lastError="";
            int rows=Feed.Children.Count;
            Dispatch(new Dictionary<string,object>{{"kind","declined"},{"text","press enter (needs your approval)"}});
            expect(Feed.Children.Count==rows+1,"a step not done shows at once");
            Dispatch(new Dictionary<string,object>{{"kind","paused"}});
            expect(!paused,"the person's own input never pauses Live");
            // Live Undo: hidden until an undoable step runs, sends live_undo without stealing focus.
            int undoSent=0;
            var savedUndo=sendLiveUndo;
            sendLiveUndo=delegate{undoSent++;return true;};
            try{
                expect(liveUndoCount==0,"Live starts with zero undoable steps");
                UndoLiveStep();
                expect(undoSent==0,"Undo does nothing when no undoable step has run");
                Dispatch(new Dictionary<string,object>{{"kind","live_undo"},{"text",""},{"remaining",1}});
                expect(liveUndoCount==1,"live_undo count updates liveUndoCount");
                bool savedAside1=barAside;
                try{
                    barAside=true;ShowWorkBar();
                    expect(workUndo.Visibility==Visibility.Visible && !Ui.Filled(workUndo) &&
                        System.Windows.Automation.AutomationProperties.GetName(workUndo)=="Undo the last step",
                        "the pill has no undo button once Live has done a step it can take back");
                    workUndo.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                    expect(undoSent==1,"the pill's undo button sends live_undo to the worker");
                    int rowsBeforeUndo=Feed.Children.Count;
                    Dispatch(new Dictionary<string,object>{{"kind","live_undo"},{"text","Pressed ctrl+z in the app."},{"ok",true},{"remaining",0}});
                    expect(liveUndoCount==0 && workUndo.Visibility==Visibility.Collapsed && Feed.Children.Count==rowsBeforeUndo+1,
                        "the result of an undo is a row of activity, the count goes to zero and the pill's undo button goes");
                }finally{barAside=savedAside1;ShowWorkBar();}
            }finally{sendLiveUndo=savedUndo;}
            await Task.Delay(100);
            CloseLive();
            expect(!liveOn && liveMic==null && liveVoice==null && !states.ContainsKey("live"),"Live closed its devices");

            // Mute can arrive before the worker is listening. Never replay those bytes.
            sent.Clear();
            var sentTexts=new List<string>();
            var savedSendText=sendLiveText;
            sendLiveAudio=fields=>{sent.Add(fields);return true;};
            sendLiveText=fields=>{sentTexts.Add((string)fields["text"]);return true;};
            newLiveMicrophone=delegate{return new WavMicrophone(new byte[0],false);};
            try{
                OpenLive();
                LiveAudioOut(new byte[LivePcm.ChunkBytes]);
                expect(liveEarly.Bytes>0,"audio queued before mute");
                expect(LiveTyped("open the inbox") && liveEarlyText.Count==1 && liveHeard=="open the inbox","typed request queued while Live starts");
                ToggleLiveMute();
                Dispatch(new Dictionary<string,object>{{"kind","live_timing"},{"stage","worker_ready"}});
                expect(sent.Count==0 && liveEarly.Bytes==0 && liveMuted,"mute discards queued startup audio");
                expect(sentTexts.Count==1 && sentTexts[0]=="open the inbox" && liveEarlyText.Count==0,"queued typed request flushes on worker_ready even when muted");
                ToggleLiveMute();
                expect(LiveAudioOut(new byte[LivePcm.ChunkBytes]) && sent.Count==1,"only fresh audio after unmute");
                CloseLive();
                // Closing before worker_ready drops queued typed requests.
                sentTexts.Clear();
                OpenLive();
                expect(LiveTyped("never send this") && liveEarlyText.Count==1,"typed request queued before close");
                CloseLive();
                expect(liveEarlyText.Count==0 && sentTexts.Count==0,"CloseLive clears queued typed requests");
            }finally{sendLiveText=savedSendText;}

            // Talking over the reply on speakers: it stops at once, what was said goes out, marked once.
            sent.Clear();
            sendLiveAudio=fields=>{sent.Add(fields);return true;};
            var sink2=new NullSpeaker();
            newLiveSpeaker=delegate{return sink2;};
            newLiveMicrophone=delegate{return new WavMicrophone(new byte[0],false);};
            OpenLive();
            Dispatch(new Dictionary<string,object>{{"kind","live_timing"},{"stage","worker_ready"},{"ms",1.0}});
            for(int i=0;i<25;i++)liveVoice.Play(new byte[LivePcm.ChunkBytes]);   // a 1 s reply
            for(int i=0;i<8;i++)LiveAudioOut(LiveRuleChecks.Level(300,40));        // its echo
            for(int i=0;i<4;i++)LiveAudioOut(LiveRuleChecks.Level(3000,40));       // the person
            expect(sink2.Drops==1 && liveBarge.Count==1,"talking over the reply stops it");
            expect(sent.Count==12 && sent.Count(l=>l.ContainsKey("barge"))==1 && sent[0].ContainsKey("barge"),"what was held back goes out, the first line marked: "+sent.Count);
            Dispatch(new Dictionary<string,object>{{"kind","voice"},{"pcm",Convert.ToBase64String(new byte[LivePcm.ChunkBytes])},{"seq",40}});
            expect(sink2.Chunks==25 && liveVoice.Hushed==1,"voice still on its way after a barge-in is not played");
            CloseLive();

            // End while a start is under way: the start ends, what was heard goes, the idle state shows.
            newLiveMicrophone=delegate{return new WavMicrophone(heard,false);};
            OpenLive();
            await Settle();
            livePending=true;
            try{
                expect(liveEarly.Bytes>0,"a start under way keeps what it heard");
                await StartLiveVoice();
                expect(!liveOn && liveMic==null && liveEarly.Bytes==0 && !states.ContainsKey("live") && !Busy,"End while Live starts ends the start and lets what was heard go");
                expect(GoText.Text==(OfflineStart?"Get a free key":LiveReady?"Start Live":"Set up Live") && Go.Tag as string==Ui.RolePrimary,"the idle state shows after a start is ended");
            }finally{livePending=false;}

            // A Live key alone starts Live: the request names a service it can use.
            int savedVendor0=cfg.Vendor;string savedOpenAi=cfg.Keys[1];
            try{
                cfg.Vendor=0;
                expect(LivePlanner()==3 && RunKey(3)=="gem-check" && RunModel(3)==cfg.Models[3],"from the offline demo Live names Gemini and its key");
                cfg.Keys[3]="";cfg.LiveKey="own-live";
                expect(LivePlanner()==3 && RunKey(3)=="own-live","with only a Live key of its own that key serves the request");
                cfg.Vendor=1;cfg.Keys[1]="";
                expect(LivePlanner()==3,"OpenAI with no key: Live still starts");
                cfg.Keys[1]="sk-check";
                expect(LivePlanner()==1 && RunKey(1)=="sk-check","a service with its key keeps planning");
            }finally{cfg.Vendor=savedVendor0;cfg.Keys[1]=savedOpenAi;}
        }finally{
            CloseLive();
            cfg.LiveProvider=savedProvider;cfg.LiveSpeak=savedSpeak;cfg.LiveKey=savedKey;cfg.Keys[3]=savedGemini;cfg.LiveHeadphones=savedHeadphones;
            newLiveMicrophone=savedMic;newLiveSpeaker=savedSpeaker;sendLiveAudio=savedSend;
        }

        // Background with the whole desktop: said before it starts, in plain words.
        expect(runChecks.Any(c=>c(new RunPlan{Task="t",Scope="Whole desktop",App="",Identity="",Mode=2,Vendor=1})=="Background works inside one app. Choose an app, or switch to Drive."),
            "Background on the whole desktop says to choose an app or Drive");

        // A long session keeps the newest rows of activity only.
        var keptRows=Feed.Children.Cast<UIElement>().ToList();
        try{
            for(int i=0;i<FeedRows+20;i++)Add("Action","row "+i);
            expect(Feed.Children.Count==FeedRows,"the activity keeps "+FeedRows+" rows: "+Feed.Children.Count);
        }finally{Feed.Children.Clear();foreach(var r in keptRows)Feed.Children.Add(r);}

        // While Live or Drive acts the pill is centred at the bottom of the work area, never in
        // the bottom-right corner where OK and Save are; at the top when a target is under it.
        if(Scope.SelectedIndex<=0 && dockScreen==null){
            bool savedAside=barAside, savedTop=pillTop;
            try{
                barAside=true;pillTop=false;
                var area=SystemParameters.WorkArea;
                var at=DockAt(Theme.CompanionWidth,80);
                expect(Math.Abs(at.X+Theme.CompanionWidth/2-(area.Left+area.Width/2))<2 && Math.Abs(at.Y-(area.Bottom-80))<2,
                    "the pill goes to the bottom centre: "+at);
                pillTop=true;
                at=DockAt(Theme.CompanionWidth,80);
                expect(Math.Abs(at.X+Theme.CompanionWidth/2-(area.Left+area.Width/2))<2 && Math.Abs(at.Y-area.Top)<2,
                    "with a target under it the pill goes to the top centre: "+at);
            }finally{barAside=savedAside;pillTop=savedTop;}
        }

        // The pointer marker: one click-through window, moved to the point, never activated.
        int savedMode=mode;bool savedMarks=cfg.Marks;int savedVendor=cfg.Vendor;
        try{
            cfg.Vendor=1;cfg.Marks=true;
            var primary=MonitorsNow().FirstOrDefault(m=>m.Primary);
            if(primary!=null){
                int cx=(int)primary.Physical.CenterX, cy=(int)primary.Physical.CenterY;
                CursorMark(new Dictionary<string,object>{{"x",cx},{"y",cy},{"state","move"}});
                await Settle();
                var want=LiveRules.MarkerAt(MonitorsNow(),cx,cy,Theme.MarkRing);
                expect(cursorMark!=null && cursorMark.IsVisible && Math.Abs(cursorMark.Left-want.X)<0.5 && Math.Abs(cursorMark.Top-want.Y)<0.5,"the marker is on the point");
                var first=cursorMark;
                CursorMark(new Dictionary<string,object>{{"x",cx+40},{"y",cy},{"state","click"}});
                expect(cursorMark==first,"the marker moves; it is not a new window");
                if(cursorMark!=null){
                    int style=GetWindowLong(new WindowInteropHelper(cursorMark).Handle,-20);
                    expect((style&0x08000020)==0x08000020,"the marker is click-through and never activated");
                }
                CursorMark(new Dictionary<string,object>{{"x",cx},{"y",cy},{"state","done"}});
                expect(cursorMark==null,"done hides the marker");
            }
            // The review in Drive does not take focus; in the other modes it does.
            SetMode(3);
            expect(!ReviewTakesFocus,"Drive: the review takes focus");
            SetMode(2);
            expect(ReviewTakesFocus,"Background: the review does not take focus");
        }finally{HideCursorMark();cfg.Marks=savedMarks;cfg.Vendor=savedVendor;SetMode(savedMode);}

        // The stuck-key guard reads the keys; the self-test never sends input.
        expect(ReleaseStuckKeys()!=null,"the stuck-key guard could not read the keys");
        if(failures.Count>0)throw new Exception("Live: "+String.Join("; ",failures));
    }
}
