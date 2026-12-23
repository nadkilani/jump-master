using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

// Find a moment in a video (#16). With the video player chosen as the app,
// the home screen offers "Find a moment"; a short dialog asks what to find and
// an optional time range. The search is a Background task with the normal
// approval: the worker (freefall_pc/features/video_search.py) pauses the
// video, clicks its timeline and asks the model about one frame per sample,
// then leaves it at the match or puts it back. The result row has the time, a
// short reason and controls to go back to where the video was, or to the match;
// each is another Background task with its own approval. Nothing here posts
// input, and no frame is kept.
partial class Desktop {
    // Players whose timeline the search reads. Others can still be searched from the tray.
    static readonly string[] VideoPlayers={"Microsoft.Media.Player"};
    const int VideoFrames=16, VideoSeeks=18;   // video_search.py MAX_FRAMES, MAX_FRAMES + 2

    Dictionary<string,object> videoPending;   // only while its own Run is being started
    FrameworkElement videoOffer, videoResultCard;
    TextBlock videoResult;
    Button videoBack, videoAgain;
    double videoStart=-1, videoFound=-1, videoBegan=-1;
    string videoIdentity="";   // the app instance the result is about: its controls move only that video

    void Init_VideoSearch(){
        var find=Ui.Plain("Find a moment in this video","Find a moment in this video",delegate{VideoAsk();});
        find.HorizontalAlignment=HorizontalAlignment.Left;
        videoOffer=Ui.Card(find);
        videoResult=Ui.FactLine();
        videoBack=Ui.Secondary("Back","Move the video back to where it was",delegate{VideoJump(videoStart);});
        videoAgain=Ui.Plain("Go to the moment","Move the video to the moment found",delegate{VideoJump(videoFound);});
        videoBack.Margin=Theme.After;
        var buttons=new StackPanel{Orientation=Orientation.Horizontal,Margin=Theme.NoteGap};
        buttons.Children.Add(videoBack);buttons.Children.Add(videoAgain);
        var stack=new StackPanel();stack.Children.Add(videoResult);stack.Children.Add(buttons);
        videoResultCard=Ui.Card(stack);
        AddDashboardCard(530,delegate{return videoOffer;});
        AddDashboardCard(531,delegate{return videoResultCard;});
        AddTrayItem("Find a moment in a video",delegate{Restore();VideoAsk();});

        AddRequestFields(delegate(RunPlan plan,Dictionary<string,object> request){
            if(videoPending!=null)request["video_search"]=videoPending;
        });
        AddApprovalLine(delegate(RunPlan plan){
            if(videoPending==null)return null;
            if(videoPending.ContainsKey("seek"))return "Jump Master clicks the video's timeline once to move it to "+VideoTimes.Say(Convert.ToDouble(videoPending["seek"]))+".";
            return "To find the moment, Jump Master pauses the video, clicks its timeline up to "+VideoSeeks+" times and sends "+Current+" up to "+VideoFrames+
                " frames of it, one with each question. That can be more screenshots than a usual task. No frame is saved.";
        });
        On("video_moment",e=>{
            object at,start,reason;
            e.Data.TryGetValue("at",out at);e.Data.TryGetValue("start",out start);e.Data.TryGetValue("reason",out reason);
            bool found=e.Data.ContainsKey("found") && e.Data["found"] is bool && (bool)e.Data["found"];
            videoStart=start==null?-1:Convert.ToDouble(start);
            videoFound=found && at!=null?Convert.ToDouble(at):-1;
            videoResult.Text=found?Ui.Facts("Found at "+VideoTimes.Say(videoFound),reason as string)
                :Ui.Facts("No reliable match","the video is back at "+VideoTimes.Say(videoStart));
            VideoShow();
        });
        // Where the video was when the search began: a search stopped part way (Stop, the
        // usage limit, a problem) still offers to put it back.
        On("video_start",e=>{object start;e.Data.TryGetValue("start",out start);videoBegan=start==null?-1:Convert.ToDouble(start);});
        ScopeChanged+=VideoShow;
        TaskStarting+=delegate(RunPlan plan){videoBegan=-1;if(videoPending==null || !videoPending.ContainsKey("seek")){videoStart=videoFound=-1;}if(videoPending!=null)videoIdentity=plan.Identity??"";VideoShow();};
        TaskEnded+=r=>{
            if(videoBegan>=0 && videoStart<0){
                videoStart=videoBegan;videoFound=-1;
                videoResult.Text=Ui.Facts("Search stopped","the video was at "+VideoTimes.Say(videoStart)+" when it began");
            }
            videoBegan=-1;
            VideoShow();
        };
        SettingsSaved+=VideoShow;
        ConversationCleared+=delegate{videoStart=videoFound=-1;VideoShow();};
        HomeReset+=delegate{videoStart=videoFound=-1;VideoShow();};
        VideoShow();
    }
    string VideoApp(){
        if(Scope.SelectedIndex<=0 || Scope.SelectedItem==null)return null;
        string scope=Scope.SelectedItem.ToString();
        int cut=scope.LastIndexOf("   ·   ",StringComparison.Ordinal);
        return cut>0?scope.Substring(0,cut):scope;
    }
    bool VideoReady {get{return !Demo && cfg.Vendor!=7 && !Busy && !paused && VideoApp()!=null;}}
    // The app chosen now is the instance the result came from (another app, or the player restarted: no).
    bool VideoHere {get{int i=Scope.SelectedIndex;return (i>0 && i<identities.Count?identities[i]:"")==videoIdentity;}}
    void VideoShow(){
        if(videoOffer==null)return;
        string app=VideoApp();
        videoOffer.Visibility=Show(VideoReady && VideoPlayers.Any(p=>p.Equals(app,StringComparison.OrdinalIgnoreCase)) && videoStart<0);
        videoResultCard.Visibility=Show(videoStart>=0 && !Busy && VideoHere);
        videoBack.Content="Back to "+VideoTimes.Say(Math.Max(0,videoStart));
        videoAgain.Content="Go to "+VideoTimes.Say(Math.Max(0,videoFound));
        videoBack.IsEnabled=videoAgain.IsEnabled=VideoReady && VideoHere;
        videoAgain.Visibility=Show(videoFound>=0);
        if(Dashboard!=null)Dashboard.Visibility=Show(Dashboard.Children.OfType<UIElement>().Any(c=>c.Visibility==Visibility.Visible));
    }

    // What to find and where, then the normal approval.
    void VideoAsk(){
        if(!VideoReady){Add("Issue","Choose the video's app from the list first. Searching runs with a model, not the offline demo or local commands.");return;}
        string app=VideoApp();
        var dialog=new Window{Title="Find a moment",Owner=win,ShowInTaskbar=false,WindowStartupLocation=WindowStartupLocation.CenterOwner,
            Width=Theme.DialogWidth,SizeToContent=SizeToContent.Height,ResizeMode=ResizeMode.NoResize,UseLayoutRounding=true};
        Ui.Paint(dialog,Window.BackgroundProperty,Token.Ground);Ui.Paint(dialog,Window.ForegroundProperty,Token.Ink);
        dialog.SetResourceReference(Window.FontFamilyProperty,"FontSans");dialog.FontSize=Theme.SizeBody;
        dialog.SourceInitialized+=delegate{Chrome(dialog);};
        var stack=new StackPanel{Margin=Theme.WindowPad};
        stack.Children.Add(Ui.FactLine("Find a moment in "+app,"Background"));
        var what=Ui.TextField("What to find",300);
        var whatField=Ui.Field("What to find",what);whatField.Margin=Theme.Above;
        stack.Children.Add(whatField);
        var from=Ui.TextField("From",8);var to=Ui.TextField("To",8);
        var range=new Grid{Margin=Theme.Above};
        range.ColumnDefinitions.Add(new ColumnDefinition());range.ColumnDefinitions.Add(new ColumnDefinition());
        var fromField=Ui.Field("From, like 1:30",from);fromField.Margin=Theme.After;
        var toField=Ui.Field("To",to);Grid.SetColumn(toField,1);
        range.Children.Add(fromField);range.Children.Add(toField);
        stack.Children.Add(range);
        stack.Children.Add(Ui.Note("Leave the range empty to search the whole video. A narrow range finds short moments more reliably."));
        var problem=Ui.Note("");problem.Visibility=Visibility.Collapsed;
        stack.Children.Add(problem);
        var buttons=new StackPanel{Orientation=Orientation.Horizontal,HorizontalAlignment=HorizontalAlignment.Right,Margin=Theme.ActionsRow};
        var cancel=Ui.Secondary("Don't search","Don't search the video",delegate{dialog.DialogResult=false;});
        cancel.IsCancel=true;cancel.Margin=Theme.After;
        Dictionary<string,object> spec=null;
        var go=Ui.Primary("Search video","Search the video",delegate{
            double a=VideoTimes.Parse(from.Text), b=VideoTimes.Parse(to.Text);
            string error=VideoTimes.Check(what.Text,a,b);
            if(error!=null){problem.Text=error;problem.Visibility=Visibility.Visible;return;}
            spec=new Dictionary<string,object>{{"what",what.Text.Trim()},{"from",a>=0?(object)a:null},{"to",b>=0?(object)b:null}};
            dialog.DialogResult=true;
        });
        go.IsDefault=true;
        buttons.Children.Add(cancel);buttons.Children.Add(go);stack.Children.Add(buttons);
        dialog.Content=stack;
        dialog.Loaded+=delegate{what.Focus();};
        if(dialog.ShowDialog()!=true || spec==null)return;
        VideoRun(spec,"Find where "+spec["what"]+" appears in the video");
    }
    // Move the video (the result row's controls): another approved Background task.
    void VideoJump(double seconds){
        if(seconds<0 || !VideoReady || !VideoHere)return;
        VideoRun(new Dictionary<string,object>{{"seek",seconds}},"Move the video to "+VideoTimes.Say(seconds));
    }
    async void VideoRun(Dictionary<string,object> spec,string task){
        if(Busy || WorkspaceHolds(delegate{VideoRun(spec,task);}))return;
        // A search needs the video's own app. With the whole desktop or no app chosen it does not start.
        if(!VideoReady){Add("Issue","Choose the video's app from the list first.");return;}
        WalkEnd();   // features/Walk.cs
        int before=mode;
        SetMode(2);
        Prompt.Text=task;
        videoPending=spec;
        try{await Run();}
        catch(Exception ex){Add("Issue",ex.Message);}
        // The person's own mode comes back, unless the search was paused and waits for Resume.
        finally{videoPending=null;if(!Busy && !paused && mode==2)SetMode(before);VideoShow();}
    }

    async Task Check_VideoSearch(){
        Restore();Back();
        if(videoOffer.Visibility==Visibility.Visible || videoResultCard.Visibility==Visibility.Visible)throw new Exception("Video search shown on the first screen");
        // A result as the worker sends it, about the app chosen now (none in the demo).
        videoIdentity="";
        Dispatch(new Dictionary<string,object>{{"kind","video_moment"},{"text","Found at 0:25."},{"found",true},{"at",25.0},{"start",190.0},{"reason","the settings dialog is open"}});
        if(videoResultCard.Visibility!=Visibility.Visible || videoResult.Text!="Found at 0:25 · the settings dialog is open" ||
           (string)videoBack.Content!="Back to 3:10" || (string)videoAgain.Content!="Go to 0:25")
            throw new Exception("Bad video result: "+videoResult.Text);
        // The demo cannot search: the controls are off and the request never carries a search.
        if(videoBack.IsEnabled)throw new Exception("Video controls enabled in the offline demo");
        Dispatch(new Dictionary<string,object>{{"kind","video_moment"},{"text","No reliable match."},{"found",false},{"at",null},{"start",10.0},{"reason",""}});
        if(videoResult.Text!="No reliable match · the video is back at 0:10" || videoAgain.Visibility==Visibility.Visible)throw new Exception("Bad no-match row: "+videoResult.Text);
        // Another app, or the player started again: the result and its controls are not offered there.
        videoIdentity="4312-1";VideoShow();
        if(videoResultCard.Visibility==Visibility.Visible || videoBack.IsEnabled)throw new Exception("A video result is offered for another app");
        videoIdentity="";VideoShow();
        Back();
        if(videoResultCard.Visibility==Visibility.Visible)throw new Exception("The video result outlived the cleared activity");
        // A search stopped part way still offers to put the video back.
        Dispatch(new Dictionary<string,object>{{"kind","video_start"},{"start",42.0}});
        Raise(TaskEnded,new TaskResult{Task="Find where x appears in the video",Mode=2,Answer="",Outcome="stopped"});
        if(videoResultCard.Visibility!=Visibility.Visible || (string)videoBack.Content!="Back to 0:42")throw new Exception("No way back after a stopped search");
        Back();
        // A search that does not start (here: no app chosen) leaves the person's mode as it was.
        int savedMode=mode;SetMode(0);
        VideoRun(new Dictionary<string,object>{{"what","x"}},"Find where x appears in the video");
        if(mode!=0 || videoPending!=null)throw new Exception("A video search left the mode at Background");
        Prompt.Clear();SetMode(savedMode);Back();
        await Task.Yield();
    }
}
