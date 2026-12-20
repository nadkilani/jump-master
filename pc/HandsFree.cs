using System;
using System.Diagnostics;
using System.Linq;
using System.Text.RegularExpressions;
using System.Speech.Recognition;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using Microsoft.Win32;

partial class Desktop {
    SpeechRecognitionEngine stream;
    bool live, muted, disconnected, overlap;
    // The Watch for a button open when the current phrase began (ControlWatch.cs). A spoken
    // stop closes only this one, never a watch opened while the phrase was being spoken.
    Window phraseWatch;
    Playback outputMeter;
    DateTime quietAfter;
    readonly DispatcherTimer audioGuard=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(50)};
    void CheckPlayback(){
        try{
            if((speaker!=null && speaker.State==System.Speech.Synthesis.SynthesizerState.Speaking) ||
               (outputMeter!=null && outputMeter.Active())){
                quietAfter=DateTime.UtcNow.AddMilliseconds(700);
                overlap=true;
            }
        }catch{Disconnect("Playback monitor unavailable. Use push-to-talk.");}
    }
    // The scope a session works in: whatever is selected now (it can change during a session).
    string bound{get{int i=Scope.SelectedIndex;return i>=0 && i<identities.Count?identities[i]:"";}}
    // A session has no time limit; the self-test sets a past end to check the expiry path.
    DateTime expires=DateTime.MaxValue;
    Button connect, mute;
    readonly DispatcherTimer health=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(300)};
    string LiveCaption {
        get{return muted?"Muted":Busy?"Working":"Listening";}
    }
    // The selected scope is still there: the whole desktop or a display always is; an app
    // while its process runs.
    bool ScopeAlive(){
        if(DateTime.UtcNow>=expires)return false;
        if(testing && Demo)return true;
        int i=Scope.SelectedIndex;
        if(i<0 || i>=identities.Count)return false;
        if(ScreenAt(i))return true;
        try{
            using(var p=Process.GetProcessById(Int32.Parse(bound.Split('-')[0]))){
                return p.MainWindowHandle!=IntPtr.Zero && p.Id+"-"+p.StartTime.ToFileTimeUtc()==bound;
            }
        }catch{return false;}
    }
    // The companion bar places both buttons (CreateCompanion).
    void VoiceSetup(){
        connect=Ui.Plain("Hands-free","Start or end a hands-free session",ToggleLive);
        mute=Ui.Plain("Mute","Mute or unmute local recognition",ToggleMute);
        audioGuard.Tick+=delegate{CheckPlayback();};
        health.Tick+=delegate{CheckHealth();};
        if(!testing){
            SystemEvents.SessionSwitch+=OnSession;
            SystemEvents.PowerModeChanged+=OnPower;
        }
    }
    void CheckHealth(){if(live && !ScopeAlive())Disconnect("App unavailable or session expired.");}
    void OnSession(object sender,SessionSwitchEventArgs e){
        if(e.Reason==SessionSwitchReason.SessionLock || e.Reason==SessionSwitchReason.RemoteDisconnect ||
           e.Reason==SessionSwitchReason.ConsoleDisconnect || e.Reason==SessionSwitchReason.SessionLogoff)
            win.Dispatcher.Invoke(new Action(()=>Disconnect("PC locked or disconnected.")));
    }
    void OnPower(object sender,PowerModeChangedEventArgs e){
        if(e.Mode==PowerModes.Suspend)win.Dispatcher.Invoke(new Action(()=>Disconnect("PC suspended.")));
    }
    void LiveControls(){
        connect.Content=live?"End":"Hands-free";
        connect.Visibility=Show(live || (!Busy && !paused && !Demo && speech==null));
        mute.Visibility=Show(live);
        mute.Content=muted?"Unmute":"Mute";
        if(live){
            Caption(LiveCaption);
            // The signal colour while the microphone is open or a task runs: it follows the
            // recognizer itself, so it cannot show listening after Mute or End closed it.
            bool on=Busy || stream!=null;
            Ui.Paint(liveDot,System.Windows.Shapes.Shape.FillProperty,on?Token.Signal:Token.InkFaint);
            Ui.Paint(caption,TextBlock.ForegroundProperty,on?Token.Signal:Token.InkSoft);
            watermark.Text=Ui.Facts("Say “Jump Master” before each request",Current);
            listen.IsEnabled=false;
        }else{
            if(disconnected && !Busy && !recording && !paused)Caption("Disconnected");
        }
    }
    void ToggleLive(){
        if(live){Disconnect("");return;}
        if(Busy || paused || reviewing || speech!=null || Demo)return;
        if(Scope.SelectedIndex<0){Add("Voice","Choose what to share before starting hands-free.");return;}
        if(cfg.Vendor<5 && String.IsNullOrWhiteSpace(cfg.Keys[cfg.Vendor])){Add("Voice","Add the model key in Settings first.");return;}
        string id=identities[Scope.SelectedIndex];
        string details="Windows recognizes speech locally. While you speak, Jump Master can look up control names locally in the selected window. No audio is sent to the provider. Say “Jump Master” first. "+
            "Until you end the session, "+Current+" ("+cfg.Models[cfg.Vendor]+") will receive each accepted request, what you share ("+
            Scope.SelectedItem.ToString().Replace("   ·   "," · ")+" now), recent conversation and any saved instructions. "+
            (cfg.Vendor==7?"Local commands stay on this PC.":"Provider usage charges may apply.")+
            " Requests run in the mode chosen in the companion."+
            (LiveReady?" Saying “Jump Master” starts live voice with "+LiveName+" instead.":"")+
            " Mute stops the microphone. End stops the session.";
        string also;
        try{also=LiveAlsoSent((string)Scope.SelectedItem,id);}catch(Exception e){Add("Voice",e.Message);return;}
        if(also.Length>0)details+="\n\n"+also;
        reviewing=true;
        try{
            if(MessageBox.Show(bubble,details,"Start hands-free?",MessageBoxButton.YesNo,MessageBoxImage.Question,MessageBoxResult.No)!=MessageBoxResult.Yes)return;
        }finally{reviewing=false;}
        expires=DateTime.MaxValue;lastError="";
        live=true;muted=disconnected=false;Silence();
        health.Start();OpenStream();UpdateFloat();
    }
    // Guide and Dry run requests in a session skip the task review, so the review's feature
    // lines (a step checker or pointer server, app notes, a server address) are said here.
    string LiveAlsoSent(string scope,string id){
        int cut=scope.LastIndexOf("   ·   ",StringComparison.Ordinal);
        var plan=new RunPlan{Task="",Scope=scope,App=cut<0 || !id.Contains("-")?"":scope.Substring(0,cut),Identity=id,Mode=mode,Vendor=cfg.Vendor};
        return String.Join("\n\n",approvalHooks.Select(h=>h(plan)).Where(s=>!String.IsNullOrEmpty(s)));
    }
    void ToggleMute(){
        if(!live)return;
        muted=!muted;
        if(muted){CloseStream();Silence();}else OpenStream();
        UpdateFloat();
    }
    void Disconnect(string reason){
        if(!live)return;
        live=muted=false;disconnected=true;health.Stop();CloseStream();Silence();
        if(consentWindow!=null)consentWindow.Close();
        if(Busy || paused)Stop();
        if(reason.Length>0)lastError=reason;
        UpdateFloat();
    }
    void CloseStream(){
        CancelPreview();audioGuard.Stop();
        if(outputMeter!=null){outputMeter.Dispose();outputMeter=null;}
        var old=stream;stream=null;phraseWatch=null;
        if(old==null)return;
        try{old.RecognizeAsyncCancel();}catch{}
        old.Dispose();audioLevel=0;
    }
    static void LoadLiveGrammar(SpeechRecognitionEngine engine){
        // Keep unrestricted dictation alongside the addressed grammar so
        // unrelated conversation can still match without a wake phrase.
        engine.LoadGrammar(new DictationGrammar());
        var addressed=new GrammarBuilder { Culture=engine.RecognizerInfo.Culture };
        addressed.Append("Jump Master");
        addressed.AppendDictation();
        engine.LoadGrammar(new Grammar(addressed));
    }
    void OpenStream(){
        if(!live || muted || stream!=null)return;
        if(!ScopeAlive()){Disconnect("Select the app again.");return;}
        try{
            if(!testing){outputMeter=new Playback();audioGuard.Start();}
            var info=SpeechRecognitionEngine.InstalledRecognizers().FirstOrDefault(r=>r.Culture.TwoLetterISOLanguageName=="en");
            if(info==null)throw new Exception("Install Windows English speech recognition.");
            var engine=stream=new SpeechRecognitionEngine(info);
            LoadLiveGrammar(engine);
            if(testing){
                if(testStream==null)throw new Exception("Missing synthetic audio.");
                engine.SetInputToAudioStream(testStream,testStream.Format);
            }else engine.SetInputToDefaultAudioDevice();
            engine.AudioLevelUpdated+=(s,e)=>{if(s==stream)audioLevel=e.AudioLevel;};
            engine.SpeechDetected+=(s,e)=>win.Dispatcher.BeginInvoke(new Action(delegate{
                if(stream==s){StartPhrase();phraseWatch=watchWindow;overlap=DateTime.UtcNow<quietAfter;CheckPlayback();}
            }));
            engine.SpeechHypothesized+=(s,e)=>win.Dispatcher.BeginInvoke(new Action(async delegate{
                if(stream==s)await HearPartial(e.Result.Text,e.Result.Confidence);
            }));
            engine.SpeechRecognitionRejected+=(s,e)=>win.Dispatcher.BeginInvoke(new Action(delegate{
                if(stream==s)CancelPreview();
            }));
            engine.SpeechRecognized+=(s,e)=>win.Dispatcher.BeginInvoke(new Action(async delegate{
                if(stream==s && live && !muted)await Hear(e.Result.Text,e.Result.Confidence);
            }));
            engine.RecognizeCompleted+=(s,e)=>win.Dispatcher.BeginInvoke(new Action(delegate{
                if(stream==s)Disconnect(e.Error==null?"Speech input ended.":"Speech input failed.");
            }));
            engine.RecognizeAsync(RecognizeMode.Multiple);
        }catch(Exception e){Disconnect(e.Message);}
    }
    async Task CheckLive(){
        Compact();live=true;expires=DateTime.MaxValue;UpdateFloat();Snapshot("live",bubble);
        using(var meter=new Playback())meter.Active();
        int missed=0, falseStarts=0;
        var clips=new[]{
            Tuple.Create("Jump Master scroll down.",false,true),
            Tuple.Create("Jump Master scroll up.",false,true),
            Tuple.Create("Please delete that draft.",false,false),
            Tuple.Create("Free fall scroll down.",false,false),
            Tuple.Create("She said jump master scroll down.",false,false),
            Tuple.Create("Jump Master scroll down.",true,false)
        };
        using(var synth=new System.Speech.Synthesis.SpeechSynthesizer())
        using(var engine=new SpeechRecognitionEngine(SpeechRecognitionEngine.InstalledRecognizers().First(r=>r.Culture.TwoLetterISOLanguageName=="en"))){
            LoadLiveGrammar(engine);
            foreach(var clip in clips){
                using(var audio=new System.IO.MemoryStream()){
                    synth.SetOutputToWaveStream(audio);synth.Speak(clip.Item1);synth.SetOutputToNull();audio.Position=0;
                    engine.SetInputToWaveStream(audio);
                    var result=engine.Recognize();
                    string body;
                    bool accepted=result!=null && Classify(result.Text,result.Confidence,clip.Item2,out body)==Address.Directed;
                    if(accepted && !clip.Item3)falseStarts++;
                    if(!accepted && clip.Item3)missed++;
                    if(accepted && clip.Item3){
                        await Hear(result.Text,result.Confidence);
                        if(!finished || failed || !live)throw new Exception("Hands-free task failed.");
                    }
                }
            }
        }
        string ignored;
        // The old wake word and half of the new one are unrelated speech now.
        if(Classify("Freefall scroll up",1,false,out ignored)!=Address.Unrelated ||
           Classify("Jump scroll up",1,false,out ignored)!=Address.Unrelated ||
           Classify("Jump Master approve",1,false,out ignored)!=Address.Directed ||
           Classify("Jump Master stop",1,true,out ignored)!=Address.Stop ||
           Classify("Jump Master mute",1,true,out ignored)!=Address.Mute)throw new Exception("Control routing failed.");
        await Hear("Jump Master mute",1);
        if(!muted || stream!=null)throw new Exception("Mute failed.");
        await Hear("Jump Master scroll up",1);
        if(Busy || Prompt.Text!="")throw new Exception("Muted work accepted.");
        Prompt.Text="scroll down";await Run();
        if(!muted || !finished || failed)throw new Exception("Muted typed request failed.");
        muted=false;
        await Hear("Jump Master stop",1);
        if(live || stream!=null)throw new Exception("End failed.");
        System.IO.File.WriteAllText("live-check.txt","Missed "+missed+" of 2, false activations "+falseStarts+" of 4");
        live=true;disconnected=false;await CheckPreview();Disconnect("");
        if(missed+falseStarts!=0)throw new Exception("Speech regression. See live-check.txt.");
    }
    // The rules are in features/HandsFreeRules.cs (Spoken). This is the self-test's form.
    static Address Classify(string words,float confidence,bool playback,out string request){
        return Spoken.Classify(words,confidence,playback,false,out request);
    }
    // A feature whose running task can wait on a clarifying question sets this. It is given a
    // directed request heard while that task runs and returns true when it was delivered as
    // the answer. It is never called during a review, and an approval word is never directed.
    Func<string,bool> liveAnswer=null;
    // A partial result: a stop ends a running task at once; anything else only prepares a
    // local preview (Preparation.cs). Nothing is sent from a partial.
    async Task HearPartial(string words,float confidence){
        if(!live || muted)return;
        if(Spoken.StopOnPartial(words,confidence,Busy || reviewing)){Disconnect("");return;}
        await Prepare(words);
    }
    async Task Hear(string words,float confidence){
        CancelPreview();
        var watch=phraseWatch;phraseWatch=null;
        if(!live || muted)return;
        bool listening=ScopeAlive();
        CheckPlayback();
        if(!live)return;
        string request;
        var intent=Spoken.Classify(words,confidence,overlap || DateTime.UtcNow<quietAfter,Busy || reviewing,out request);
        var heard=Spoken.Decide(intent,listening,Busy,reviewing,Prompt.Text.Length>0,liveAnswer!=null);
        bool local=cfg.Vendor==7, watching=watch!=null && watchWindow==watch;
        // Closes the local watch only: no focus change, no request, no Live (Spoken.StopsWatch).
        if(Spoken.StopsWatch(heard,request,local,watching)){CloseWatch();return;}
        switch(heard){
            case Heard.Mute: ToggleMute();return;
            case Heard.End:
                Disconnect("");
                if(Spoken.EndsWatch(heard,words,local,watching) && watchWindow==watch)CloseWatch();
                return;
            case Heard.Ask:
                response="Please repeat your request after “Jump Master”, or type it here.";
                Expand(true);return;
            case Heard.Answer: liveAnswer(request);return;
            case Heard.Submit:
                // With a Live key the wake word starts live voice (features/Live.cs), which then hears the person directly.
                if(LiveReady && !Busy){Disconnect("");await StartLiveVoice();return;}
                Prompt.Text=request;
                await Run();return;
        }
    }
}
