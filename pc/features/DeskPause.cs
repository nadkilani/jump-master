using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;

// A desk whose page asks for a check that a person is there (pc/DESKS.md). While desks work the app
// looks at their pages once a second (DeskPerson.cs). A desk that meets such a check stops its task,
// keeps its browser and calls the person, who opens the page in their own browser or takes the desk
// over and does the check there. The check is the person's alone: nothing here clicks or answers it.
partial class Desktop {
    partial class Desk {
        public string Check, CheckUrl;        // the site that asks, while the desk waits for the person; what to open in their browser
        public bool CheckSeen, CheckRefused;  // code sees the check (or only the model said so); the site refuses after it
        public bool CheckGone;                // code no longer sees it, and the desk waits to be handed back
        public bool CheckStays, Handing;      // it was handed back and still looks like a check; that look is on its way
        public string Opened;                 // its last step, as written, where that did open an address
        public string StepFrom;               // where its page was when the step in Step was announced
        public string Passed;                 // the site the desk went on with after a check
        public string Doc;                    // the page as last looked at
        public readonly HashSet<string> Alone=new HashSet<string>();   // sites it went on at with nobody there, in this run
        public DateTime CheckSince;
        public int Sights, Left, Given;       // looks in a row that say the same; seconds of its limit still to work, and as its task was told
        public TimeSpan WorkFrom;             // its clock when its task started or went on
        public bool Looking, Called;          // a look is on its way; the person was brought to its choices
        public bool Asked {get{return Check!=null && (State==DeskPausing || State==DeskYours);}}
    }
    const int DeskSightsNeeded=2;     // some of these pages go away by themselves within a second
    const int DeskQuietSeconds=3;     // the person's last press or key before a desk goes on by itself
    const int DeskUnreadMs=10000;     // how long a desk's page is tried at the end before its answer is dropped
    const int DeskMaybeMs=2500;       // how long a page that may still become a check is waited for, as in the desk's client
    const int DeskLeastSeconds=5;     // less than this is no time to work in

    void DesksLook(){
        foreach(var d in desks.ToArray()){
            // Nobody came. A person who has the page open is there.
            if(d.Check!=null && d.State==DeskYours && d.Takeover==null && (DateTime.UtcNow-d.CheckSince).TotalSeconds>=DeskPerson.WaitSeconds)
                DeskEnd(d,DeskFailed,d.CheckGone?DeskPerson.NobodyBack(d.Check):d.CheckStays?DeskPerson.Left(d.Check):DeskPerson.NobodyCame(d.Check,d.CheckRefused));
            else if((d.State==DeskWorking && d.Worker!=null) || (d.State==DeskYours && d.Check!=null))DeskLater(DeskLook(d));
            else if(d.State==DeskYours && d.Link!=null)d.Link.Again();   // a person works on it: they need its picture
        }
        DesksCall();
    }
    // ---- a desk calls the person: at a site's check, before a step that asks first, and with a question
    // What the desk waits for from the person ("your OK"), or null.
    static string DeskNeeds(Desk d){
        if(d.State==DeskYours)return d.Check!=null && !d.Stopping?"you":null;
        if(d.State!=DeskWorking || d.Stopping)return null;
        return d.ReviewId!=null?DeskRules.Ok:d.QuestionId!=null?DeskRules.Answer:null;
    }
    partial class Desk {
        public string ReviewStep, Missed;     // the kind of step it asks for (DeskRules.StepKind); that of the one nobody answered for in time
        public DateTime ReviewSince;public int ReviewWait;
        public int Allowed;                   // steps the person allowed in this run
        public Button Allow;                  // Allow once, while a step waits for it
        public Point AllowAt;                 // where that stands in the window, and on deskWatch: since when, and since when it asks
        public double StoodAt, AskedAt;
        public bool AllowFocus;               // it had the keyboard when it was held back
    }
    readonly Stopwatch deskWatch=Stopwatch.StartNew();
    double deskPressAt=-60;                   // the last mouse press or release in the window
    readonly DispatcherTimer deskHold=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(100)};
    bool deskHomeDue;
    double DeskNow(){return deskWatch.Elapsed.TotalSeconds;}
    // From DeskView: the window as the rules below need to see it.
    void DeskHoldInit(Window view,ScrollViewer list){
        view.PreviewMouseDown+=delegate{deskPressAt=DeskNow();};
        view.PreviewMouseUp+=delegate{deskPressAt=DeskNow();};
        view.StateChanged+=delegate{
            if(view.WindowState==WindowState.Minimized)return;
            foreach(var d in desks)d.StoodAt=DeskNow();   // nobody saw it while the window was away
            DeskHold();
        };
        // However it moved: the window went to it, the table over it grew, a line wrapped, somebody scrolled.
        list.LayoutUpdated+=delegate{
            if(deskWindow!=view)return;
            bool moved=false;
            foreach(var d in desks){
                if(d.Allow==null || !d.Allow.IsVisible)continue;
                var at=d.Allow.TranslatePoint(new Point(0,0),view);
                if(!DeskRules.Moved(at.X-d.AllowAt.X,at.Y-d.AllowAt.Y,d.Allow.ActualHeight))continue;
                d.AllowAt=at;d.StoodAt=DeskNow();moved=true;   // small moves add up from here
            }
            if(moved)DeskHold();
        };
    }
    bool DeskMayAllow(Desk d){double now=DeskNow();return DeskRules.MayAllow(now-d.AskedAt,now-d.StoodAt);}
    bool DeskMayMove(){
        return DeskRules.MayMove(Mouse.LeftButton==MouseButtonState.Pressed || Mouse.RightButton==MouseButtonState.Pressed,DeskNow()-deskPressAt);
    }
    // Shows Allow once as enabled or not, and goes back to the table when the desks have ended, as soon as each may.
    void DeskHold(){
        bool wait=false;
        if(deskWindow!=null){
            foreach(var d in desks){
                if(d.Allow==null)continue;
                bool may=DeskMayAllow(d);
                wait|=!may;
                if(d.Allow.IsEnabled==may)continue;
                if(!may)d.AllowFocus=d.Allow.IsKeyboardFocused;
                d.Allow.IsEnabled=may;
                if(may && d.AllowFocus && (Keyboard.FocusedElement==null || Keyboard.FocusedElement==deskWindow))d.Allow.Focus();
            }
            if(deskHomeDue && DeskMayMove()){deskHomeDue=deskMoved=false;deskList.ScrollToHome();}
            wait|=deskHomeDue;
        }
        if(wait)deskHold.Start();else deskHold.Stop();
    }
    // A step waits for the person's OK.
    void DeskAsks(Desk d,string text,int seconds){
        d.ReviewStep=DeskRules.StepKind(text.Split('\n')[0]);
        d.ReviewWait=seconds;d.ReviewSince=DateTime.UtcNow;d.AskedAt=DeskNow();d.Called=false;
        DeskHold();
    }
    // Answered or taken back: the wait took nothing from the desk's time, as in the worker.
    void DeskReviewed(Desk d){d.ReviewId=null;d.WorkFrom+=DateTime.UtcNow-d.ReviewSince;}
    // The worker takes its question back. After its whole time with no answer, nobody came.
    void DeskUnanswered(Desk d,string id){
        if(d.ReviewId==null || id!=d.ReviewId || d.Stopping || d.Taken)return;
        if((DateTime.UtcNow-d.ReviewSince).TotalSeconds>=d.ReviewWait-1)d.Missed=d.ReviewStep??"";
    }
    bool deskMoved;   // the window went to a desk's choices by itself, and goes back to the table when all have ended
    // Once a second. A desk's choices can be below the edge of the window, so the window goes to them,
    // once, and not away from another desk that waits: the person may be reading that one. When that one
    // has its answer, the next is shown. The taskbar button calls for as long as a desk waits where the
    // person does not see its choices. Not while they press: the press would land on another desk's buttons.
    void DesksCall(){
        foreach(var d in desks)if(DeskNeeds(d)==null)d.Called=false;
        var waits=desks.Where(d=>DeskNeeds(d)!=null).ToList();
        if(deskWindow==null || deskList==null)return;
        if(!waits.Any(d=>d.Called) && waits.Count>0 && DeskMayMove()){
            var next=waits[0];
            next.Called=deskMoved=true;
            DeskBring(next);
        }
        DeskAlert();
    }
    void DeskAlert(){
        if(deskWindow!=null && deskList!=null)DeskSignal(desks.Any(d=>DeskNeeds(d)!=null && !DeskChoicesSeen(d)));
    }
    // The question with its buttons, or the buttons alone where both do not fit.
    void DeskBring(Desk d){
        if(d.Actions==null || !d.Actions.IsVisible)return;
        deskList.UpdateLayout();
        double above=d.Ask.IsVisible?d.Actions.TranslatePoint(new Point(0,0),d.Ask).Y:0;
        above=Math.Max(0,Math.Min(above,deskList.ViewportHeight-d.Actions.ActualHeight));
        d.Actions.BringIntoView(new Rect(0,-above,d.Actions.ActualWidth,above+d.Actions.ActualHeight));
    }
    // Whether the person has the desk's choices in front of them: its page is open, or they are in view.
    bool DeskChoicesSeen(Desk d){
        if(d.Takeover!=null)return true;
        return deskWindow!=null && deskWindow.IsActive && DeskInView(d);
    }
    bool DeskInView(Desk d){
        if(d.Actions==null || !d.Actions.IsVisible)return false;
        double end=d.Actions.TranslatePoint(new Point(0,d.Actions.ActualHeight),deskList).Y;
        return end>0 && end<=deskList.ViewportHeight+1;
    }
    // The window's taskbar button says that a desk waits, without taking the keyboard.
    void DeskSignal(bool on){
        if(deskWindow.TaskbarItemInfo==null){
            if(!on)return;
            deskWindow.TaskbarItemInfo=new System.Windows.Shell.TaskbarItemInfo{ProgressValue=1};
        }
        deskWindow.TaskbarItemInfo.ProgressState=on?System.Windows.Shell.TaskbarItemProgressState.Paused:System.Windows.Shell.TaskbarItemProgressState.None;
    }
    async Task DeskLook(Desk d){
        var link=d.Link;
        if(d.Looking || link==null)return;
        if(!link.HasPage){link.Again();return;}
        int run=d.Run;
        d.Looking=true;
        try{
            var page=DeskPerson.Read(await link.ReadApart(DeskPerson.Look));
            if(d.Link==link && d.Run==run)DeskSaw(d,page);
        }catch(InvalidOperationException){}   // the page changed under the look: the next one is a second away
        catch(TimeoutException){}
        finally{d.Looking=false;}
    }
    void DeskSaw(Desk d,DeskPerson.Page page){
        bool same=d.Doc==page.Doc;
        d.Doc=page.Doc;
        if(d.State==DeskWorking && !d.Stopping && !d.Taken){
            d.Sights=DeskStands(d,page)?d.Sights+1:0;
            if(d.Sights>=DeskSightsNeeded)DeskCall(d,true,page.Kind==DeskPerson.Kind.Refused);
        }else if(d.State==DeskYours && d.Check!=null){
            bool gone=d.CheckSeen && page.Past;
            d.Sights=!gone?0:same?d.Sights+1:1;
            bool settled=d.Sights>=DeskSightsNeeded;
            if(settled && DeskGoesOnAlone(d,page)){DeskGoOn(d);return;}
            bool seen=d.CheckSeen || page.Kind!=DeskPerson.Kind.None, refused=page.Kind==DeskPerson.Kind.None?d.CheckRefused:page.Kind==DeskPerson.Kind.Refused;
            if(seen==d.CheckSeen && refused==d.CheckRefused && settled==d.CheckGone)return;
            d.CheckSeen=seen;d.CheckRefused=refused;d.CheckGone=settled;
            DeskShow(d);DesksShow();
        }
    }
    // Whether a desk whose check is gone goes on by itself. Not from a page that may be the site's next
    // step (it has something to fill in and is not the page the desk had asked for), and not under the
    // person's hands. With nobody at its page it does so once for a site in a run: a check that comes
    // and goes by itself would otherwise have it start again and again, each time with the model paid.
    // Nor once the person has taken the page over to finish it: they say when it is the desk's again.
    bool DeskGoesOnAlone(Desk d,DeskPerson.Page page){
        if(d.CheckStays)return false;
        if(page.Fields>0 && DeskProof.Address(d.Link.Address)!=DeskProof.Address(d.CheckUrl??""))return false;
        if(d.Takeover!=null)return (DateTime.UtcNow-d.Link.Touched).TotalSeconds>=DeskQuietSeconds;
        return d.Alone.Add(d.Check);
    }
    // A check the person has not already dealt with, or a refusal after one they did.
    static bool DeskStands(Desk d,DeskPerson.Page page){
        if(page.Kind==DeskPerson.Kind.None)return false;
        return page.Kind==DeskPerson.Kind.Check || d.Passed==DeskPerson.Site(d.Link==null?"":d.Link.Address);
    }
    // The desk's task has ended with the page as it is. An answer given at a check is no answer.
    async Task DeskEndsAtCheck(Desk d){
        var link=d.Link;
        if(d.Stopping || d.Taken || d.Halted || closing || link==null || !link.Open)return;
        link.AnswersDialogs=true;
        link.Post("Page.handleJavaScriptDialog",DeskLink.Args("accept",false));   // one that is open already keeps the page from answering
        Func<bool> mine=()=>d.Link==link && link.Open && !d.Stopping && !d.Taken && !closing;
        var page=await DeskPerson.Sure(()=>link.HasPage?link.ReadApart(DeskPerson.Look):Task.FromResult(""),mine,DeskMaybeMs,DeskUnreadMs);
        if(page==null){if(mine())DeskUnread(d);return;}
        d.Doc=page.Doc;
        if(DeskStands(d,page))DeskCall(d,true,page.Kind==DeskPerson.Kind.Refused);
    }
    // Nobody can say whether the answer comes from a check, so it is not the desk's result.
    static void DeskUnread(Desk d){
        d.Result=d.Said="";
        if(d.Finished && d.Problem=="")d.Problem=DeskPerson.Unread;
    }
    // Stop the desk's task, keep its page and call the person. The time it waits is not the desk's.
    // `held`: its step did not run, so the page is the one it had opened before.
    void DeskCall(Desk d,bool seen,bool refused,bool held=false){
        if(d.State!=DeskWorking || d.Stopping || d.Taken || d.Link==null || !d.Link.Open)return;
        d.Check=DeskPerson.Site(d.Link.Address);d.CheckUrl=DeskPerson.Own(DeskPerson.Brought(d.Step,d.Opened,d.StepFrom,d.Link.Address,held),d.Link.Address);
        d.CheckSeen=seen;d.CheckRefused=refused;d.CheckGone=d.CheckStays=false;d.CheckSince=DateTime.UtcNow;d.Sights=0;d.Called=false;
        if(d.ReviewId!=null)DeskReviewed(d);
        d.Left-=(int)Math.Ceiling((d.Clock.Elapsed-d.WorkFrom).TotalSeconds);
        d.ReviewId=d.QuestionId=null;d.CanAddTime=false;
        if(d.Left<DeskLeastSeconds){
            // Nothing is left to go on with, so nobody is called for it.
            d.Problem=DeskPerson.TimeUp(d.Check);d.Stopping=true;
            DeskStopWorker(d);DeskShow(d);
            return;
        }
        d.Clock.Stop();
        d.Taken=true;
        if(d.Worker!=null){d.State=DeskPausing;DeskStopWorker(d);}
        DeskShow(d);DesksShow();
    }
    // The person hands back a desk that had met a check. The page is looked at once more, and where it
    // still looks like a check it stays theirs: the model gets no input there, whoever is right about it.
    async Task DeskHandLook(Desk d){
        var link=d.Link;
        if(d.Handing || link==null || !link.HasPage)return;
        int run=d.Run;
        d.Handing=true;
        try{
            Func<bool> mine=()=>d.Link==link && d.Run==run && d.State==DeskYours && d.Check!=null && !d.Stopping && !closing;
            var page=await DeskPerson.Sure(()=>link.ReadApart(DeskPerson.Look),mine,DeskMaybeMs,-1);
            if(!mine())return;
            if(page!=null && page.Kind==DeskPerson.Kind.None){DeskGoOn(d);return;}
            d.CheckStays=true;d.CheckGone=false;d.Sights=0;d.CheckSince=DateTime.UtcNow;
            if(page!=null){d.CheckSeen=true;d.CheckRefused=page.Kind==DeskPerson.Kind.Refused;}
            DeskShow(d);DesksShow();
        }finally{d.Handing=false;}
    }
    // The check is behind the desk: its task goes on in the same browser, on the same page.
    void DeskGoOn(Desk d){
        d.Passed=d.Check;
        d.Check=d.CheckUrl=null;d.CheckRefused=d.CheckGone=d.CheckStays=false;
        d.Result=d.Said="";
        d.Clock.Start();
        DeskResume(d,"This page asked for a check that you are a person. The person at this computer has dealt with it. ");
    }
    // The person goes on in their own browser, and nothing automated follows them there.
    void DeskOpenOwn(Desk d){
        if(!d.Asked || d.Stopping || d.CheckUrl==null)return;
        string site=d.Check, url=d.CheckUrl;
        if(!DeskOpens(url))return;
        d.Problem=DeskPerson.Opened(site);
        DeskStop(d);
    }
    bool DeskOpens(string url){
        try{openLink(url);return true;}
        catch(System.ComponentModel.Win32Exception){}
        catch(InvalidOperationException){}
        DeskSay("Your browser did not open. The address is "+url);
        return false;
    }
    static string DeskCheckWords(Desk d){return d.CheckGone?DeskPerson.Gone(d.Check):d.CheckStays?DeskPerson.Stays(d.Check,d.CheckRefused):DeskPerson.Wants(d.Check,d.CheckRefused);}
    static string DeskTakeWords(Desk d){
        return d.CheckGone || d.CheckStays || d.CheckRefused?DeskCheckWords(d):d.CheckSeen?"Do the check in the page. The desk goes on by itself after it":"Do the check in the page, then hand it back";
    }
}
