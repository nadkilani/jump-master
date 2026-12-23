using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;

// A clarifying question keeps the task open (issue 8). The worker
// (pc/freefall_pc/features/question.py) sends `question` when Jump Master needs a
// detail; the question itself is Jump Master's reply, shown as a reply row in the Say
// type and in the companion, and read aloud when that is on. This block says the
// task is waiting, keeps the goal in view, shows the time to answer and takes the
// answer: typed here, or the next request after "Jump Master" in a hands-free session
// (HandsFree.cs liveAnswer).
// The answer goes back on the worker's stdin as text for the same task and the
// same approval. It approves nothing: sensitive steps still get their own review.
// Stop cancels. New task stops this one and clears the field. A change of app or
// a closed app drops the question and stops the task.
partial class Desktop {
    string questionId, questionGoal="";
    DateTime questionEnds;
    FrameworkElement questionCard, questionBarCard;
    TextBox answerBox, answerBar;
    TextBlock questionFacts, questionTime, questionBarFacts, questionBarTime;
    bool promptAfterStop;
    Func<string,bool> questionVoice;
    readonly DispatcherTimer questionClock=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(500)};

    void Init_Question(){
        questionVoice=AnswerQuestion;
        HomeReset+=delegate{CloseQuestion();};
        questionCard=BuildQuestion(out answerBox,out questionFacts,out questionTime);
        AddDashboardCard(470,delegate{return questionCard;});
        AddCompanionCard(470,delegate{
            questionBarCard=BuildQuestion(out answerBar,out questionBarFacts,out questionBarTime);
            ShowQuestion(questionId!=null);
            return questionBarCard;
        });
        On("question",e=>{
            object id,seconds,goal;
            e.Data.TryGetValue("id",out id);e.Data.TryGetValue("seconds",out seconds);e.Data.TryGetValue("task",out goal);
            if(!(id is string) || !Busy)return;
            double s=120;
            try{s=Convert.ToDouble(seconds,System.Globalization.CultureInfo.InvariantCulture);}catch(Exception){}
            OpenQuestion((string)id,goal as string??currentTask,s);
        });
        On("question_end",e=>{
            object id;e.Data.TryGetValue("id",out id);
            if(questionId==null || !(id is string) || (string)id!=questionId)return;
            CloseQuestion();
            if(e.Text.Length>0)Add("Issue",e.Text);
        });
        questionClock.Tick+=delegate{ShowQuestionTime();};
        TaskStarting+=delegate{CloseQuestion();};
        TaskEnded+=delegate{
            CloseQuestion();
            if(promptAfterStop){promptAfterStop=false;Prompt.Clear();if(Floating){draft.Focus();}else Prompt.Focus();}
        };
        ScopeChanged+=delegate{
            if(questionId!=null && Busy){CloseQuestion();Add("Issue","The app changed, so the question was dropped and the task stopped.");Stop();}
        };
        ShowQuestion(false);
    }
    FrameworkElement BuildQuestion(out TextBox box,out TextBlock facts,out TextBlock time){
        var stack=new StackPanel();
        var top=new DockPanel();
        time=Ui.Text("",Theme.Figure,Token.InkSoft);time.Margin=Theme.Before;
        DockPanel.SetDock(time,Dock.Right);top.Children.Add(time);
        facts=Ui.FactLine();top.Children.Add(facts);
        stack.Children.Add(top);
        // Validate on submit. MaxLength clips pasted text before we can
        // inspect it, and a single-line box can lose a second line.
        box=Ui.TextField("Your answer",0);box.Margin=Theme.NoteGap;
        box.AcceptsReturn=true;box.TextWrapping=TextWrapping.Wrap;
        box.MaxHeight=Theme.DraftMax;box.VerticalScrollBarVisibility=ScrollBarVisibility.Auto;
        var field=box;
        field.TextChanged+=delegate{
            if(questionId!=null)ShowQuestionFacts(AnswerTooLong(field.Text.Trim()));
        };
        box.PreviewKeyDown+=(s,e)=>{
            if(e.Key==Key.Enter){e.Handled=true;if(!e.IsRepeat)AnswerQuestion(field.Text);}
        };
        stack.Children.Add(box);
        var buttons=new StackPanel{Orientation=Orientation.Horizontal,HorizontalAlignment=HorizontalAlignment.Right,Margin=Theme.NoteGap};
        var fresh=Ui.Plain("New task","Stop this task and start a new one",QuestionNewTask);fresh.Margin=Theme.After;
        var send=Ui.Secondary("Send answer","Send answer",delegate{AnswerQuestion(field.Text);});
        buttons.Children.Add(fresh);buttons.Children.Add(send);
        stack.Children.Add(buttons);
        return Ui.Card(stack);
    }
    void OpenQuestion(string id,string goal,double seconds){
        questionId=id;questionGoal=goal??"";
        questionEnds=DateTime.UtcNow.AddSeconds(Math.Max(1,seconds));
        foreach(var box in new[]{answerBox,answerBar})if(box!=null)box.Clear();
        TakeKeyboardBack();   // from the Word it was lent to (features/Live.cs)
        ShowQuestion(true);
        questionClock.Start();
        SetState("question","Waiting for your answer",StateBusy+50);
        // Hands-free (HandsFree.cs, Hear): the next request after "Jump Master" is the answer.
        liveAnswer=questionVoice;
        if(Floating){Expand(true);if(answerBar!=null)answerBar.Focus();}
        else answerBox.Focus();
    }
    void CloseQuestion(){
        if(questionId==null && !questionClock.IsEnabled)return;
        questionId=null;questionClock.Stop();
        if(liveAnswer==questionVoice)liveAnswer=null;
        ClearState("question");
        ShowQuestion(false);
    }
    void ShowQuestionFacts(bool tooLong){
        string goal=questionGoal.Length>80?questionGoal.Substring(0,79)+"…":questionGoal;
        string hint=tooLong?"Shorten your answer to 500 characters or fewer.":lentTo!=null && !OursInFront()?"Click in the box to answer":"Waiting for your answer";
        foreach(var facts in new[]{questionFacts,questionBarFacts})if(facts!=null)facts.Text=Ui.Facts(hint,"Task: "+goal);
    }
    void ShowQuestion(bool on){
        ShowQuestionFacts(false);
        if(questionCard!=null)questionCard.Visibility=Show(on);
        if(questionBarCard!=null)questionBarCard.Visibility=Show(on);
        ShowQuestionTime();
        if(questionCard!=null){
            Fill(Dashboard,dashboardSlots);
            Dashboard.Visibility=Show(Dashboard.Children.OfType<UIElement>().Any(c=>c.Visibility==Visibility.Visible));
        }
    }
    // The time to answer, as a fact: "1:58 to answer".
    void ShowQuestionTime(){
        string text=questionId==null?"":TaskClock((questionEnds-DateTime.UtcNow).TotalSeconds)+" to answer";
        foreach(var t in new[]{questionTime,questionBarTime})if(t!=null)t.Text=text;
    }
    static string TaskClock(double seconds){
        int t=(int)Math.Max(0,Math.Ceiling(seconds));
        return (t/60)+":"+(t%60).ToString("00");
    }
    // The shared app is still the one this task was approved for. No app (primary screen): true.
    bool TargetStillThere(){
        // A shared screen or display has no app to close (DisplayShare.cs checks the display).
        if(String.IsNullOrEmpty(taskIdentity) || taskIdentity.StartsWith(MonitorMap.Prefix,StringComparison.Ordinal))return true;
        try{
            using(var p=Process.GetProcessById(Int32.Parse(taskIdentity.Split('-')[0])))
                return !p.HasExited && p.Id+"-"+p.StartTime.ToFileTimeUtc()==taskIdentity;
        }catch(Exception){return false;}
    }
    static bool AnswerTooLong(string text){
        // The Python worker counts Unicode code points, not UTF-16 units.
        int count=0;
        for(int i=0;i<text.Length;i++){
            if(++count>500)return true;
            if(Char.IsSurrogatePair(text,i))i++;
        }
        return false;
    }
    // Send the answer to the open question. True when a question was open (handled).
    bool AnswerQuestion(string text){
        if(questionId==null)return false;
        text=(text??"").Trim();
        if(text.Length==0)return true;
        if(!Busy){CloseQuestion();return true;}
        if(cfg.DraftCheck && SensitiveText(text)){
            const string problem="Possible key or password. Edit your answer and try again.";
            if(questionFacts!=null)questionFacts.Text=problem;
            if(questionBarFacts!=null)questionBarFacts.Text=problem;
            if(Floating){
                workTyping=true;
                ShowWorkBar();
                Expand(true);
            }
            var field=Floating && answerBar!=null?answerBar:answerBox;
            if(field!=null && field.IsVisible)field.Focus();
            return true;
        }
        if(!TargetStillThere()){CloseQuestion();Add("Issue","The app closed, so the task stopped.");Stop();return true;}
        if(AnswerTooLong(text)){
            // Keep the question and its timer alive. A spoken reply can be
            // edited here too, but must never overwrite an existing draft.
            var field=Floating && answerBar!=null?answerBar:answerBox;
            if(field.Text.Length==0){field.Text=text;field.CaretIndex=field.Text.Length;}
            // A global issue focuses the task box (Enter there can stop the
            // task) and masks subsequent replies. Keep this on the question.
            ShowQuestionFacts(true);
            if(Floating && !expanded)Expand(true);
            if(field.IsVisible && !field.IsKeyboardFocusWithin)field.Focus();
            return true;
        }
        string id=questionId;
        CloseQuestion();
        // One control line on the worker's own stdin pipe: {"op":"answer","id":...,"text":...}.
        if(!Send("answer",new Dictionary<string,object>{{"id",id},{"text",text}})){Stop();return true;}
        Add("Answer",text);
        if(lentTo!=null && !testing){var lending=LendKeyboard(lentTo);}   // features/Live.cs
        return true;
    }
    void QuestionNewTask(){
        CloseQuestion();
        if(Busy){promptAfterStop=true;Stop();return;}
        Prompt.Clear();if(Floating)draft.Focus();else Prompt.Focus();
    }

    async Task Check_Question(){
        Restore();Back();
        // Not running: a question event is ignored.
        Dispatch(new Dictionary<string,object>{{"kind","question"},{"text","What should it say?"},{"id","q0"},{"task","Draft"},{"seconds",120}});
        if(questionId!=null || questionCard.Visibility==Visibility.Visible)throw new Exception("A question opened with no task running");
        OpenQuestion("q1","Draft an email to sam",120);
        await Dispatcher.Yield(DispatcherPriority.ApplicationIdle);
        if(questionCard.Visibility!=Visibility.Visible)throw new Exception("The question block is hidden");
        if(!questionFacts.Text.StartsWith("Waiting for your answer") || !questionFacts.Text.Contains("Draft an email to sam"))
            throw new Exception("The question block does not keep the goal: "+questionFacts.Text);
        if(questionTime.Text!="2:00 to answer" && questionTime.Text!="1:59 to answer")throw new Exception("Bad answer time: "+questionTime.Text);
        if(Captioned("",StateBusy)!="Waiting for your answer")throw new Exception("The caption does not say it waits");
        if(liveAnswer!=questionVoice)throw new Exception("Hands-free does not take the answer");
        string edge=new string('x',499)+"\U0001F680";
        if(answerBox.MaxLength!=0 || !answerBox.AcceptsReturn || AnswerTooLong(edge) || !AnswerTooLong(edge+"!"))
            throw new Exception("The answer field can lose part of a reply");
        var priorError=lastError;
        answerBox.Text=edge+"!";
        if(!questionFacts.Text.Contains("500") || lastError!=priorError)
            throw new Exception("Answer length needs a warning on the question only");
        answerBox.Text=edge;
        if(!questionFacts.Text.StartsWith("Waiting for your answer") || lastError!=priorError)
            throw new Exception("Shortening the answer left a stale warning");
        answerBox.Clear();
        int filled=FindAll<Button>(win).Count(b=>b.IsVisible && Ui.Filled(b));
        if(filled!=1)throw new Exception("Question: "+filled+" filled buttons in view, want 1");
        // A late or unknown end leaves it; its own end closes it.
        Dispatch(new Dictionary<string,object>{{"kind","question_end"},{"text",""},{"id","other"}});
        if(questionId!="q1")throw new Exception("An unknown question_end closed the question");
        // No task running: the answer goes nowhere and the question closes.
        if(!AnswerQuestion("Lunch at noon") || questionId!=null)throw new Exception("An answer without a task was not dropped");
        OpenQuestion("q2","Draft",120);
        Dispatch(new Dictionary<string,object>{{"kind","question_end"},{"text","No answer in 2 minutes, so the task stopped."},{"id","q2"}});
        if(questionId!=null || questionCard.Visibility==Visibility.Visible)throw new Exception("question_end did not close the question");
        if(liveAnswer==questionVoice)throw new Exception("Hands-free still answers a closed question");
        if(TaskClock(61.2)!="1:02" || TaskClock(-3)!="0:00")throw new Exception("Bad clock");
        Back();
    }
}
