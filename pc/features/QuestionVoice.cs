using System;
using System.Diagnostics;
using System.Linq;
using System.Speech.Recognition;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;
using Microsoft.Win32;

partial class Desktop {
    // One utterance fills a draft. It never calls the task dictation path,
    // sends a model request, accepts a proposal or writes to the source.
    sealed class QuestionVoice {
        readonly Window page;
        readonly TextBox field;
        readonly Button primary,preview;
        readonly TextBlock status;
        readonly Func<bool> prepare;
        readonly bool append;
        readonly DispatcherTimer timer=new DispatcherTimer{Interval=TimeSpan.FromSeconds(12)};
        readonly Stopwatch age=new Stopwatch();
        SpeechRecognitionEngine active;
        public readonly Button Button;
        public bool Running {get{return active!=null;}}

        public QuestionVoice(Window owner,TextBox input,Button action,TextBlock note,Func<bool> ready,Button suggestion=null,bool appendNotes=false){
            append=appendNotes;
            preview=suggestion;page=owner;field=input;primary=action;status=note;prepare=ready;
            Button=Ui.Secondary("Dictate",append?"Add a note with Windows speech recognition":"Dictate one question with Windows speech recognition",Start);
            Button.Margin=Theme.Before;
            field.TextChanged+=delegate{End();};
            page.Deactivated+=delegate{End();};
            page.Closing+=delegate{End();};
            page.PreviewKeyDown+=(s,e)=>{
                if(Running && e.Key==Key.Escape){e.Handled=true;End();}
            };
            timer.Tick+=delegate{End();};
        }
        void Draft(bool listening){
            primary.IsEnabled=!listening;
            if(preview!=null)preview.IsEnabled=!listening;
            if(listening){
                field.Focus();
                if(append)field.Select(field.Text.Length,0);
                else field.SelectAll();
            }
        }
        public static void CheckDraft(){
            var input=Ui.TextField("Question",180);
            input.Text="original";
            var send=new Button();
            var open=new Button();
            var window=new Window();
            var voice=new QuestionVoice(window,input,send,Ui.Note(""),()=>true,open);
            voice.Draft(true);
            if(open.IsEnabled || send.IsEnabled || input.SelectedText!="original")throw new Exception("Dictation did not yield to typing");
            voice.Draft(false);
            var notes=Ui.TextArea("Notes",100);
            var dictation=new QuestionVoice(window,notes,send,Ui.Note(""),()=>true,appendNotes:true);
            dictation.Fill("Hotel",0.8f,true);
            dictation.Fill("Uncertain",0.3f,true);
            dictation.Fill("Flight",0.9f,true);
            if(notes.Text!="Hotel"+Environment.NewLine+"Flight")
                throw new Exception("Dictation must keep previous notes and skip uncertain words.");
            window.Close();
            if(!open.IsEnabled || !send.IsEnabled || input.Text!="original" || open.Visibility!=Visibility.Visible)
                throw new Exception("Cancel discarded the proposal");
        }
        void Start(){
            if(Running){End();return;}
            if(!page.IsActive || !prepare())return;
            try{
                var info=SpeechRecognitionEngine.InstalledRecognizers().FirstOrDefault(x=>x.Culture.TwoLetterISOLanguageName=="en");
                if(info==null){status.Text="Install Windows English speech recognition or type instead.";return;}
                var engine=active=new SpeechRecognitionEngine(info);
                engine.LoadGrammar(new DictationGrammar());
                engine.InitialSilenceTimeout=engine.BabbleTimeout=timer.Interval;
                engine.RecognizeCompleted+=(sender,e)=>page.Dispatcher.BeginInvoke(new Action(delegate{
                    if(active!=engine)return;
                    var result=e.Cancelled || e.Error!=null?null:e.Result;
                    bool current=age.Elapsed<timer.Interval && page.IsActive;
                    End();
                    Fill(result==null?null:result.Text,result==null?0:result.Confidence,current);
                }));
                SystemEvents.SessionSwitch+=Switched;
                Draft(true);Ui.Role(primary,Ui.RoleSecondary);
                Ui.Role(Button,Ui.RoleLive);Button.Content="Stop";
                status.Text="Listening on this PC for up to 12 seconds. Esc cancels.";
                age.Restart();timer.Start();
                engine.SetInputToDefaultAudioDevice();
                engine.RecognizeAsync(RecognizeMode.Single);
            }catch(Exception){
                End();status.Text="Could not start dictation. Check the microphone or type instead.";
            }
        }
        void Fill(string heard,float confidence,bool current){
            string separator=append && field.Text.Length>0?Environment.NewLine:"";
            int remaining=field.MaxLength-(append?field.Text.Length+separator.Length:0);
            string words=Accept(heard,confidence,current,remaining);
            if(words==null){status.Text="Could not confirm the words. Try again or type instead.";return;}
            if(append)field.Select(field.Text.Length,0);
            else field.SelectAll();
            field.SelectedText=separator+words;
            field.CaretIndex=field.Text.Length;
            field.Focus();status.Text="Check the words before continuing.";
        }
        void Switched(object sender,SessionSwitchEventArgs e){
            page.Dispatcher.BeginInvoke(new Action(End),DispatcherPriority.Send);
        }
        public void End(){
            var old=active;
            if(old==null)return;
            active=null;timer.Stop();age.Stop();
            SystemEvents.SessionSwitch-=Switched;
            try{old.RecognizeAsyncCancel();}catch(InvalidOperationException){}
            finally{old.Dispose();}
            Draft(false);Ui.Role(primary,Ui.RolePrimary);
            Ui.Role(Button,Ui.RoleSecondary);Button.Content="Dictate";
            status.Text="Microphone off.";
        }
        public static string Accept(string heard,float confidence,bool current,int max){
            if(!current || String.IsNullOrWhiteSpace(heard) || !(confidence>=0.60f) ||
               heard.Length>max || heard.Any(Char.IsControl))return null;
            return heard.Trim();
        }
    }

    Task Check_QuestionVoice(){
        QuestionVoice.CheckDraft();
        string question="what would happen if we halved it?";
        if(QuestionVoice.Accept(question,0.8f,true,180)!=question ||
           QuestionVoice.Accept(question,0.8f,false,180)!=null ||
           QuestionVoice.Accept(question,0.3f,true,180)!=null ||
           QuestionVoice.Accept(question,0.8f,true,8)!=null ||
           QuestionVoice.Accept("keep half\nsave",1,true,180)!=null)
            throw new Exception("Accepted stale or uncertain speech");
        return Task.FromResult(0);
    }
}
