using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;

// Shortcuts and draft protection (#24).
//
// - "Shortcut to open the companion" in Settings: three presets, your own
//   (recorded from the keys you press) or tray and button only. A shortcut
//   that would take Esc, Ctrl + Enter, Ctrl + D, the talk shortcut or a common
//   Windows shortcut is refused with one line saying why. A shortcut another
//   program already owns is refused when you save (the owner's 0.4.1 check),
//   and if one is taken later the home screen says so. The tray menu shows the
//   shortcut next to "Open companion".
// - Esc: twice within 1 second always stops a running task, in the main window
//   and the companion (the native client's own Esc twice keeps working too).
//   One Esc in a text field that holds text does not close anything: press it
//   again to close. Nothing typed is cleared by Esc.
// - Ctrl + D turns dictation on and off in the main window, as in the companion.
partial class Desktop {
    public partial class Profile {
        // 0 Ctrl + Space (Ctrl + Shift + Space, then Alt + Shift + Space when it is taken),
        // 1 Ctrl + Shift + Space, 2 Alt + Shift + Space, 3 your own, 4 tray and button only.
        public int OpenChoice;
        public int OpenModifiers, OpenKey;   // your own: RegisterHotKey modifiers and virtual key
    }

    const uint ModAlt=1, ModCtrl=2, ModShift=4, ModWin=8, ModNoRepeat=0x4000;
    static readonly string[] OpenChoices={"Ctrl + Space","Ctrl + Shift + Space","Alt + Shift + Space","My own shortcut","Tray and button only"};
    static readonly TimeSpan EscTwice=TimeSpan.FromSeconds(1);

    ComboBox openChoice;
    TextBox openRecorder;
    TextBlock openNote;
    uint recordedMods; int recordedKey;
    string openProblem="";   // why the shortcut is not working, for Settings
    System.Windows.Forms.ToolStripMenuItem trayOpenItem;   // App.cs tray menu; RegisterTalk sets its shortcut text

    void Init_Shortcuts(){
        if(!DesktopPreview)AddSettingsSection("Shortcut to open the companion",210,delegate{
            openChoice=Ui.Choice("Shortcut to open the companion",OpenChoices);
            openRecorder=Ui.TextField("Your own shortcut",40);
            openRecorder.IsReadOnly=true;openRecorder.IsReadOnlyCaretVisible=true;openRecorder.Margin=Theme.NoteGap;
            openRecorder.PreviewKeyDown+=Record;
            openNote=Ui.Note("");
            openChoice.SelectionChanged+=delegate{ShowOpenChoice();};
            var s=new StackPanel();
            s.Children.Add(openChoice);s.Children.Add(openRecorder);s.Children.Add(openNote);
            return s;
        },delegate(Profile p){
            openChoice.SelectedIndex=Math.Max(0,Math.Min(OpenChoices.Length-1,p.OpenChoice));
            recordedMods=(uint)p.OpenModifiers;recordedKey=p.OpenKey;
            ShowOpenChoice();
        },delegate(Profile p){
            p.OpenChoice=openChoice.SelectedIndex;
            if(openChoice.SelectedIndex==3){p.OpenModifiers=(int)recordedMods;p.OpenKey=recordedKey;}
        },delegate{
            int choice=openChoice.SelectedIndex;
            if(choice==3){
                if(recordedKey==0)return "Press the keys for your shortcut to open the companion, or choose another option.";
                string why=ShortcutProblem(recordedMods,recordedKey,Shortcut.SelectedIndex);
                if(why!=null)return why;
                return ShortcutTaken(recordedMods,recordedKey);
            }
            if(choice==1)return ShortcutTaken(ModCtrl|ModShift,32);
            if(choice==2)return ShortcutTaken(ModAlt|ModShift,32);
            return null;
        });

        // Esc runs before the windows' own Esc handling (class handlers run first).
        if(!escHooked){
            escHooked=true;
            EventManager.RegisterClassHandler(typeof(Window),Keyboard.PreviewKeyDownEvent,new KeyEventHandler(delegate(object s,KeyEventArgs e){
                if(current!=null)current.OnEscape(s,e);
            }));
        }
        current=this;
        escHint.Tick+=delegate{escHint.Stop();ClearState("shortcuts");};

        // Ctrl + D in the main window, as in the companion.
        win.PreviewKeyDown+=(s,e)=>{
            if(e.Key!=Key.D || Keyboard.Modifiers!=ModifierKeys.Control)return;
            e.Handled=true;
            if(e.IsRepeat)return;
            if(recording)EndVoice();
            else if(speech==null && Home.IsVisible && !Busy && !reviewing)BeginVoice(false);
        };
        win.SourceInitialized+=delegate{
            Mic.ToolTip="Hold to talk, or press Ctrl + D. Windows turns speech into text on this PC and the task runs when you let go.";
        };
    }
    static bool escHooked;
    static Desktop current;

    // ---- choosing and recording
    void ShowOpenChoice(){
        if(openChoice==null)return;
        openRecorder.Visibility=Show(openChoice.SelectedIndex==3);
        openRecorder.Text=recordedKey==0?"":ShortcutName(recordedMods,recordedKey);
        string problem=openChoice.SelectedIndex==3 && recordedKey!=0?ShortcutProblem(recordedMods,recordedKey,Shortcut==null?cfg.Shortcut:Shortcut.SelectedIndex):null;
        openNote.Text=problem??(openChoice.SelectedIndex==3 && recordedKey==0?"Click the field, then press the keys you want.":
            openChoice.SelectedIndex==cfg.OpenChoice && openProblem!=""?openProblem:"");
        openNote.Visibility=Show(openNote.Text!="");
    }
    void Record(object sender,KeyEventArgs e){
        var key=e.Key==Key.System?e.SystemKey:e.Key;
        var mods=Keyboard.Modifiers;
        // Tab and Shift + Tab still move between fields; Esc keeps its meaning.
        if((key==Key.Tab && (mods==ModifierKeys.None || mods==ModifierKeys.Shift)) || key==Key.Escape)return;
        e.Handled=true;
        if((key==Key.Back || key==Key.Delete) && mods==ModifierKeys.None){recordedKey=0;recordedMods=0;ShowOpenChoice();return;}
        if(key==Key.LeftCtrl || key==Key.RightCtrl || key==Key.LeftAlt || key==Key.RightAlt ||
           key==Key.LeftShift || key==Key.RightShift || key==Key.LWin || key==Key.RWin)return;
        recordedMods=((mods&ModifierKeys.Alt)!=0?ModAlt:0)|((mods&ModifierKeys.Control)!=0?ModCtrl:0)|
                     ((mods&ModifierKeys.Shift)!=0?ModShift:0)|((mods&ModifierKeys.Windows)!=0?ModWin:0);
        recordedKey=KeyInterop.VirtualKeyFromKey(key);
        ShowOpenChoice();
    }

    static string KeyName(int vk){
        if(vk>=0x41 && vk<=0x5A)return ((char)vk).ToString();
        if(vk>=0x30 && vk<=0x39)return ((char)vk).ToString();
        if(vk>=0x70 && vk<=0x87)return "F"+(vk-0x6F);
        if(vk==32)return "Space";
        if(vk==13)return "Enter";
        if(vk==27)return "Esc";
        if(vk==9)return "Tab";
        if(vk==46)return "Del";
        return KeyInterop.KeyFromVirtualKey(vk).ToString();
    }
    static string ShortcutName(uint mods,int vk){
        var parts=new List<string>();
        if((mods&ModWin)!=0)parts.Add("Windows");
        if((mods&ModCtrl)!=0)parts.Add("Ctrl");
        if((mods&ModAlt)!=0)parts.Add("Alt");
        if((mods&ModShift)!=0)parts.Add("Shift");
        parts.Add(KeyName(vk));
        return String.Join(" + ",parts);
    }

    // Shortcuts most Windows apps use, and what each does.
    static readonly Tuple<uint,int,string>[] Taken={
        Tuple.Create(ModCtrl,(int)'A',"selects everything in most apps"),
        Tuple.Create(ModCtrl,(int)'C',"copies in most apps"),
        Tuple.Create(ModCtrl,(int)'V',"pastes in most apps"),
        Tuple.Create(ModCtrl,(int)'X',"cuts in most apps"),
        Tuple.Create(ModCtrl,(int)'Z',"undoes in most apps"),
        Tuple.Create(ModCtrl,(int)'Y',"redoes in most apps"),
        Tuple.Create(ModCtrl,(int)'S',"saves in most apps"),
        Tuple.Create(ModCtrl,(int)'O',"opens a file in most apps"),
        Tuple.Create(ModCtrl,(int)'N',"opens a new window in most apps"),
        Tuple.Create(ModCtrl,(int)'P',"prints in most apps"),
        Tuple.Create(ModCtrl,(int)'F',"finds text in most apps"),
        Tuple.Create(ModCtrl,(int)'H',"replaces text in most apps"),
        Tuple.Create(ModCtrl,(int)'W',"closes a tab or window in most apps"),
        Tuple.Create(ModCtrl,(int)'T',"opens a tab in most apps"),
        Tuple.Create(ModCtrl,(int)'R',"reloads in most apps"),
        Tuple.Create(ModCtrl,9,"switches tabs in most apps"),
        Tuple.Create(ModCtrl,0x73,"closes a tab in most apps"),
        Tuple.Create(ModCtrl|ModShift,(int)'T',"reopens a closed tab in most browsers"),
        Tuple.Create(ModCtrl|ModShift,(int)'N',"opens a new folder or private window"),
        Tuple.Create(ModAlt,0x73,"closes the app you are in"),
        Tuple.Create(ModAlt,9,"switches between apps"),
        Tuple.Create(ModAlt,32,"opens the window menu"),
        Tuple.Create(ModAlt,13,"opens properties in many apps"),
        Tuple.Create(ModCtrl|ModAlt,46,"opens the Windows security screen"),
    };
    // Why this shortcut cannot open the companion, in one line, or null when it can.
    // talk: the "Shortcut to talk" choice (0 to 2 use Ctrl + Alt + Space, V or F as fallbacks).
    static string ShortcutProblem(uint mods,int vk,int talk){
        string name=ShortcutName(mods,vk);
        if(vk==27)return "Esc stops a task, so a shortcut cannot use it.";
        if(vk==16 || vk==17 || vk==18 || vk==91 || vk==92)return "Add a key other than Ctrl, Alt or Shift.";
        if((mods&ModWin)!=0)return "Windows keeps shortcuts with the Windows key for itself. Use Ctrl or Alt.";
        if((mods&(ModCtrl|ModAlt))==0)return "Use Ctrl or Alt in the shortcut, so it does not type a character.";
        if(mods==ModCtrl && vk==13)return "Ctrl + Enter runs the task. Choose another shortcut.";
        if(mods==ModCtrl && vk=='D')return "Ctrl + D turns dictation on and off. Choose another shortcut.";
        if(mods==(ModCtrl|ModAlt) && (vk==32 || vk=='V' || vk=='F') && talk!=3)return name+" is for talking. Choose another shortcut.";
        foreach(var t in Taken)if(t.Item1==mods && t.Item2==vk)return name+" "+t.Item3+". Choose another shortcut.";
        return null;
    }

    // ---- registering (called from RegisterTalk in Native.cs)
    // The shortcuts to try, in order. Ctrl + Space falls back as it always has;
    // a shortcut you chose is tried alone, so a clash is reported, not hidden.
    List<Tuple<uint,int,string>> OpenCombos(){
        var list=new List<Tuple<uint,int,string>>();
        switch(cfg.OpenChoice){
            case 0:
                list.Add(Tuple.Create(ModCtrl,32,OpenChoices[0]));
                list.Add(Tuple.Create(ModCtrl|ModShift,32,OpenChoices[1]));
                list.Add(Tuple.Create(ModAlt|ModShift,32,OpenChoices[2]));
                break;
            case 1: list.Add(Tuple.Create(ModCtrl|ModShift,32,OpenChoices[1]));break;
            case 2: list.Add(Tuple.Create(ModAlt|ModShift,32,OpenChoices[2]));break;
            case 3:
                if(cfg.OpenKey!=0 && ShortcutProblem((uint)cfg.OpenModifiers,cfg.OpenKey,cfg.Shortcut)==null)
                    list.Add(Tuple.Create((uint)cfg.OpenModifiers,cfg.OpenKey,ShortcutName((uint)cfg.OpenModifiers,cfg.OpenKey)));
                break;
        }
        return list;
    }
    // Register hotkey 103 and return its name, or "" when there is none.
    string RegisterOpen(){
        openProblem="";
        var combos=OpenCombos();
        foreach(var c in combos)
            if(testing || RegisterHotKey(handle,103,ModNoRepeat|c.Item1,(uint)c.Item2)){
                if(c!=combos[0])openProblem="Another program uses "+combos[0].Item3+", so "+c.Item3+" opens the companion.";
                return c.Item3;
            }
        if(combos.Count>0){
            openProblem="Another program already uses "+(combos.Count==1?combos[0].Item3:"all three shortcuts")+". Choose another shortcut in Settings, or open the companion from the tray.";
            Add("Issue",openProblem);
        }
        return "";
    }

    // A shortcut another program owns right now, before it is saved (issue 24,
    // from 0.4.1): try it under a spare id and let it go again. The one this app
    // holds already is not taken. Null when it is free.
    string ShortcutTaken(uint mods,int vk){
        string name=ShortcutName(mods,vk);
        if(testing || name==summon)return null;
        if(!RegisterHotKey(handle,104,ModNoRepeat|mods,(uint)vk))
            return "Another program already uses "+name+". Choose another shortcut, or open the companion from the tray.";
        UnregisterHotKey(handle,104);
        return null;
    }

    // ---- Esc
    DateTime shortcutEsc=DateTime.MinValue;
    object lastEscWindow;
    readonly DispatcherTimer escHint=new DispatcherTimer{Interval=EscTwice};
    void OnEscape(object sender,KeyEventArgs e){
        if(e.Key!=Key.Escape || e.Handled || (sender!=win && (bubble==null || sender!=bubble)))return;
        // An active Settings search handles Escape before the draft guard.
        // Leave Esc on an open picker to the window's normal dropdown handling.
        if(sender==win && Prefs.IsVisible && SettingsQuery.Text.Length>0 && !Busy && previewCancel==null){
            shortcutEsc=DateTime.MinValue;
            if(e.IsRepeat)e.Handled=true;
            return;
        }
        var window=(Window)sender;
        var now=DateTime.UtcNow;
        bool twice=!e.IsRepeat && sender==lastEscWindow && now-shortcutEsc<EscTwice;
        shortcutEsc=twice?DateTime.MinValue:now;lastEscWindow=sender;
        // Twice within a second always stops a running task.
        if(previewCancel!=null){
            // Keep the collapsed companion open to receive the second press.
            e.Handled=true;
            if(twice)Stop();
            return;
        }
        if(Busy && twice){e.Handled=true;Stop();return;}
        // One Esc in a field that holds text closes nothing; a second one goes on as usual.
        if(!twice && HoldsText(window)){
            e.Handled=true;
            ClearMark();Silence();
            if(recording)EndVoice();
            if(sender==bubble){SetState("shortcuts","Esc again to close",StateAttention+1);escHint.Stop();escHint.Start();}
        }
    }
    static bool HoldsText(Window window){
        var focused=Keyboard.FocusedElement as DependencyObject;
        if(focused==null || Window.GetWindow(focused)!=window)focused=FocusManager.GetFocusedElement(window) as DependencyObject;
        var box=focused as TextBox;
        if(box!=null)return box.IsVisible && !box.IsReadOnly && box.Text.Length>0;
        var secret=focused as PasswordBox;
        return secret!=null && secret.IsVisible && secret.Password.Length>0;
    }

    static void PressEsc(Window window){
        var source=PresentationSource.FromVisual(window);
        var down=new KeyEventArgs(Keyboard.PrimaryDevice,source,0,Key.Escape){RoutedEvent=Keyboard.PreviewKeyDownEvent};
        window.RaiseEvent(down);
    }

    async Task Check_Shortcuts(){
        // Refused shortcuts, each with its reason.
        var cases=new[]{
            Tuple.Create(ModCtrl,27,"Esc stops a task"),
            Tuple.Create(ModCtrl|ModShift,27,"Esc stops a task"),
            Tuple.Create(ModCtrl,(int)'C',"copies"),
            Tuple.Create(ModCtrl,(int)'D',"dictation"),
            Tuple.Create(ModCtrl,13,"runs the task"),
            Tuple.Create(ModCtrl|ModAlt,(int)'V',"is for talking"),
            Tuple.Create(ModAlt,0x73,"closes the app"),
            Tuple.Create(ModWin|ModCtrl,(int)'K',"Windows key"),
            Tuple.Create(ModShift,(int)'K',"Use Ctrl or Alt"),
            Tuple.Create(ModCtrl,17,"other than Ctrl"),
        };
        foreach(var c in cases){
            string why=ShortcutProblem(c.Item1,c.Item2,0);
            if(why==null || !why.Contains(c.Item3))throw new Exception(ShortcutName(c.Item1,c.Item2)+" was not refused for: "+c.Item3+" ("+why+")");
        }
        if(ShortcutProblem(ModCtrl|ModShift,(int)'K',0)!=null)throw new Exception("Ctrl + Shift + K was refused");
        if(ShortcutProblem(ModCtrl|ModAlt,(int)'O',0)!=null)throw new Exception("Ctrl + Alt + O was refused");

        if(DesktopPreview){
            if(openChoice!=null || openRecorder!=null)throw new Exception("Preview exposed global shortcut settings");
        }else{
            // Settings refuses a clashing shortcut of your own.
            Edit();
            openChoice.SelectedIndex=3;recordedMods=ModCtrl;recordedKey='C';
            string problem=ValidateSettings();
            if(problem==null || !problem.Contains("copies"))throw new Exception("Settings accepted Ctrl + C: "+problem);
            recordedKey=0;
            if(ValidateSettings()==null)throw new Exception("Settings accepted an empty shortcut of your own");
            openChoice.SelectedIndex=0;
            Back();

            // Your own shortcut and tray only change what opens the companion, and the tooltips say so.
            int choice=cfg.OpenChoice,omods=cfg.OpenModifiers,okey=cfg.OpenKey;
            try{
                cfg.OpenChoice=3;cfg.OpenModifiers=(int)(ModCtrl|ModShift);cfg.OpenKey='K';
                RegisterTalk();
                if(summon!="Ctrl + Shift + K")throw new Exception("Your own shortcut was not used: "+summon);
                cfg.OpenChoice=1;RegisterTalk();
                if(summon!="Ctrl + Shift + Space")throw new Exception("The chosen preset was not used: "+summon);
                if(trayOpenItem!=null && trayOpenItem.ShortcutKeyDisplayString!=summon)throw new Exception("The tray menu shows another shortcut");
                cfg.OpenChoice=4;RegisterTalk();
                if(summon!="")throw new Exception("Tray only still has a shortcut: "+summon);
            }finally{cfg.OpenChoice=choice;cfg.OpenModifiers=omods;cfg.OpenKey=okey;RegisterTalk();}
        }
        // With Settings open and its window out of sight, both shortcuts and the tray bring it back
        // as it was, and neither the companion nor the microphone opens.
        Edit();
        Model.Text="not saved yet";
        foreach(int id in new[]{102,103}){
            win.Hide();
            bool handled=false;
            OnMessage(handle,0x312,new IntPtr(id),IntPtr.Zero,ref handled);
            if(!win.IsVisible || !Prefs.IsVisible || Model.Text!="not saved yet" || Floating || recording || livePending)
                throw new Exception("Shortcut "+id+" did not bring Settings back as it was");
        }
        win.WindowState=WindowState.Maximized;
        try{
            win.Hide();Summoned();
            if(win.WindowState!=WindowState.Maximized)throw new Exception("A shortcut made a maximized Settings window smaller");
        }finally{win.WindowState=WindowState.Normal;}
        reviewing=true;
        try{
            win.Hide();
            if(Summoned() || win.IsVisible)throw new Exception("A shortcut went past an open review");
        }finally{reviewing=false;}
        Restore();Back();

        // One Esc in a draft with text neither hides the companion nor clears the draft.
        Compact();
        await Settle();
        draft.Text="keep this draft";draft.Focus();
        shortcutEsc=DateTime.MinValue;
        PressEsc(bubble);
        if(!Floating || !expanded || draft.Text!="keep this draft")throw new Exception("One Esc closed the companion or cleared the draft");
        PressEsc(bubble);
        if(expanded || draft.Text!="keep this draft")throw new Exception("Esc twice did not close the reply, or it cleared the draft");
        previewCancel=new System.Threading.CancellationTokenSource();
        try{
            shortcutEsc=DateTime.MinValue;
            UpdateFloat();halt.Focus();
            PressEsc(bubble);
            if(!Floating || previewCancel.IsCancellationRequested)throw new Exception("The companion missed the first Esc");
            PressEsc(bubble);
            if(!previewCancel.IsCancellationRequested)throw new Exception("The companion missed the second Esc");
        }finally{previewCancel.Dispose();previewCancel=null;UpdateFloat();}
        NewChat();
        Restore();

        // A budget read can be stopped before any task worker exists.
        shortcutEsc=DateTime.MinValue;
        previewCancel=new System.Threading.CancellationTokenSource();
        try{
            ShowHome();
            if(GoText.Text!="Stop")throw new Exception("No stop control during the Excel read");
            PressEsc(win);
            if(previewCancel.IsCancellationRequested)throw new Exception("One Esc stopped the read");
            PressEsc(win);
            if(!previewCancel.IsCancellationRequested)throw new Exception("Esc twice missed the read");
        }finally{previewCancel.Dispose();previewCancel=null;ShowHome();}

        // Esc twice within a second stops a running task, from the main window;
        // one Esc does not (the owner's 0.4.1 self-test, on this Esc handling).
        shortcutEsc=DateTime.MinValue;
        var pending=Run();
        if(!Busy)throw new Exception("The demo did not start");
        PressEsc(win);
        if(cancelled || !Busy)throw new Exception("One Esc stopped the task");
        PressEsc(win);
        await pending;
        if(!cancelled)throw new Exception("Esc twice did not stop the task");
        Prompt.Clear();
    }
}
