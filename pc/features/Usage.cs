using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;

// Session usage and the usage limit (#15). The counts are in UsageMeter
// (features/UsageRules.cs); the worker reports each model request
// (freefall_pc/features/usage.py). One fact line on the home screen and in the
// companion, hidden until there is usage, cleared with the activity
// (HomeReset, ConversationCleared). Counts stay in memory and hold no text.
//
// The limit: a number of model requests and minutes in use (Settings). Before
// the limit a warning; at it the session pauses: the running task stops before
// its next model request with its queued steps dropped (the worker), the
// hands-free microphone is muted and new tasks are refused. The task text goes
// back into the task field. "Allow ... more" (a click) raises the allowance by
// one limit and resumes the interrupted task through the normal approval;
// Stop discards it. Nothing a model or a spoken phrase does reaches AllowMore.
partial class Desktop {
    public partial class Profile { public int UsageRequests, UsageMinutes; public decimal UsageUsd; }   // 0: no limit

    UsageMeter usage;
    readonly Stopwatch usageActive=new Stopwatch(), usageListening=new Stopwatch();
    double usageActiveBase, usageListeningBase;
    readonly DispatcherTimer usageTick=new DispatcherTimer{Interval=TimeSpan.FromSeconds(1)};
    TextBox usageRequestsBox, usageMinutesBox, usageUsdBox;
    readonly List<UsageView> usageViews=new List<UsageView>();
    string usageInterrupted;      // the task the limit stopped, kept for Allow more
    bool usageTripped;            // the limit stopped the running task

    class UsageView {public FrameworkElement Card; public TextBlock Facts, Note; public Button Allow, Stop; public StackPanel Actions;}

    void Init_Usage(){
        usage=new UsageMeter(cfg.UsageRequests,cfg.UsageMinutes,cfg.UsageUsd);
        AddSettingsSection("Usage limit",520,delegate{
            usageRequestsBox=Ui.TextField("Most model requests per session",5);
            usageMinutesBox=Ui.TextField("Most minutes in use per session",4);
            usageUsdBox=Ui.TextField("Most estimated spend per session (USD)",8);
            var s=new StackPanel();
            s.Children.Add(Ui.Field("Most model requests per session",usageRequestsBox));
            var minutes=Ui.Field("Most minutes in use per session",usageMinutesBox);
            minutes.Margin=Theme.NoteGap;
            s.Children.Add(minutes);
            var usd=Ui.Field("Most estimated spend per session (USD)",usageUsdBox,
                Ui.Note("Jump Master pauses at a limit and asks you before going on. What a request costs is known when it has ended, so the one that reaches the spend limit is the last. A spend limit counts only models whose price is known. Leave empty for no limit. A session starts again when you clear the activity."));
            usd.Margin=Theme.NoteGap;
            s.Children.Add(usd);
            return s;
        },delegate(Profile p){
            usageRequestsBox.Text=p.UsageRequests>0?p.UsageRequests.ToString():"";
            usageMinutesBox.Text=p.UsageMinutes>0?p.UsageMinutes.ToString():"";
            usageUsdBox.Text=p.UsageUsd>0m?p.UsageUsd.ToString("0.00##",System.Globalization.CultureInfo.InvariantCulture):"";
        },delegate(Profile p){
            p.UsageRequests=UsageLimitValue(usageRequestsBox.Text);
            p.UsageMinutes=UsageLimitValue(usageMinutesBox.Text);
            p.UsageUsd=UsageUsdLimitValue(usageUsdBox.Text);
        },delegate{
            if(UsageLimitValue(usageRequestsBox.Text)<0 || UsageLimitValue(usageRequestsBox.Text)>10000)return SettingProblem(usageRequestsBox,"Choose from 1 to 10,000 model requests, or leave it empty.");
            if(UsageLimitValue(usageMinutesBox.Text)<0 || UsageLimitValue(usageMinutesBox.Text)>600)return SettingProblem(usageMinutesBox,"Choose from 1 to 600 minutes, or leave it empty.");
            decimal u=UsageUsdLimitValue(usageUsdBox.Text);
            if(u<0m || u>1000m)return SettingProblem(usageUsdBox,"Choose from 0.01 to 1,000 USD, or leave it empty.");
            return null;
        });
        AddDashboardCard(520,delegate{return UsageCard();});
        AddCompanionCard(520,delegate{return UsageCard();});

        AddRunCheck(delegate(RunPlan plan){
            UsageMeasure();
            if(usage.Check()==null)return null;
            UsagePause(false);
            return usage.PauseText()+" Choose "+usage.AllowText()+" to go on.";
        });
        AddRequestFields(delegate(RunPlan plan,Dictionary<string,object> request){
            var budget=usage.Budget();
            if(budget!=null)request["usage_budget"]=budget;
        });
        AddApprovalLine(delegate(RunPlan plan){
            if(!usage.Limited)return null;
            var left=new List<string>();
            if(usage.RequestLimit>0)left.Add(UsageMeter.Count(usage.RequestsLeft,"model request","model requests"));
            if(usage.MinuteLimit>0)left.Add(UsageMeter.Clock(usage.SecondsLeft)+" in use");
            if(usage.UsdLimit>0m)left.Add(UsageMeter.FormatUsdLimit(usage.UsdLeft)+" USD estimated");
            return "Your usage limit leaves "+String.Join(" and ",left)+" in this session. Jump Master pauses when that is used up.";
        });
        On("usage",e=>{
            object call;e.Data.TryGetValue("call",out call);
            string id=call as string;
            bool past=usage.UsdLimit>0m && usage.UsdLeft<=0m;   // before this event
            if((string)e.Data["phase"]=="start")usage.Start(id,(int)Math.Min(1000,UsageInt(e.Data,"images")??0));
            else if((string)e.Data["phase"]=="live")usage.Live(id,UsageInt(e.Data,"input_tokens"),UsageInt(e.Data,"output_tokens"),(int)Math.Min(1000000,UsageInt(e.Data,"frames")??0),UsageDecimal(e.Data,"cost_usd"));
            else usage.End(id,UsageInt(e.Data,"input_tokens"),UsageInt(e.Data,"output_tokens"),UsageDecimal(e.Data,"cost_usd"));
            if(e.Data.ContainsKey("checks_uncounted"))usage.ChecksUncounted=true;
            // Live is stopped where it is. A task's request that reaches the limit was allowed, and so is its answer: the
            // worker refuses the next one. It does not know what desks spent since it started, so one that begins past
            // the limit is stopped here.
            if(((string)e.Data["phase"]=="live" || (past && (string)e.Data["phase"]=="start")) && usage.Paused==null && usage.UsdLimit>0m && usage.UsdLeft<=0m && usage.Check()!=null){
                if(Busy){usageTripped=true;StopWorker();}
                UsagePause(true);
            }else UsageShow();
        });
        On("usage_limit",e=>{
            string reason=e.Data.ContainsKey("limit")?(e.Data["limit"] as string):null;
            usage.Paused=reason=="time"?"time":reason=="cost"?"cost":"requests";
            usageTripped=true;
            UsagePause(true);
        });
        TaskStarting+=delegate{usage.TaskStarts();usageTripped=false;usageInterrupted=null;UsageMeasure();UsageShow();};
        TaskEnded+=r=>{
            UsageMeasure();
            if(usageTripped){
                usageInterrupted=r.Task;
                if(Prompt.Text.Trim()=="")Prompt.Text=r.Task;     // the draft is kept
                Status.Text=Ui.Facts("Paused at your usage limit","Nothing shared");
                response=usage.PauseText();
                Add("Paused",usage.PauseText()+(r.Task==formTask?"":" Your task is back in the task field."));
            }
            usageTripped=false;
            UsageShow();
        };
        ConversationCleared+=UsageReset;
        HomeReset+=UsageReset;
        SettingsSaved+=delegate{
            usage.UpdateLimits(cfg.UsageRequests,cfg.UsageMinutes,cfg.UsageUsd);
            if(usage.Paused==null)ClearState("usage");
            UsageShow();
        };
        usageTick.Tick+=delegate{UsageMeasure();UsageShow();};
        usageTick.Start();
        UsageShow();
    }

    static int UsageLimitValue(string text){
        var t=(text??"").Trim().Replace(",","");
        if(t.Length==0)return 0;
        int n;
        return Int32.TryParse(t,System.Globalization.NumberStyles.None,System.Globalization.CultureInfo.InvariantCulture,out n) && n>0?n:-1;
    }
    static decimal UsageUsdLimitValue(string text){
        var t=(text??"").Trim();
        if(t.StartsWith("$",StringComparison.Ordinal))t=t.Substring(1).Trim();
        if(t.Length==0)return 0m;
        decimal d;
        return Decimal.TryParse(t,System.Globalization.NumberStyles.AllowDecimalPoint,System.Globalization.CultureInfo.InvariantCulture,out d) && d>=0.01m?d:-1m;
    }
    static long? UsageInt(Dictionary<string,object> data,string key){
        object v;
        if(!data.TryGetValue(key,out v) || v==null || v is bool)return null;
        try{return Convert.ToInt64(v,System.Globalization.CultureInfo.InvariantCulture);}catch(Exception){return null;}
    }
    static decimal? UsageDecimal(Dictionary<string,object> data,string key){
        object v;
        if(!data.TryGetValue(key,out v) || v==null || v is bool)return null;
        try{
            decimal d=Convert.ToDecimal(v,System.Globalization.CultureInfo.InvariantCulture);
            return d>=0?(decimal?)d:null;
        }catch(Exception){return null;}
    }

    FrameworkElement UsageCard(){
        var v=new UsageView{Facts=Ui.FactLine(),Note=Ui.Note("")};
        v.Allow=Ui.Secondary("Allow more","Allow more usage and go on with the task",UsageAllowMore);
        v.Stop=Ui.Plain("Stop","Stop and discard the paused task",UsageStop);
        v.Allow.Margin=Theme.After;
        v.Actions=new StackPanel{Orientation=Orientation.Horizontal,Margin=Theme.NoteGap};
        v.Actions.Children.Add(v.Allow);v.Actions.Children.Add(v.Stop);
        var stack=new StackPanel();
        stack.Children.Add(v.Facts);stack.Children.Add(v.Note);stack.Children.Add(v.Actions);
        v.Card=Ui.Card(stack);
        usageViews.Add(v);
        UsageShow();
        return v.Card;
    }

    // The clocks: time in use (a task runs or the microphone listens) and time listening.
    void UsageMeasure(){
        if(usage==null)return;
        bool listening=live && !muted && stream!=null;
        if(listening)usageListening.Start();else usageListening.Stop();
        if(Busy || listening || workspaceCalls>0)usageActive.Start();else usageActive.Stop();
        usage.ListeningSeconds=usageListeningBase+usageListening.Elapsed.TotalSeconds;
        usage.ActiveSeconds=usageActiveBase+usageActive.Elapsed.TotalSeconds;
        if(usage.Paused==null && usage.MinuteLimit>0 && usage.SecondsLeft<=0 && usage.Check()!=null){
            // The time ran out: the worker stops its own task at the same moment (usage_budget);
            // this stops it too if it has not, and mutes the microphone. A request limit is
            // reached, not passed, by the last allowed request: the next task is refused instead.
            if(Busy){usageTripped=true;StopWorker();}
            UsagePause(true);
        }
    }
    // The boundary: the microphone stops and is never reopened from here.
    void UsagePause(bool notify){
        if(live && !muted)ToggleMute();
        SetState("usage","Paused at your usage limit",StateAttention+10);
        if(notify && !Busy){Status.Text=Ui.Facts("Paused at your usage limit","Nothing shared");}
        UsageShow();
    }
    void UsageShow(){
        if(usage==null)return;
        // The offline demo uses no model and sends nothing, so with no limit set there is
        // nothing to report: a line counting "screenshots to the model" would say otherwise.
        bool paused=usage.Paused!=null, shown=usage.Shown && !(Demo && !usage.Limited && !paused);
        string warning=usage.Warning();
        foreach(var v in usageViews){
            v.Card.Visibility=Show(shown);
            v.Facts.Text=Ui.Facts(usage.Facts(UsageService()));
            v.Note.Text=paused?usage.PauseText()+(usageInterrupted!=null?" Allow more to go on with your task, or stop it.":" Allow more to go on."):(cfg.Vendor==5 || cfg.Vendor==6?null:usage.SpendNote())??warning??"";
            v.Note.Visibility=Show(v.Note.Text.Length>0);
            v.Allow.Content=usage.AllowText();
            v.Actions.Visibility=Show(paused && !Busy);
            v.Stop.Visibility=Show(usageInterrupted!=null || live);
        }
        if(Dashboard!=null)Dashboard.Visibility=Show(Dashboard.Children.OfType<UIElement>().Any(c=>c.Visibility==Visibility.Visible));
    }
    // The model and where its figures come from. The worker has the price list (freefall_pc/prices.py).
    string UsageService(){
        if(Demo)return "Offline demo on this PC";
        if(cfg.Vendor==7)return "Local commands, no model";
        string model=cfg.Models[cfg.Vendor];
        string name=Current+(String.IsNullOrEmpty(model)?"":" "+model);
        return cfg.Vendor==5 || cfg.Vendor==6?name+" on this PC":usage.PriceUnknown?name+", price not known":name;
    }
    // The person's click: one more limit, then the interrupted task again, through its approval.
    void UsageAllowMore(){
        if(Busy || usage.Paused==null)return;
        if(usageInterrupted!=null && Prompt.Text.Length>0 && Prompt.Text!=usageInterrupted){
            Add("Issue","Your draft has changed. Clear it to resume the earlier task, or stop that task to keep editing.");
            return;
        }
        usage.AllowMore();
        ClearState("usage");
        string task=usageInterrupted;
        usageInterrupted=null;
        UsageShow();
        if(task==null){Status.Text="Nothing shared";return;}
        Prompt.Text=task;
        UsageResume();
    }
    async void UsageResume(){
        try{await Run(true);}catch(Exception ex){Add("Issue",ex.Message);}
    }
    // Stop: the paused task is discarded and hands-free ends. The limit stays reached.
    void UsageStop(){
        if(Busy)return;
        if(usageInterrupted!=null && Prompt.Text==usageInterrupted)Prompt.Clear();
        usageInterrupted=null;
        if(live)Disconnect("");
        UsageShow();
    }
    // A new session: the counts, the clocks and the pause start again.
    void UsageReset(){
        usage.Reset(cfg.UsageRequests,cfg.UsageMinutes,cfg.UsageUsd);
        usageActive.Reset();usageListening.Reset();usageActiveBase=usageListeningBase=0;
        usageInterrupted=null;usageTripped=false;
        ClearState("usage");
        UsageShow();
    }

    async Task Check_Usage(){
        Restore();Back();
        foreach(var v in usageViews)if(v.Card.Visibility==Visibility.Visible)throw new Exception("Usage shown before any usage");
        // The offline demo with no limit set reports nothing.
        Dispatch(new Dictionary<string,object>{{"kind","usage"},{"call","d-1"},{"phase","start"},{"images",1}});
        if(Demo && usageViews.Any(v=>v.Card.Visibility==Visibility.Visible))throw new Exception("The offline demo showed usage with no limit set");
        Back();
        int usageSaved=cfg.UsageRequests,vendorSaved=cfg.Vendor;
        cfg.Vendor=1;   // a service with a price list; the demo says something else
        cfg.UsageRequests=50;UsageReset();   // with a limit the line shows for every model service
        try{
        // Events as the worker sends them: complete, missing, repeated and late.
        Dispatch(new Dictionary<string,object>{{"kind","usage"},{"call","x-1"},{"phase","start"},{"images",1}});
        Dispatch(new Dictionary<string,object>{{"kind","usage"},{"call","x-1"},{"phase","start"},{"images",1}});
        Dispatch(new Dictionary<string,object>{{"kind","usage"},{"call","x-2"},{"phase","start"},{"images",1}});
        Dispatch(new Dictionary<string,object>{{"kind","usage"},{"call","x-2"},{"phase","end"},{"input_tokens",null},{"output_tokens",null}});
        Dispatch(new Dictionary<string,object>{{"kind","usage"},{"call","x-1"},{"phase","end"},{"input_tokens",900},{"output_tokens",100}});
        Dispatch(new Dictionary<string,object>{{"kind","usage"},{"call","x-1"},{"phase","end"},{"input_tokens",900},{"output_tokens",100}});
        var facts=usageViews[0].Facts.Text;
        if(usageViews[0].Card.Visibility!=Visibility.Visible || !facts.Contains("2 model requests") ||
           !facts.Contains("1,000 tokens by the model's count for 1 of 2 requests") || facts.Contains(" 0 tokens"))
            throw new Exception("Bad usage line: "+facts);
        if(!facts.Contains("price not known"))throw new Exception("No word that the price is not known: "+facts);
        // What it cost: the session, and the latest task beside it.
        usage.TaskStarts();
        Dispatch(new Dictionary<string,object>{{"kind","usage"},{"call","x-3"},{"phase","start"},{"images",1}});
        Dispatch(new Dictionary<string,object>{{"kind","usage"},{"call","x-3"},{"phase","end"},{"input_tokens",900},{"output_tokens",100},{"cost_usd",0.0124}});
        facts=usageViews[0].Facts.Text;
        if(!facts.Contains("about $0.0124 USD for 1 of 3 requests") || !facts.Contains("latest task about $0.0124 USD") || facts.Contains("price not known"))
            throw new Exception("Bad cost: "+facts);
        await Settle();Snapshot("usage-cost");
        // Back clears it.
        Back();
        if(usageViews.Any(v=>v.Card.Visibility==Visibility.Visible) || usage.Requests!=0)throw new Exception("Usage outlived the cleared activity");
        }finally{cfg.UsageRequests=usageSaved;cfg.Vendor=vendorSaved;Back();UsageReset();}
        // A limit of 1 request: the demo's request uses it up, the next task is refused and keeps its draft.
        int saved=cfg.UsageRequests;
        try{
            cfg.UsageRequests=1;UsageReset();
            // The demo's own example asks its model once; "scroll down" is answered on this PC with no request.
            Prompt.Text="";await Run();
            if(!finished || usage.Requests!=1)
                throw new Exception("The first task under the limit failed: finished "+finished+", "+usage.Requests+" requests, paused "+usage.Paused+", issue "+lastError+", reply "+response);
            int started=0;
            Action<RunPlan> count=p=>started++;
            TaskStarting+=count;
            try{Prompt.Text="scroll up";await Run();}finally{TaskStarting-=count;}
            if(started!=0 || Busy || usage.Paused!="requests" || Prompt.Text!="scroll up")throw new Exception("A task ran past the usage limit");
            if(usageViews[0].Actions.Visibility!=Visibility.Visible || usageViews[0].Card.Visibility!=Visibility.Visible)throw new Exception("No way to go on after the pause");
            usageInterrupted="original request";
            UsageAllowMore();
            if(usage.Paused!="requests" || Prompt.Text!="scroll up" || Busy)
                throw new Exception("Allow more replaced a different draft");
            usageInterrupted=null;
            usage.AllowMore();ClearState("usage");
            if(usage.Check()!=null || usage.RequestsLeft!=1)throw new Exception("Allow more did not allow one more request");
        }finally{cfg.UsageRequests=saved;Prompt.Clear();Back();}
        await Task.Yield();
    }
}
