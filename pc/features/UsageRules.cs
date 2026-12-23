using System;
using System.Collections.Generic;
using System.Globalization;

// The usage of one session and its limit (#15). Plain C# with no window, so
// pc/tests/test_usage.py builds it for .NET 8 with the cases in pc/check/meter.
// The window side is pc/features/Usage.cs.
//
// Counts only: requests, token counts, screenshots and seconds. No task text,
// prompt, reply or screenshot is ever given to this class.
//
// Honesty: a request is counted when it starts (Jump Master's own count). Tokens
// are the model service's own counts and are added only for a request whose
// service reported them; the rest is said as not known, never as 0. Each
// request has a unique id from the worker; an event seen twice is counted once.
//
// The limit: RequestLimit model requests and MinuteLimit minutes in use (0: none).
// Reaching either pauses the session. Only AllowMore raises the allowance, by
// one more limit; the window calls it only from the person's click.
class UsageMeter {
    // What requests cost, by the worker's price list (freefall_pc/prices.py), and for how many it is known:
    // the session's, and of these the latest task's.
    int priced, taskPriced, taskRequests;
    decimal pricedUsd, taskUsd;
    bool noPrice;   // the latest request whose price could be told had none
    public int Requests, Reported, Unreported, Images;
    public long InputTokens, OutputTokens;
    public bool ChecksUncounted;
    public double ActiveSeconds, ListeningSeconds;
    public int RequestLimit, MinuteLimit, RequestAllowance;
    public double SecondAllowance;
    public decimal UsdLimit, UsdAllowance;
    public string Paused;   // null, "requests", "time" or "cost"
    readonly HashSet<string> started=new HashSet<string>(StringComparer.Ordinal), ended=new HashSet<string>(StringComparer.Ordinal);

    public UsageMeter(int requestLimit,int minuteLimit,decimal usdLimit=0m){Reset(requestLimit,minuteLimit,usdLimit);}

    // A new session: nothing counted, the configured limit, not paused.
    public void Reset(int requestLimit,int minuteLimit,decimal usdLimit=0m){
        Requests=Reported=Unreported=Images=0;InputTokens=OutputTokens=0;ChecksUncounted=false;
        ActiveSeconds=ListeningSeconds=0;Paused=null;started.Clear();ended.Clear();live.Clear();
        noPrice=false;priced=taskPriced=taskRequests=0;pricedUsd=taskUsd=0;liveCost.Clear();
        RequestLimit=Math.Max(0,requestLimit);MinuteLimit=Math.Max(0,minuteLimit);UsdLimit=Math.Max(0m,usdLimit);
        RequestAllowance=RequestLimit;SecondAllowance=MinuteLimit*60.0;UsdAllowance=UsdLimit;
    }
    // Apply new Settings limits to the active session without clearing accumulated usage.
    public void UpdateLimits(int requestLimit,int minuteLimit,decimal usdLimit=0m){
        int rl=Math.Max(0,requestLimit), ml=Math.Max(0,minuteLimit);
        decimal ul=Math.Max(0m,usdLimit);
        if(rl!=RequestLimit){RequestLimit=rl;RequestAllowance=rl;if(Paused=="requests" && (rl==0 || Requests<RequestAllowance))Paused=null;}
        if(ml!=MinuteLimit){MinuteLimit=ml;SecondAllowance=ml*60.0;if(Paused=="time" && (ml==0 || ActiveSeconds<SecondAllowance))Paused=null;}
        if(ul!=UsdLimit){UsdLimit=ul;UsdAllowance=ul;if(Paused=="cost" && (ul==0m || EstimatedUsd<UsdAllowance))Paused=null;}
    }
    public bool Shown {get{return Requests>0 || ActiveSeconds>=1 || ListeningSeconds>=1 || Paused!=null;}}
    public bool Limited {get{return RequestLimit>0 || MinuteLimit>0 || UsdLimit>0m;}}
    public int Running {get{return Math.Max(0,Requests-Reported-Unreported);}}

    // A task starts: what it costs is counted from here.
    public void TaskStarts(){taskPriced=taskRequests=0;taskUsd=0;}
    // A desk (Desks.cs) and a question to a local model (AskConversation.cs) run beside the task and are no part of it.
    static bool OfTask(string call){return !call.StartsWith("desk ",StringComparison.Ordinal) && !call.StartsWith("ask ",StringComparison.Ordinal);}

    // A request started. False when this id was seen before.
    public bool Start(string call,int images){
        if(String.IsNullOrEmpty(call) || !started.Add(call))return false;
        Requests++;Images+=Math.Max(0,images);
        if(OfTask(call))taskRequests++;
        return true;
    }
    // A request ended. Tokens are null when the model service did not report them, the cost when it is not known.
    public bool End(string call,long? input,long? output,decimal? costUsd=null){
        if(String.IsNullOrEmpty(call) || !ended.Add(call))return false;
        if(started.Add(call)){Requests++;if(OfTask(call))taskRequests++;}   // its start was not seen: it still was a request
        if(costUsd.HasValue && costUsd.Value>=0){
            priced++;pricedUsd+=costUsd.Value;
            if(OfTask(call)){taskPriced++;taskUsd+=costUsd.Value;}
            noPrice=false;
        }else if((input.HasValue && output.HasValue) || priced==0)noPrice=true;   // a reply cut short says nothing of the model's price
        if(input.HasValue && output.HasValue && input.Value>=0 && output.Value>=0){
            Reported++;InputTokens+=input.Value;OutputTokens+=output.Value;
        }else Unreported++;
        return true;
    }

    // A Live session's running totals (`usage` phase "live", sent again every
    // few seconds with the same id): one request, and its tokens and frames
    // are the newest totals, not added again. Tokens the service stopped
    // reporting keep their last known count. False when nothing changed.
    readonly Dictionary<string,long[]> live=new Dictionary<string,long[]>(StringComparer.Ordinal);
    readonly Dictionary<string,decimal> liveCost=new Dictionary<string,decimal>(StringComparer.Ordinal);
    public bool Live(string call,long? input,long? output,int frames,decimal? costUsd=null){
        if(String.IsNullOrEmpty(call))return false;
        long[] was;
        bool known=input.HasValue && output.HasValue && input.Value>=0 && output.Value>=0;
        if(!live.TryGetValue(call,out was)){
            was=new long[]{-1,-1,0};   // input, output (-1: not known), frames
            live[call]=was;
            if(started.Add(call))Requests++;
            ended.Add(call);
            Unreported++;
        }
        bool changed=false;
        frames=Math.Max(0,frames);
        if(frames>was[2]){Images+=(int)(frames-was[2]);was[2]=frames;changed=true;}
        if(known && (input.Value!=was[0] || output.Value!=was[1])){
            if(was[0]<0){Unreported--;Reported++;}
            else{InputTokens-=was[0];OutputTokens-=was[1];}
            InputTokens+=input.Value;OutputTokens+=output.Value;
            was[0]=input.Value;was[1]=output.Value;changed=true;
        }
        if(costUsd.HasValue && costUsd.Value>0){
            decimal prev;
            if(!liveCost.TryGetValue(call,out prev) || prev!=costUsd.Value){
                liveCost[call]=costUsd.Value;changed=true;
            }
        }
        return changed;
    }

    static string FormatUsd(decimal usd){
        return usd>0 && usd<0.0001m?"under $0.0001":"$"+usd.ToString("0.0000",CultureInfo.InvariantCulture);
    }
    public static string FormatUsdLimit(decimal usd){
        return "$"+usd.ToString("0.00##",CultureInfo.InvariantCulture);
    }

    public decimal EstimatedUsd {
        get{
            decimal total=pricedUsd;
            foreach(var v in liveCost.Values)total+=v;
            return total;
        }
    }

    public string Estimate(){
        if(priced==0)return null;
        return "about "+FormatUsd(pricedUsd)+" USD"+(priced==Requests?"":" for "+priced+" of "+Requests+" requests");
    }
    // The latest task's part, when the session holds more than that task.
    public string TaskEstimate(){
        if(taskPriced==0 || taskRequests==Requests-live.Count)return null;
        return "latest task about "+FormatUsd(taskUsd)+" USD"+(taskPriced==taskRequests?"":" for "+taskPriced+" of "+taskRequests+" requests");
    }
    // The latest request had no known price.
    public bool PriceUnknown {get{return noPrice;}}
    public string SpendNote(){
        return UsdLimit>0m && PriceUnknown?"Your spend limit does not count this model: its price is not known.":null;
    }

    public string LiveEstimate(){
        if(liveCost.Count==0)return null;
        decimal total=0;
        foreach(var v in liveCost.Values)total+=v;
        if(total<=0)return null;
        return "Live estimate "+FormatUsd(total)+" USD";
    }

    // ---- the limit
    public int RequestsLeft {get{return RequestLimit==0?-1:Math.Max(0,RequestAllowance-Requests);}}
    public double SecondsLeft {get{return MinuteLimit==0?-1:Math.Max(0,SecondAllowance-ActiveSeconds);}}
    public decimal UsdLeft {get{return UsdLimit==0m?-1m:Math.Max(0m,UsdAllowance-EstimatedUsd);}}
    // Pause when the limit is reached; returns the reason, or null.
    public string Check(){
        if(Paused!=null)return Paused;
        if(RequestLimit>0 && Requests>=RequestAllowance)Paused="requests";
        else if(MinuteLimit>0 && ActiveSeconds>=SecondAllowance)Paused="time";
        else if(UsdLimit>0m && EstimatedUsd>=UsdAllowance)Paused="cost";
        return Paused;
    }
    // What is left for the next task, for the request field usage_budget; null without a limit.
    public Dictionary<string,object> Budget(){
        if(!Limited)return null;
        var b=new Dictionary<string,object>();
        b["requests"]=RequestLimit>0?(object)RequestsLeft:null;
        b["seconds"]=MinuteLimit>0?(object)Math.Round(SecondsLeft,1):null;
        b["usd"]=UsdLimit>0m?(object)(double)UsdLeft:null;
        return b;
    }
    // The worker may say that it is reached while a hair is left here.
    bool SpendUsedUp {get{return UsdLimit>0m && (UsdLeft<=0m || Paused=="cost");}}
    // One more limit, from the person's click. Only what is used up grows.
    public void AllowMore(){
        if(RequestLimit>0 && RequestsLeft==0)RequestAllowance=Requests+RequestLimit;
        if(MinuteLimit>0 && SecondsLeft<=0)SecondAllowance=ActiveSeconds+MinuteLimit*60.0;
        if(SpendUsedUp)UsdAllowance=EstimatedUsd+UsdLimit;
        Paused=null;
    }

    // ---- words (DESIGN.md: numerals, unknown said as not known, where a figure comes from)
    public static string Count(long n,string one,string many){
        return n.ToString("N0",CultureInfo.InvariantCulture)+" "+(n==1?one:many);
    }
    public static string Clock(double seconds){
        int s=(int)Math.Floor(Math.Max(0,seconds));
        return s>=3600?String.Format(CultureInfo.InvariantCulture,"{0}:{1:00}:{2:00}",s/3600,s/60%60,s%60)
            :String.Format(CultureInfo.InvariantCulture,"{0}:{1:00}",s/60,s%60);
    }
    // The tokens fact: the model service's own count, for how many of the requests.
    public string Tokens(){
        if(Requests==0)return null;
        if(Reported==0)return Running>0 && Unreported==0?null:"tokens not known";
        string total=Count(InputTokens+OutputTokens,"token","tokens")+" by the model's count";
        return Reported==Requests?total:total+" for "+Reported+" of "+Requests+" requests";
    }
    // The fact line after the service ("OpenAI gpt-4.1-mini"): requests, tokens, screenshots, time.
    public string[] Facts(string service){
        var f=new List<string>{"This session",service};
        if(Requests>0)f.Add(Count(Requests,"model request","model requests"));
        f.Add(Tokens());
        f.Add(Estimate());
        f.Add(TaskEstimate());
        var liveEst=LiveEstimate();
        if(liveEst!=null)f.Add(liveEst);
        if(Images>0)f.Add(Count(Images,"screenshot to the model","screenshots to the model"));
        if(ChecksUncounted)f.Add("step checks not counted");
        if(ListeningSeconds>=1)f.Add("listening "+Clock(ListeningSeconds));
        if(ActiveSeconds>=1)f.Add(Clock(ActiveSeconds)+" in use");
        return f.ToArray();
    }
    // A warning before the limit, or null: within a fifth of it (at least 1 request, 1 minute, or $0.01).
    public string Warning(){
        if(Paused!=null)return null;
        var parts=new List<string>();
        if(RequestLimit>0){
            int left=RequestsLeft;
            if(left<=Math.Max(1,RequestLimit/5))parts.Add("after "+Count(left,"more model request","more model requests"));
        }
        if(MinuteLimit>0){
            double left=SecondsLeft;
            if(left<=Math.Max(60,MinuteLimit*12))parts.Add("in "+Clock(left)+" of use");
        }
        if(UsdLimit>0m){
            decimal left=UsdLeft;
            if(left<=Math.Max(0.01m,UsdLimit/5m))parts.Add("after "+FormatUsdLimit(left)+" USD more");
        }
        return parts.Count==0?null:"Jump Master pauses "+String.Join(" or ",parts)+".";
    }
    public string PauseText(){
        if(Paused=="requests")return "Paused at your limit of "+Count(RequestAllowance,"model request","model requests")+".";
        if(Paused=="time")return "Paused at your limit of "+Count((long)Math.Round(SecondAllowance/60),"minute","minutes")+" in use.";
        if(Paused=="cost")return UsdAllowance>0m?"Paused at your estimated spend limit of "+FormatUsdLimit(UsdAllowance)+" USD.":"Paused at your estimated spend limit.";
        return null;
    }
    // The button that allows more: says how much.
    public string AllowText(){
        var parts=new List<string>();
        if(RequestLimit>0 && RequestsLeft==0)parts.Add(Count(RequestLimit,"more request","more requests"));
        if(MinuteLimit>0 && SecondsLeft<=0)parts.Add(Count(MinuteLimit,"more minute","more minutes"));
        if(SpendUsedUp)parts.Add(FormatUsdLimit(UsdLimit)+" USD more");
        return parts.Count==0?"Allow more":"Allow "+String.Join(" and ",parts);
    }
}
