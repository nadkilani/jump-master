using System;
using System.Diagnostics;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using Path = System.IO.Path;

// The practice window (pull request 59): JumpMasterPractice.exe (pc/Practice.cs and
// pc/Practice.xaml) is a separate sample app that only counts stars. In Local commands
// the home screen's fact line has "Open practice window": it starts the sample, selects
// it, picks Guide and puts "Show me Add star" in the task field. Nothing starts on its
// own, and a draft the person typed is never replaced. pc/practice_test.py drives the
// sample with Local commands; `JumpMaster.exe --check --practice-test` drives this
// launcher (pc/verify.ps1 -Fixture).
partial class Desktop {
    const string PracticeExe="JumpMasterPractice.exe";
    Button practiceButton;
    Process practiceWindow;
    bool openingPractice, practiceOnly;

    void Init_PracticeLauncher(){
        practiceButton=Ui.Plain("Open practice window","Try Local commands on a sample window. No task starts on its own.",
            async delegate{await PreparePractice(ConfirmLocalPractice);});
        Grid.SetColumn(practiceButton,2);
        Options.Children.Add(practiceButton);
        ShowPracticeButton();
        HomeReset+=ShowPracticeButton;
        SettingsSaved+=ShowPracticeButton;
        AppClosing+=delegate{
            var p=practiceWindow;practiceWindow=null;
            if(p!=null)try{if(!p.HasExited)p.CloseMainWindow();p.Dispose();}catch(InvalidOperationException){}
        };
    }
    // The demo can offer a switch. Never offer a network provider the sample.
    void ShowPracticeButton(){
        if(practiceButton==null)return;
        practiceButton.Visibility=Show(!liveOn && !livePending && !paused && !Busy && !taskLive && (Demo || cfg.Vendor==7));
    }
    bool ConfirmLocalPractice(){
        return MessageBox.Show(win,
            "Switch to Local commands and open a sample window?\n\n"+
            "Jump Master will save Local commands and Guide as your defaults. No key or network is needed. "+
            "The sample counts stars. You decide when to run the task.",
            "Open practice window",MessageBoxButton.YesNo,MessageBoxImage.Question,MessageBoxResult.No)==MessageBoxResult.Yes;
    }
    async Task PreparePractice(Func<bool> consent){
        if(PracticeBusy() || !Home.IsVisible)return;
        if(Demo){
            if(!String.IsNullOrWhiteSpace(Prompt.Text)){
                Add("Practice","Finish or clear the current draft before opening a practice window.");
                return;
            }
            if(!consent() || !Demo || PracticeBusy() || !Home.IsVisible ||
               !String.IsNullOrWhiteSpace(Prompt.Text))return;
            cfg.Vendor=7;cfg.Mode=1;cfg.ScopeIdentity="";
            Back();
            SaveProfile();
            WarmSoon();
        }
        await OpenPractice();
    }
    bool PracticeBusy(){
        return openingPractice || closing || workspaceOpen || Busy || live || livePending ||
            recording || paused || reviewing || speech!=null;
    }
    bool PracticeBlocked(){
        return PracticeBusy() || cfg.Vendor!=7;
    }
    async Task OpenPractice(){
        if(PracticeBlocked())return;
        if(!String.IsNullOrWhiteSpace(Prompt.Text)){
            Add("Practice","Finish or clear the current draft before opening a practice window.");
            return;
        }
        openingPractice=true;
        int original=epoch;
        try{
            if(practiceWindow==null || practiceWindow.HasExited){
                if(practiceWindow!=null)practiceWindow.Dispose();
                practiceWindow=null;
                practiceWindow=Process.Start(new ProcessStartInfo(Path.Combine(Root,PracticeExe)){
                    UseShellExecute=false,WorkingDirectory=Root
                });
            }
            var p=practiceWindow;
            for(int i=0;i<60 && !p.HasExited && p.MainWindowHandle==IntPtr.Zero;i++){
                await Task.Delay(80);
                p.Refresh();
            }
            // Never redirect a task in progress or select an app of the same name.
            // Only the sample started here becomes the shared app.
            openingPractice=false;
            if(closing || original!=epoch || PracticeBlocked() || !Home.IsVisible || !String.IsNullOrWhiteSpace(Prompt.Text))return;
            if(p.HasExited || p.MainWindowHandle==IntPtr.Zero)throw new InvalidOperationException();
            string identity=p.Id+"-"+p.StartTime.ToFileTimeUtc();
            Apps();
            int index=identities.IndexOf(identity);
            if(index<1)throw new InvalidOperationException();
            Scope.SelectedIndex=index;
            SetMode(1);
            Prompt.Text="Show me Add star";
            Add("Practice","Start with Guide. The practice window only counts stars. Bring it into view to see the pointer.");
            Prompt.Focus();
        }catch(Exception){
            Add("Practice","Could not open the practice window. Check that "+PracticeExe+" is beside JumpMaster.exe and try again.");
        }finally{openingPractice=false;}
    }

    // ---- self-test (--check): where the button shows, and a draft is never replaced
    async Task Check_PracticeLauncher(){
        int savedVendor=cfg.Vendor;
        try{
            cfg.Vendor=0;Back();
            if(practiceButton.Visibility!=Visibility.Visible || (string)practiceButton.Content!="Open practice window")throw new Exception("Practice missing in the demo");
            bool asked=false;
            await PreparePractice(delegate{asked=true;return false;});
            if(!asked || !Demo || practiceWindow!=null)throw new Exception("Practice ignored a decline");
            Prompt.Text="My draft";
            await RunDemo();
            if(Prompt.Text!="My draft" || Busy)throw new Exception("Demo replaced the draft");
            if(OfflineStart && (GoText.Text!="Get a free key" || (string)TrySecond.Content!="Use another service"))
                throw new Exception("Offline start choices missing");
            await PreparePractice(delegate{throw new Exception("Prompted with a draft");});
            if(!Demo || Prompt.Text!="My draft")throw new Exception("Practice replaced the draft");
            Prompt.Clear();
            cfg.Vendor=7;Back();
            if(!LiveReady && GoText.Text!="Set up Live")throw new Exception("Live setup label");
            if(ExampleTask(true)!="List controls" || ExampleTask(false)!="Find controls save")
                throw new Exception("Local examples");
            Prompt.Text="Draft";
            TryRequest(ExampleTask(true));
            if(Prompt.Text!="List controls" || Busy || !Prompt.CanUndo)throw new Exception("Example was not editable");
            if(Prompt.CaretIndex!=Prompt.Text.Length || Prompt.SelectionLength!=0)throw new Exception("Example insertion point");
            Prompt.Undo();
            if(Prompt.Text!="Draft")throw new Exception("Example lost the draft");
            Prompt.Clear();
            cfg.Vendor=3;Back();
            if(practiceButton.Visibility==Visibility.Visible)throw new Exception("Practice appeared for a hosted service");
            cfg.Vendor=7;Back();
            if(practiceButton.Visibility!=Visibility.Visible)throw new Exception("The practice button is missing in Local commands");
            Prompt.Text="Keep my draft";
            await OpenPractice();
            if(practiceWindow!=null || Prompt.Text!="Keep my draft")throw new Exception("Opening practice replaced a draft");
            Prompt.Clear();
        }finally{cfg.Vendor=savedVendor;Back();}
    }

    // ---- JumpMaster.exe --check --practice-test (pc/verify.ps1 -Fixture): starts the real
    // sample beside the app, and a second copy of it that must never be chosen.
    async Task CheckPractice(){
        cfg.Vendor=0;Back();
        if(practiceButton.Visibility!=Visibility.Visible)throw new Exception("Practice is missing in the demo");
        practiceOnly=true;
        try{
            Prompt.Text="Keep my draft";
            await OpenPractice();
            if(practiceWindow!=null || Prompt.Text!="Keep my draft")throw new Exception("Draft was replaced.");
            Prompt.Clear();
            using(var other=Process.Start(Path.Combine(Root,PracticeExe))){
                try{
                    if(!other.WaitForInputIdle(5000))throw new Exception("Second sample did not open.");
                    await PreparePractice(delegate{return true;});
                    if(cfg.Vendor!=7 || practiceWindow==null || Scope.SelectedIndex<1 || mode!=1 || Prompt.Text!="Show me Add star" ||
                       !identities[Scope.SelectedIndex].StartsWith(practiceWindow.Id+"-") || Busy)
                        throw new Exception("Wrong practice target, task or mode.");
                    if((AppMenu.Content as string)!="Jump Master practice")throw new Exception("The practice window is named "+AppMenu.Content);
                    win.Width=win.MinWidth;await Settle();
                    // At minimum width the status must still fit beside or below the target.
                    var label=new TextBlock{Text=Status.Text,FontFamily=Status.FontFamily,FontSize=Status.FontSize};
                    label.Measure(new Size(Double.PositiveInfinity,Double.PositiveInfinity));
                    if(Status.Text!=IdleStatus || Status.ActualWidth+1<label.DesiredSize.Width ||
                       Status.TranslatePoint(new Point(Status.ActualWidth,Status.ActualHeight),Home).X>Home.ActualWidth+1)
                        throw new Exception("Sharing status clipped by the practice target.");
                    Snapshot("practice-launcher");
                    Prompt.Clear();
                    var first=practiceWindow;
                    await OpenPractice();
                    if(first!=practiceWindow)throw new Exception("Duplicate practice process.");
                    // Word alone is lent the keyboard; the sample stands in for it here (features/Live.cs).
                    foreach(var plan in new[]{new RunPlan{Mode=2,App="WINWORD"},new RunPlan{Mode=2,App="chrome"},new RunPlan{Mode=3,App="WINWORD"}})
                        if(NeedsKeyboard(plan)!=(plan.Mode==2 && plan.App=="WINWORD"))throw new Exception("The keyboard is lent to "+plan.App+" in mode "+plan.Mode);
                    try{
                        string held=first.Id+"-"+first.StartTime.ToFileTimeUtc();
                        win.Activate();await Settle();
                        bool here=OursInFront();
                        questionId="open";
                        await LendKeyboard(held);
                        if(here && !OursInFront())throw new Exception("The keyboard left an open question.");
                        questionId=null;
                        // It goes to the task's app and not to its twin, and comes back.
                        foreach(var p in new[]{first,other,first}){
                            string id=p.Id+"-"+p.StartTime.ToFileTimeUtc();
                            if(Overlay.ProcessOf(WorkWindow((uint)p.Id))!=p.Id)throw new Exception("The window of a task's app was not found.");
                            win.Activate();await Settle();
                            bool ours=OursInFront();
                            await LendKeyboard(id);
                            if(!ours){CheckLog("keyboard: not lent, another window is in front");continue;}
                            if(!InFront(id))throw new Exception("The task's app did not get the keyboard.");
                            if(ReviewTakesFocus)throw new Exception("A review takes the keyboard it was lent.");
                            // The home screen is still above it.
                            IntPtr app=WorkWindow((uint)p.Id), at=new System.Windows.Interop.WindowInteropHelper(win).Handle;
                            while(at!=IntPtr.Zero && at!=app)at=GetWindow(at,2);
                            if(at!=app)throw new Exception("The task's app covers the home screen.");
                            if(win.Topmost)throw new Exception("The home screen stayed on top of every app.");
                            bool back=TakeKeyboardBack();
                            CheckLog("keyboard: lent, and "+(back?"taken back":"Windows did not give it back"));
                            if(back==InFront(id))throw new Exception("It is not known who has the keyboard.");
                        }
                        win.Activate();await Settle();
                        await LendKeyboard(first.Id+"-1");   // the number of a process that is gone, taken by another
                        if(InFront(first.Id+"-1"))throw new Exception("An app that is gone got the keyboard.");
                        // Nothing was lent: the app the person works in keeps the keyboard, whatever the task shows.
                        win.Activate();await Settle();
                        lentTo=first.Id+"-"+first.StartTime.ToFileTimeUtc();lent=false;
                        SetForegroundWindow(WorkWindow((uint)first.Id));
                        for(int i=0;i<20 && !InFront(lentTo);i++)await Task.Delay(50);
                        if(InFront(lentTo) && TakeKeyboardBack())throw new Exception("The keyboard was taken from an app it was not lent to.");
                    }finally{questionId=null;lentTo=null;lent=false;}
                }finally{
                    other.CloseMainWindow();
                    if(practiceWindow!=null && !practiceWindow.HasExited)practiceWindow.CloseMainWindow();
                }
            }
        }finally{practiceOnly=false;}
    }
}
