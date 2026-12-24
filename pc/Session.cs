using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows;
using System.Windows.Controls;

// Pause on takeover (issue 2) and the single-use review of one sensitive action (issue 1).
partial class Desktop {
    // The worker's events for pause and review (see the control protocol in pc/ARCHITECTURE.md).
    void Init_Session(){
        Ui.Role(PauseTask,Ui.RoleSecondary);
        On("completed",e=>{completed=(e.Text+"\n"+completed);completed=completed.Substring(0,Math.Min(750,completed.Length));});
        On("paused",e=>{if(liveOn)return;paused=true;StopWorker();});   // Live goes on; Mute and Stop are its controls
        On("review",e=>ReviewAction(runScope,e.Text,(string)e.Data["id"],(System.Collections.IList)e.Data["region"],ReviewDestination(e.Data),ReviewMismatch(e.Data)?DeskRules.Mismatch:null,(int)(UsageInt(e.Data,"seconds")??ReviewSeconds)));
        On("dismiss",e=>{if(challenge==(string)e.Data["id"]){DismissReview();Silence();}});
        PauseTask.Click+=delegate{PauseOrResume();};
    }
    // The shared app of the running task, for the review window.
    string runScope="";
    bool paused;
    string completed="";
    Button barPause;
    void PauseOrResume(){
        if(paused){
            if(Busy)return;
            if(cfg.Vendor==7 && completed.Length>0){
                Stop();Add("Result","The local command already completed.");return;
            }
            ResumeTask();
        }else if(Busy && !cancelled && !liveOn && !liveRunActive){
            paused=true;StopWorker();
        }
    }
    async void ResumeTask(){
        try{await Run(true);}catch(Exception ex){Add("Issue",ex.Message);}
    }
    void PauseState(){
        // Never resume a playbook step as an ordinary command without its role check.
        if(replaying && paused && !Busy){abortPlaybook=true;paused=false;cancelled=true;}
        string label=paused && Busy?"Pausing":paused?"Resume":"Pause";
        PauseTask.Content=label;
        PauseTask.Visibility=Show((paused || Busy) && Acting(mode) && !liveOn && !liveRunActive);
        PauseTask.IsEnabled=!Busy || !cancelled;
        PauseTask.ToolTip=paused?"Continue the paused task":"Pause and stop screen sharing";
        if(barPause!=null){
            barPause.Content=label;
            barPause.Visibility=PauseTask.Visibility;
            barPause.IsEnabled=PauseTask.IsEnabled;
        }
        if(paused && !Busy){
            pausedKeys.Start();
            cancelled=failed=finished=false;
            Status.Text="Screen sharing stopped";
            response=String.IsNullOrEmpty(Prompt.Text)?"Resume from the current screen or stop here.":
                "Resume continues the original task. Your unsent draft stays here.";
            Add("Paused",response);
        }
        if(!Busy){
            Clear.IsEnabled=Settings.IsEnabled=Provider.IsEnabled=Options.IsEnabled=Prompt.IsEnabled=Mic.IsEnabled=SendTask.IsEnabled=!paused;
            if(!paused)SetMode(mode);
        }
        // Paused: Go stays Stop (it discards the paused task) in the signal colour (App.cs ShowHome).
        ShowHome();
        UpdateFloat();
    }
    Window actionReview;
    string challenge;
    // The worker declines a review nobody answers after the event's `seconds`; this is the shortest (freefall_pc/features/review.py).
    const int ReviewSeconds=45;
    // The review's heading: the step (the first line of what the worker sent) as a question,
    // "Send draft?". What follows that line (the visible fields) stays under the heading.
    static string ReviewQuestion(string description,out string rest){
        var lines=(description??"").Replace("\r","").Split('\n');
        string step=lines[0].Trim().TrimEnd('.','?',':');
        rest=String.Join("\n",lines.Skip(1)).Trim();
        if(step.Length==0)return "Allow this step?";
        return Char.ToUpperInvariant(step[0])+step.Substring(1)+"?";
    }
    const string ReviewMore="There is more above. Scroll to read it.";
    static bool ReviewHides(ScrollViewer v){return v.VerticalOffset<v.ScrollableHeight-1;}
    void DismissReview(){
        var w=actionReview;
        actionReview=null;challenge=null;reviewing=false;
        if(w!=null)w.Close();
    }
    void Decide(bool allow){
        string id=challenge;
        DismissReview();Silence();aloudDeclined=!allow;
        if(id==null || !Busy || cancelled)return;
        // One control line on the worker's own stdin pipe: {"op":"review","id":...,"approve":...}.
        if(!Send("review",new Dictionary<string,object>{{"id",id},{"approve",allow}}))Stop();
    }
    void ReviewAction(string scope,string description,string id,System.Collections.IList region,string destination=null,string mismatch=null,int seconds=ReviewSeconds){
        if(actionReview!=null){Stop();return;}
        Silence();ClearMark();reviewing=true;challenge=id;timeClock.Start();   // with no time limit too: a closed app ends the wait
        // In Drive and Live the review never takes focus from the app being driven (features/Live.cs):
        // it shows without activating, and a click on it does not activate it, so after the
        // decision the keys still go to that app.
        bool takesFocus=ReviewTakesFocus;
        var w=actionReview=new Window{Title="Review one action",Width=Theme.ReviewWidth,SizeToContent=SizeToContent.Height,ShowActivated=takesFocus,
            Topmost=true,ResizeMode=ResizeMode.NoResize,WindowStartupLocation=WindowStartupLocation.CenterScreen,UseLayoutRounding=true};
        Ui.Paint(w,Window.BackgroundProperty,Token.Ground);Ui.Paint(w,Window.ForegroundProperty,Token.Ink);
        w.SetResourceReference(Window.FontFamilyProperty,"FontSans");w.FontSize=Theme.SizeBody;
        // Kept out of screen capture like the companion bubble: the brain's
        // stale-plan check must not see the review as a change in the app.
        // The self-test's -review.png is rendered from the visual tree, not captured.
        w.SourceInitialized+=delegate{
            Chrome(w);
            var hw=new System.Windows.Interop.WindowInteropHelper(w).Handle;
            SetWindowDisplayAffinity(hw,0x11);
            if(!takesFocus)SetWindowLong(hw,-20,GetWindowLong(hw,-20)|0x08000000);
        };
        // Never taller than the screen. The text scrolls when it must; where the step goes and the buttons do not,
        // so the choice is never in view without them, and a line there says when there is more to read.
        w.MaxHeight=SystemParameters.WorkArea.Height;
        var page=new Grid{Margin=Theme.WindowPad};
        page.RowDefinitions.Add(new RowDefinition());page.RowDefinitions.Add(new RowDefinition{Height=GridLength.Auto});
        var stack=new StackPanel();var foot=new StackPanel();
        var body=new ScrollViewer{Content=stack,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,Focusable=false};
        Grid.SetRow(foot,1);page.Children.Add(body);page.Children.Add(foot);
        var more=Ui.Note(ReviewMore);
        more.Visibility=Visibility.Collapsed;foot.Children.Add(more);
        // The screen may show something else than was asked for (match_check.py): said first, before the question.
        if(mismatch!=null){
            var wrong=Ui.Text(mismatch,Theme.BodyStrong,Token.Ink);wrong.TextWrapping=TextWrapping.Wrap;wrong.TextTrimming=TextTrimming.None;wrong.Margin=Theme.Below;
            stack.Children.Add(wrong);
        }
        string details;
        var heading=Ui.Text(ReviewQuestion(description,out details),Theme.SayLarge,Token.Ink);
        heading.TextWrapping=TextWrapping.Wrap;heading.TextTrimming=TextTrimming.None;
        stack.Children.Add(heading);
        // The app as a fact line under the heading, as in the approval dialog; the step itself in Say.
        var where=Ui.FactLine(scope);where.TextTrimming=TextTrimming.None;where.Margin=Theme.NoteGap;
        stack.Children.Add(where);
        if(!String.IsNullOrEmpty(destination)){
            var to=Ui.Text(destination,Theme.BodyStrong,Token.Ink);to.TextWrapping=TextWrapping.Wrap;to.TextTrimming=TextTrimming.None;to.Margin=Theme.Above;
            foot.Children.Add(to);
        }
        var what=Ui.Text(details,Theme.Say,Token.Ink);what.TextWrapping=TextWrapping.Wrap;what.TextTrimming=TextTrimming.None;
        var box=new ScrollViewer{MaxHeight=Theme.ReviewMax,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,Content=what,Margin=Theme.Above,
            Visibility=Show(details.Length>0)};
        stack.Children.Add(box);
        Action fit=delegate{
            // One thing scrolls: the fields in their box, or all of the text when it does not fit the screen.
            if(body.ScrollableHeight>0)box.MaxHeight=Double.PositiveInfinity;
            // Once shown the line keeps its room, so the buttons never move under a press.
            if(ReviewHides(body) || ReviewHides(box))more.Visibility=Visibility.Visible;
            else if(more.Visibility==Visibility.Visible)more.Visibility=Visibility.Hidden;
        };
        body.ScrollChanged+=delegate{fit();};   // the box's own reach it too
        box.PreviewMouseWheel+=(s,e)=>{
            if(e.Delta<0?ReviewHides(box):box.VerticalOffset>0)return;
            e.Handled=true;
            body.RaiseEvent(new System.Windows.Input.MouseWheelEventArgs(e.MouseDevice,e.Timestamp,e.Delta){RoutedEvent=UIElement.MouseWheelEvent});
        };
        var note=Ui.Text("Check the destination and contents in the app"+(seconds>ReviewSeconds?", again if you were away":"")+". If you do nothing, this is declined in "+DeskRules.Wait(seconds)+"."+
            (lentTo!=null && !takesFocus?" Answer with the mouse: the keyboard stays with the app.":""),Theme.Body,Token.InkSoft);
        note.TextWrapping=TextWrapping.Wrap;note.TextTrimming=TextTrimming.None;note.Margin=Theme.Above;
        stack.Children.Add(note);
        var why=Ui.Note("");why.Visibility=Visibility.Collapsed;stack.Children.Add(why);
        var buttons=new StackPanel{Orientation=Orientation.Horizontal,HorizontalAlignment=HorizontalAlignment.Right,Margin=Theme.ActionsRow};
        var stop=Ui.Secondary("Stop task","Stop task",Stop);Ui.Paint(stop,Control.ForegroundProperty,Token.Signal);stop.Margin=Theme.After;
        var no=Ui.Secondary("Decline","Decline",delegate{Decide(false);});no.Margin=Theme.After;no.IsDefault=true;   // Enter declines unless the person moved to Allow once
        var yes=Ui.Primary("Allow once","Allow once",delegate{Decide(true);});
        buttons.Children.Add(stop);buttons.Children.Add(no);buttons.Children.Add(yes);
        foot.Children.Add(buttons);w.Content=page;
        System.Windows.Automation.AutomationProperties.SetName(w,NameOf(mismatch,heading.Text,scope,destination,details,note.Text));   // as in Approval (App.cs)
        w.Loaded+=delegate{
            if(takesFocus)no.Focus();
            fit();w.UpdateLayout();   // the line has its room before the window has its place
            // Beside the app, or beside Jump Master's own window when it cannot be (pc/features/ReviewFallback.cs).
            PlaceReview(w,region,why,scope);
        };
        w.PreviewKeyDown+=(s,e)=>{
            if(e.Key==System.Windows.Input.Key.Escape){e.Handled=true;Decide(false);}
            // The text moves and the focus stays on Decline.
            var text=body.ScrollableHeight>0?body:box;
            if(e.Key==System.Windows.Input.Key.PageDown){e.Handled=true;text.PageDown();}
            else if(e.Key==System.Windows.Input.Key.PageUp){e.Handled=true;text.PageUp();}
        };
        w.Closed+=delegate{if(actionReview==w){actionReview=null;Decide(false);}};
        w.Show();
        ReadNotice(AloudRules.Waiting);   // features/Aloud.cs
    }
}
