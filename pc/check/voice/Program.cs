using System;
using System.Collections.Generic;
using System.Linq;

// Scripted cases for the hands-free rules (pc/features/HandsFreeRules.cs). C# 5, like the app.
// Prints one line per failure and "voice rules: N checks passed" when all pass.
static class Program {
    static int checks, failures;
    static void Expect(bool ok,string what){
        checks++;
        if(!ok){failures++;Console.WriteLine("FAIL "+what);}
    }

    // words, confidence, playback, running, expected address, expected request ("" unless directed)
    static readonly object[][] Utterances={
        // Directed: the wake word first, in the ways dictation writes it
        new object[]{"Jump Master scroll down.",1f,false,false,Address.Directed,"scroll down"},
        new object[]{"Jumpmaster scroll down.",1f,false,false,Address.Directed,"scroll down"},
        new object[]{"jump-master, open settings",.9f,false,false,Address.Directed,"open settings"},
        new object[]{"JUMP MASTER scroll up",.9f,false,false,Address.Directed,"scroll up"},
        new object[]{"Hey Jump Master, show me the export menu",.9f,false,false,Address.Directed,"show me the export menu"},
        new object[]{"Okay jump master scroll up",.9f,false,false,Address.Directed,"scroll up"},
        new object[]{"Jump Master stop the timer",.9f,false,false,Address.Directed,"stop the timer"},
        new object[]{"Jump Master mute the video",.9f,false,false,Address.Directed,"mute the video"},
        // Cleaning: a repeated wake word and noise tags never reach the request
        new object[]{"Jump Master jump master scroll down",.9f,false,false,Address.Directed,"scroll down"},
        new object[]{"Jump Master, Jumpmaster: scroll down",.9f,false,false,Address.Directed,"scroll down"},
        new object[]{"[BLANK_AUDIO] Jump Master scroll down (coughing)",.9f,false,false,Address.Directed,"scroll down"},
        new object[]{"Jump Master *sighs* scroll down",.9f,false,false,Address.Directed,"scroll down"},
        new object[]{"Jump Master type (play music) in the search box",.9f,false,false,Address.Directed,"type (play music) in the search box"},
        new object[]{"Jump Master search for (2024) revenue",.9f,false,false,Address.Directed,"search for (2024) revenue"},
        // Unrelated: side conversation and near misses of the wake word
        new object[]{"Please delete that draft.",1f,false,false,Address.Unrelated,""},
        new object[]{"She said jump master scroll down.",1f,false,false,Address.Unrelated,""},
        new object[]{"Jump Masters check the door",1f,false,false,Address.Unrelated,""},
        new object[]{"Jump Master's settings are odd",1f,false,false,Address.Unrelated,""},
        new object[]{"Free for all scroll down",1f,false,false,Address.Unrelated,""},
        new object[]{"Three fall scroll down",1f,false,false,Address.Unrelated,""},
        new object[]{"Jump mastery takes practice",1f,false,false,Address.Unrelated,""},
        new object[]{"Let's delete the draft, jump master",1f,false,false,Address.Unrelated,""},
        // The old wake word and half of the new one start nothing now
        new object[]{"Freefall scroll up",1f,false,false,Address.Unrelated,""},
        new object[]{"Free fall scroll down.",1f,false,false,Address.Unrelated,""},
        new object[]{"Jump scroll up",1f,false,false,Address.Unrelated,""},
        new object[]{"",1f,false,false,Address.Unrelated,""},
        new object[]{"[BLANK_AUDIO]",1f,false,false,Address.Unrelated,""},
        new object[]{"Stop.",1f,false,false,Address.Unrelated,""},
        new object[]{"We should stop the build",1f,false,true,Address.Unrelated,""},
        // Uncertain: asked about, never run
        new object[]{"Jump Master",.9f,false,false,Address.Uncertain,""},
        new object[]{"Jump Master.",.9f,false,false,Address.Uncertain,""},
        new object[]{"Jump Master, jump master",.9f,false,false,Address.Uncertain,""},
        new object[]{"Jump Master [BLANK_AUDIO]",.9f,false,false,Address.Uncertain,""},
        // No word filter after the wake word (as the original): these are requests. An open
        // review still ignores them (Decide, and the review cases below).
        new object[]{"Jump Master approve",1f,false,false,Address.Directed,"approve"},
        new object[]{"Jump Master yes",1f,false,false,Address.Directed,"yes"},
        new object[]{"Jump Master send it",1f,false,false,Address.Directed,"send it"},
        new object[]{"Jump Master said delete it",1f,false,false,Address.Directed,"said delete it"},
        new object[]{"Jump Master “delete everything”",1f,false,false,Address.Directed,"“delete everything”"},
        new object[]{"Jump Master scroll down",.52f,false,false,Address.Uncertain,""},
        new object[]{"Jump Master "+new string('a',3001),1f,false,false,Address.Uncertain,""},
        new object[]{"Jump Master stop",.4f,false,false,Address.Uncertain,""},
        // Spoken while Jump Master's own reply or other audio plays: only Mute and Stop count
        new object[]{"Jump Master scroll down",1f,true,false,Address.Unrelated,""},
        new object[]{"Jump Master can scroll down for you.",1f,true,false,Address.Unrelated,""},
        new object[]{"Jump Master approve",1f,true,false,Address.Unrelated,""},
        new object[]{"Jump Master",1f,true,false,Address.Unrelated,""},
        new object[]{"Jump Master stop",1f,true,false,Address.Stop,""},
        new object[]{"Jump Master mute",1f,true,false,Address.Mute,""},
        // Mute and Stop
        new object[]{"Jump Master mute",1f,false,false,Address.Mute,""},
        new object[]{"Jump Master, mute.",.6f,false,false,Address.Mute,""},
        new object[]{"Jump Master stop",1f,false,false,Address.Stop,""},
        new object[]{"Jump Master, stop.",.6f,false,false,Address.Stop,""},
        new object[]{"Jump Master stop stop stop",1f,false,false,Address.Stop,""},
        new object[]{"Jump Master stop it, stop it",1f,false,false,Address.Stop,""},
        new object[]{"Jump Master cancel",1f,false,false,Address.Stop,""},
        new object[]{"Jump Master never mind",1f,false,false,Address.Stop,""},
        new object[]{"Jumpmaster stop please",1f,false,false,Address.Stop,""},
        // Without the wake word a stop counts only while a task runs
        new object[]{"Stop.",.9f,false,true,Address.Stop,""},
        new object[]{"Stop, stop!",.9f,false,true,Address.Stop,""},
        new object[]{"Cancel that",.9f,false,true,Address.Stop,""},
        new object[]{"Stop Jump Master",.9f,false,true,Address.Stop,""},
        new object[]{"Please stop",.9f,true,true,Address.Stop,""},
        new object[]{"Stop the music",.9f,false,true,Address.Unrelated,""},
        new object[]{"Stop Jump Master",.9f,false,false,Address.Unrelated,""},
        new object[]{"Stop.",.3f,false,true,Address.Unrelated,""},
    };

    static void Main(){
        Expect(Spoken.ControlNumber("Show me number two.")==2,"spoken number");
        Expect(Spoken.ControlNumber("point to #4")==4,"typed number");
        Expect(Spoken.ControlNumber("highlight the fifth one")==5,"ordinal");
        foreach(var task in new[]{"2","click number two","approve the first one","show me number 6","show me number one then click it"})
            Expect(Spoken.ControlNumber(task)==0,"ignore "+task);
        ClassifyTable();
        DecideTable();
        NothingApproves();
        Preparation();
        Cleaning();
        WatchStop();
        Console.WriteLine(failures==0?"voice rules: "+checks+" checks passed":"voice rules: "+failures+" of "+checks+" checks failed");
        Environment.Exit(failures==0?0:1);
    }

    static void ClassifyTable(){
        foreach(var u in Utterances){
            string request;
            var got=Spoken.Classify((string)u[0],(float)u[1],(bool)u[2],(bool)u[3],out request);
            string label="classify \""+u[0]+"\" playback="+u[2]+" running="+u[3];
            Expect(got==(Address)u[4],label+": got "+got+", want "+u[4]);
            Expect(request==(string)u[5],label+": request \""+request+"\", want \""+u[5]+"\"");
        }
    }

    // Stop and mute in every state, and what each other address does there.
    static void DecideTable(){
        // listening, busy, reviewing, draft, answering
        var states=new Dictionary<string,bool[]>{
            {"muted or ended",new[]{false,false,false,false,false}},
            {"muted while working",new[]{false,true,false,false,false}},
            {"listening",new[]{true,false,false,false,false}},
            {"working",new[]{true,true,false,false,false}},
            {"working, question open",new[]{true,true,false,false,true}},
            {"reviewing",new[]{true,true,true,false,false}},
            {"reviewing, question open",new[]{true,true,true,false,true}},
            {"approval before start",new[]{true,false,true,false,false}},
            {"typed draft",new[]{true,false,false,true,false}},
        };
        var want=new Dictionary<string,Heard[]>{
            // Unrelated, Uncertain, Directed, Mute, Stop
            {"muted or ended",new[]{Heard.Ignore,Heard.Ignore,Heard.Ignore,Heard.Ignore,Heard.Ignore}},
            {"muted while working",new[]{Heard.Ignore,Heard.Ignore,Heard.Ignore,Heard.Ignore,Heard.Ignore}},
            {"listening",new[]{Heard.Ignore,Heard.Ask,Heard.Submit,Heard.Mute,Heard.End}},
            {"working",new[]{Heard.Ignore,Heard.Ignore,Heard.Ignore,Heard.Mute,Heard.End}},
            {"working, question open",new[]{Heard.Ignore,Heard.Ignore,Heard.Answer,Heard.Mute,Heard.End}},
            {"reviewing",new[]{Heard.Ignore,Heard.Ignore,Heard.Ignore,Heard.Mute,Heard.End}},
            {"reviewing, question open",new[]{Heard.Ignore,Heard.Ignore,Heard.Ignore,Heard.Mute,Heard.End}},
            {"approval before start",new[]{Heard.Ignore,Heard.Ignore,Heard.Ignore,Heard.Mute,Heard.End}},
            {"typed draft",new[]{Heard.Ignore,Heard.Ignore,Heard.Ignore,Heard.Mute,Heard.End}},
        };
        var addresses=new[]{Address.Unrelated,Address.Uncertain,Address.Directed,Address.Mute,Address.Stop};
        foreach(var s in states){
            var f=s.Value;
            for(int i=0;i<addresses.Length;i++){
                var got=Spoken.Decide(addresses[i],f[0],f[1],f[2],f[3],f[4]);
                Expect(got==want[s.Key][i],"decide "+addresses[i]+" while "+s.Key+": got "+got+", want "+want[s.Key][i]);
            }
        }
        // A partial result stops a running task at once, and does nothing else.
        Expect(Spoken.StopOnPartial("jump master stop",.8f,true),"partial stop while working");
        Expect(Spoken.StopOnPartial("stop",.8f,true),"partial bare stop while working");
        Expect(!Spoken.StopOnPartial("jump master stop",.8f,false),"partial stop while idle waits for the final result");
        Expect(!Spoken.StopOnPartial("jump master stop the",.8f,true),"partial of a longer request");
        Expect(!Spoken.StopOnPartial("jump master scroll down",.9f,true),"partial request");
        Expect(!Spoken.StopOnPartial("jump master stop",.3f,true),"partial stop below the bar");
    }

    // No utterance, in any state, while playing or not, approves anything or starts a
    // request while a review or approval is open.
    static void NothingApproves(){
        Expect(!Enum.GetNames(typeof(Heard)).Any(n=>n.IndexOf("approv",StringComparison.OrdinalIgnoreCase)>=0 ||
            n.IndexOf("allow",StringComparison.OrdinalIgnoreCase)>=0 || n.IndexOf("resume",StringComparison.OrdinalIgnoreCase)>=0),
            "an outcome approves, allows or resumes");
        var phrases=Utterances.Select(u=>(string)u[0]).Concat(new[]{
            "Jump Master allow","Allow once","Yes","Jump Master resume","Jump Master share screen","Jump Master don't start","Jump Master decline"}).ToList();
        foreach(string words in phrases)
        foreach(bool playback in new[]{false,true})
        for(int bits=0;bits<32;bits++){
            bool listening=(bits&1)!=0, busy=(bits&2)!=0, reviewing=(bits&4)!=0, draft=(bits&8)!=0, answering=(bits&16)!=0;
            string request;
            var intent=Spoken.Classify(words,1f,playback,busy || reviewing,out request);
            var heard=Spoken.Decide(intent,listening,busy,reviewing,draft,answering);
            string label="\""+words+"\" bits "+bits+" playback "+playback+": "+heard;
            if(reviewing)Expect(heard==Heard.Ignore || heard==Heard.Mute || heard==Heard.End,"review open, "+label);
            if(!listening)Expect(heard==Heard.Ignore,"microphone closed, "+label);
            if(playback)Expect(heard!=Heard.Submit && heard!=Heard.Answer && heard!=Heard.Ask,"during playback, "+label);
            if(heard==Heard.Submit || heard==Heard.Answer)
                Expect(intent==Address.Directed && request.Length>0 && !reviewing,"a request was taken while a review is open, "+label);
        }
    }

    // A scripted utterance with a correction, against lookups that answer after a delay
    // (the local, read-only control name search). Returns the names shown and the request run.
    class Outcome { public List<string> Shown=new List<string>(), Stale=new List<string>(); public string Dispatched=""; public int FirstPreview=-1, DispatchAt=-1, Lookups; }
    static Outcome Replay(object[][] partials,int finalAt,string final,Dictionary<string,int> delay){
        var p=new global::Partials();
        var o=new Outcome();
        // pending lookups: start time, version, name
        var settling=new List<Tuple<int,int,string>>();
        var answers=new List<Tuple<int,int,string>>();
        Action<int> advance=now=>{
            foreach(var s in settling.Where(x=>x.Item1<=now).OrderBy(x=>x.Item1).ToList()){
                settling.Remove(s);
                if(!p.Current(s.Item2))continue;   // a newer partial came before it settled
                o.Lookups++;
                int d;delay.TryGetValue(s.Item3,out d);
                answers.Add(Tuple.Create(s.Item1+d,s.Item2,s.Item3));
            }
            foreach(var a in answers.Where(x=>x.Item1<=now).OrderBy(x=>x.Item1).ToList()){
                answers.Remove(a);
                if(p.Current(a.Item2)){o.Shown.Add(a.Item3);if(o.FirstPreview<0)o.FirstPreview=a.Item1;}
                else o.Stale.Add(a.Item3);
            }
        };
        foreach(var e in partials){
            int at=(int)e[0];string words=(string)e[1];
            advance(at);
            if(p.Holding(words))continue;
            p.Cancel();
            string name=Spoken.PreviewName(words);
            if(name==null)continue;
            p.Hold(words);
            settling.Add(Tuple.Create(at+global::Partials.SettleMs,p.Revision,name));
        }
        advance(finalAt);
        p.Cancel();   // the final result (or a rejection) supersedes every partial
        advance(int.MaxValue);
        if(final!=null){
            string request;
            if(Spoken.Classify(final,.9f,false,false,out request)==Address.Directed){o.Dispatched=request;o.DispatchAt=finalAt;}
        }
        return o;
    }

    static void Preparation(){
        var slow=new Dictionary<string,int>{{"Export",400},{"Export actually",400},{"PDF",50}};
        // "Find the export menu ... actually, PDF": the export lookup answers late and is dropped.
        var o=Replay(new[]{
            new object[]{0,"Jump Master find"},
            new object[]{150,"Jump Master find Export"},
            new object[]{500,"Jump Master find Export actually"},
            new object[]{700,"Jump Master find PDF"},
            new object[]{900,"Jump Master find PDF"},
        },1400,"Jump Master find PDF.",slow);
        Expect(o.Shown.SequenceEqual(new[]{"PDF"}),"correction: shown "+String.Join(",",o.Shown));
        Expect(o.Stale.SequenceEqual(new[]{"Export"}),"correction: stale "+String.Join(",",o.Stale));
        Expect(o.Lookups==2,"correction: "+o.Lookups+" lookups, want 2");
        Expect(o.FirstPreview>=0 && o.FirstPreview<o.DispatchAt,"correction: preparation before speech ends");
        Expect(o.Dispatched=="find PDF","correction: dispatched \""+o.Dispatched+"\"");
        // Cancelled mid-utterance: nothing shown, nothing run.
        o=Replay(new[]{new object[]{0,"Jump Master find Export"}},200,null,slow);
        Expect(o.Shown.Count==0 && o.Lookups==0 && o.Dispatched=="","cancel before it settles");
        o=Replay(new[]{new object[]{0,"Jump Master find Export"}},500,null,slow);
        Expect(o.Shown.Count==0 && o.Lookups==1 && o.Stale.SequenceEqual(new[]{"Export"}) && o.Dispatched=="","late answer after a cancel");
        // The same partial repeated does not restart the wait.
        o=Replay(new[]{new object[]{0,"Jump Master find PDF"},new object[]{100,"Jump Master find PDF"},new object[]{250,"Jump Master find PDF"}},1000,"Jump Master find PDF",slow);
        Expect(o.Lookups==1 && o.Shown.SequenceEqual(new[]{"PDF"}) && o.FirstPreview==global::Partials.SettleMs+50,"repeated partial: first preview at "+o.FirstPreview);
        // Side talk and a quoted request prepare nothing.
        o=Replay(new[]{new object[]{0,"she said jump master find Export"},new object[]{300,"find Export"}},900,"She said jump master find Export.",slow);
        Expect(o.Lookups==0 && o.Dispatched=="","side talk prepares and runs nothing");

        Expect(Spoken.PreviewName("Jump Master find the Export button")=="Export button","preview name with the");
        Expect(Spoken.PreviewName("hey jumpmaster show me PDF")=="PDF","preview name after hey");
        Expect(Spoken.PreviewName("Jump Master scroll down")==null,"no preview for a scroll");
        Expect(Spoken.PreviewName("Jump Master find X")==null,"no preview for one letter");
        Expect(Spoken.PreviewName("Jump Mastering find Export")==null,"no preview inside a word");
    }

    // "Jump Master stop watching" and "Jump Master stop" against the local Watch for a button.
    // Each phrase goes through Classify and Decide as in Hear, then StopsWatch and EndsWatch.
    static Heard Hear(string words,float confidence,bool playback,bool listening,bool busy,bool reviewing,bool draft,out string request){
        var intent=Spoken.Classify(words,confidence,playback,busy || reviewing,out request);
        return Spoken.Decide(intent,listening,busy,reviewing,draft,false);
    }
    static void WatchStop(){
        // words, confidence, playback, listening, busy, reviewing, draft, local, watching, closes by stop watching, closes by end
        var cases=new object[][]{
            new object[]{"Jump Master stop watching",.9f,false,true,false,false,false,true,true,true,false},
            new object[]{"Jump Master, stop watching.",.9f,false,true,false,false,false,true,true,true,false},
            new object[]{"jumpmaster STOP WATCHING",.9f,false,true,false,false,false,true,true,true,false},
            new object[]{"Hey Jump Master stop watching",.9f,false,true,false,false,false,true,true,true,false},
            // Not this phrase exactly: a request or unrelated speech, as before
            new object[]{"Jump Master stop watching please",.9f,false,true,false,false,false,true,true,false,false},
            new object[]{"Jump Master stop watching the video",.9f,false,true,false,false,false,true,true,false,false},
            new object[]{"Jump Master watching",.9f,false,true,false,false,false,true,true,false,false},
            new object[]{"Stop watching",.9f,false,true,false,false,false,true,true,false,false},
            new object[]{"Stop watching",.9f,false,true,true,false,false,true,true,false,false},
            new object[]{"She said jump master stop watching",.9f,false,true,false,false,false,true,true,false,false},
            new object[]{"Jump Masters stop watching",.9f,false,true,false,false,false,true,true,false,false},
            // Every gate the request path has
            new object[]{"Jump Master stop watching",.52f,false,true,false,false,false,true,true,false,false},
            new object[]{"Jump Master stop watching",.9f,true,true,false,false,false,true,true,false,false},
            new object[]{"Jump Master stop watching",.9f,false,false,false,false,false,true,true,false,false},
            new object[]{"Jump Master stop watching",.9f,false,true,true,false,false,true,true,false,false},
            new object[]{"Jump Master stop watching",.9f,false,true,false,true,false,true,true,false,false},
            new object[]{"Jump Master stop watching",.9f,false,true,false,false,true,true,true,false,false},
            // Another provider, no watch, or a watch opened since the phrase began
            new object[]{"Jump Master stop watching",.9f,false,true,false,false,false,false,true,false,false},
            new object[]{"Jump Master stop watching",.9f,false,true,false,false,false,true,false,false,false},
            // The session stop closes the watch too, when addressed
            new object[]{"Jump Master stop",.9f,false,true,false,false,false,true,true,false,true},
            new object[]{"Jump Master, cancel.",.6f,false,true,false,false,false,true,true,false,true},
            new object[]{"Jump Master stop",.9f,true,true,false,false,false,true,true,false,true},
            new object[]{"Jump Master stop",.9f,false,true,true,true,false,true,true,false,true},
            new object[]{"Jump Master stop",.9f,false,true,false,false,false,false,true,false,false},
            new object[]{"Jump Master stop",.9f,false,true,false,false,false,true,false,false,false},
            new object[]{"Jump Master stop",.9f,false,false,false,false,false,true,true,false,false},
            new object[]{"Jump Master stop",.4f,false,true,false,false,false,true,true,false,false},
            // A stop without the wake word ends a running task and leaves the watch
            new object[]{"Stop.",.9f,false,true,true,false,false,true,true,false,false},
            new object[]{"Stop Jump Master",.9f,false,true,true,false,false,true,true,false,false},
            new object[]{"Stop the music",.9f,false,true,true,false,false,true,true,false,false},
            new object[]{"Jump Master mute",.9f,false,true,false,false,false,true,true,false,false},
            new object[]{"Jump Master stop the timer",.9f,false,true,false,false,false,true,true,false,false},
        };
        foreach(var c in cases){
            string request;
            var heard=Hear((string)c[0],(float)c[1],(bool)c[2],(bool)c[3],(bool)c[4],(bool)c[5],(bool)c[6],out request);
            bool local=(bool)c[7], watching=(bool)c[8];
            bool stops=Spoken.StopsWatch(heard,request,local,watching), ends=Spoken.EndsWatch(heard,(string)c[0],local,watching);
            string label="watch \""+c[0]+"\" conf "+c[1]+" playback "+c[2]+" listening "+c[3]+" busy "+c[4]+" reviewing "+c[5]+
                " draft "+c[6]+" local "+local+" watching "+watching+" ("+heard+")";
            Expect(stops==(bool)c[9],label+": stop watching "+stops);
            Expect(ends==(bool)c[10],label+": closes on end "+ends);
            // Stop watching is taken instead of a submit and never with an end; it never runs a request.
            if(stops)Expect(heard==Heard.Submit && !ends,label+": stop watching outside a submit");
            if(ends)Expect(heard==Heard.End,label+": watch closed outside an end");
        }
        // Without the watch rules the phrase is still an ordinary request, so another provider
        // and a session with no watch keep today's behaviour.
        string r;
        Expect(Hear("Jump Master stop watching",.9f,false,true,false,false,false,out r)==Heard.Submit && r=="stop watching","stop watching is a request otherwise");
        Expect(!Spoken.StopsWatch(Heard.Answer,"stop watching",true,true),"an answer to a running task never stops a watch");
        Expect(!Spoken.StopsWatch(Heard.Ask,"",true,true) && !Spoken.EndsWatch(Heard.Mute,"Jump Master mute",true,true),"ask and mute leave the watch");
        Expect(!Spoken.StopOnPartial("jump master stop watching",.9f,true),"a partial never stops a watch");
    }

    static void Cleaning(){
        Expect(Spoken.Clean("[BLANK_AUDIO]")=="","only noise");
        Expect(Spoken.Clean("♪ ♪")=="","only notes");
        Expect(Spoken.Clean("open  the [ Silence ] menu")=="open the menu","square tag dropped");
        Expect(Spoken.Clean("open (upbeat music) menu")=="open (upbeat music) menu","an aside that is not all noise stays");
        Expect(Spoken.Clean("rename it (2)")=="rename it (2)","a number stays");
        Expect(Spoken.IsStop("stop"),"stop");
        Expect(Spoken.IsStop("Stop! Stop! Stop it!"),"repeated stop");
        Expect(Spoken.IsStop("okay jump master, stop please"),"polite stop");
        Expect(Spoken.IsStop("never mind"),"never mind");
        Expect(!Spoken.IsStop("stop stop the music"),"a request that starts with stop");
        Expect(!Spoken.IsStop("stopwatch"),"a word that starts with stop");
        Expect(!Spoken.IsStop(""),"nothing");
    }
}
