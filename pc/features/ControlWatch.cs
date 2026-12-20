using System;
using System.Diagnostics;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;

// A one-shot local notification. Never attach to another process or invoke a control.
partial class Desktop {
    Window watchWindow;
    static int scanActive;

    void Init_ControlWatch(){
        ScopeChanged+=CloseWatch;
        SettingsSaved+=CloseWatch;
        TaskStarting+=plan=>CloseWatch();
        AppClosing+=CloseWatch;
        win.Closing+=delegate{CloseWatch();};
    }
    void CloseWatch(){
        CancelExportWatch();
        var dialog=watchWindow;watchWindow=null;exportWatchOpen=false;
        if(dialog!=null)dialog.Close();
    }
    Window MakeWatchWindow(string title,bool showActivated){
        var dialog=new Window{Owner=Floating?bubble:win,Title=title,ShowInTaskbar=false,
            Width=Theme.DialogWidth,WindowStartupLocation=WindowStartupLocation.CenterOwner,
            SizeToContent=SizeToContent.Height,ResizeMode=ResizeMode.NoResize,ShowActivated=showActivated};
        Ui.Paint(dialog,Window.BackgroundProperty,Token.Ground);Ui.Paint(dialog,Window.ForegroundProperty,Token.Ink);
        dialog.SetResourceReference(Window.FontFamilyProperty,"FontSans");dialog.FontSize=Theme.SizeBody;
        dialog.SourceInitialized+=delegate{Chrome(dialog);};
        return dialog;
    }

    void AddWatchChoice(ContextMenu menu,string identity){
        if(cfg.Vendor!=7)return;
        bool can=CanWatch(identity);
        var choice=new MenuItem{Header="Watch for a button",IsEnabled=can};
        choice.Click+=delegate{OpenWatch(identity);};
        menu.Items.Add(choice);
        var export=new MenuItem{Header="Watch for an export",IsEnabled=can};
        export.Click+=delegate{OpenExportWatch(identity);};
        menu.Items.Add(export);
        menu.Items.Add(new Separator());
    }
    bool CanWatch(string id){
        int index=Scope.SelectedIndex;
        if(String.IsNullOrEmpty(id) || index<=0 || index>=identities.Count || identities[index]!=id ||
            sessionLocked || closing || cfg.Vendor!=7 || !CanFindApp() || !GuideAlive(id))return false;
        try{
            using(var app=Process.GetProcessById(Int32.Parse(id.Split('-')[0])))
                return !IsHidden(app.ProcessName);
        }catch(Exception){return false;}
    }

    // Keep even an unresponsive UI Automation provider off the dispatcher.
    // A blocked provider retains the single scan slot until it returns.
    static int WatchMatches(string id,string label,CancellationToken stop){
        if(Interlocked.CompareExchange(ref scanActive,1,0)!=0)return -1;
        try{
            if(stop.IsCancellationRequested || !GuideAlive(id))return -1;
            int pid=Int32.Parse(id.Split('-')[0]),count=0;
            var filter=new AndCondition(
                new PropertyCondition(AutomationElement.ProcessIdProperty,pid),
                new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Button),
                new PropertyCondition(AutomationElement.IsPasswordProperty,false),
                new PropertyCondition(AutomationElement.IsOffscreenProperty,false),
                new PropertyCondition(AutomationElement.IsEnabledProperty,true),
                new PropertyCondition(AutomationElement.NameProperty,label,PropertyConditionFlags.IgnoreCase));
            foreach(var window in Overlay.WindowsOf(pid)){
                if(stop.IsCancellationRequested || !GuideAlive(id))return -1;
                var root=AutomationElement.FromHandle(window.Item1);
                if(root.Current.ProcessId!=pid)continue;
                foreach(AutomationElement button in root.FindAll(TreeScope.Descendants,filter)){
                    if(stop.IsCancellationRequested)return -1;
                    if(!button.Current.BoundingRectangle.IsEmpty && ++count>1)return 2;
                }
            }
            return GuideAlive(id)?count:-1;
        }catch(Exception){return -1;}
        finally{Interlocked.Exchange(ref scanActive,0);}
    }

    static string WatchResult(int count){
        if(count==1)return "One matching button is available. Review it in the app. Nothing was clicked.";
        if(count>1)return "Several buttons match. Nothing was clicked.";
        return count==0?null:"Could not read this app. Watching stopped.";
    }

    void OpenWatch(string id){
        if(!CanWatch(id))return;
        if(watchWindow!=null){if(exportWatchOpen)CloseWatch();else return;}
        var dialog=MakeWatchWindow("Watch for a button",true);
        watchWindow=dialog;
        var panel=new StackPanel{Margin=Theme.WindowPad};
        var input=Ui.TextField("Exact button name",120);
        var status=Ui.Note("For up to two minutes, check this app locally. Nothing will be clicked or sent.");
        panel.Children.Add(Ui.Field("Exact button name",input,Ui.Note(Scope.SelectedItem.ToString())));
        panel.Children.Add(status);
        var timer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(500)};
        var clock=new Stopwatch();
        var cancel=new CancellationTokenSource();
        var token=cancel.Token;
        var start=Ui.Primary("Start watch","Watch for this button",delegate{
            if(String.IsNullOrWhiteSpace(input.Text) || !CanWatch(id))return;
            input.IsEnabled=false;
            clock.Start();
            timer.Start();
            status.Text="Watching for up to two minutes.";
        });
        start.IsEnabled=false;
        input.TextChanged+=delegate{start.IsEnabled=!String.IsNullOrWhiteSpace(input.Text);};
        input.IsEnabledChanged+=delegate{start.Visibility=Show(input.IsEnabled);};
        var close=Ui.Plain("Stop","Stop watching and close",CloseWatch);
        panel.Children.Add(start);
        panel.Children.Add(close);
        bool scanning=false;
        long nextScan=0;
        Action<string> finish=message=>{
            timer.Stop();
            cancel.Cancel();
            status.Text=message;
            close.Content="Close";
            System.Windows.Automation.AutomationProperties.SetName(close,"Close");
            System.Media.SystemSounds.Asterisk.Play();
        };
        Func<bool> expired=delegate{
            if(token.IsCancellationRequested)return true;
            if(!CanWatch(id)){CloseWatch();return true;}
            if(clock.Elapsed.TotalSeconds<120)return false;
            finish("Two minutes elapsed. Watching stopped.");
            return true;
        };
        timer.Tick+=async delegate{
            if(expired() || scanning)return;
            int remaining=120-(int)clock.Elapsed.TotalSeconds;
            status.Text="Watching locally. Seconds left: "+remaining;
            if(clock.ElapsedMilliseconds<nextScan)return;
            nextScan=clock.ElapsedMilliseconds+1500;
            scanning=true;
            string label=input.Text.Trim();
            int count=await Task.Run(()=>WatchMatches(id,label,token));
            scanning=false;
            if(expired())return;
            string message=WatchResult(count);
            if(message!=null)finish(message);
        };
        dialog.Content=panel;
        dialog.PreviewKeyDown+=(s,e)=>{if(e.Key==Key.Escape){e.Handled=true;CloseWatch();}};
        dialog.Closed+=delegate{timer.Stop();cancel.Cancel();cancel.Dispose();if(watchWindow==dialog)watchWindow=null;};
        dialog.Loaded+=delegate{input.Focus();};
        dialog.ShowDialog();
    }

    Task Check_ControlWatch(){
        if(WatchResult(0)!=null || WatchResult(1)==WatchResult(2) || WatchResult(-1)==null ||
           WatchMatches("0-0","Test",CancellationToken.None)!=-1 ||
           WatchMatches("0-0","Test",new CancellationToken(true))!=-1)
            throw new Exception("A watch accepted a missing app or ambiguous control");
        return Task.FromResult(true);
    }
}
