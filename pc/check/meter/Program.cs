using System;
using System.Collections.Generic;
using System.Linq;

// Scripted cases for the usage meter (pc/features/UsageRules.cs) and the video
// search times (pc/features/VideoSearchRules.cs). C# 5, like the app.
// Prints one line per failure and "meter rules: N checks passed" when all pass.
static class Program {
    static int checks, failures;
    static void Expect(bool ok,string what){
        checks++;
        if(!ok){failures++;Console.WriteLine("FAIL "+what);}
    }
    static string Line(UsageMeter m){return String.Join(" · ",m.Facts("OpenAI gpt-4.1-mini").Where(f=>!String.IsNullOrEmpty(f)));}

    static int Main(){
        var lite=new UsageMeter(0,0);
        Expect(!lite.PriceUnknown,"nothing is said of a price before a request has ended");
        lite.End("other",1000000,1000000);
        Expect(lite.Estimate()==null && lite.PriceUnknown,"no estimate for a model without a price");
        lite.End("small",2515,34,0.0008395m);
        lite.End("small",2515,34,0.0008395m);
        Expect(lite.Estimate()=="about $0.0008 USD for 1 of 2 requests" && !lite.PriceUnknown,"only known rates once");
        lite.Reset(0,0);
        lite.End("missing",1000,null);
        Expect(lite.Estimate()==null,"partial count stays unknown");
        // The latest task beside the session, without the desks that ran at the same time.
        lite.Reset(0,0);lite.TaskStarts();
        lite.Start("a-1",1);lite.End("a-1",10,1,0.01m);
        Expect(lite.TaskEstimate()==null && lite.Estimate()=="about $0.0100 USD","one task is the session: "+lite.TaskEstimate());
        lite.TaskStarts();
        Expect(lite.TaskEstimate()==null,"nothing of a task that asked nothing yet");
        lite.Start("b-1",1);lite.End("b-1",10,1,0.02m);lite.Start("desk 1.1 c-1",1);lite.End("desk 1.1 c-1",10,1,0.04m);
        Expect(lite.TaskEstimate()=="latest task about $0.0200 USD" && lite.Estimate()=="about $0.0700 USD",lite.TaskEstimate()+", "+lite.Estimate());
        lite.Start("b-2",1);lite.End("b-2",null,null);
        Expect(lite.TaskEstimate()=="latest task about $0.0200 USD for 1 of 2 requests",lite.TaskEstimate());
        // A spend limit says when it cannot count, and holds for a task's requests as for Live's.
        var spend=new UsageMeter(0,0,0.05m);
        spend.Start("s-1",1);
        Expect(spend.SpendNote()==null,"nothing to say while the first request runs");
        spend.End("s-1",10,1);
        Expect(spend.SpendNote()!=null && spend.Check()==null,"a limit that counts nothing says so");
        spend.End("s-2",10,1,0.03m);
        Expect(spend.SpendNote()==null && spend.Budget()["usd"].Equals(0.02),"counting: "+spend.Budget()["usd"]);
        spend.End("s-3",10,1,0.03m);
        Expect(spend.Check()=="cost","the limit is reached");
        // The worker stops at a hair above the limit, or the app does: "Allow more" raises it either way.
        var hair=new UsageMeter(0,0,0.05m);
        hair.End("h-1",10,1,0.04997m);
        Expect(Math.Abs((double)hair.Budget()["usd"]-0.00003)<1e-9 && hair.Check()==null,"the budget is not rounded away: "+hair.Budget()["usd"]);
        hair.Paused="cost";
        Expect(hair.AllowText()=="Allow $0.05 USD more",hair.AllowText());
        hair.AllowMore();
        Expect(hair.Paused==null && hair.UsdLeft==0.05m,"allow more after the worker's word: "+hair.UsdLeft);
        // Another model later on: the line follows the latest.
        hair.End("h-2",10,1);
        Expect(hair.PriceUnknown && hair.SpendNote()!=null,"a model without a price after one with a price");
        hair.End("h-3",10,1,0.01m);hair.End("h-4",null,null);
        Expect(!hair.PriceUnknown,"a reply cut short does not make the model's price unknown");
        // Beside Live, and a question to a local model beside the task.
        lite.Reset(0,0);lite.TaskStarts();
        lite.Live("l-live",100,10,1,0.01m);lite.End("t-1",10,1,0.02m);
        Expect(lite.TaskEstimate()==null && lite.EstimatedUsd==0.03m,"Live and its task both count: "+lite.EstimatedUsd);
        lite.Reset(0,0);lite.TaskStarts();lite.End("t-2",10,1,0.02m);lite.Start("ask 1",0);lite.End("ask 1",null,null);
        Expect(lite.TaskEstimate()=="latest task about $0.0200 USD",lite.TaskEstimate());
        lite.Reset(0,0);
        lite.End("tiny",1,1,0.0000028m);
        Expect(lite.Estimate().Contains("under $0.0001"),"tiny amount is not zero");
        // Nothing to show before anything happened.
        var m=new UsageMeter(0,0);
        Expect(!m.Shown && m.Budget()==null && m.Check()==null && m.Warning()==null,"empty meter shows nothing and has no limit");

        // Complete usage: tokens from the model's own count.
        Expect(m.Start("a-1",2) && m.End("a-1",1200,34),"first request counted");
        Expect(m.Shown,"shown once there is usage");
        Expect(Line(m)=="This session · OpenAI gpt-4.1-mini · 1 model request · 1,234 tokens by the model's count · 2 screenshots to the model",Line(m));

        // Duplicate events are counted once.
        Expect(!m.Start("a-1",2) && !m.End("a-1",1200,34),"repeated events refused");
        Expect(m.Requests==1 && m.InputTokens==1200 && m.Images==2,"repeated events not counted");

        // Missing usage: not known, never 0; the total says how many requests it covers.
        m.Start("a-2",1);m.End("a-2",null,null);
        Expect(m.Tokens()=="1,234 tokens by the model's count for 1 of 2 requests",m.Tokens());
        var none=new UsageMeter(0,0);
        none.Start("b-1",1);none.End("b-1",null,5);
        Expect(none.Tokens()=="tokens not known" && !Line(none).Contains(" 0 "),Line(none));

        // Delayed usage: the end arrives later, after another request started; and an end
        // whose start was never seen still counts as a request, once.
        var late=new UsageMeter(0,0);
        late.Start("c-1",1);
        Expect(late.Tokens()==null && late.Running==1,"a running request has no token fact yet: "+late.Tokens());
        late.Start("c-2",1);late.End("c-2",10,2);
        Expect(late.Tokens()=="12 tokens by the model's count for 1 of 2 requests",late.Tokens());
        late.End("c-1",100,1);
        Expect(late.Tokens()=="113 tokens by the model's count" && late.Requests==2,late.Tokens());
        late.End("c-3",1,1);late.Start("c-3",1);
        Expect(late.Requests==3,"an end without its start counts once: "+late.Requests);

        // A Live session reports its running totals again and again under one id: the newest count.
        var lv=new UsageMeter(0,0);
        Expect(lv.Live("l-live",null,null,3) && lv.Requests==1 && lv.Images==3 && lv.Tokens()=="tokens not known","the first Live report: one request, frames, tokens not known yet: "+lv.Tokens());
        Expect(lv.Live("l-live",1000,200,12) && lv.Requests==1 && lv.InputTokens==1000 && lv.Images==12,"a later report updates the totals");
        Expect(lv.Live("l-live",5000,900,40) && lv.InputTokens==5000 && lv.OutputTokens==900 && lv.Images==40 && lv.Requests==1,"and again, never added twice: "+lv.InputTokens);
        Expect(!lv.Live("l-live",5000,900,40),"the same totals change nothing");
        Expect(!lv.Live("l-live",null,null,40) && lv.InputTokens==5000,"tokens no longer reported keep their last count");
        Expect(lv.Tokens()=="5,900 tokens by the model's count",lv.Tokens());
        lv.Start("l-1",1);lv.End("l-1",10,2);
        Expect(lv.Requests==2 && lv.InputTokens==5010 && lv.Images==41,"a task's request beside the Live session");
        Expect(lv.LiveEstimate()==null,"no live cost without a reported cost");
        Expect(lv.Live("l-live",5000,900,40,0.00004m) && lv.LiveEstimate()=="Live estimate under $0.0001 USD","tiny live cost rounds honestly");
        Expect(lv.Live("l-live",6000,1000,45,0.0125m) && lv.LiveEstimate()=="Live estimate $0.0125 USD","live cost updates to newest total");
        Expect(!lv.Live("l-live",6000,1000,45,0.0125m),"same live cost changes nothing");
        Expect(lv.Live("l-live-2",100,20,2,0.0025m) && lv.LiveEstimate()=="Live estimate $0.0150 USD","multiple live sessions sum their costs");
        Expect(Array.IndexOf(lv.Facts("Gemini live"),"Live estimate $0.0150 USD")>=0,"live estimate appears in Facts");
        lv.Reset(0,0);
        Expect(lv.LiveEstimate()==null && lv.Live("l-live",1,1,1) && lv.Requests==1 && lv.InputTokens==1,"a reset forgets the Live totals and cost");

        // A request limit: warning before, pause at, nothing past it until the person allows more.
        var r=new UsageMeter(5,0);
        Expect(r.Budget()["requests"].Equals(5) && r.Budget()["seconds"]==null,"budget before any request");
        for(int i=1;i<=3;i++)r.Start("r-"+i,1);
        Expect(r.Warning()==null,"no warning with 2 of 5 left: "+r.Warning());
        r.Start("r-4",1);
        Expect(r.Warning()=="Jump Master pauses after 1 more model request.",r.Warning()??"null");
        Expect(r.Check()==null,"not paused with 1 left");
        r.Start("r-5",1);
        Expect(r.Check()=="requests" && r.Budget()["requests"].Equals(0),"paused at the limit");
        Expect(r.PauseText()=="Paused at your limit of 5 model requests.",r.PauseText());
        Expect(r.AllowText()=="Allow 5 more requests",r.AllowText());
        r.Start("r-6",1);
        Expect(r.Check()=="requests","still paused: a request past the limit never lifts it");
        r.AllowMore();
        Expect(r.Paused==null && r.RequestsLeft==5 && r.Check()==null,"allow more gives one more limit from here: "+r.RequestsLeft);
        r.Reset(5,0);
        Expect(r.Requests==0 && r.Paused==null && !r.Shown,"reset starts a new session");

        // A time limit, without any pricing.
        var t=new UsageMeter(0,2);
        t.ActiveSeconds=50;
        Expect(t.Warning()==null,"no warning at 50 s of 2 minutes");
        t.ActiveSeconds=61;
        Expect(t.Warning()=="Jump Master pauses in 0:59 of use.",t.Warning()??"null");
        Expect(t.Budget()["seconds"].Equals(59.0) && t.Budget()["requests"]==null,"seconds left in the budget");
        t.ActiveSeconds=120;
        Expect(t.Check()=="time" && t.PauseText()=="Paused at your limit of 2 minutes in use.",t.PauseText());
        Expect(t.AllowText()=="Allow 2 more minutes",t.AllowText());
        t.AllowMore();
        Expect(t.Check()==null && t.SecondsLeft==120,"two more minutes");
        Expect(UsageMeter.Clock(3725)=="1:02:05" && UsageMeter.Clock(59.9)=="0:59","clock");

        // An optional USD spend limit: warning before, pause at, AllowMore raises by one limit.
        var c=new UsageMeter(0,0,0.50m);
        Expect(c.Limited && c.Budget()["usd"].Equals(0.5) && c.Budget()["requests"]==null && c.Budget()["seconds"]==null,"usd budget before spend");
        c.Live("c-live",1000,200,5,0.30m);
        Expect(c.Warning()==null && c.Check()==null,"no warning at $0.30 of $0.50");
        c.Live("c-live",2000,400,10,0.42m);
        Expect(c.Warning()=="Jump Master pauses after $0.08 USD more.",c.Warning()??"null");
        Expect(c.Check()==null,"not paused with $0.08 left");
        c.Live("c-live",3000,600,15,0.50m);
        Expect(c.Check()=="cost" && c.Budget()["usd"].Equals(0.0),"paused at spend limit");
        Expect(c.PauseText()=="Paused at your estimated spend limit of $0.50 USD.",c.PauseText()??"null");
        Expect(c.AllowText()=="Allow $0.50 USD more",c.AllowText());
        c.AllowMore();
        Expect(c.Paused==null && c.UsdLeft==0.50m && c.Check()==null,"allow more gives another $0.50 from here");
        c.Reset(0,0,0.50m);
        Expect(c.EstimatedUsd==0m && c.Paused==null && !c.Shown,"reset clears spend and pause");
        var fallback=new UsageMeter(0,0);
        fallback.Paused="cost";
        Expect(fallback.PauseText()=="Paused at your estimated spend limit.",fallback.PauseText()??"null");

        // UpdateLimits applies changed Settings caps without clearing accumulated spend.
        var u=new UsageMeter(0,0);
        u.Live("u-live",1000,200,5,0.20m);
        u.UpdateLimits(0,0,0.20m);
        Expect(u.EstimatedUsd==0.20m && u.Check()=="cost","new cap applies to accumulated spend");
        u.UpdateLimits(0,0,0.50m);
        Expect(u.Paused==null && u.UsdLeft==0.30m && u.Check()==null,"raising cap lifts cost pause");
        u.UpdateLimits(0,0,0m);
        Expect(!u.Limited && u.UsdLeft==-1m,"clearing cap removes limit");

        // Listening time and uncounted checks are said; time in use.
        var l=new UsageMeter(0,0);
        l.ListeningSeconds=192;l.ActiveSeconds=340;l.ChecksUncounted=true;
        Expect(l.Shown && Line(l)=="This session · OpenAI gpt-4.1-mini · step checks not counted · listening 3:12 · 5:40 in use",Line(l));

        // Video search times.
        Expect(VideoTimes.Parse("1:30")==90 && VideoTimes.Parse("45")==45 && VideoTimes.Parse("1:02:03")==3723,"times");
        Expect(VideoTimes.Parse("")==-1 && VideoTimes.Parse("1:75")==-2 && VideoTimes.Parse("abc")==-2,"bad times");
        Expect(VideoTimes.Say(24)=="0:24" && VideoTimes.Say(3723)=="1:02:03","said times");
        Expect(VideoTimes.Check("the dialog",-1,-1)==null && VideoTimes.Check(" ",-1,-1)!=null,"what to find");
        Expect(VideoTimes.Check("x",90,60)=="End the time range after it starts.","range order");

        if(failures>0){Console.WriteLine(failures+" of "+checks+" checks failed");return 1;}
        Console.WriteLine("meter rules: "+checks+" checks passed");
        return 0;
    }
}
