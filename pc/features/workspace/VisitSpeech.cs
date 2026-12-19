using System;
using System.Linq;
using System.Speech.Recognition;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;
using Microsoft.Win32;

sealed partial class VisitPreview {
    readonly TextBlock speechStatus=Ui.Note("");
    readonly TextBox phrase=Ui.TextField("Chart request",180);
    readonly Button microphone=Ui.Secondary("Speak once","Listen for one local chart request",null);
    readonly StackPanel requests=new StackPanel();
    readonly DispatcherTimer timeout=new DispatcherTimer{Interval=TimeSpan.FromSeconds(8)};
    SpeechRecognitionEngine listening;
    Button applyRequest;

    public void AddRequests(Window page){
        AddTiming(page);
        var line=new DockPanel();
        applyRequest=Ui.Secondary("Try","Try the typed request on this chart",delegate{Interpret(phrase.Text);});
        foreach(var b in new[]{microphone,applyRequest}){
            DockPanel.SetDock(b,Dock.Right);b.Margin=Theme.Before;line.Children.Add(b);
        }
        line.Children.Add(phrase);
        requests.Margin=Theme.RowGap;
        requests.Children.Add(Ui.Field("Type or speak one request",line));
        requests.Children.Add(Ui.Note("Type “what about "+data.Name(data.Count-1)+"?” or “compare with "+data.Name(0)+"”. Try saying “keep half”, “next row” or “keep them and explain”. Speech uses Windows English recognition on this PC for up to 8 seconds."));
        requests.Children.Add(speechStatus);
        Children.Insert(Children.IndexOf(control),requests);
        phrase.KeyDown+=(s,e)=>{
            if(e.Key==Key.Enter){e.Handled=true;Interpret(phrase.Text);}
        };
        microphone.Click+=delegate{
            if(listening!=null){EndListening();return;}
            Listen(page);
        };
        timeout.Tick+=delegate{EndListening();};
        phrase.TextChanged+=delegate{
            EndListening();
            accept.IsEnabled=String.IsNullOrWhiteSpace(phrase.Text);
        };
        day.DropDownOpened+=delegate{EndListening();};
        share.ValueChanged+=delegate{EndListening();};
        page.Deactivated+=delegate{EndListening();};
        page.Closed+=delegate{EndListening();};
        page.PreviewKeyDown+=(s,e)=>{
            if(e.Key==Key.Escape && listening!=null){e.Handled=true;EndListening();}
        };
    }

    public void Interpret(string text,bool typed=true){
        EndListening();
        if(stage==Stage.Added)return;
        int target,percent;
        ChartCommand.Intent intent;
        int? reference;
        string issue=data.Resolve(text,Selected,out target,out percent,out intent,out reference,stage==Stage.Compare);
        if(issue==null && intent==ChartCommand.Intent.Move && target==baseline)
            issue="That row is the comparison. Choose a different row.";
        if(issue!=null){speechStatus.Text=issue;phrase.Focus();return;}
        if(target!=Selected){
            // Changing the selection first returns the view to Source.
            if(stage==Stage.Compare && intent==ChartCommand.Intent.Explain)Record(ChartTrial.Event.Correct);
            following=intent==ChartCommand.Intent.Move;
            try{day.SelectedIndex=target;}
            finally{following=false;}
        }
        switch(intent){
            case ChartCommand.Intent.Guide:
                guide.IsChecked=true;
                cue.BringIntoView();
                break;
            case ChartCommand.Intent.Shorten:
            case ChartCommand.Intent.Expand:
                if(!CanShorten){
                    speechStatus.Text="Propose a caption comparing two rows first.";
                    phrase.Focus();return;
                }
                SetBrief(intent==ChartCommand.Intent.Shorten);
                break;
            case ChartCommand.Intent.Move:
                break;
            case ChartCommand.Intent.Remove:
            case ChartCommand.Intent.Share:
                Change(Stage.Compare);
                share.Value=percent;
                break;
            case ChartCommand.Intent.Explain:
                Change(Stage.Draft,reference);
                break;
            case ChartCommand.Intent.Discard:
                CancelPreview();
                break;
            default:
                speechStatus.Text="Choose a phrase from the examples.";
                return;
        }
        phrase.Clear();
        speechStatus.Text="";
    }
    void Listen(Window page){
        if(!page.IsActive || stage==Stage.Added)return;
        try{
            var info=SpeechRecognitionEngine.InstalledRecognizers().FirstOrDefault(r=>r.Culture.TwoLetterISOLanguageName=="en");
            if(info==null){speechStatus.Text="Install Windows English speech recognition or type a request.";return;}
            var engine=listening=new SpeechRecognitionEngine(info);
            var grammar=new GrammarBuilder{Culture=info.Culture};
            grammar.Append(new Choices(data.Spoken()));
            engine.LoadGrammar(new Grammar(grammar));
            engine.InitialSilenceTimeout=timeout.Interval;
            engine.BabbleTimeout=timeout.Interval;
            var duration=System.Diagnostics.Stopwatch.StartNew();
            engine.RecognizeCompleted+=(sender,e)=>Dispatcher.BeginInvoke(new Action(delegate{
                // A new press gets a new engine. Neither a late callback nor a
                // result for a different target may change this preview.
                if(listening!=engine)return;
                var result=e.Cancelled || e.Error!=null || duration.Elapsed>=timeout.Interval?null:e.Result;
                string command=result!=null && result.Confidence>=0.70f?result.Text:null;
                EndListening();
                if(!page.IsActive)return;
                if(command==null){speechStatus.Text="Could not recognize a request. Try again or type it.";return;}
                Interpret(command,false);
            }));
            SystemEvents.SessionSwitch+=StopSpeechOnSwitch;
            accept.IsEnabled=false;Ui.Role(accept,Ui.RoleSecondary);
            Ui.Role(microphone,Ui.RoleLive);microphone.Content="Stop";
            AutomationProperties.SetName(microphone,"Stop listening");
            speechStatus.Text="Listening on this PC. Press Esc to stop.";
            timeout.Start();
            engine.SetInputToDefaultAudioDevice();
            engine.RecognizeAsync(RecognizeMode.Single);
        }catch(Exception){
            EndListening();
            speechStatus.Text="Could not start speech. Check the microphone or type a request.";
        }
    }
    void StopSpeechOnSwitch(object sender,SessionSwitchEventArgs e){
        Dispatcher.BeginInvoke(new Action(EndListening),DispatcherPriority.Send);
    }
    void EndListening(){
        var old=listening;
        if(old==null)return;
        listening=null;timeout.Stop();
        SystemEvents.SessionSwitch-=StopSpeechOnSwitch;
        try{old.RecognizeAsyncCancel();}catch(InvalidOperationException){}
        finally{old.Dispose();}
        accept.IsEnabled=String.IsNullOrWhiteSpace(phrase.Text);Ui.Role(accept,Ui.RolePrimary);
        Ui.Role(microphone,Ui.RoleSecondary);microphone.Content="Speak once";
        AutomationProperties.SetName(microphone,"Listen for one local chart request");
        speechStatus.Text="Microphone off.";
    }
}
