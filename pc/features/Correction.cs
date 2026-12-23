using System;
using System.Collections;
using System.Collections.Generic;
using System.Threading.Tasks;
using System.Windows.Threading;

// Change a running task (issue 7). Text typed in the companion while a task runs,
// or said after "Jump Master" in a hands-free session, goes to the running worker as
// a change of that task (control op `correct`, pc/freefall_pc/features/correction.py)
// instead of stopping it and starting another. The worker holds the steps that have
// not run at once and answers `correction`: held, then applied with what was kept,
// or refused with why. The activity shows the change and what it kept.
// A change is text for the same task, app, mode and model. It approves nothing, and
// it is only offered when the app and mode chosen now are the running task's:
// anything else stops the task and starts a new one, with its own approval.
// While Jump Master waits for an answer to its question, text is the answer.
partial class Desktop {
    readonly Dictionary<string,string> correctionTexts=new Dictionary<string,string>();
    int correctionSeq;
    RunPlan correctionPlan;
    Func<string,bool> correctionVoice;

    void Init_Correction(){
        correctionVoice=delegate(string text){return Busy && CorrectTask(text);};
        On("correction",CorrectionEvent);
        TaskStarting+=CorrectionStarting;
        TaskEnded+=delegate{CorrectionEnded();};
        // A closed question leaves the hands-free answer empty; the change takes it back.
        On("question_end",e=>win.Dispatcher.BeginInvoke(new Action(ArmCorrectionVoice),DispatcherPriority.Background));
    }
    bool taskChanged;   // the running task took a change, so its first words no longer say all of it
    void CorrectionStarting(RunPlan plan){
        taskChanged=false;correctionTexts.Clear();ClearState("correction");
        correctionPlan=plan;
        ArmCorrectionVoice();
    }
    void CorrectionEnded(){
        correctionTexts.Clear();ClearState("correction");
        correctionPlan=null;
        if(liveAnswer==correctionVoice)liveAnswer=null;
    }
    // Hands-free (HandsFree.cs, Hear): a request after "Jump Master" while this task runs is a
    // change of it. Approval words are never directed (Spoken.Classify), so none reaches here.
    void ArmCorrectionVoice(){
        if(liveAnswer==null && correctionPlan!=null && CorrectionOffered())liveAnswer=correctionVoice;
    }
    // Guide answers and stops, and Local commands plan nothing: neither takes a change.
    bool CorrectionOffered(){
        return correctionPlan!=null && correctionPlan.Mode!=1 && correctionPlan.Vendor!=7;
    }
    // Match the worker's 500 Unicode code point limit, counting pairs once.
    static bool ChangeTooLong(string text){
        int count=0;
        for(int i=0;i<text.Length;i++){
            if(++count>500)return true;
            if(Char.IsSurrogatePair(text,i))i++;
        }
        return false;
    }

    // Send text as a change of the running task. False when this task cannot take one:
    // the caller then does what it did before (Stop and run the text as a new task).
    bool CorrectTask(string text){
        if(liveOn)return LiveTyped(text);   // Live has no task to change: typed text is a request to Live
        text=(text??"").Trim();
        if(!Busy || cancelled || reviewing || text.Length==0 || !CorrectionOffered())return false;
        if(questionId!=null)return AnswerQuestion(text);
        if(HoldPrivateReply(text))return true;
        string chosen=Scope.SelectedIndex>=0 && Scope.SelectedIndex<identities.Count?identities[Scope.SelectedIndex]:null;
        if(!TaskChange.SameTask(correctionPlan.Identity,correctionPlan.Mode,chosen,mode))return false;
        if(!TargetStillThere()){Add("Issue","The app closed, so the task stopped.");Stop();return true;}
        if(ChangeTooLong(text)){
            // Never send a shortened, different change (its last words might
            // forbid the next step). The task goes on as it was; Stop is there.
            // Consume Submit so it cannot stop the task and start a new one.
            if(Prompt.Text.Length==0)Prompt.Text=text;
            workTyping=true;
            Add("Issue","No change sent. Shorten your change to 500 characters or fewer. The task goes on as planned; Stop ends it.");
            return true;
        }
        string id="change-"+(++correctionSeq);
        // One control line on the worker's own stdin pipe: {"op":"correct","id":...,"text":...}.
        if(!Send("correct",new Dictionary<string,object>{{"id",id},{"text",text}}))return false;
        correctionTexts[id]=text;
        Prompt.Clear();
        Add("Change",text);
        response=Ui.Facts("Changing the task",text);
        SetState("correction","Changing the task",StateBusy+40);
        return true;
    }
    void CorrectionEvent(WorkerEvent e){
        object id,state;
        e.Data.TryGetValue("id",out id);e.Data.TryGetValue("state",out state);
        string text;
        if(!(id is string) || !(state is string) || !correctionTexts.TryGetValue((string)id,out text))return;
        switch((string)state){
            case "held":
                SetState("correction","Changing the task",StateBusy+40);
                break;
            case "applied":
                taskChanged=true;
                correctionTexts.Remove((string)id);
                if(correctionTexts.Count==0)ClearState("correction");
                string kept=Ui.Facts(TaskChange.Record(CorrectionCount(e.Data,"done"),CorrectionCount(e.Data,"uncertain"),CorrectionCount(e.Data,"not_started")));
                Add("Changed",kept);
                response=Ui.Facts("Changed",kept);
                UpdateFloat();
                break;
            case "refused":
                correctionTexts.Remove((string)id);
                if(correctionTexts.Count==0)ClearState("correction");
                Add("Issue",e.Text);
                // The words stay, to send again as a new task once this one ends.
                if(Prompt.Text.Length==0)Prompt.Text=text;
                break;
        }
    }
    static int CorrectionCount(Dictionary<string,object> data,string key){
        object v;
        var list=data.TryGetValue(key,out v)?v as IList:null;
        return list==null?0:list.Count;
    }

    async Task Check_Correction(){
        Restore();Back();
        string edge=new string('x',499)+"\U0001F680";
        if(ChangeTooLong(edge) || !ChangeTooLong(edge+"!") || !ChangeTooLong(new string('x',500)+" do not click"))
            throw new Exception("Task change length disagrees with the worker");
        // No task: nothing is sent and the caller keeps its old behaviour.
        if(CorrectTask("Put the legend on the right"))throw new Exception("A change was taken with no task running");
        // Unknown ids are ignored; a known change shows what it kept.
        correctionTexts["change-x"]="Put the legend on the right";
        Dispatch(new Dictionary<string,object>{{"kind","correction"},{"id","other"},{"state","applied"},{"text",""}});
        Dispatch(new Dictionary<string,object>{{"kind","correction"},{"id","change-x"},{"state","held"},{"text","Put the legend on the right"}});
        if(Captioned("",StateBusy)!="Changing the task")throw new Exception("The caption does not say the task is changing");
        Dispatch(new Dictionary<string,object>{{"kind","correction"},{"id","change-x"},{"state","applied"},{"text",""},
            {"done",new ArrayList{"click 200 150"}},{"uncertain",new ArrayList()},{"not_started",new ArrayList{"click 700 300"}}});
        if(response!="Changed · 1 step kept · 1 step dropped")throw new Exception("The change did not say what it kept: "+response);
        if(Captioned("",StateBusy)=="Changing the task")throw new Exception("The caption still says the task is changing");
        if(correctionTexts.Count!=0)throw new Exception("An applied change stayed open");
        // Refused: why, and the words go back to the task field.
        correctionTexts["change-y"]="Make it blue";Prompt.Clear();
        Dispatch(new Dictionary<string,object>{{"kind","correction"},{"id","change-y"},{"state","refused"},{"text","The task already ended. Send your change as a new task."}});
        if(Prompt.Text!="Make it blue" || lastError!="The task already ended. Send your change as a new task.")throw new Exception("A refused change was lost");
        // Hands-free takes a change only while a task that can take one runs.
        var plan=new RunPlan{Task="Make a chart",Identity="1-1",Mode=2,Vendor=1};
        liveAnswer=null;CorrectionStarting(plan);
        if(liveAnswer!=correctionVoice)throw new Exception("Hands-free does not take a change");
        if(correctionVoice("Jump Master approve"))throw new Exception("A change was taken with no task running");
        CorrectionEnded();
        if(liveAnswer!=null)throw new Exception("Hands-free still takes a change after the task");
        CorrectionStarting(new RunPlan{Task="Find the save button",Identity="1-1",Mode=1,Vendor=1});
        if(liveAnswer==correctionVoice)throw new Exception("Guide took a change");
        CorrectionEnded();
        if(!TaskChange.SameTask("1-1",2,"1-1",2) || TaskChange.SameTask("1-1",2,"2-1",2) || TaskChange.SameTask("1-1",2,"1-1",0))
            throw new Exception("A change of app or mode was taken as the same task");
        Prompt.Clear();Back();
        await Task.Yield();
    }
}
