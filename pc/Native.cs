using System;
using System.Linq;
using System.Runtime.InteropServices;
using System.Speech.Recognition;
using System.Speech.Synthesis;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Shapes;
using System.Windows.Threading;

partial class Desktop {
    [DllImport("user32.dll")] static extern bool RegisterHotKey(IntPtr h,int id,uint modifiers,uint key);
    [DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr h,int id);
    [DllImport("user32.dll")] static extern short GetAsyncKeyState(int key);
    [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h,int index);
    [DllImport("user32.dll")] static extern int SetWindowLong(IntPtr h,int index,int val);
    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr h,int attr,ref int val,int size);
    IntPtr handle;
    Window bubble;

    SpeechRecognitionEngine speech;
    SpeechSynthesizer speaker;
    bool recording, viaKey;
    int hot;
    DateTime began;
    readonly DispatcherTimer timer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(60)};
    readonly DispatcherTimer hide=new DispatcherTimer{Interval=TimeSpan.FromSeconds(3)};
    readonly DispatcherTimer pausedKeys=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(35)};
    DateTime lastEsc;
    bool escDown;
    void NativeSetup(){
        pausedKeys.Tick+=delegate{
            if(!paused){pausedKeys.Stop();return;}
            bool down=GetAsyncKeyState(27)<0;
            if(down && !escDown){
                if((DateTime.UtcNow-lastEsc).TotalMilliseconds<=1000)Stop();
                lastEsc=DateTime.UtcNow;
            }
            escDown=down;
        };
        handle=new WindowInteropHelper(win).Handle;
        Chrome(win);
        HwndSource.FromHwnd(handle).AddHook(OnMessage);
        timer.Tick+=delegate{
            if((viaKey && (GetAsyncKeyState(hot)>=0 || GetAsyncKeyState(17)>=0 || GetAsyncKeyState(18)>=0)) ||
               (DateTime.UtcNow-began).TotalSeconds>120) EndVoice();
        };
        hide.Tick+=delegate{ClearPointers();};
        Mic.ToolTip="Hold to talk. Windows turns speech into text on this PC and the task runs when you let go.";
        Mic.PreviewMouseLeftButtonDown+=(s,e)=>{e.Handled=true;Mic.CaptureMouse();BeginVoice(false);};
        Mic.PreviewMouseLeftButtonUp+=(s,e)=>{e.Handled=true; Mic.ReleaseMouseCapture();EndVoice();};
        Mic.LostMouseCapture+=delegate{if(!viaKey)EndVoice();};
        RegisterTalk();
    }
    void RegisterTalk(){
        if(DesktopPreview){
            talkKeys="";ShowHome();
            return;
        }
        UnregisterHotKey(handle,102);
        hot=new[]{32,86,70,0}[cfg.Shortcut];
        bool ok=false;
        if(hot!=0)foreach(int key in new[]{hot,86,70,32}.Distinct()){
            if(testing || RegisterHotKey(handle,102,0x4003,(uint)key)){hot=key;ok=true;break;}
        }
        // The shortcut is shown once, beside Start Live (App.cs ShowHome).
        string talk=ok?"Ctrl + Alt + "+(hot==32?"Space":((char)hot).ToString()):"";
        UnregisterHotKey(handle,103);
        string open=RegisterOpen();   // pc/features/Shortcuts.cs
        talkKeys=talk;ShowHome();
        // The tray menu shows it too (pc/features/Shortcuts.cs, trayOpenItem).
        if(trayOpenItem!=null)trayOpenItem.ShortcutKeyDisplayString=open;
        summon=open;
        if(hideBar!=null)hideBar.ToolTip=open==""?"Hide the companion":"Hide the companion ("+open+" opens it again)";
    }
    // A shortcut or the tray may start what it asks for. With Settings open its window comes back
    // to the front instead, also when it is minimized or behind another app (features/SummonRules.cs).
    bool Summoned(){
        var what=SummonRules.For(Prefs.Visibility==Visibility.Visible,reviewing,sessionLocked);
        if(what==Summon.Settings)Restore();
        return what==Summon.Start;
    }
    IntPtr OnMessage(IntPtr h,int msg,IntPtr p,IntPtr l,ref bool handled){
        if((paused || live) && !liveOn && msg==0x312 && p.ToInt32()==102)return IntPtr.Zero;
        if(msg!=0x312 || (p.ToInt32()!=102 && p.ToInt32()!=103) || !Summoned())return IntPtr.Zero;
        if(p.ToInt32()==103){
            handled=true;
            if(Floating && expanded && !Busy)HideCompanion();
            else Compact();
        }else if(p.ToInt32()==102 && !recording){
            // With a Live key the talk shortcut starts and ends Live voice (features/Live.cs).
            handled=true;
            if(LiveReady || liveOn)StartOrEndLive();
            else{Compact(); BeginVoice(true);}
        }
        return IntPtr.Zero;
    }
    async System.Threading.Tasks.Task CheckVoice(){
        // Exercise the same recognizer and draft updates without touching a microphone.
        using(var wav=new System.IO.MemoryStream())
        using(var synth=new SpeechSynthesizer()){
            synth.SetOutputToWaveStream(wav);
            synth.Speak("Scroll down.");
            synth.SetOutputToNull();
            wav.Position=0;
            Compact();
            BeginVoice(false,wav);
            // Push to talk runs the request when the dictation ends, as the original does.
            for(int i=0;(speech!=null || Busy) && i<300;i++)await System.Threading.Tasks.Task.Delay(80);
            if(speech!=null || Busy || String.IsNullOrWhiteSpace(currentTask) || !finished || failed)
                throw new Exception("Voice check failed. "+lastError);
            System.IO.File.WriteAllText("voice-check.txt",currentTask);
        }
    }
    void BeginVoice(bool key,System.IO.Stream testAudio=null){
        if(workspaceOpen || recording || speech!=null || reviewing)return;
        if(testAudio==null && voiceBegin!=null && voiceBegin(key))return;
        try{
            Silence();
            var available=SpeechRecognitionEngine.InstalledRecognizers();
            if(available.Count==0)throw new Exception("Install a Windows speech language to dictate.");
            var info=available.FirstOrDefault(x=>x.Culture.Equals(System.Globalization.CultureInfo.CurrentUICulture))??available[0];
            speech=new SpeechRecognitionEngine(info);
            speech.LoadGrammar(new DictationGrammar());
            if(testing && testAudio!=null)speech.SetInputToWaveStream(testAudio);
            else speech.SetInputToDefaultAudioDevice();
            speech.SpeechHypothesized+=(s,e)=>win.Dispatcher.BeginInvoke(new Action(()=>{
                if(speech==s && recording && Floating)Caption(e.Result.Text);
            }));
            speech.AudioLevelUpdated+=(s,e)=>audioLevel=e.AudioLevel;
            speech.SpeechRecognized+=(s,e)=>win.Dispatcher.BeginInvoke(new Action(()=>{
                if(speech!=s)return; Prompt.Text=(Prompt.Text+" "+e.Result.Text).Trim();Prompt.CaretIndex=Prompt.Text.Length;
            }));
            speech.RecognizeCompleted+=(s,e)=>win.Dispatcher.BeginInvoke(new Action(()=>{
                if(speech!=s)return;
                DisposeVoice();
                if(e.Error!=null)Add("Issue",e.Error.Message);
                if(Floating){Expand(true);draft.Focus();} UpdateFloat();
                Status.Text=Ui.Facts("Microphone off","Running what you said");
                DictationDone(e.Error==null);
            }));
            began=DateTime.UtcNow; viaKey=key;recording=true;
            speech.RecognizeAsync(RecognizeMode.Multiple);
            timer.Start(); UpdateFloat(); Status.Text=Ui.Facts("Listening on this PC","Release to finish");Ui.Paint(Mic,Control.BackgroundProperty,Token.Line);
        }catch(Exception e){ DisposeVoice(); Add("Voice","Could not use the microphone. Check Windows speech and microphone permissions. "+e.Message); }
    }
    // Push to talk: the words go straight into a task when the dictation ends. The field
    // stays editable; nothing runs when nothing was heard or a task already runs.
    async void DictationDone(bool ok){
        if(!ok || Busy || paused || reviewing || liveOn || String.IsNullOrWhiteSpace(Prompt.Text))return;
        try{await Run();}catch(Exception e){Add("Issue",e.Message);}
    }
    void DisposeVoice(){
        if(voiceDrop!=null)voiceDrop();
        timer.Stop();recording=false;audioLevel=0;Mic.Background=Brushes.Transparent;
        var old=speech;speech=null;if(old!=null)old.Dispose(); UpdateFloat();
    }
    void EndVoice(){
        if(!recording)return;
        if(voiceEnd!=null && voiceEnd())return;
        timer.Stop();recording=false;Status.Text="Finishing dictation";
        try{speech.RecognizeAsyncStop();}catch{DisposeVoice();}
    }
    void Silence(){aloudStops++;if(speaker!=null)speaker.SpeakAsyncCancelAll();}
    void ReadAloud(string text,bool notice=false){
        text=AloudRules.Spoken(text);
        // An open microphone would take it for the person's words.
        if(text=="" || recording || speech!=null)return;
        if(aloudHeard!=null){aloudHeard(text);return;}   // features/Aloud.cs
        try{if(speaker==null)speaker=new SpeechSynthesizer();speaker.SpeakAsync(text);}
        catch(Exception e){if(!notice)Add("Voice",e.Message);}   // a notice must not take the place of why a task failed
    }
    // Opening the main window keeps a hands-free session going.
    void Restore(){
        if(Floating){EndVoice();bubble.Hide();}
        win.Show();if(win.WindowState==WindowState.Minimized)win.WindowState=WindowState.Normal;win.Activate();Prompt.Focus();
    }
    readonly System.Collections.Generic.Queue<Window> arrows=new System.Collections.Generic.Queue<Window>();
    void ClearMark(){
        ClearPointers();
        Raise(MarksCleared);
    }
    // The pointer rings only: what the fade timer removes.
    void ClearPointers(){
        hide.Stop();
        while(arrows.Count>0)arrows.Dequeue().Close();
    }
    void Mark(int x,int y,string label=""){
        // Physical pixels on any display, placed through that display (pc/features/DisplayShare.cs).
        Point at;Box area;
        if(!PointerAt(x,y,out at,out area))return;
        // The signature mark: one thin signal ring on the point and a small label on Raised.
        double half=Theme.MarkRing/2, w=Theme.MarkWidth, h=Theme.MarkHeight;
        bool left=at.X>area.Right-w+half;
        bool down=at.Y<area.Y+h-half;
        double ox=left?w-half:half, oy=down?half:h-half;
        if(mode!=1 || label.Length==0)ClearPointers();
        while(arrows.Count>=5)arrows.Dequeue().Close();
        var canvas=new Canvas{IsHitTestVisible=false};
        var ring=new Ellipse{Width=Theme.MarkRing,Height=Theme.MarkRing,StrokeThickness=Theme.MarkStroke};
        Ui.Paint(ring,Shape.StrokeProperty,Token.Signal);
        Canvas.SetLeft(ring,ox-half);Canvas.SetTop(ring,oy-half);canvas.Children.Add(ring);
        if(label.Length>0){
            var text=Ui.Text(label,Theme.Small,Token.Ink);text.MaxWidth=Theme.MarkLabelMax;
            var note=new Border{Child=text,CornerRadius=Theme.RadiusControl,Padding=Theme.TipPad,BorderThickness=Theme.Hairline};
            Ui.Paint(note,Border.BackgroundProperty,Token.Raised);Ui.Paint(note,Border.BorderBrushProperty,Token.Line);
            note.Measure(new Size(w,h));
            Canvas.SetLeft(note,left?ox-half-Theme.S2-note.DesiredSize.Width:ox+half+Theme.S2);
            Canvas.SetTop(note,oy-note.DesiredSize.Height/2);
            canvas.Children.Add(note);
        }
        var marker=new Window{WindowStyle=WindowStyle.None,AllowsTransparency=true,Background=Brushes.Transparent,
            Left=at.X-ox,Top=at.Y-oy,Width=w,Height=h,ShowInTaskbar=false,Topmost=true,ShowActivated=false,
            ResizeMode=ResizeMode.NoResize,Content=canvas};
        marker.SetResourceReference(Window.FontFamilyProperty,"FontSans");
        marker.SourceInitialized+=delegate{
            var hw=new WindowInteropHelper(marker).Handle;SetWindowLong(hw,-20,GetWindowLong(hw,-20)|0x08000020);
            SetWindowDisplayAffinity(hw,0x11);
        };
        arrows.Enqueue(marker);marker.Show();
        if(SystemParameters.ClientAreaAnimation)
            marker.BeginAnimation(Window.OpacityProperty,new System.Windows.Media.Animation.DoubleAnimation(0,1,Theme.Motion));
        hide.Stop();hide.Interval=TimeSpan.FromSeconds(mode==1?12:2);hide.Start();
    }
    // Dark or light window chrome (title bar) to match the palette.
    void Chrome(Window w){
        var h=new WindowInteropHelper(w).Handle;
        if(h==IntPtr.Zero)return;
        int dark=Theme.Current.Dark?1:0;
        DwmSetWindowAttribute(h,20,ref dark,4);
    }
    void Cleanup(){
        Disconnect("");
        if(!testing){
            Microsoft.Win32.SystemEvents.SessionSwitch-=OnSession;
            Microsoft.Win32.SystemEvents.PowerModeChanged-=OnPower;
        }
        UnregisterHotKey(handle,102); UnregisterHotKey(handle,103); ClearMark();DisposeVoice();Silence();
        if(speaker!=null)speaker.Dispose();
        if(bubble!=null)bubble.Close();
    }
}
