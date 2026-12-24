using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Threading;

// A Live session nobody uses ends by itself: it shares the screen and can cost money while the person is away.
// What is said, typed, answered or done counts as use, and so do the lines of a task that waits for something. The times are in LiveRules.Rest.
partial class Desktop {
    readonly DispatcherTimer liveRest=new DispatcherTimer{Interval=TimeSpan.FromSeconds(5)};
    Func<DateTime> liveRestClock=()=>DateTime.UtcNow;   // the self-test sets its own
    DateTime liveUsed, livePerson;   // the last sign of any use, and of the person
    string liveUsedLast;
    bool liveRestTold;

    void Init_LiveRest(){
        liveRest.Tick+=delegate{LiveRestTick();};
        if(!testing)liveRest.Start();
        AppClosing+=liveRest.Stop;
        On("live_text",e=>LiveUsed((e.Data.ContainsKey("role")?e.Data["role"] as string:"")=="user"));
        foreach(string kind in new[]{"step","cursor","reply","live_undo"})On(kind,e=>LiveUsed(false));
    }
    void LiveUsed(bool person){
        liveUsed=liveRestClock();if(person)livePerson=liveUsed;
        if(!liveRestTold || LiveRules.Rest(TimeSpan.Zero,liveUsed-livePerson)!=0)return;
        liveRestTold=false;if(SaidReply.Text==LiveRules.RestSoon)SaidReply.Text="";
        if(liveOn){ShowHome();UpdateFloat();}
    }
    void LiveRestTick(){
        if(!liveOn)return;
        // Words typed to it, the microphone turned off or on, and a step that waits for an answer are use too.
        string now=liveMuted+liveHeard;
        if(liveUsedLast!=now || reviewing){liveUsedLast=now;LiveUsed(true);return;}
        int rest=LiveRules.Rest(liveRestClock()-liveUsed,liveRestClock()-livePerson);
        if(rest==1 && !liveRestTold){liveRestTold=true;SaidReply.Text=LiveRules.RestSoon;ShowHome();UpdateFloat();}
        if(rest==2){EndLiveVoice();Add("Jump Master",LiveRules.RestDone);}
    }

    async Task Check_LiveRest(){
        var clock=DateTime.UtcNow;
        bool speak=cfg.LiveSpeak;var mic=newLiveMicrophone;var speaker=newLiveSpeaker;
        Action<bool,string> expect=delegate(bool ok,string what){if(!ok)throw new Exception("Live rest: "+what);};
        liveRestClock=()=>clock;
        newLiveMicrophone=delegate{return new WavMicrophone(new byte[0],false);};newLiveSpeaker=delegate{return new NullSpeaker();};
        try{
            Restore();Back();cfg.LiveSpeak=true;OpenLive();LiveRestTick();
            clock=clock.AddMinutes(8);LiveRestTick();
            expect(liveOn && !liveRestTold,"8 quiet minutes end nothing");
            Dispatch(new Dictionary<string,object>{{"kind","live_text"},{"role","user"},{"text","Scroll down"},{"final",true}});
            LiveRestTick();
            clock=clock.AddMinutes(8);LiveRestTick();LiveRestTick();
            expect(liveOn && !liveRestTold,"words start the time again");
            clock=clock.AddMinutes(1.5);LiveRestTick();
            await Settle();
            expect(liveOn && SaidReply.Text==LiveRules.RestSoon && SaidReply.IsVisible,"it says that it is about to end, also when replies are spoken: "+SaidReply.Text);
            Dispatch(new Dictionary<string,object>{{"kind","step"},{"text","Scroll down"}});
            LiveRestTick();
            expect(liveOn && !liveRestTold && SaidReply.Text=="","a step keeps it on, and the question goes");
            for(int n=0;n<4;n++){clock=clock.AddMinutes(8);Dispatch(new Dictionary<string,object>{{"kind","reply"},{"text","Still waiting."}});LiveRestTick();}
            expect(liveOn && !liveRestTold,"a task that watches for something goes on");
            clock=clock.AddMinutes(11);LiveRestTick();
            await Settle();
            expect(!liveOn && liveMic==null,"after 10 quiet minutes the microphone closes and the session ends");
        }finally{
            CloseLive();newLiveMicrophone=mic;newLiveSpeaker=speaker;liveRestClock=()=>DateTime.UtcNow;liveUsedLast=null;liveRestTold=false;SaidReply.Text="";cfg.LiveSpeak=speak;Back();
        }
    }
}
