using System;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Shapes;
using System.Windows.Threading;
using System.Threading.Tasks;
using System.Runtime.InteropServices;

partial class Desktop {
    [DllImport("user32.dll")] static extern bool SetWindowDisplayAffinity(IntPtr hwnd, uint affinity);
    bool Floating {get{return bubble!=null && bubble.IsVisible;}}
    bool expanded, reviewing, syncing, replacing;
    string summon="", currentTask="", response="", lastError="";
    TextBox draft;
    TextBlock caption, result, watermark, draftWarning;
    StackPanel panel;
    Button listen, submit, halt, actionMode, target, hideBar;
    Border card;
    Ellipse liveDot;
    volatile int audioLevel;
    Button chevron, openReply;
    static bool SendKey(Key key,ModifierKeys modifiers){
        return key==Key.Enter && (modifiers==ModifierKeys.None || modifiers==ModifierKeys.Control);
    }
    void UpdateSubmit(){
        submit.IsEnabled=draft.IsEnabled && !String.IsNullOrWhiteSpace(draft.Text);
    }
    Point dragStart;
    bool dragArmed;
    int dock=1;

    // While Live or Drive works the companion is the pill instead: a capsule centred above the
    // taskbar with the meter or the state dot, "Listening · Notepad" over the words heard (or the
    // step being done), and Mute and Stop, or one Stop. No other buttons (DESIGN.md section 6).
    DockPanel workBar;
    StackPanel workMeter, barBody;
    Ellipse workDot;
    TextBlock workMark, workState, workSep, workApp, workLine;
    Button workWords, workMute, workUndo, workResume, workEnd;
    Border optionsRule;
    bool workTyping;   // the person opened the field to type to Live or change the task
    bool pillTop;      // a planned click or typing target is under the pill's bottom place
    bool pillHeld;     // the pointer is on the pill: its width waits, so nothing moves under it
    bool pillDone;     // a task ended: the pill shows the result line, then the idle bar returns
    string pillOutcome="", pillResult="", pillStep="", pillWordsKey="";
    double pillWidth=Theme.PillMinWidth;
    readonly DispatcherTimer pillLinger=new DispatcherTimer{Interval=Theme.PillLinger};

    // The companion: a single bar (the live dot, the field, send), a fact line
    // under it (state, mode, app) and, when expanded, the reply and feature blocks.
    // Same palette as the main window. No orb. One soft shadow under it, the only
    // shadow in the app, in the transparent room around the bar.
    void CreateCompanion(){
        // No taskbar button: the tray icon (App.cs) is the app's one place in the taskbar.
        // The window is as wide as the idle bar; the pill is centred in it and the rest is
        // transparent, so clicks there reach the app below.
        bubble=new Window{Title="Jump Master companion",Width=Theme.CompanionWidth+Theme.ShadowRoom.Left+Theme.ShadowRoom.Right,SizeToContent=SizeToContent.Height,
            WindowStyle=WindowStyle.None,ResizeMode=ResizeMode.NoResize,AllowsTransparency=true,
            Background=null,Topmost=true,ShowInTaskbar=false,UseLayoutRounding=true};
        bubble.SetResourceReference(Window.FontFamilyProperty,"FontSans");bubble.FontSize=Theme.SizeBody;
        Ui.Paint(bubble,Window.ForegroundProperty,Token.Ink);
        bubble.SourceInitialized+=delegate{if(!Demo)SetWindowDisplayAffinity(new WindowInteropHelper(bubble).Handle,0x11);};
        card=new Border{CornerRadius=Theme.RadiusSurface,BorderThickness=Theme.Hairline,Padding=Theme.SurfacePad,Cursor=Cursors.SizeAll,
            Width=Theme.CompanionWidth,HorizontalAlignment=HorizontalAlignment.Center};
        Ui.Paint(card,Border.BackgroundProperty,Token.Raised);Ui.Paint(card,Border.BorderBrushProperty,Token.Line);
        card.Effect=Theme.BarShadow();
        bubble.Content=new Border{Padding=Theme.ShadowRoom,Child=card};
        var layers=new Grid();card.Child=layers;
        var body=barBody=new StackPanel{Cursor=Cursors.Arrow};layers.Children.Add(body);
        layers.Children.Add(CreateWorkBar());
        // Drag the bar by any empty part of it to dock at the left, middle or right of the top edge
        // of any display (pc/features/Displays.cs).
        // No mouse capture, so clicks on the reply and the buttons still arrive.
        card.MouseLeftButtonDown+=(s,e)=>{dragStart=System.Windows.Forms.Cursor.Position.ToPoint();dragArmed=true;};
        card.MouseMove+=(s,e)=>{
            if(!dragArmed)return;
            if(e.LeftButton!=MouseButtonState.Pressed){dragArmed=false;return;}
            var p=System.Windows.Forms.Cursor.Position.ToPoint();
            if((p-dragStart).Length<6)return;
            dragArmed=false;GlideStop();bubble.DragMove();
            DockDropped();
            PositionBar();
        };
        card.MouseLeftButtonUp+=delegate{dragArmed=false;};

        // One line, 58 high with the card's padding, unless a long draft wraps.
        var bar=new DockPanel{MinHeight=Theme.CompanionBarHeight-Theme.SurfacePad.Top-Theme.SurfacePad.Bottom-Theme.Hairline.Top-Theme.Hairline.Bottom};
        body.Children.Add(bar);
        liveDot=new Ellipse{Width=Theme.DotSize,Height=Theme.DotSize,Margin=Theme.After,VerticalAlignment=VerticalAlignment.Center};
        bar.Children.Add(liveDot);
        hideBar=Ui.Glyph("\uE711","Hide the companion",HideCompanion);
        chevron=Ui.Glyph("\uE70D","Show or hide the reply",delegate{Expand(!expanded);});
        submit=Ui.AsGlyph(Ui.Primary("\uE74A","Send",async delegate{await SubmitBar();}),"Send (Enter)");
        submit.Padding=Theme.NoBorder;submit.MinWidth=submit.MinHeight=0;submit.Width=submit.Height=Theme.SendSize;submit.VerticalAlignment=VerticalAlignment.Center;
        listen=Ui.Glyph("\uE720","Talk (Ctrl + D)",ToggleTalk);
        halt=Ui.Role(Ui.Primary("Stop","Stop task",delegate{Stop();}),Ui.RoleLive);
        barPause=Ui.Plain("Pause","Pause or resume task",PauseOrResume);
        VoiceSetup();LiveBarSetup();
        foreach(var b in new[]{hideBar,chevron,connect,mute,liveBar,liveMuteBar,halt,barPause,submit,listen}){DockPanel.SetDock(b,Dock.Right);bar.Children.Add(b);}
        foreach(var b in new[]{connect,mute,liveBar,liveMuteBar,halt,barPause})b.Padding=Theme.GlyphPad;
        var input=new Grid();bar.Children.Add(input);
        // Enter is handled by the companion. Keep every pasted line and let
        // the destination validate the whole request before submitting it.
        draft=new TextBox{Background=Brushes.Transparent,BorderThickness=Theme.NoBorder,Padding=Theme.NoBorder,
            TextWrapping=TextWrapping.Wrap,MaxHeight=Theme.DraftMax,AcceptsReturn=true,VerticalScrollBarVisibility=ScrollBarVisibility.Auto};
        System.Windows.Automation.AutomationProperties.SetName(draft,"Ask Jump Master");
        System.Windows.Automation.AutomationProperties.SetHelpText(draft,"Enter sends. Shift + Enter starts a new line.");
        draft.PreviewKeyDown+=PointByNumber;
        draft.PreviewKeyDown+=ReviewPrivateDraft;
        draft.PreviewKeyDown+=RecallKey;
        watermark=Ui.Text("Ask Jump Master",Theme.Body,Token.InkFaint);watermark.Margin=Theme.CaretNudge;watermark.IsHitTestVisible=false;
        input.Children.Add(draft);input.Children.Add(watermark);
        // Validation belongs to this draft. The task that is already
        // running can still produce a reply or a real error of its own.
        draftWarning=Ui.FactLine();draftWarning.Visibility=Visibility.Collapsed;
        draftWarning.Margin=Theme.NoteGap;body.Children.Add(draftWarning);
        draft.TextChanged+=delegate{
            UpdateSubmit();
            draftWarning.Visibility=Visibility.Collapsed;
            watermark.Visibility=Show(draft.Text.Length==0);
            if(syncing)return;
            Prompt.Text=draft.Text;
        };

        panel=new StackPanel();body.Children.Add(panel);
        result=Ui.Text("",Theme.Say,Token.Ink);result.TextWrapping=TextWrapping.Wrap;result.TextTrimming=TextTrimming.CharacterEllipsis;
        result.MaxHeight=Theme.ReplyMax;
        openReply=Ui.Plain("","Open the full activity",Restore);
        openReply.Content=result;openReply.Padding=Theme.NoBorder;openReply.Margin=Theme.NoteGap;
        openReply.HorizontalContentAlignment=HorizontalAlignment.Stretch;
        panel.Children.Add(openReply);
        // Feature blocks (AddCompanionCard), under the reply.
        companionHost=new StackPanel();panel.Children.Add(companionHost);FillCompanion();

        // The fact line under the bar shows only when the state is not Ready (a problem, a pause).
        var options=new DockPanel();
        optionsRule=new Border{Child=options,BorderThickness=Theme.RuleAbove,Padding=Theme.CompanionFootPad,Margin=Theme.NoteGap,Visibility=Visibility.Collapsed};
        Ui.Paint(optionsRule,Border.BorderBrushProperty,Token.Line);
        body.Children.Add(optionsRule);
        // One fact line, evenly spaced: state · mode · app. A StackPanel, so nothing stretches into a gap.
        var facts=new StackPanel{Orientation=Orientation.Horizontal,VerticalAlignment=VerticalAlignment.Center};
        options.Children.Add(facts);
        caption=Ui.Text("Ready",Theme.Small,Token.InkSoft);caption.MaxWidth=Theme.CompanionWidth/3;
        facts.Children.Add(caption);
        actionMode=Ui.Plain("Dry run","Choose how Jump Master helps",ChooseMode);actionMode.Padding=Theme.NoBorder;
        target=Ui.Plain("Screen","Choose the app to share",ChooseTarget);target.Padding=Theme.NoBorder;target.MaxWidth=Theme.CompanionWidth/3;
        facts.Children.Add(Sep());facts.Children.Add(actionMode);facts.Children.Add(Sep());facts.Children.Add(target);
        foreach(var b in new[]{actionMode,target})b.FontSize=Theme.SizeSmall;
        hideBar.ToolTip=summon==""?"Hide the companion":"Hide the companion ("+summon+" opens it again)";
        bubble.PreviewKeyDown+=FindAppKey;
        bubble.PreviewKeyDown+=QuestionKey;
        bubble.PreviewKeyDown+=async(s,e)=>{
            if(e.Key==Key.D && Keyboard.Modifiers==ModifierKeys.Control){e.Handled=true;if(!e.IsRepeat)ToggleTalk();}
            if(SendKey(e.Key,Keyboard.Modifiers) && draft.IsKeyboardFocusWithin){e.Handled=true;if(!e.IsRepeat)await SubmitBar();}
            if(e.Key==Key.Escape){
                e.Handled=true;ClearMark();Silence();
                if(pillDone){PillLingerEnd();return;}
                if(workTyping){
                    workTyping=false;
                    if(recording)EndVoice();
                    if(live)Disconnect("");
                    QuietBar(barAside);UpdateFloat();return;
                }
                if(live)Disconnect("");else if(recording)EndVoice();else if(expanded)Expand(false);else if(!Busy)HideCompanion();
            }
        };
        bubble.Closing+=(s,e)=>{if(!closing){e.Cancel=true;HideCompanion();}};
    }
    DockPanel CreateWorkBar(){
        workBar=new DockPanel{Height=Theme.PillHeight-Theme.Hairline.Top-Theme.Hairline.Bottom,Cursor=Cursors.Arrow,Visibility=Visibility.Collapsed};
        // The lead: the level meter while listening, the state dot otherwise, a mark when done.
        // Only the meter and the dot take the signal colour.
        var lead=new Grid{VerticalAlignment=VerticalAlignment.Center,Margin=Theme.WorkGap};
        workMeter=new StackPanel{Orientation=Orientation.Horizontal,Height=Theme.BarMeterHeight,VerticalAlignment=VerticalAlignment.Center};
        LiveMeterBars(workMeter,4,Theme.BarMeterHeight);
        workDot=new Ellipse{Width=Theme.DotSize,Height=Theme.DotSize,VerticalAlignment=VerticalAlignment.Center};
        Ui.Paint(workDot,Shape.FillProperty,Token.Signal);
        workMark=Ui.Text("",Theme.Body,Token.Ink);workMark.FontFamily=Theme.Glyphs;
        foreach(var e in new UIElement[]{workMeter,workDot,workMark})lead.Children.Add(e);
        DockPanel.SetDock(lead,Dock.Left);workBar.Children.Add(lead);
        // Stop: a quiet outlined button, 32 high. The signal colour stays on the meter and the dot.
        workEnd=Ui.Secondary("Stop","Stop live voice",delegate{if(liveOn || livePending)StartOrEndLive();else Stop();});
        workMute=Ui.Glyph("\uE720","Mute microphone",delegate{ToggleLiveMute();});
        // Undo: an icon to the left of Mute, there only once Live has done a step it can take back.
        workUndo=Ui.Glyph("\uE7A7","Undo the last step",delegate{UndoLiveStep();});
        workResume=Ui.Secondary("Resume","Resume task",PauseOrResume);
        foreach(var b in new[]{workEnd,workMute,workUndo,workResume}){
            b.Height=b.MinHeight=Theme.PillButton;b.VerticalAlignment=VerticalAlignment.Center;b.Margin=Theme.Before;
            b.Resources["RadiusControl"]=Theme.RadiusPillButton;   // concentric with the pill
            DockPanel.SetDock(b,Dock.Right);workBar.Children.Add(b);
        }
        workMute.Width=workMute.MinWidth=Theme.PillButton;workMute.Padding=Theme.NoBorder;
        workUndo.Width=workUndo.MinWidth=Theme.PillButton;workUndo.Padding=Theme.NoBorder;
        // The words: "Listening · Notepad" over what was heard (or the step). They are one
        // quiet button: a click opens the field to type to Live or change the task.
        workState=Ui.Text("Listening",Theme.Pill,Token.Ink);
        workSep=Sep();workSep.Margin=Theme.Beside;
        workApp=Ui.Text("",Theme.Small,Token.InkSoft);
        var head=new StackPanel{Orientation=Orientation.Horizontal};
        foreach(var t in new[]{workState,workSep,workApp})head.Children.Add(t);
        workLine=Ui.Text("",Theme.Body,Token.Ink);workLine.TextWrapping=TextWrapping.NoWrap;
        var words=new StackPanel{VerticalAlignment=VerticalAlignment.Center};
        words.Children.Add(head);words.Children.Add(workLine);
        workWords=Ui.Plain("","Type instead",delegate{
            if(pillDone){Restore();return;}
            if(liveOn || livePending?!liveOn:paused || cancelled)return;   // starting, paused or stopping: nothing to type to
            workTyping=true;UpdateFloat();QuietBar(false);bubble.Activate();draft.Focus();
        });
        workWords.Content=words;workWords.Padding=Theme.NoBorder;workWords.MinWidth=workWords.MinHeight=0;
        workWords.HorizontalContentAlignment=HorizontalAlignment.Left;workWords.VerticalAlignment=VerticalAlignment.Center;
        workBar.Children.Add(workWords);
        // The width waits while the pointer is on the pill, so Mute and Stop stay under it.
        card.MouseEnter+=delegate{pillHeld=true;};
        card.MouseLeave+=delegate{pillHeld=false;if(workBar.IsVisible)ShowWorkBar();};
        pillLinger.Tick+=delegate{PillLingerEnd();};
        return workBar;
    }
    // The pill for the state now: listening (meter, Listening · app, what was heard, Mute, Stop),
    // muted, working in Drive (dot, Working · app, the step, Stop), paused, or done (the result).
    // Its height never changes between them; its width follows the words, eased.
    void ShowWorkBar(){
        if(workBar==null)return;
        bool voice=liveOn || livePending;
        bool work=barAside && (voice || Busy || paused || pillDone) && !workTyping;
        bool was=workBar.Visibility==Visibility.Visible;
        barBody.Visibility=Show(!work);workBar.Visibility=Show(work);
        card.Padding=work?Theme.WorkPad:Theme.SurfacePad;
        card.CornerRadius=work?Theme.RadiusPill:Theme.RadiusSurface;
        card.Height=work?Theme.PillHeight:Double.NaN;
        if(!work){if(was)PositionBar();return;}
        bool done=pillDone && !voice && !Busy && !paused;
        bool muted=voice && liveOn && liveMuted;
        string state=done?pillOutcome:voice?(liveOn?liveWord:"Starting"):Busy && cancelled?(paused?"Pausing":"Stopping"):paused?"Paused":"Working";
        string app=done?"":SharedName();
        workState.Text=state;
        workApp.Text=muted && app!=""?app+" still shared":app;
        workApp.Visibility=workSep.Visibility=Show(app!="");
        // The lead: meter while the microphone is open, a mark when done, else the dot.
        workMeter.Visibility=Show(voice && liveOn && !liveMuted);
        workMark.Text=done?(pillOutcome=="Done"?"\uE73E":"\uE7BA"):"";
        workMark.Visibility=Show(done);
        workDot.Visibility=Show(!done && workMeter.Visibility!=Visibility.Visible);
        LiveMeterDraw(workMeter);
        // The second line: what was heard, the reply, the step, or the result.
        bool reply=voice && liveShowReply && (liveWord=="Speaking" || !cfg.LiveSpeak) && !String.IsNullOrWhiteSpace(SaidReply.Text);
        string line, kind;
        if(done){line=pillResult;kind="result";}
        else if(voice && ConnectionStep!=""){line=ConnectionStep;kind="connecting";}
        else if(voice && liveRestTold){line=LiveRules.RestSoon;kind="notice";}   // features/LiveRest.cs
        else if(muted){line="";kind="muted";}
        else if(voice){line=reply?SaidReply.Text:liveHeard;kind=reply?"reply":"heard";if(String.IsNullOrWhiteSpace(line)){line="Say what you want done";kind="prompt";}}
        else if(pillStep!="" && Busy){line=pillStep;kind="step";}
        else{line=currentTask;kind="task";}
        line=(line??"").Trim();
        workLine.ToolTip=line.Length>0?line:null;
        workLine.Visibility=Show(line.Length>0);
        // The controls: Mute and Stop while listening, one Stop while working, Resume when paused.
        workMute.Visibility=Show(voice && liveOn);
        if(liveMuted)Ui.Paint(workMute,Control.BackgroundProperty,Token.Line);else workMute.Background=Brushes.Transparent;
        NameMicButton(workMute);
        workUndo.Visibility=Show(voice && liveOn && liveUndoCount>0);
        workResume.Visibility=Show(!voice && paused && !done);
        workResume.IsEnabled=PauseTask.IsEnabled;
        workEnd.Visibility=Show(!done);
        workEnd.Content="Stop";
        workEnd.ToolTip=voice?"Stop live voice":"Stop task";
        System.Windows.Automation.AutomationProperties.SetName(workEnd,(string)workEnd.ToolTip);
        string action=done?"Open the full activity":voice?"Type instead":"Change the task";
        workWords.ToolTip=action;System.Windows.Automation.AutomationProperties.SetName(workWords,action);
        // A new state or a new kind of line cross-fades; words arriving while listening do not.
        string key=state+"|"+kind;
        if(was && key!=pillWordsKey && SystemParameters.ClientAreaAnimation)
            workWords.BeginAnimation(UIElement.OpacityProperty,new System.Windows.Media.Animation.DoubleAnimation(0,1,Theme.Motion));
        pillWordsKey=key;
        FitPill(line,kind=="heard" || kind=="task");
        if(!was)PositionBar();
    }
    // The pill's width: what its words need, between PillMinWidth and PillMaxWidth. A line
    // that does not fit is cut at a word: the person's own words (heard, or the task) keep
    // their newest words ("…a shopping list"), anything else keeps its start. While the
    // pointer is on the pill the width waits, so nothing moves under it.
    void FitPill(string line,bool theirs){
        var inf=new Size(Double.PositiveInfinity,Double.PositiveInfinity);
        string words=String.Join(" ",line.Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        workLine.Text=theirs && words.Length>0?Quoted(words):words;
        // Layout rounding takes up to a pixel at each level, and a line a fraction too narrow loses its
        // last word to an ellipsis, so the words get two to spare.
        const double spare=2;
        MeasureAgain();
        workBar.Measure(inf);workWords.Measure(inf);workLine.Measure(inf);
        double chrome=card.Padding.Left+card.Padding.Right+card.BorderThickness.Left+card.BorderThickness.Right+spare;
        double room=Theme.PillMaxWidth-chrome-(workBar.DesiredSize.Width-workWords.DesiredSize.Width);
        int n=words.Length;
        while(n>2 && room>0 && workLine.DesiredSize.Width>room){
            n=Math.Max(2,Math.Min(n-1,(int)(n*room/workLine.DesiredSize.Width)));
            string cut=theirs?LiveRules.Tail(words,n):Head(words,n);
            workLine.Text=theirs?Quoted(cut):cut;
            workLine.Measure(inf);
        }
        MeasureAgain();
        workBar.Measure(inf);
        double want=DisplayLayout.Fit(workBar.DesiredSize.Width+chrome,Theme.PillMinWidth,Theme.PillMaxWidth);
        if(pillHeld && workBar.IsVisible)return;
        if(Math.Abs(want-pillWidth)<0.5)return;
        pillWidth=want;
        if(workBar.IsVisible && bubble.IsVisible)PositionBar();
    }
    // A changed text marks only itself for measuring. Its parents would answer a second measure
    // before the next layout with the size of the words before.
    void MeasureAgain(){
        foreach(UIElement text in new[]{workState,workLine})
            for(var e=text;e!=null && e!=card;e=VisualTreeHelper.GetParent(e) as UIElement)e.InvalidateMeasure();
    }
    // The start of a line, at most `max` characters, cut at a word, with an ellipsis.
    static string Head(string text,int max){
        if(text.Length<=max)return text;
        string cut=text.Substring(0,Math.Max(1,max-1));
        if(Char.IsHighSurrogate(cut[cut.Length-1]))cut=cut.Substring(0,cut.Length-1);
        int space=cut.LastIndexOf(' ');
        if(space>0)cut=cut.Substring(0,space);
        return cut.TrimEnd()+"\u2026";
    }
    // The shared app's name in words: the program's own name ("Notepad"), else its window
    // title; a display or the whole desktop by name. Never a process name or number.
    string pillAppFor, pillAppName;
    string SharedName(){
        int i=Scope.SelectedIndex;
        if(i<0 || i>=identities.Count || Scope.Items.Count==0)return "";
        // The offline demo's simulated screen, but Live from the demo shares the whole desktop.
        if(i==0)return Demo && !liveOn && !livePending?Scope.Items[0].ToString():ShareWords(0,0);
        if(ScreenAt(i))return ShareWords(i,0).Split('\u00B7')[0].Trim();
        if(identities[i]==pillAppFor)return pillAppName;
        string name="";
        try{
            using(var p=System.Diagnostics.Process.GetProcessById(Int32.Parse(identities[i].Split('-')[0])))name=AppName(p.MainWindowHandle);
        }catch(Exception){name="";}
        pillAppFor=identities[i];pillAppName=name.Length>0?name:"the shared app";
        return pillAppName;
    }
    // A task or Live session ended. Done or a problem: the pill keeps its place and height
    // and shows the result line for a few seconds (Theme.PillLinger), then the idle bar comes
    // back. Stopped, ended or paused: the idle bar comes back at once.
    void EndPill(TaskResult r){
        bool show=barAside && Floating && !paused && !workTyping && r!=null && r.Outcome!="stopped";
        if(!show){SetBarAside(false);return;}
        pillOutcome=r.Outcome=="done"?"Done":"Problem";
        pillResult=r.Outcome=="done"?(r.Answer??""):lastError;
        pillDone=true;
        pillLinger.Stop();pillLinger.Start();
        UpdateFloat();
    }
    void PillLingerEnd(){
        pillLinger.Stop();
        if(pillDone)SetBarAside(false);
    }

    // ---- the pill's motion: place, width and opacity change over Theme.Slide at most, eased
    // out with no bounce or overshoot, and at once when Windows animations are off. A new
    // target takes over from wherever the pill is, so a move can change course mid-way.
    readonly System.Diagnostics.Stopwatch glideClock=new System.Diagnostics.Stopwatch();
    double[] glideFrom=new double[4], glideTo=new double[4];   // left, top, card width, opacity
    readonly System.Collections.Generic.List<Action> glideDone=new System.Collections.Generic.List<Action>();
    bool Gliding{get{return glideClock.IsRunning;}}
    void Glide(double left,double top,double width,double opacity,Action done){
        if(done!=null)glideDone.Add(done);
        glideTo=new[]{left,top,width,opacity};
        if(!SystemParameters.ClientAreaAnimation || !bubble.IsVisible){GlideSet(glideTo);GlideStop();return;}
        glideFrom=new[]{bubble.Left,bubble.Top,Double.IsNaN(card.Width)?card.ActualWidth:card.Width,bubble.Opacity};
        if(!glideClock.IsRunning)CompositionTarget.Rendering+=PillFrame;
        glideClock.Restart();
    }
    void PillFrame(object sender,EventArgs e){
        if(bubble==null || !bubble.IsVisible || closing){GlideSet(glideTo);GlideStop();return;}
        double t=glideClock.Elapsed.TotalMilliseconds/Theme.Slide.TotalMilliseconds, k=DisplayLayout.Ease(t);
        var v=new double[4];
        for(int i=0;i<4;i++)v[i]=glideFrom[i]+(glideTo[i]-glideFrom[i])*k;
        GlideSet(v);
        if(t>=1)GlideStop();
    }
    void GlideSet(double[] v){
        if(!Double.IsNaN(v[0]))bubble.Left=v[0];
        if(!Double.IsNaN(v[1]))bubble.Top=v[1];
        if(v[2]>0)card.Width=v[2];
        bubble.Opacity=v[3];
    }
    // Stop where the pill is now; whoever waited for the move hears it has ended.
    void GlideStop(){
        if(glideClock.IsRunning){CompositionTarget.Rendering-=PillFrame;glideClock.Reset();}
        var done=glideDone.ToArray();glideDone.Clear();
        foreach(var d in done)d();
    }
    // Finish a move at once (the self-test, before a snapshot).
    void GlideFinish(){
        if(glideClock.IsRunning)GlideSet(glideTo);
        GlideStop();
        bubble.UpdateLayout();
    }
    static TextBlock Sep(){
        var t=Ui.Text("·",Theme.Small,Token.InkSoft);t.Margin=Theme.Between;
        return t;
    }
    // Before a batch of planned clicks or typing in Drive. A capture-excluded companion is
    // still a real window for hit testing, so the pill keeps clear of every point: it slides
    // to the top centre of its work area when a point is under its bottom place, and back
    // when the bottom is clear. The worker hears back once the pill has stopped, from where
    // it really is (physical pixels, Overlay.Rect), never from where it was meant to go.
    void MoveBarClear(System.Collections.IList points,Action<bool> reply){
        if(!Floating){reply(true);return;}
        var h=new WindowInteropHelper(bubble).Handle;
        Func<ScreenArea,bool> clearOf=delegate(ScreenArea r){
            if(r==null)return false;
            foreach(System.Collections.IList p in points){
                if(r.Contains(Convert.ToDouble(p[0]),Convert.ToDouble(p[1])))return false;
            }
            return true;
        };
        // The pill and its shadow, in the window's physical pixels, moved by (dx, dy) device independent pixels.
        Func<double,double,ScreenArea> pill=delegate(double dx,double dy){
            var box=Overlay.Rect(h);
            if(box==null)return null;
            double scale=bubble.ActualWidth>0?box.W/bubble.ActualWidth:1;
            var inner=workBar.IsVisible?pillWidth+Theme.ShadowRoom.Left+Theme.ShadowRoom.Right:bubble.ActualWidth;
            return DisplayLayout.Middle(new ScreenArea(box.X+dx*scale,box.Y+dy*scale,box.W,box.H),bubble.ActualWidth,inner);
        };
        Action answer=delegate{reply(clearOf(pill(0,0)));};
        if(!barAside || reviewing || workTyping || dragArmed || bubble.IsMouseCaptureWithin){answer();return;}
        bool was=pillTop;
        Func<bool,ScreenArea> placed=delegate(bool top){
            pillTop=top;
            var at=DockAt(bubble.Width,bubble.ActualHeight);
            pillTop=was;
            return pill(at.X-bubble.Left,at.Y-bubble.Top);
        };
        bool next=clearOf(placed(false))?false:clearOf(placed(true))?true:was;
        if(next==was && !Gliding){answer();return;}
        pillTop=next;
        PositionBar(answer);
    }
    // Where the companion goes now: docked at the top while idle, the pill's place while
    // Live or Drive works. Moves are eased (Glide); `done` runs once the companion has stopped.
    void PositionBar(){PositionBar(null);}
    void PositionBar(Action done){
        bool pill=workBar!=null && workBar.Visibility==Visibility.Visible;
        double height=pill?Theme.PillHeight+Theme.ShadowRoom.Top+Theme.ShadowRoom.Bottom:bubble.ActualHeight;
        var at=DockAt(bubble.Width,height);
        Glide(at.X,at.Y,pill?pillWidth:Theme.CompanionWidth,1,done);
    }
    // The self-test: let any move end, then wait for layout.
    async Task PillSettled(){
        for(int i=0;i<60 && Gliding;i++)await Task.Delay(16);
        GlideFinish();
        await Dispatcher.Yield(DispatcherPriority.ApplicationIdle);
    }
    void ChooseMode(){ChooseMode(actionMode);}
    void ChooseTarget(){ChooseTarget(target);}
    void ChooseMode(UIElement at){
        if(Demo){Restore();Edit();return;}
        var menu=new ContextMenu();
        foreach(int i in Enumerable.Range(0,Modes.Length)){
            var item=new MenuItem{Header=ModeNames[i],IsChecked=i==mode};
            item.Click+=delegate{if(i==1)WalkKeepGuide();SetMode(i);UpdateFloat();};menu.Items.Add(item);
        }
        menu.PlacementTarget=at;menu.IsOpen=true;
    }
    void ChooseTarget(UIElement at){
        if(Demo){Restore();Edit();return;}
        var menu=new ContextMenu{MaxHeight=410};
        var find=new MenuItem{Header="Find an app",InputGestureText="Ctrl + K",IsEnabled=CanFindApp()};
        find.Click+=delegate{FindApp();};
        menu.Items.Add(find);menu.Items.Add(new Separator());
        string identity=Scope.SelectedIndex>0?identities[Scope.SelectedIndex]:"";
        Apps();
        Scope.SelectedIndex=identities.IndexOf(identity);
        UpdateFloat();
        AddWatchChoice(menu,identity);
        var labels=ScopeLabels();
        foreach(int i in Enumerable.Range(0,identities.Count)){
            string entry=Scope.Items[i].ToString().Replace("   ·   "," · ");
            var item=new MenuItem{Header=labels[i],IsChecked=i==Scope.SelectedIndex};
            if(entry!=labels[i])item.ToolTip=entry;   // the program name and number
            item.Click+=delegate{Scope.SelectedIndex=i;UpdateFloat();};menu.Items.Add(item);
        }
        menu.PlacementTarget=at;menu.IsOpen=true;
    }
    void ToggleTalk(){
        if(live || paused)return;
        if(recording)EndVoice();else if(speech==null){Expand(true);BeginVoice(false);}
    }
    async Task SubmitBar(){
        if(speech!=null || reviewing || replacing || paused || previewCancel!=null || String.IsNullOrWhiteSpace(draft.Text))return;
        workTyping=false;
        if(Busy){
            if(CorrectTask(draft.Text))return;  // a change of the running task (features/Correction.cs)
        }
        // Live and in-place corrections have their own limits. Validate a
        // replacement before stopping the task it would replace.
        string submitted=draft.Text;
        if(Busy && HoldPrivateReply(submitted))return;
        if(submitted.Trim().Length>3000){
            workTyping=Busy;
            draftWarning.Text=Busy?"No replacement sent. Shorten your task to 3,000 characters or fewer.":
                "Nothing sent. Shorten your task to 3,000 characters or fewer.";
            draftWarning.Visibility=Visibility.Visible;
            Expand(true);
            return;
        }
        if(Busy){
            replacing=true;Stop();
            try{while(Busy)await Task.Delay(50);}finally{replacing=false;}
            if(draft.Text!=submitted)return; // Edits made during Stop need a new Enter.
        }
        if(!closing && Floating){Remember(submitted);await Run();}
    }
    void Compact(){
        if(WorkspaceHolds(Compact))return;
        if(Prefs.Visibility==Visibility.Visible || reviewing)return;
        if(bubble==null)CreateCompanion();
        PositionBar();bubble.Show();SetWindowDisplayAffinity(new WindowInteropHelper(bubble).Handle,Demo?0u:0x11u);win.Hide();bubble.Activate();Expand(true);
        WarmSoon();   // Live from here starts on a worker that has loaded (features/WarmWorker.cs)
        if(cfg.OfflineSpeech && speechHelper==null)PrepareDictation();
    }
    // Hiding the companion keeps a hands-free session going; Esc, End and Stop end it.
    void HideCompanion(){
        EndVoice();Silence();ClearMark();
        if(Busy){Expand(false);return;}
        bubble.Hide();
    }
    void Expand(bool open){
        expanded=open;
        chevron.ToolTip=open?"Collapse details":"Show details";
        System.Windows.Automation.AutomationProperties.SetName(chevron,(string)chevron.ToolTip);
        chevron.Content=open?"\uE70E":"\uE70D";panel.Visibility=Show(open);UpdateFloat();
        if(open && !barAside){draft.Focus();draft.CaretIndex=draft.Text.Length;}   // never while Live or Drive acts
    }
    void Caption(string text){
        if(caption==null)return;
        caption.Text=text;caption.ToolTip=text;
        optionsRule.Visibility=Show(!String.IsNullOrEmpty(text) && text!="Ready");
    }
    void SyncDraft(){
        if(draft==null || draft.Text==Prompt.Text)return;
        syncing=true;draft.Text=Prompt.Text;draft.CaretIndex=draft.Text.Length;syncing=false;
    }
    void UpdateFloat(){
        UpdateAskKey();
        if(bubble==null || closing)return;
        SyncDraft();
        Caption(Captioned(paused?"Paused":recording?"Listening":Busy?currentTask:lastError!=""?"Problem":cancelled?"Stopped":finished?"Done":"Ready",
            paused?StateAttention:recording?StateListening:Busy?StateBusy:lastError!=""?StateAttention:StateIdle));
        // Live: the dot, the state and Stop take the signal colour; Stop is the one filled button.
        halt.Visibility=Show(Busy || paused || previewCancel!=null);
        barPause.Visibility=PauseTask.Visibility;barPause.Content=PauseTask.Content;barPause.IsEnabled=PauseTask.IsEnabled;
        draft.IsEnabled=listen.IsEnabled=!paused && !(Busy && cancelled) && previewCancel==null;
        UpdateSubmit();
        Ui.Role(submit,Busy || paused?Ui.RolePlain:Ui.RolePrimary);
        Ui.Paint(liveDot,Shape.FillProperty,Busy?Token.Signal:Token.InkFaint);
        Ui.Paint(caption,TextBlock.ForegroundProperty,Busy?Token.Signal:Token.InkSoft);
        actionMode.Content=Demo?"Offline demo":ModeNames[mode]+"  ⌄";
        string scope=(Scope.SelectedItem??"Choose app").ToString().Split('·')[0].Trim();
        target.Content=Demo?scope:(scope.Length>17?scope.Substring(0,16)+"…":scope)+"  ⌄";
        target.ToolTip=Demo?"The offline demo uses a simulated screen":"Choose the app to share";
        actionMode.IsEnabled=target.IsEnabled=!Busy && !paused && !Demo;
        result.Text=lastError!=""?lastError:response;openReply.Visibility=Show(result.Text.Length>0);
        System.Windows.Automation.AutomationProperties.SetHelpText(openReply,result.Text);
        watermark.Text=Busy?"Change the task":finished?"Ask a follow-up":"Ask Jump Master";
        if(recording)Ui.Paint(listen,Control.BackgroundProperty,Token.Line);else listen.Background=Brushes.Transparent;
        // One voice button: Live when a Live key is saved, the microphone for dictation otherwise.
        listen.Visibility=Show(!LiveReady || recording);
        LiveControls();LiveBarShow();ShowWorkBar();
        string action=liveOn?"Send to Live":Busy?"Change task":"Send";
        submit.ToolTip=action+" (Enter). Shift + Enter starts a new line.";
        System.Windows.Automation.AutomationProperties.SetName(submit,action);
    }
}

static class ScreenPoint {
    public static Point ToPoint(this System.Drawing.Point p){return new Point(p.X,p.Y);}
}
