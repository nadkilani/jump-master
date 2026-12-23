using System;
using System.Collections.Generic;
using System.Threading.Tasks;

// "Read replies aloud" beyond the reply (App.cs, "reply"): that a step waits for the person's answer, and that a task did
// not finish. Windows speech, on this PC. Never during Live, which has a voice of its own. The words are in AloudRules.cs.
partial class Desktop {
    Action<string> aloudHeard;   // the self-test takes the words instead of the speaker
    int aloudStops;              // and counts how often the voice was stopped
    bool aloudDeclined;          // the last step was declined, so the person knows why the task ends
    void Init_Aloud(){
        TaskStarting+=delegate{aloudDeclined=false;};
        TaskEnded+=delegate(TaskResult r){if(r.Outcome=="failed" && !aloudDeclined)ReadNotice("The task did not finish. The screen says why.");};
    }
    void ReadNotice(string text){if(cfg.Speak && !liveOn)ReadAloud(text,true);}

    async Task Check_Aloud(){
        bool speak=cfg.Speak,wasLive=liveOn;var said=new List<string>();
        aloudHeard=said.Add;
        try{
            foreach(bool on in new[]{false,true}){
                cfg.Speak=on;said.Clear();
                Dispatch(new Dictionary<string,object>{{"kind","reply"},{"text","See https://www.example.com/a/b?c=1 for **more**."}});
                ReviewAction("Fixture","Send draft\n\nTo: recipient@example.test","aloud-check",null);
                await Settle();DismissReview();
                Raise(TaskEnded,new TaskResult{Task="x",Mode=2,Answer="",Outcome="failed"});
                Raise(TaskEnded,new TaskResult{Task="x",Mode=2,Answer="",Outcome="stopped"});
                string got=String.Join("|",said),want=!on?"":String.Join("|","See example.com for more.",AloudRules.Waiting,"The task did not finish. The screen says why.");
                if(got!=want)throw new Exception("Read aloud, switch "+(on?"on":"off")+": "+got);
            }
            // Not during Live, not into an open microphone, not after a step the person declined; and a decision stops the voice.
            var ended=new TaskResult{Task="x",Mode=2,Answer="",Outcome="failed"};
            said.Clear();
            liveOn=true;try{Raise(TaskEnded,ended);}finally{liveOn=wasLive;}
            recording=true;try{Raise(TaskEnded,ended);ReadAloud("words");}finally{recording=false;}
            challenge="aloud-check";int stops=aloudStops;Decide(false);
            if(aloudStops==stops)throw new Exception("A decision does not stop the voice");
            Raise(TaskEnded,ended);
            if(said.Count>0)throw new Exception("Read aloud when it must be quiet: "+String.Join("|",said));
        }finally{aloudHeard=null;aloudDeclined=false;cfg.Speak=speak;DismissReview();Back();}
    }
}
