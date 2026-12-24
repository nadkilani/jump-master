using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;
using Path = System.IO.Path;
using Forms = System.Windows.Forms;
using System.Threading;

partial class Desktop {
    static readonly string Root = AppDomain.CurrentDomain.BaseDirectory;
#if DESKTOP_PREVIEW
    static readonly bool DesktopPreview=true;
#else
    static readonly bool DesktopPreview=false;
#endif
    // Kept from Freefall PC on purpose: saved settings and keys stay readable after the rename,
    // and the single-instance names below still find a running older build (FullAccess.cs repeats them).
    static readonly string Folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        DesktopPreview?"JumpMasterDesktopPreview":"FreefallPC");
    static readonly string FileName = Path.Combine(Folder,"settings.dat");
    static readonly string[] Vendors = {"fake","openai","anthropic","gemini","openrouter","ollama","lmstudio","controls","deepseek","vercel","openai-compatible","chatgpt"};
    static readonly string[] Names = {"Offline demo","OpenAI","Anthropic","Google Gemini","OpenRouter","Ollama","LM Studio","Local commands","DeepSeek","Vercel AI Gateway","Custom server","ChatGPT plan (Codex CLI)"};
    const string GeminiDefault="gemini-3.5-flash";
    static readonly string[] Models = {"demo","gpt-4.1-mini","claude-sonnet-5-5",GeminiDefault,"google/gemini-2.5-flash","qwen3-vl:8b","","controls","deepseek-flash","","","default"};
    static readonly string[] Modes = {"dry-run","guide","background","drive"};
    static readonly string LoginLink = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Startup),"Jump Master.lnk");
    bool closing;
    Window consentWindow;
    static EventWaitHandle wake;
    static Mutex unique;
    Profile cfg = new Profile();
    readonly JavaScriptSerializer json = new JavaScriptSerializer();
    readonly Window win;
    readonly bool testing;
    int mode;
    Process worker;
    bool cancelled, failed, finished;
    readonly List<string> identities = new List<string>();
    readonly Forms.NotifyIcon tray = new Forms.NotifyIcon();
    static Visibility Show(bool yes) { return yes ? Visibility.Visible : Visibility.Collapsed; }
    bool Demo { get {return cfg.Vendor==0;} }
    bool Busy { get {return worker!=null;} }
    string Current { get {return Names[cfg.Vendor];} }

    [STAThread] static int Main(string[] args) {
        if(args.Length==1 && args[0]=="--project-reader")return ProjectReader.Child();
        bool test = args.Contains("--check-session") || args.Contains("--check-live") || args.Contains("--check") || args.Contains("--check-voice");
        try {
            int handed;
            if(!test && !DesktopPreview && FullAccessStart(args,out handed))return handed;
            if(!test) {
                bool first;
                string suffix=System.Security.Principal.WindowsIdentity.GetCurrent().User.Value;
                if(DesktopPreview)suffix+=".DesktopPreview";
                wake=new EventWaitHandle(false,EventResetMode.AutoReset,@"Local\FreefallPC.Open."+suffix);
                unique=new Mutex(true,@"Local\FreefallPC.Instance."+suffix,out first);
                if(!first){wake.Set();return 0;}
            }
            Application app = new Application();
            Desktop d = new Desktop(test);
            app.MainWindow=d.win;
            d.win.Show();
            if (test) {
                d.win.Dispatcher.BeginInvoke(new Action(async delegate {
                    try {
                        if(args.Contains("--check-session")){
                            await d.CheckContinuous();app.Shutdown(0);return;
                        }
                        if(args.Contains("--check-live")){
                            await d.CheckLive();app.Shutdown(0);return;
                        }
                        if(args.Contains("--check-voice")){
                            await d.CheckVoice();
                            app.Shutdown(0);return;
                        }
                        if(args.Contains("--practice-test")){
                            await d.CheckPractice();app.Shutdown(0);return;
                        }
                        await d.SelfTest();
                        app.Shutdown(0);
                    } catch(Exception e) { CheckFailed(e); app.Shutdown(1); }
                }), System.Windows.Threading.DispatcherPriority.ApplicationIdle);
            } else {
                ThreadPool.RegisterWaitForSingleObject(wake,(o,t)=>d.win.Dispatcher.BeginInvoke(new Action(d.Restore)),null,-1,false);
                if(args.Contains("--tray"))d.win.Hide();
            }
            return app.Run();
        } catch(Exception e) {
            if(test) CheckFailed(e);
            else MessageBox.Show(e.Message,"Jump Master");
            return 1;
        }
    }
    // A PNG of a window's content on its background, with the main window's padding around it.
    void Snapshot(string name,Window source=null) {
        SaveSnapshot(name,source??win,1);
        if(SitePictures.Contains(name))SaveSnapshot(name+"-2x",source??win,2);   // features/SitePictures.cs
    }
    static void SaveSnapshot(string name,Window source,int scale) {
        source.UpdateLayout();
        FrameworkElement surface=(FrameworkElement)source.Content;
        var pad=Theme.WindowPad;
        var image=new RenderTargetBitmap((int)(surface.ActualWidth+pad.Left+pad.Right)*scale,(int)(surface.ActualHeight+pad.Top+pad.Bottom)*scale,96*scale,96*scale,PixelFormats.Pbgra32);
        var visual=new DrawingVisual();
        using(var pen=visual.RenderOpen()){
            pen.DrawRectangle(Theme.Current.Ground,null,new Rect(0,0,image.PixelWidth,image.PixelHeight));
            // Exclude offscreen scroll content and shadows from the scaling calculation.
            var offset=VisualTreeHelper.GetOffset(surface);
            var bounds=new Rect(offset.X,offset.Y,surface.ActualWidth,surface.ActualHeight);
            var brush=new VisualBrush(surface){ViewboxUnits=BrushMappingMode.Absolute,Viewbox=bounds,Stretch=Stretch.None,AutoLayoutContent=false};
            pen.DrawRectangle(brush,null,new Rect(pad.Left,pad.Top,bounds.Width,bounds.Height));
        }
        image.Render(visual);
        var png=new PngBitmapEncoder(); png.Frames.Add(BitmapFrame.Create(image));
        using(var file=File.Create(name+".png")) png.Save(file);
    }
    Desktop(bool test,bool workspaceOnly=false) {
        testing=test;
        Theme.Install(Application.Current.Resources);
        using(var x=typeof(Desktop).Assembly.GetManifestResourceStream("Main.xaml"))
            win=(Window)XamlReader.Load(x);
        // The window's styles serve every window: the companion, dialogs, menus, tooltips and marks.
        foreach(System.Collections.DictionaryEntry style in win.Resources)Application.Current.Resources[style.Key]=style.Value;
        if(workspaceOnly)return;
        if(DesktopPreview)win.Title+=" (preview)";
        Bind();
        StyleCore();
        if(!test)SettingsFile.Recover(FileName);   // never the self-test: this is the person's own folder
        if(!test && File.Exists(FileName)) try {
            var data=ProtectedData.Unprotect(File.ReadAllBytes(FileName),null,DataProtectionScope.CurrentUser);
            var profile=json.Deserialize<Profile>(Encoding.UTF8.GetString(data));
            if(profile.Vendor>=0 && profile.Vendor<Vendors.Length && profile.Models.Length>=7 && profile.Keys.Length>=7){
                Array.Resize(ref profile.Models,Vendors.Length);Array.Resize(ref profile.Keys,Vendors.Length);
                if(profile.Shortcut<0 || profile.Shortcut>3)profile.Shortcut=0;
                if(profile.OpenChoice<0 || profile.OpenChoice>=OpenChoices.Length)profile.OpenChoice=0;
                if(profile.Mode<0 || profile.Mode>=Modes.Length)profile.Mode=3;
                if(profile.SharedSeen==null)profile.SharedSeen=new string[0];
                profile.Models[7]="controls";cfg=profile;
            }
        } catch {MessageBox.Show("Could not read the saved settings, so Jump Master starts with the offline demo.","Jump Master");}
        CoreSettings();
        CoreEvents();
        Settings.Click += delegate { if(Home.IsVisible) Edit(); else ReturnHome(); };
        Provider.Click += delegate {Edit();};
        Scope.SelectionChanged+=delegate{ShowScope();RememberScope();ClearMark();Raise(ScopeChanged);};
        Save.Click += delegate { Store(); };
        Cancel.Click += delegate { ReturnHome(); };
        Prompt.TextChanged += delegate { Hint.Visibility=Show(Prompt.Text.Length==0);SyncDraft(); };
        // Start Live; End while Live runs or starts; Stop while a typed task runs or is paused.
        Go.Click += delegate {
            if(liveOn || livePending)StartOrEndLive();
            else if(Busy || paused || taskLive || previewCancel!=null)Stop();
            else if(DemoDone)NewChat();
            else if(keyChecking)CancelKeyCheck();
            else if(OfflineStart)OpenKeyPage();   // features/FirstKey.cs
            else StartOrEndLive();
        };
        SendTask.Click += async delegate { if(!Busy && !paused){Remember(Prompt.Text);await Run();} };
        Prompt.KeyDown += async (s,e)=>{
            if(e.Key!=System.Windows.Input.Key.Enter || System.Windows.Input.Keyboard.Modifiers!=System.Windows.Input.ModifierKeys.None)return;
            e.Handled=true;
            if(!e.IsRepeat && !Busy && !paused){Remember(Prompt.Text);await Run();}
        };
        // Before a key is saved the first example is not shown; the demo is in the tray menu.
        TryFirst.Click += delegate { TryRequest(Unquoted(TryFirst)); };
        TrySecond.Click += delegate {
            if(OfflineStart){if(!PracticeBusy()){Restore();Edit();}}
            else TryRequest(Unquoted(TrySecond));
        };
        win.PreviewKeyDown += async (s,e)=>{
            if(e.Key==System.Windows.Input.Key.Enter && System.Windows.Input.Keyboard.Modifiers==System.Windows.Input.ModifierKeys.Control && !Busy && Home.IsVisible){
                e.Handled=true;Remember(Prompt.Text);await Run();
            }
            if(e.Key==System.Windows.Input.Key.Escape) {
                var choice=System.Windows.Input.Keyboard.FocusedElement as ComboBox;
                if(choice!=null && choice.IsDropDownOpen){choice.IsDropDownOpen=false;e.Handled=true;return;}
                if(Prefs.IsVisible){e.Handled=true;if(!ClearSettingsSearch())ReturnHome();return;}
                ClearMark(); Silence();
            }
        };
        ModeMenu.Click += delegate { ChooseMode(ModeMenu); };
        AppMenu.Click += delegate { ChooseTarget(AppMenu); };
        Clear.Click += delegate { NewChat(); };
        win.SourceInitialized += delegate { NativeSetup(); };
        // Follow Windows: light or dark (and the accent colour, for look C) when the setting changes.
        if(!test) Microsoft.Win32.SystemEvents.UserPreferenceChanged += (s,e)=>win.Dispatcher.BeginInvoke(new Action(delegate{
            if(e.Category!=Microsoft.Win32.UserPreferenceCategory.General && e.Category!=Microsoft.Win32.UserPreferenceCategory.Color)return;
            Theme.Use(Theme.Startup()); Chrome(win); if(bubble!=null)UpdateFloat();
        }));
        win.StateChanged += delegate { if(win.WindowState==WindowState.Minimized && !testing) win.Hide(); };
        win.Closed += delegate { closing=true; Raise(AppClosing); Stop(); Cleanup(); tray.Dispose(); };
        RunInits();
        BuildSettings();
        Back();
        foreach(var problem in initErrors)Add("Issue","A feature could not start. "+problem);
        if(!testing) {
            tray.Icon=System.Drawing.Icon.ExtractAssociatedIcon(Forms.Application.ExecutablePath);
            tray.Text=win.Title; tray.Visible=true;
            tray.DoubleClick+=delegate{Restore();};
            var menu=new Forms.ContextMenuStrip();
            menu.Items.Add("Open Jump Master",null,delegate{Restore();});
            // The demo is offered only before a key is saved: the first screen has one action.
            var demoItem=new Forms.ToolStripMenuItem("Run the demo",null,async delegate{Restore();await RunDemo();});
            menu.Items.Add(demoItem);
            menu.Opening+=delegate{demoItem.Visible=OfflineStart && !Busy && !paused;};
            trayOpenItem=menu.Items.Add("Open companion",null,delegate{if(workspaceOpen || Summoned())Compact();}) as Forms.ToolStripMenuItem;
            if(trayOpenItem!=null)trayOpenItem.ShortcutKeyDisplayString=summon;
            menu.Items.Add("Stop task",null,delegate{Stop();});
            foreach(var item in trayItems){var click=item.Item2;menu.Items.Add(item.Item1,null,delegate{click();});}
            menu.Items.Add("Exit",null,delegate{win.Close();});
            tray.ContextMenuStrip=trayMenu=menu;
        }
    }
    static readonly string[] ModeNames={"Dry run","Guide","Background","Drive"};
    // Background and Drive click and type; Dry run and Guide do not.
    static bool Acting(int m){return m>=2;}
    // Roles for the buttons declared in Main.xaml (Ui.Role).
    void StyleCore(){
        Ui.Large(Ui.Role(Go,Ui.RolePrimary)); Ui.Role(Save,Ui.RolePrimary); Ui.Role(Cancel,Ui.RoleSecondary);
        Ui.Large(Ui.Role(MuteLive,Ui.RoleSecondary)); Ui.Large(PauseTask);
        MuteLive.FontWeight=PauseTask.FontWeight=FontWeights.Medium;
        foreach(var b in new[]{Provider,ModeMenu,AppMenu,Clear,TryFirst,TrySecond,NoKeyFirst,SeeAll})Ui.Role(b,Ui.RolePlain);
        // The footer's choices: plain words, a little heavier than the line they sit on.
        foreach(var b in new[]{Provider,ModeMenu,AppMenu}){b.FontWeight=FontWeights.Medium;b.MinHeight=Theme.FootHeight;}
        foreach(var b in new[]{TryFirst,TrySecond,NoKeyFirst}){b.FontSize=Theme.SizeField;b.Padding=Theme.TryPad;b.MinHeight=0;}
        // The activity sits at the top of its row, as high as the whole rows it shows (SnapFeed).
        Scroll.VerticalAlignment=VerticalAlignment.Top;
        Home.SizeChanged+=delegate{SnapFeedLater();};
        Feed.SizeChanged+=delegate{SnapFeedLater();};
        // Clear activity ends the row of links under the activity, on the field's right edge.
        Clear.Padding=Theme.LinkPad;
        Ui.AsGlyph(Ui.Role(Settings,Ui.RolePlain),"Settings");
        Ui.Paint(Settings,Control.ForegroundProperty,Token.InkSoft);
        Ui.AsGlyph(Ui.Role(Mic,Ui.RolePlain),"Hold to talk");
        Ui.AsGlyph(Ui.Role(SendTask,Ui.RoleSecondary),"Run it (Enter)");
        SendTask.Padding=Theme.NoBorder;SendTask.MinWidth=SendTask.MinHeight=0;SendTask.Width=SendTask.Height=Theme.SendSize;
        Prompt.Resources["RadiusControl"]=Theme.RadiusSurface;
        ModeMenu.ToolTip="Choose how Jump Master helps";
        MuteLive.ToolTip="Mute or unmute the microphone";
        TryFirst.ToolTip=TrySecond.ToolTip="Put this in the task field";
        SeeAll.ToolTip="What you can ask";SeeAll.FontSize=Theme.SizeSmall;SeeAll.Padding=Theme.NoBorder;SeeAll.MinHeight=0;
    }
    // The home screen's two example requests (Main.xaml TryBlock). A click puts one in the field.
    // What the button says, not what it would say now: the mode or the page in front may have changed since.
    static string Unquoted(Button b){return ((string)b.Content).Trim('\u201C','\u201D');}
    static string Quoted(string s){return "\u201C"+s+"\u201D";}
    string ExampleTask(bool first){
        if(cfg.Vendor==7)return first?"List controls":"Find controls save";
        return ExamplePair()[first?0:1];   // features/ExampleList.cs
    }
    void TryRequest(string text){
        if(Busy || paused)return;
        // The first-key screen can keep the editor unbuilt until the first suggestion.
        Prompt.ApplyTemplate();
        Prompt.Focus();
        if(Prompt.Text==text){Prompt.Select(text.Length,0);return;}
        // Treat the example as one editable replacement, including in the undo stack.
        Prompt.BeginChange();
        try{Prompt.SelectAll();Prompt.SelectedText=text;}
        finally{Prompt.EndChange();}
        Prompt.Select(Prompt.Text.Length,0);
    }
    bool OfflineStart{get{return Demo && !LiveReady && !liveOn && !livePending;}}
    // A demo run from the first screen: while it runs and after it ends, its result takes
    // the key screen's place until Add your key (NewChat) or Back.
    bool demoRan;
    // A task that is not the demo or Live ended: its outcome in one line is the heading
    // (features/TaskReport.cs, OutcomeHeading) until the activity is cleared or a task starts.
    string doneHeading;
    bool DemoDone{get{return OfflineStart && demoRan && !Busy && !paused && !taskLive && previewCancel==null;}}
    async Task RunDemo(){
        if(PracticeBusy() || !OfflineStart)return;
        if(!String.IsNullOrWhiteSpace(Prompt.Text)){
            Add("Demo","Finish or clear your draft before starting the demo.");
            return;
        }
        try{await Run();}catch(Exception e){Add("Issue",e.Message);}
    }
    // The talk shortcut as text (Native.cs RegisterTalk), shown beside Start Live when a Live key is set.
    string talkKeys="";
    const string IdleStatus="Nothing shared yet";
    // Live: the status line, its dot, the level meter and the End or Stop button take the signal
    // colour. Nothing else does. (`live` is the hands-free session, HandsFree.cs.)
    bool taskLive, activity;
    // "Clear activity" is there only when there is activity and nothing runs. After the demo
    // Add your key does the same.
    void ShowClear(){Clear.Visibility=Show(activity && !taskLive && !liveOn && !livePending && !DemoDone);ShowLinks();}
    // The row of links under the activity: there when one of its links is, never during Live.
    void ShowLinks(){
        DoneLinks.Visibility=Show(!liveOn && DoneLinks.Children.OfType<UIElement>().Any(c=>c.Visibility==Visibility.Visible));
    }
    // The window keeps one height (Main.xaml) before, during and after a task and during
    // Live, so nothing jumps between states: the activity scrolls and shows whole rows.
    void FitFeed(bool activityShown){
        SnapFeedLater();
    }
    // The activity's own row of the home grid (Main.xaml row 5), less its margin.
    double FeedRoom(){
        return Math.Max(0,Home.RowDefinitions[5].ActualHeight-Scroll.Margin.Top-Scroll.Margin.Bottom);
    }
    void SnapFeedLater(){
        win.Dispatcher.BeginInvoke(System.Windows.Threading.DispatcherPriority.Loaded,new Action(SnapFeed));
    }
    // The activity shows whole rows only: its viewport is as high as the rows that fit, so no
    // row is cut in half at the top or bottom. While a task runs or Live is on it shows the
    // newest rows, scrolled to the end; a finished result reads from its first row, scrolled
    // to the top, and the rest is a scroll away.
    void SnapFeed(){
        if(Scroll.Visibility!=Visibility.Visible){Scroll.ClearValue(FrameworkElement.HeightProperty);return;}
        bool fromTop=!Busy && !liveOn && !taskLive;
        double room=FeedRoom(), sum=0;
        int count=Feed.Children.Count;
        for(int k=0;k<count;k++){
            var row=Feed.Children[fromTop?k:count-1-k] as FrameworkElement;
            if(row==null || row.Visibility!=Visibility.Visible)continue;
            double h=row.ActualHeight+row.Margin.Top+row.Margin.Bottom;
            if(sum+h>room+0.5)break;
            sum+=h;
        }
        // Not even the newest row fits whole: it is shown from its start, cut at the bottom.
        if(sum<=0)Scroll.ClearValue(FrameworkElement.HeightProperty);
        else if(Double.IsNaN(Scroll.Height) || Math.Abs(Scroll.Height-sum)>0.5)Scroll.Height=sum;
        if(fromTop)Scroll.ScrollToHome();else Scroll.ScrollToEnd();
    }
    void SetLive(bool on){
        taskLive=on;ShowHome();
    }
    // The home screen for its state (Main.xaml): before you start, a typed task (running,
    // paused or done) or Live. One filled button: Start Live, or Stop in the signal colour.
    void ShowHome(){
        if(PlaybookButton!=null)PlaybookButton.Visibility=Show(cfg.Vendor==7 || teaching || replaying);
        if(deskButton!=null)deskButton.Visibility=Show(!OfflineStart);   // features/Desks.cs
        if(Go==null)return;
        // The first screen has no other pages in its header, unless notes were saved here before.
        AskLocal.Visibility=Show(!OfflineStart);
        WorkspaceButton.Visibility=Show(!OfflineStart || File.Exists(Path.Combine(Folder,"workspace.dat")));
        // Live from the moment the microphone opens (a start still waiting on the first-time
        // dialog is not Live yet); Go ends a start under way either way (Go.Click).
        bool liveNow=liveOn, task=Busy || paused || taskLive || previewCancel!=null, stop=liveNow || task;
        UpdateAskKey();
        bool hot=taskLive || liveNow;
        LiveMeter.Visibility=Show(liveOn && !liveMuted);
        ShowPracticeButton();
        ShowDueHome();   // features/DueHome.cs
        bool demoDone=DemoDone;
        Headline.Text=liveNow?liveWord:Busy && cancelled?(paused?"Pausing":"Stopping"):paused?"Paused":task?(OfflineStart?"Running demo":"Working"):
            demoDone?(cancelled?"Demo stopped":failed?"Demo did not finish":"Demo finished"):
            doneHeading!=null && !keyChecking?doneHeading:
            keyChecking?"Checking your key":OfflineStart?"Add your Gemini key":keyReady && LiveReady && !activity?KeyReady:"What do you want done?";
        Headline.ToolTip=doneHeading!=null && Headline.Text==doneHeading?doneHeading:null;
        Hint.Text=Demo?"Typed tasks use a fixed example":cfg.Vendor==7?"Ctrl + L to list controls":"Or type it here, or drop a file";
        // During Live: the last thing heard. The reply too only when it is not spoken aloud.
        bool heard=SaidYou.Text.Length>0, replied=(liveRestTold || !cfg.LiveSpeak) && SaidReply.Text.Length>0;
        SaidYou.Visibility=Show(heard);
        SaidReply.Visibility=Show(replied);
        Said.Visibility=Show(liveNow && (heard || replied));
        // No label column on screen: who said it is the line's accessible name.
        System.Windows.Automation.AutomationProperties.SetName(SaidYou,"You: "+SaidYou.Text);
        System.Windows.Automation.AutomationProperties.SetName(SaidReply,"Jump Master: "+SaidReply.Text);
        // During Live the activity is plain lines at the heading's edge, with no rules (Ui.Plain).
        Ui.Plain(Feed,liveNow);
        // With no key saved the key field takes the task field's place (features/FirstKey.cs),
        // except while the demo runs and after it, when its result replaces the key screen.
        bool keyFirst=OfflineStart && !task && !demoDone;
        // Nothing can be typed while a task runs (Prompt is disabled; changes go through the
        // companion, a question has its own box), and after the demo adding a key is the next step: the
        // field gives its room to the activity then. It stays while paused, where the draft waits.
        bool running=task && !paused;
        TaskField.Visibility=Show(!liveNow && !keyFirst && !running && !demoDone);
        KeyBlock.Visibility=Show(keyFirst);
        // The first screen is one action: no footer facts, no examples, one quiet link.
        // The footer stays while the test log is on, because its "Test log on" line must
        // never be out of sight (features/TestLog.cs).
        Foot.Visibility=Show(!keyFirst || cfg.TestLog);
        bool fresh=!activity && !task && !liveNow;
        homeFresh=fresh;ShowExamples();
        Scroll.Visibility=Show(!fresh);
        FitFeed(!fresh && !liveNow);
        // Before you start the buttons sit under the heading; during Live, under the activity.
        Grid.SetRow(StartRow,liveNow?6:2);
        StartRow.Margin=liveNow?Theme.LiveStartGap:Theme.StartGap;
        GoText.Text=stop?"Stop":demoDone?"Add your key":keyChecking?"Stop check":OfflineStart?"Get a free key":LiveReady?"Start Live":"Set up Live";
        Go.ToolTip=demoDone?"Clear the demo and add a Gemini key":OfflineStart && !stop && !keyChecking?"Open Google AI Studio in your browser":GoText.Text;
        GoGlyph.Visibility=Show(!stop && !OfflineStart);
        Go.Padding=stop?Theme.LargeTextPad:Theme.LargePad;
        Ui.Role(Go,stop?Ui.RoleLive:Ui.RolePrimary);
        System.Windows.Automation.AutomationProperties.SetName(Go,GoText.Text);
        MuteLive.Visibility=Show(liveOn);
        MuteLive.Content=liveMuted?"Unmute":"Mute";NameMicButton(MuteLive);
        // One hint beside the button: the talk shortcut, why Live cannot start yet, or how to stop.
        // How to stop is said during the first Live session only: the companion says it too.
        Hotkey.Text=liveNow?(ConnectionStep!=""?ConnectionStep:LiveFirstSession?"Esc twice stops everything":""):task || keyChecking || demoDone?"":OfflineStart?(keyAsked?KeyOpened:KeyFree):LiveReady?talkKeys:"Needs a Gemini or OpenAI key";
        ShowExamplesTitle();
        ExamplesTitle.Visibility=TryFirst.Visibility=Show(!OfflineStart);
        NoKeyBlock.Visibility=Show(OfflineStart && (undoCard==null || undoCard.Visibility!=Visibility.Visible));
        Ui.Paint(TrySecond,Control.ForegroundProperty,OfflineStart?Token.InkSoft:Token.Ink);
        TrySecond.FontSize=OfflineStart?Theme.SizeBody:Theme.SizeField;
        TrySecond.ToolTip=OfflineStart?"Choose OpenAI, Anthropic, a local model or another service in Settings":"Put this in the task field";
        // The footer is one short line: the app in words (it opens the app list), then what is
        // shared. While a task runs or Live is on the status line names the app instead. The
        // service and the mode are not repeated here (Settings, the companion, the first-time dialog).
        AppMenu.Visibility=Show(!liveNow && !Busy && !taskLive);
        Dot.Visibility=Show(hot);
        Ui.Paint(Dot,Shape.FillProperty,hot?Token.Signal:Token.InkFaint);
        Ui.Paint(Status,TextBlock.ForegroundProperty,hot?Token.Signal:Token.InkSoft);
        ShowClear();
    }
    void Back(){
        Secret.Clear(); Prefs.Visibility=Visibility.Collapsed; Home.Visibility=Visibility.Visible;
        Provider.IsEnabled=true;
        ModeMenu.IsEnabled=AppMenu.IsEnabled=!Demo;
        Apps(); SetMode(Demo?0:cfg.Mode);
        Forget(); Feed.Children.Clear(); activity=false; demoRan=false; doneHeading=null; keyReady=false; Raise(HomeReset);
        // No "Ready" row: the Try block says what a first task looks like.
        SetLive(false);
        Status.Text=IdleStatus;
        shownDemo=Demo;
    }
    // Back from Settings: the mode, the scope, the activity and recent context stay. Only a
    // switch into or out of the offline demo starts the home screen again.
    bool shownDemo;
    void ReturnHome(){
        if(Demo!=shownDemo){Back();return;}
        Secret.Clear(); Prefs.Visibility=Visibility.Collapsed; Home.Visibility=Visibility.Visible;
        Provider.IsEnabled=true;
        ModeMenu.IsEnabled=AppMenu.IsEnabled=!Demo;
        Apps(); SetMode(Demo?0:walkBack>=0 || formBack>=0?mode:cfg.Mode);   // a walkthrough stays in Guide, a paused form in Background
        if(!Busy && !paused && !liveOn)Status.Text=IdleStatus;
        ShowHome();
        UpdateFloat();
    }
    void SetMode(int n,bool remember=true){
        if(n<0 || n>=Modes.Length)n=0;
        mode=n;
        if(WalkMode(n) || formBack>=0)remember=false;   // features/Walk.cs, features/Form.cs
        if(remember && !replaying && !Demo && cfg.Mode!=n){cfg.Mode=n;SaveProfile();}
        if(n!=1 && guideTargets.Count!=0)ForgetGuideTargets();
        ModeMenu.Content=ModeNames[mode];
        ShowExamplesTitle();   // one of them is for Drive
    }
    // The examples make way for the line that offers a web search: the window keeps its height, and
    // that line would leave their heading alone at its foot.
    bool homeFresh;
    // A line that offers something else takes their place: the web search, and the undo of files (not without a key,
    // where "Use another service" stands here).
    void ShowExamples(){
        TryBlock.Visibility=Show(homeFresh && (webCard==null || webCard.Visibility!=Visibility.Visible) &&
            (OfflineStart || undoCard==null || undoCard.Visibility!=Visibility.Visible));
    }
    // The heading over the two example requests (not shown before a key is saved).
    void ShowExamplesTitle(){
        ExamplesTitle.Text=cfg.Vendor!=7?"Try a task":
            Scope.SelectedIndex>0?"Try in the selected app":"Choose an app below to try these";
        SeeAll.Visibility=Show(!Demo && cfg.Vendor!=7);
        TryFirst.Content=Quoted(ExampleTask(true));
        TrySecond.Content=OfflineStart?"Use another service":Quoted(ExampleTask(false));
    }
    void ShowScope(){
        ShowExamplesTitle();
        var item=Scope.SelectedItem==null?"Choose app":AppTitle(Scope.SelectedIndex);
        AppMenu.Content=item;
        AppMenu.ToolTip="Choose the app to share or press Ctrl + K to find one";
        System.Windows.Automation.AutomationProperties.SetName(AppMenu,item);
    }
    // The scope list: the whole desktop first, then each display (with more than one), then
    // the open apps. The last choice is remembered; an app that has closed falls back to the
    // whole desktop.
    bool listing;
    void Apps(){
        listing=true;
        try{ListScopes();}finally{listing=false;}
        int keep=Demo?0:identities.IndexOf(cfg.ScopeIdentity??"");
        Scope.SelectedIndex=keep<0?0:keep;
        ShowScope();
    }
    void RememberScope(){
        int i=Scope.SelectedIndex;
        if(listing || replaying || Demo || i<0 || i>=identities.Count || cfg.ScopeIdentity==identities[i])return;
        cfg.ScopeIdentity=identities[i];SaveProfile();
    }
    void ListScopes(){
        Scope.Items.Clear(); identities.Clear(); identities.Add("");
        Scope.Items.Add(Demo?"Simulated screen":cfg.Vendor==7?"Choose one app":"Whole desktop"); Scope.SelectedIndex=0;
        if(Demo)return;
        AddScreens();
        foreach(var entry in RunningApps()){
            Scope.Items.Add(entry.Item1);identities.Add(entry.Item2);
        }
    }
    List<Tuple<string,string>> RunningApps(){
        var apps=new List<Tuple<string,string>>();
        int selfId=Process.GetCurrentProcess().Id;
        foreach(var p in Process.GetProcesses()){
            using(p)try{
                // The practice launcher's self-test lists only the sample (features/PracticeLauncher.cs).
                if(practiceOnly && p.ProcessName!="JumpMasterPractice")continue;
                if(p.Id==selfId || p.MainWindowHandle==IntPtr.Zero ||
                    p.ProcessName.Equals("WindowsTerminal",StringComparison.OrdinalIgnoreCase) ||
                    // The frame of every Store app (Calculator, Settings): the client never shares it.
                    p.ProcessName.Equals("ApplicationFrameHost",StringComparison.OrdinalIgnoreCase)) continue;
                string id=p.Id+"-"+p.StartTime.ToFileTimeUtc();
                apps.Add(Tuple.Create(p.ProcessName+"   ·   "+p.Id+AppTags(p),id));
            } catch { }
        }
        return apps;
    }
    string Friendly(string message){
        if(!message.StartsWith("instant: "))return message;
        string line=message.Substring(9);
        if(!line.EndsWith(" (ok)"))return message;
        line=line.Substring(0,line.Length-5);
        string[] fields=line.Split(' ');
        if(fields[0]=="scroll" && fields.Length==5){
            int amount;
            if(Int32.TryParse(fields[4],out amount) && amount!=0)
                return (mode==0?"Would scroll ":"Scrolled ")+(amount>0?"down.":"up.");
        }
        return (mode==0?"Would run ":"Ran ")+line;
    }
    // What a row's label says. The internal labels stay ("Issue" is what features add).
    static string Shown(string label){
        switch(label){
            case "Issue": case "Voice": return "Problem";
            case "Request": return "Task";
            case "Action": return "Step";
            default: return label;
        }
    }
    void Add(string label,string message){
        if(label=="Issue" || label=="Voice"){lastError=message;if(Floating)Expand(true);}
        if(label=="Jump Master" || label=="Result" || label=="Preview" || label=="Plan" || label=="Action"){
            if(label=="Jump Master" || label=="Result" || label=="Preview")answer=message;
            if((label!="Result" && label!="Preview") || String.IsNullOrEmpty(response) || !response.StartsWith("Jump Master · "))
                response=Ui.Facts(label,message);
            if(Floating && label=="Jump Master" && !liveOn)Expand(true);   // Live replies never open the panel
            if(Busy && !expanded && (label=="Action" || label=="Plan"))Caption(Captioned(currentTask,StateBusy));
        }
        if(Floating && expanded)UpdateFloat();
        // Planned steps look planned. A demo task is marked as simulated once, on its own row.
        Feed.Children.Add(Ui.Row(Shown(label),message,Demo && label=="Request"?"Simulated":null,label=="Plan",label=="Jump Master"?Theme.Say:null));
        // A long Live session: the newest rows only.
        while(Feed.Children.Count>FeedRows)Feed.Children.RemoveAt(0);
        if(label!="Ready")activity=true;
        ShowHome();
        Scroll.ScrollToEnd();
    }
    const int FeedRows=300;
    string previous="", answer="";
    // Recent tasks and replies sent with the next task: the newest 2,000 characters, as the original's memory.
    const int ContextChars=2000;
    static string RecentContext(string before,string turn){
        string all=String.IsNullOrEmpty(before)?turn:before+"\n"+turn;
        return all.Length<=ContextChars?all:all.Substring(all.Length-ContextChars);
    }
    int epoch;
    void Forget(){
        previous=answer=lastError=response="";
        finished=failed=cancelled=false;
        epoch++;
        ClearMark();
    }
    void NewChat(){
        if(Busy || paused)return;
        Forget(); Prompt.Clear(); Feed.Children.Clear();activity=false;demoRan=false;doneHeading=null;ShowHome();Silence();UpdateFloat();
        Raise(ConversationCleared);
    }
    // The approval dialog: a heading, an optional fact line, what is shared, and two
    // buttons that say what they do. The safe one is the default and the bordered one.
    // The first-time dialog for an app (Run) has the app as its heading and no fact line.
    static string NameOf(params string[] parts){return String.Join(" ",parts.Where(p=>!String.IsNullOrWhiteSpace(p)).Select(p=>p.Trim()).Select(p=>".?!".IndexOf(p[p.Length-1])<0?p+".":p));}
    Window Approval(string task,string facts,string disclosure,string allow,out Button accept){
        var review=new Window{Title="Jump Master",Owner=Floating?bubble:win,ShowInTaskbar=false,
            WindowStartupLocation=WindowStartupLocation.CenterScreen,Width=Theme.DialogWidth,SizeToContent=SizeToContent.Height,
            ResizeMode=ResizeMode.NoResize,UseLayoutRounding=true};
        Ui.Paint(review,Window.BackgroundProperty,Token.Ground);Ui.Paint(review,Window.ForegroundProperty,Token.Ink);
        review.SetResourceReference(Window.FontFamilyProperty,"FontSans");review.FontSize=Theme.SizeBody;
        review.SourceInitialized+=delegate{Chrome(review);};
        var stack=new StackPanel{Margin=Theme.WindowPad};
        // The heading (the task, or the app for the first-time dialog), with the facts under it.
        var request=Ui.Text(task,Theme.SayLarge,Token.Ink);request.TextWrapping=TextWrapping.Wrap;request.TextTrimming=TextTrimming.None;
        stack.Children.Add(new ScrollViewer{MaxHeight=Theme.TaskMax,Content=request,VerticalScrollBarVisibility=ScrollBarVisibility.Auto});
        if(!String.IsNullOrEmpty(facts)){var factLine=Ui.FactLine(facts);factLine.Margin=Theme.NoteGap;stack.Children.Add(factLine);}
        var text=Ui.Text(disclosure,Theme.Body,Token.Ink);text.TextWrapping=TextWrapping.Wrap;text.TextTrimming=TextTrimming.None;text.Margin=Theme.Above;
        stack.Children.Add(text);
        var buttons=new StackPanel{Orientation=Orientation.Horizontal,HorizontalAlignment=HorizontalAlignment.Right};
        var cancel=Ui.Secondary(paused?"Stay paused":"Don\u2019t start",paused?"Stay paused":"Don\u2019t start this task",delegate{review.DialogResult=false;});
        cancel.IsCancel=true;cancel.IsDefault=true;cancel.Margin=Theme.After;
        accept=Ui.Primary(allow,allow,delegate{review.DialogResult=true;});
        buttons.Children.Add(cancel);buttons.Children.Add(accept);
        var foot=new Border{Child=buttons,BorderThickness=Theme.RuleAbove,Padding=Theme.ApprovalFootPad,Margin=Theme.ActionsRow};
        Ui.Paint(foot,Border.BorderBrushProperty,Token.Line);
        stack.Children.Add(foot);review.Content=stack;
        // The focus is on the safe button, so a screen reader says the window's name and that button: the name is what is asked.
        System.Windows.Automation.AutomationProperties.SetName(review,NameOf(task,facts,disclosure));
        review.Loaded+=delegate{cancel.Focus();};
        return review;
    }
    bool ApproveTask(string task,string facts,string disclosure,string allow){
        Button accept;
        var review=Approval(task,facts,disclosure,allow,out accept);
        // Ending hands-free closes a pending approval (HandsFree.cs, Disconnect).
        consentWindow=review;
        try{return review.ShowDialog()==true;}finally{consentWindow=null;}
    }
    // Who receives what Jump Master sees, in plain words: never a model id.
    static string ServiceWords(int vendor){
        switch(vendor){
            case 5: case 6: return "a model on this PC";   // Ollama, LM Studio
            case 10: return "the server you set";
            case 11: return "OpenAI";                      // ChatGPT plan
            default: return Names[vendor];
        }
    }
    // The first-time dialog's text: what Jump Master sees and does in the app, who receives
    // it (null: nothing leaves this PC), and how to stop. About 20 words.
    static string ConsentSentence(string app,bool acting,bool hears,string receivers){
        string does=acting?(hears?"hear you, see "+app+" and click and type in it.":"see "+app+" and click and type in it."):
            (hears?"hear you and see ":"see ")+app+". It will not click or type.";
        string goes=receivers==null?"Nothing it sees leaves this PC.":"What it "+(hears?"hears and sees":"sees")+" goes to "+receivers+".";
        return "Jump Master will "+does+" "+goes+" Esc twice stops.";
    }
    // The shared app in words ("Notepad"): the name the app gives itself, else its process
    // name. Never the process number. The first entry is the list's own words ("Whole desktop").
    readonly ConcurrentDictionary<string,string> appTitles=new ConcurrentDictionary<string,string>();
    string AppTitle(int index){
        if(index<0 || index>=Scope.Items.Count || index>=identities.Count)return "";
        string item=Scope.Items[index].ToString();
        return index==0?item:AppTitle(item,identities[index]);
    }
    // Any thread (features/FindApp.cs asks for many at once).
    string AppTitle(string item,string id){
        int cut=item.IndexOf("   ·   ",StringComparison.Ordinal);
        if(cut<0)return item;
        string title;
        if(appTitles.TryGetValue(id,out title))return title;
        title=item.Substring(0,cut);
        int pid;
        if(Int32.TryParse(id.Split('-')[0],out pid))try{
            using(var p=Process.GetProcessById(pid)){
                string named=(p.MainModule.FileVersionInfo.FileDescription??"").Trim();
                if(id==pid+"-"+p.StartTime.ToFileTimeUtc() && named.Length>0 && named.Length<=40 && !named.EndsWith(".exe",StringComparison.OrdinalIgnoreCase))title=named;
            }
        }catch(Exception){}
        if(appTitles.Count>200)appTitles.Clear();
        appTitles[id]=title;
        return title;
    }
    // Stop: ends hands-free listening, discards a paused task, or stops the running one.
    void Stop(){
        abortPlaybook=true;
        if(lessonWindow!=null)lessonWindow.Close();
        CloseWatch();
        if(previewCancel!=null){
            previewCancel.Cancel();
            if(consentWindow!=null)consentWindow.Close();
            if(previewWindow!=null)previewWindow.Close();
            Status.Text="Stopped";return;
        }
        if(chartCancel!=null){
            chartCancel.Cancel();
            if(live)Disconnect("");
            Status.Text="Stopping the Excel copy";return;
        }
        if(live){Disconnect("");return;}
        if(liveOn)CloseLive();   // Live: the microphone closes and what it kept goes at once (features/Live.cs)
        if(paused && consentWindow!=null)consentWindow.Close();
        paused=false;
        if(!Busy){WalkEnd();FormOver("Stopped. What was typed so far is still in the form.");cancelled=true;Status.Text="Stopped";response="";PauseState();return;}
        StopWorker();
    }
    // Ask the worker to stop (control op "stop"); kill it if it is still running
    // 1.5 s later. Closing the app kills at once. Killing stays the fallback in every path.
    void StopWorker(){
        var w=worker;
        if(w==null)return;
        cancelled=true;DismissReview();
        if(closing || !Send("stop")){Kill(w);return;}
        var timer=new System.Windows.Threading.DispatcherTimer{Interval=TimeSpan.FromMilliseconds(1500)};
        timer.Tick+=delegate{timer.Stop();if(worker==w)Kill(w);};
        timer.Start();
        PauseState();
    }
    static void Kill(Process w){
        try{ if(!w.HasExited)w.Kill(); }catch(InvalidOperationException){}
    }
    // Shows what the worker says until its output ends (-1), or until a worker that is kept for the next task is ready
    // for it: the exit code of this one. That line counts after a stop too, or a task that Esc twice ended goes on here for ever.
    async Task<int> HearWorker(TextReader from,bool keepAlive,bool liveRun,int runEpoch){
        string line;
        while((line=await from.ReadLineAsync())!=null){
            // A line that is not one JSON object is skipped: ending this loop would leave the worker running with Stop gone.
            Dictionary<string,object> data;
            try{data=json.Deserialize<Dictionary<string,object>>(line);}catch(ArgumentException){continue;}catch(InvalidOperationException){continue;}
            if(data==null)continue;
            object value;
            string kind=data.TryGetValue("kind",out value)?value as string:null;
            if(keepAlive && kind=="worker_ready")return data.TryGetValue("code",out value) && value is int?(int)value:0;
            // After a stop nothing more is shown, with one exception: End is how a Live
            // session finishes, and its report arrives after it (features/TaskReport.cs).
            if(epoch!=runEpoch || (cancelled && !(liveRun && kind=="task_report")))continue;
            Dispatch(data);
        }
        return -1;
    }
    // True: the worker is kept for the next task. One that said it is ready waits for that and does not end by itself,
    // so nothing here waits for its end; the caller ends it.
    async Task<bool> SettleWorker(Process w,int ready,Task<string> errors,int runEpoch){
        if(ready==0 && !cancelled && !failed && finished && epoch==runEpoch){
            worker=null;
            return ReturnSpare(w);
        }
        if(ready<0){
            if(errors!=null)await errors;
            w.WaitForExit();
        }
        if((!finished || (ready<0 && w.ExitCode!=0)) && !cancelled && !failed){failed=true;Add("Issue","The task ended early. Check that the runtime folder is intact, then run it again.");}
        return false;
    }
    // The worker's event kinds. A feature adds its own with On("kind", handler).
    void CoreEvents(){
        On("step",e=>Add(Acting(mode)?"Action":"Plan",StepRow(e.Text)));
        On("summary",e=>Add(mode==0?"Preview":"Result",reportUnchecked?"Model report, not independently checked. "+Friendly(e.Text):Friendly(e.Text)));
        On("reply",e=>{Add("Jump Master",e.Text);if(cfg.Speak && !liveOn)ReadAloud(e.Text);});
        On("point",e=>{if(!Demo && cfg.Marks)Mark((int)e.Data["x"],(int)e.Data["y"],e.Text);});
        On("error",e=>{failed=true;Add("Issue",e.Text.Contains("stale_target")?"The screen or control changed. Check the app and try again.":e.Text);});
        On("stopped",e=>{cancelled=true;});
        On("done",e=>{finished=true;});
    }
    // The key under which the dialog about what is shared is remembered for this scope and service.
    string SharedKeyFor(int index,bool liveRun,int vendor){
        string service=vendor==7?Names[vendor]:Names[vendor]+" "+RunModel(vendor);
        if(liveRun)service=LiveName+(LivePictures?" with pictures":"")+" and "+service;
        else if(mailRun)service+=" for mail";   // asked once of its own
        return LiveRules.SharedKey(service,LiveRules.ScopeKind(identities[index],MonitorMap.Prefix));
    }
    // The worker's command line; `warm` starts it ahead of its request (features/WarmWorker.cs).
    static ProcessStartInfo WorkerStart(bool warm){
        return new ProcessStartInfo(Path.Combine(Root,"runtime","python.exe"),"-I -B bridge.py"+(warm?" --warm":"")){
            UseShellExecute=false,CreateNoWindow=true,WorkingDirectory=Path.Combine(Root,"runtime"),
            RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8 };
    }
    async Task Run(bool resume=false,bool reviewPointer=false){
        if(arranging)return;
        if(reviewPointer && (Demo || mode!=1 || live || liveStarting || recording || speechPending ||
            guideTargets.Count!=1 || !String.IsNullOrWhiteSpace(Prompt.Text)))return;
        if(WorkspaceHoldsRun(resume))return;
        if(paused && !resume)return;
        bool inSession=live;
        // A Live session (features/Live.cs) is a run with no task text.
        bool liveRun=liveStarting;liveStarting=false;
        if(live && !ScopeAlive()){Disconnect("Select the app again.");return;}
        disconnected=false;
        if(Busy || speech!=null || reviewing || replacing || guideActRun!=null)return;
        // A paused task and a newly typed companion draft are independent.
        bool fromPause=resume && paused;
        var task=liveRun?"":reviewPointer?"Press it":fromPause?currentTask:Prompt.Text.Trim();
        if(Demo && task=="" && !liveRun)task="Simulate a click and type a greeting";
        if(task=="" && !liveRun){if(Floating)draft.Focus();else Prompt.Focus();return;}
        if(task.Equals("clear annotations",StringComparison.OrdinalIgnoreCase) ||
           task.Equals("clear drawings",StringComparison.OrdinalIgnoreCase)){ClearMark();Prompt.Clear();return;}
        if(!liveRun && !reviewPointer && !fromPause && TryUpdateCommand(task,false))return;
        if(!liveRun && !reviewPointer && !resume && TryDueCommand(task))return;
        if(!liveRun && !reviewPointer && !resume && !inSession && TryWalk(task))return;   // features/Walk.cs
        if(!liveRun && !reviewPointer && !resume && !inSession && TryExamples(task))return;   // features/ExampleList.cs
        if(!liveRun && !reviewPointer && (resume || !inSession) && TryScreenTable(task,resume))return;   // features/ScreenTable.cs
        if(!liveRun && !reviewPointer && !resume && !inSession && TryMailAnswers(task))return;   // features/MailAnswers.cs
        if(!liveRun && !reviewPointer && !resume && !inSession && TryCheckFile(task))return;   // features/CheckFile.cs
        if(!liveRun && !reviewPointer && !resume && !inSession && TryDates(task))return;   // features/Dates.cs
        if(!liveRun && !reviewPointer && !resume && !inSession && TryForm(task))return;   // features/Form.cs
        if(!liveRun && !reviewPointer && !resume && !inSession && TryTidy(task))return;   // features/Tidy.cs
        if(!liveRun && !reviewPointer && !resume && !inSession && TryFilesBack(task))return;   // features/FilesUndo.cs
        if(!liveRun && !reviewPointer && !resume && !inSession && TryFileNames(task))return;   // features/FileNames.cs
        if(!liveRun && !reviewPointer && !resume && !inSession && TryReceipts(task))return;   // features/Receipts.cs
        if(!liveRun && !reviewPointer && !resume && !inSession && TrySlides(task))return;   // features/Slides.cs
        // A dropped file is only for the features above: its words must never become a task that clicks and types.
        if(givenFile!=null){givenFile=null;Add("Issue","The chosen app changed meanwhile. Drop the file again.");return;}
        if(!liveRun && !reviewPointer && !resume && !inSession && TryFindFile(task))return;   // features/FindFile.cs
        if(!liveRun && !reviewPointer && !resume && !inSession && TryWebSearch(task))return;   // features/WebSearch.cs
        int index=Scope.SelectedIndex;
        // A Live key alone starts Live: the model service the request names (features/Live.cs).
        int vendor=liveRun?LivePlanner():cfg.Vendor;
        if(liveRun && Demo)SetMode(cfg.Mode);   // from the offline demo: the saved mode, on the whole desktop
        // A time comparison has no app target. Handle it before the scope check.
        if(vendor==7 && !liveRun && !reviewPointer && TimeQuestion.Accepts(task)){
            if(mcpTaskId>0 || resume || inSession || liveOn || sessionLocked || replaying || Demo || mode==0){
                Add("Issue","Use Guide and ask directly with Local commands.");return;
            }
            AskTime(task);return;
        }
        if(index<0 || (ScreenAt(index) && vendor==7)){Add("Issue","Choose one app from the list. Open the list again if it’s missing.");return;}
        string scope=(string)Scope.SelectedItem, name=ScreenAt(index)?"":scope.Substring(0,scope.LastIndexOf("   ·   ",StringComparison.Ordinal));
        var plan=new RunPlan{Task=task,Scope=scope,App=name,Identity=identities[index],Mode=mode,Vendor=vendor,Live=liveRun,ReviewPointer=reviewPointer};
        bool localLookup=cfg.LocalGuide && !tableRun && LocalGuideLookup(plan,resume || inSession);
        // Only with the setting on and a model selected; with it off nothing here changes.
        bool routedLocal=cfg.LocalGuide && cfg.Vendor!=7 && (localLookup || (reviewPointer && guideRunLocal));
        if(routedLocal)vendor=plan.Vendor=7;
        foreach(var check in runChecks){
            string problem;
            try{problem=check(plan);}catch(Exception e){problem=e.Message;}
            if(!String.IsNullOrEmpty(problem)){Add("Issue",problem);return;}
        }
        if(vendor==7 && !liveRun && !reviewPointer && (PlainWriting.Accepts(plan.Task) ||
            (ChartSource.Question(plan.Task??"") && DocumentWindow(plan.Identity)!=null))){
            if(mcpTaskId>0 || resume || inSession || routedLocal || Demo){Add("Issue","Start the preview directly with Local commands.");return;}
            await QuestionDocument(plan);return;
        }
        if(vendor==7 && !liveRun && !reviewPointer &&
               (String.Equals(plan.Task,"preview budget",StringComparison.OrdinalIgnoreCase) ||
                (ExcelTarget(plan.Identity) && (BudgetPlan.Accepts(plan.Task??"") || ChartSource.Question(plan.Task??""))))){
            if(mcpTaskId>0 || resume || inSession || routedLocal || Demo){Add("Issue","Start the preview directly with Local commands.");return;}
            await ExcelBudget(plan);return;
        }
        if(vendor==7 && !liveRun && !reviewPointer && ExcelChartWords(plan.Task??"")){
            if(mcpTaskId>0 || resume){Add("Issue","Start the Excel copy directly from Jump Master.");return;}
            await ExcelChart(plan);return;
        }
        if(reviewPointer && guideActRun==null)return;
        task=liveRun?"":(plan.Task??"").Trim();
        if(task=="" && !liveRun){Prompt.Focus();return;}
        // Only a real app in Background or a display in Drive; anywhere else the words go on as an ordinary task.
        bool screenshot=!liveRun && !resume && mcpTaskId<=0 && !Demo && mode>=2 && ScreenshotWords(task);
        // Recent tasks and replies last while the app runs (Clear activity and New task clear them), as the original's memory does.
        string prior=vendor!=7?previous:"";
        if(resume){
            prior=("Interrupted. Inspect the current screen. Preserve manual edits. Do not repeat acknowledged actions. If uncertain, ask. Completed steps: "+completed+"\n"+prior);
            prior=prior.Substring(0,Math.Min(ContextChars,prior.Length));
        }
        string service=Names[vendor], model=RunModel(vendor), key=routedLocal?"":RunKey(vendor);
        if(vendor!=0){
            if(NeedsKey(vendor) && String.IsNullOrWhiteSpace(key)){Restore();Edit();Secret.Focus();return;}
            // What is shared and with which service is asked once per service and kind of scope, then remembered.
            string sharedKey=SharedKeyFor(index,liveRun,vendor);
            bool oneStep=guideActRun!=null;
            bool differentApp=fromPause && resumeElsewhere;
            if(oneStep || differentApp || !LiveRules.Seen(cfg.SharedSeen,sharedKey)){
                // The app is the title; one sentence says what Jump Master sees and does there and
                // who receives it, in words: no process number, no model id, no mode word.
                string title=AppTitle(index), there=title;
                if(ScreenAt(index)){there=ShareWords(index,3);if(index>0)title=Char.ToUpper(there[0])+there.Substring(1);}
                string receivers=oneStep || vendor==7?null:ServiceWords(vendor);
                if(liveRun){
                    string hears=ServiceWords(LiveRules.KeyVendor[LiveRules.ProviderIndex(cfg.LiveProvider)]);
                    receivers=receivers==null || receivers==hears?hears:hears+" and "+receivers;
                }
                string message=ConsentSentence(there,oneStep || Acting(mode),liveRun,receivers);
                if(liveRun && LivePictures)message+=" Gemini also gets pictures when the view changes, even while you are quiet.";
                if(!oneStep && !mailRun && vendor!=7 && (prior.Length>0 || !String.IsNullOrEmpty(cfg.Instructions)))
                    message+=" "+(prior.Length>0 && !String.IsNullOrEmpty(cfg.Instructions)?"Your recent tasks, replies and custom instructions":
                        prior.Length>0?"Your recent tasks and replies":"Your custom instructions")+" go with it.";
                string allow=differentApp?"Resume here":oneStep?"Allow once":vendor==7?"Read "+title:ScreenAt(index)?ShareWords(index,2):"Share "+title;
                foreach(var line in approvalHooks){
                    string extra=null;
                    try{extra=line(plan);}catch(Exception e){Add("Issue",e.Message);return;}
                    if(!String.IsNullOrEmpty(extra))message+="\n\n"+extra;
                }
                reviewing=true;
                try{
                    if(!ApproveTask(title,null,message,allow))return;
                }finally{reviewing=false;}
                if(fromPause && (!paused || !InstanceAlive(plan.Identity) || index!=Scope.SelectedIndex ||
                    index>=identities.Count || identities[index]!=plan.Identity)){
                    if(paused)Add("Issue","The selected app changed. Choose the app again before resuming.");
                    return;
                }
                if(!oneStep && !differentApp){
                    cfg.SharedSeen=LiveRules.Remember(cfg.SharedSeen,sharedKey);
                    SaveProfile();
                }
            }
        }
        if(inSession && (!live || !ScopeAlive()))return;
        if(vendor==7 && !liveRun && !reviewPointer && !inSession && WindowCommands.Parse(task)!=null){
            if(mcpTaskId>0 || resume){Add("Issue","Request a window move directly from Jump Master.");return;}
            await ArrangeSelected(plan);return;
        }
        paused=false;
        if(!resume)completed="";
        runScope=scope;
        int runEpoch=epoch;
        currentTask=task;lastError=response=answer="";
        demoRan=vendor==0 && !liveRun && OfflineStart;
        doneHeading=null;keyReady=false;
        if(!fromPause)Prompt.Clear();
        if(prior=="" && !routedLocal){Feed.Children.Clear();activity=false;}
        ClearMark(); Silence();
        finished=failed=cancelled=false;
        Clear.IsEnabled=Settings.IsEnabled=Provider.IsEnabled=Options.IsEnabled=Prompt.IsEnabled=Mic.IsEnabled=SendTask.IsEnabled=false;
        SetLive(true);
        plan.Task=task; Raise(TaskStarting,plan);
        Status.Text=liveRun?LiveSharing(index,AppTitle(index)):
            Ui.Facts(vendor==0?"Running offline demo":vendor==7?"Reading "+AppTitle(index)+" on this PC":"Sharing "+(ScreenAt(index)?ShareWords(index,3):AppTitle(index))+" with "+service,"Esc twice to stop");
        if(liveRun)Add("Live",LiveName);else Add("Request",task);
        if(routedLocal && localLookup)Add("Guide","Looking for a control on this PC. No model call.");
        try{
            var fields=new Dictionary<string,object>{{"vendor",Vendors[vendor]},{"model",model},{"key",key},
                {"task",task},{"context",prior},{"instructions",cfg.Instructions},{"desktop",true},{"mode",Modes[mode]},{"app",name},
                {"identity",identities[index]},{"approved",true}};
            foreach(var fill in requestHooks)fill(plan,fields);
            if(routedLocal)fields["instructions"]="";
            if(mailRun)MailFields(fields);
            bool keepAlive=!liveRun && !screenshot && !Demo && !testing && NeedsSpare(vendor,LiveReady);
            if(keepAlive)fields["keep_alive"]=true;
            if(screenshot)fields["screenshot"]=StartScreenshot();
            var request=json.Serialize(fields);
            if(live){CancelPreview();dispatchAt=speechClock.ElapsedMilliseconds;}
            // The worker started ahead, if one is waiting (it has loaded everything), else a new one.
            var taken=TakeSpare();
            var w=taken??Process.Start(WorkerStart(false));
            bool returned=false;
            try{
                worker=w;
                PauseState();if(Floating)Expand(false);else UpdateFloat();
                Task<string> errors=taken==null?w.StandardError.ReadToEndAsync():null;
                var bytes=Encoding.UTF8.GetBytes(request+"\n");
                w.StandardInput.BaseStream.Write(bytes,0,bytes.Length); w.StandardInput.BaseStream.Flush();
                int ready=await HearWorker(w.StandardOutput,keepAlive,liveRun,runEpoch);
                returned=await SettleWorker(w,ready,keepAlive?null:errors,runEpoch);
            }finally{
                if(!returned){
                    Kill(w);
                    w.Dispose();
                }
            }
        }catch(Exception e){if(!cancelled && epoch==runEpoch){failed=true;Add("Issue",e.Message);}}
        finally{
            DismissReview();worker=null;
            if(vendor!=0 && !routedLocal && !liveRun && !failed && epoch==runEpoch && (finished || replacing)){
                string turn="User request ("+Modes[mode]+"): "+task.Substring(0,Math.Min(task.Length,250))+
                    "\nPrevious result: "+(cancelled?"Interrupted. Check current screen.":answer.Substring(0,Math.Min(answer.Length,300)));
                previous=RecentContext(previous,turn);
            }
            if(cancelled){ClearMark();Silence();response="";}
            if(failed && guideActRun==null && Prompt.Text=="" && RoutineRules.Refill(RoutineRuns(plan),plan.Mode,completed,lastError))Prompt.Text=task;
            if(Floating && !replacing)Expand(true);
            Clear.IsEnabled=Settings.IsEnabled=Provider.IsEnabled=Options.IsEnabled=Prompt.IsEnabled=Mic.IsEnabled=SendTask.IsEnabled=true;
            SetLive(false);if(!paused && guideActRun==null)SetMode(Demo?0:mode,!replaying);
            Status.Text=Ui.Facts(cancelled?"Stopped":failed?"Problem, see above":"Finished","Nothing shared");
            if(live && (failed || cancelled || paused)){
                bool keepPause=paused;
                if(keepPause)paused=false;
                Disconnect(failed?"Voice ended. Check the activity.":"");
                paused=keepPause;
            }
            // Before PauseState, which clears the outcome flags of a paused task.
            var ended=new TaskResult{Task=task,Mode=mode,Answer=answer,Outcome=cancelled?"stopped":failed?"failed":finished?"done":"failed"};
            if(!liveRun && !demoRan && epoch==runEpoch)doneHeading=OutcomeHeading(ended,lastError);
            PauseState();
            Raise(TaskEnded,ended);
        }
    }
}
