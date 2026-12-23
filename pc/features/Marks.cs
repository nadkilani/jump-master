using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;
using System.Windows.Threading;

// Guide marks (#12): circles, boxes and numbered steps drawn over the shared
// app, from the worker's `mark_frame` and `mark` events
// (pc/freefall_pc/features/marks.py). Each mark is its own small window that
// never takes focus or clicks (WS_EX_TRANSPARENT | WS_EX_NOACTIVATE) and is
// left out of every capture (WDA_EXCLUDEFROMCAPTURE), so the model never sees
// its own marks. Marks follow their app when it moves or changes scaling and
// are removed when it changes size, closes or the frame they were planned on
// is gone. The geometry is pc/features/MarkGeometry.cs (tested on Linux).
partial class Desktop {
    const int MarkFramesKept=16, MaxMarkLabel=60;   // no count limit on marks

    sealed class MarkFrame {
        public int Seq; public double W, H; public Box Region; public double Scale;
        public List<Tuple<IntPtr,Box>> Windows;
    }
    sealed class ScreenMark {
        public string Id, Shape, Label; public int N, Pid; public bool Keep, Pending;
        public IntPtr Hwnd; public Box At, Window, Dip, Note; public double Scale;
        public DateTime Until; public Window View; public Canvas Canvas;
    }
    readonly List<MarkFrame> markFrames=new List<MarkFrame>();
    readonly List<ScreenMark> screenMarks=new List<ScreenMark>();
    readonly Dictionary<string,Task<List<Box>>> secureChecks=new Dictionary<string,Task<List<Box>>>();
    readonly List<Tuple<FrameworkElement,StackPanel>> markLists=new List<Tuple<FrameworkElement,StackPanel>>();
    RunPlan markScope;   // the Guide task the marks belong to
    int markPid;         // its shared app's process, 0 for the primary screen
    bool markNoted, sessionLocked;
    DispatcherTimer overlayTimer;
    static readonly int SelfPid=Process.GetCurrentProcess().Id;
    // The self-test's practice window stands in for the shared app's windows. Null: the task's app.
    Func<List<Tuple<IntPtr,Box>>> sharedWindowsForCheck;

    void Init_Marks(){
        AddRequestFields(delegate(RunPlan plan,Dictionary<string,object> request){
            if(plan.Mode==1 && cfg.Marks && plan.Vendor!=0 && plan.Vendor!=7)request["marks"]=true;
        });
        TaskStarting+=delegate(RunPlan plan){
            RemoveMarks();markFrames.Clear();secureChecks.Clear();markNoted=false;
            markScope=plan.Mode==1?plan:null;
            markPid=0;
            int dash=plan.Identity==null?-1:plan.Identity.IndexOf('-');
            int pid;
            if(markScope!=null && dash>0 && Int32.TryParse(plan.Identity.Substring(0,dash),out pid))markPid=pid;
        };
        // Stop, a failure or a lost scope removes them; a finished Guide answer stays on screen.
        TaskEnded+=delegate(TaskResult r){markFrames.Clear();if(r.Outcome!="done")RemoveMarks();};
        MarksCleared+=delegate{
            bool had=screenMarks.Count>0;
            RemoveMarks();
            if(had)Send("marks",new Dictionary<string,object>{{"event","cleared"}});
        };
        ScopeChanged+=delegate{RemoveMarks();markScope=null;};
        AppClosing+=delegate{RemoveMarks();};
        On("mark_frame",OnMarkFrame);
        On("mark",OnMark);
        AddDashboardCard(630,MarkList);
        AddCompanionCard(630,MarkList);
        overlayTimer=new DispatcherTimer{Interval=Theme.MarkTrack};
        overlayTimer.Tick+=delegate{TrackOverlays();};
        if(!testing){
            Microsoft.Win32.SessionSwitchEventHandler locked=(s,e)=>win.Dispatcher.BeginInvoke(new Action(delegate{
                if(e.Reason==Microsoft.Win32.SessionSwitchReason.SessionLock){sessionLocked=true;CloseWatch();}
                else if(e.Reason==Microsoft.Win32.SessionSwitchReason.SessionUnlock)sessionLocked=false;
                else return;
                TrackOverlays();
            }));
            Microsoft.Win32.SystemEvents.SessionSwitch+=locked;
            AppClosing+=delegate{Microsoft.Win32.SystemEvents.SessionSwitch-=locked;};
        }
    }

    // ---- reading the worker's events
    static bool Number(Dictionary<string,object> d,string key,out double v){
        v=0;object o;
        if(!d.TryGetValue(key,out o) || o==null || o is bool || o is string)return false;
        try{v=Convert.ToDouble(o,System.Globalization.CultureInfo.InvariantCulture);}catch(Exception){return false;}
        return Box.Finite(v);
    }
    static Box BoxOf(object o){
        var list=o as IList;
        if(list==null || list.Count!=4)return null;
        var n=new double[4];
        for(int i=0;i<4;i++){
            if(list[i]==null || list[i] is bool || list[i] is string)return null;
            try{n[i]=Convert.ToDouble(list[i],System.Globalization.CultureInfo.InvariantCulture);}catch(Exception){return null;}
        }
        var b=new Box(n[0],n[1],n[2],n[3]);
        return b.Valid && b.W>0 && b.H>0?b:null;
    }
    static string Field(Dictionary<string,object> d,string key){object o;return d.TryGetValue(key,out o)?o as string:null;}

    // What the shared app shows now: its visible windows in physical pixels, or the primary screen.
    List<Tuple<IntPtr,Box>> SharedWindows(){
        if(sharedWindowsForCheck!=null)return sharedWindowsForCheck();
        var none=new List<Tuple<IntPtr,Box>>();
        if(markScope==null)return none;
        if(markPid==0){
            var screen=SharedScreen(markScope.Identity);   // the primary screen or the chosen display (#23)
            if(screen!=null)none.Add(Tuple.Create(IntPtr.Zero,screen));
            return none;
        }
        // The same app instance that was approved, not a later process with its number.
        try{
            using(var p=Process.GetProcessById(markPid))
                if(markPid+"-"+p.StartTime.ToFileTimeUtc()!=markScope.Identity)return none;
        }catch(Exception){return none;}
        return Overlay.WindowsOf(markPid);
    }

    void OnMarkFrame(WorkerEvent e){
        double seq,w,h;
        object region;
        if(markScope==null || !Number(e.Data,"seq",out seq) || !Number(e.Data,"width",out w) || !Number(e.Data,"height",out h))return;
        if(!e.Data.TryGetValue("region",out region) || BoxOf(region)==null || w<=0 || h<=0)return;
        var windows=SharedWindows();
        if(windows.Count==0)return;
        markFrames.Add(new MarkFrame{Seq=(int)seq,W=w,H=h,Region=BoxOf(region),Scale=MonitorMap.ScaleAt(MonitorsNow(),BoxOf(region)),Windows=windows});
        while(markFrames.Count>MarkFramesKept)markFrames.RemoveAt(0);
    }

    void OnMark(WorkerEvent e){
        var d=e.Data;
        string op=Field(d,"op"), id=Field(d,"id");
        if(op=="clear"){RemoveMarks();return;}
        if(op=="erase"){
            if(id!=null){foreach(var m in screenMarks.Where(x=>x.Id==id).ToList())RemoveMark(m,null);return;}
            var region=FrameRect(d,false);
            if(region==null)return;
            foreach(var m in screenMarks.Where(x=>x.At!=null && region.Item2!=null && x.At.Intersects(region.Item2)).ToList())RemoveMark(m,null);
            return;
        }
        if(op!="add" || markScope==null)return;
        string shape=Field(d,"shape");
        double n=0;
        if(shape!="circle" && shape!="box" && shape!="step")return;
        if(shape=="step" && (!Number(d,"n",out n) || n<1 || n>99 || n!=Math.Floor(n)))return;
        var placed=FrameRect(d,true);
        if(placed==null)return;
        if(id!=null)foreach(var old in screenMarks.Where(x=>x.Id==id).ToList())RemoveMark(old,null);
        object keep;
        var mark=new ScreenMark{Id=id,Shape=shape,N=(int)n,Label=(e.Text??"").Replace('\n',' ').Trim(),
            Keep=d.TryGetValue("keep",out keep) && keep is bool && (bool)keep,
            Hwnd=placed.Item1,At=placed.Item2,Window=placed.Item3,Scale=placed.Item4.Scale,Pid=sharedWindowsForCheck!=null?SelfPid:markPid,
            Until=DateTime.UtcNow+Theme.MarkLinger,Pending=placed.Item1!=IntPtr.Zero && sharedWindowsForCheck==null};
        if(mark.Label.Length>MaxMarkLabel)mark.Label=mark.Label.Substring(0,MaxMarkLabel);
        screenMarks.Add(mark);
        MarkView(mark);
        if(mark.Pending)CheckSecure(mark,placed.Item4.Seq);
        overlayTimer.Start();
        TrackOverlays();
        RefreshMarkLists();
    }

    // A mark's rectangle in its frame, placed on the shared window under its centre:
    // (window, physical rectangle at capture, that window then, the frame). Null when
    // the frame is gone, a number is bad, or the mark is not on the shared app.
    Tuple<IntPtr,Box,Box,MarkFrame> FrameRect(Dictionary<string,object> d,bool onApp){
        double seq,x,y,w,h;
        if(!Number(d,"seq",out seq) || !Number(d,"x",out x) || !Number(d,"y",out y) || !Number(d,"w",out w) || !Number(d,"h",out h))return null;
        var frame=markFrames.LastOrDefault(f=>f.Seq==seq);
        if(frame==null)return null;
        var rect=new Box(x,y,w,h);
        foreach(var shared in frame.Windows.OrderBy(t=>t.Item2.W*t.Item2.H)){
            var at=MarkGeometry.Anchor(frame.W,frame.H,frame.Region,rect,shared.Item2);
            if(at!=null)return Tuple.Create(shared.Item1,at,shared.Item2,frame);
        }
        if(onApp)return null;
        var anywhere=MarkGeometry.FrameToScreen(frame.W,frame.H,frame.Region,rect);
        return anywhere==null?null:Tuple.Create(IntPtr.Zero,anywhere,frame.Region,frame);
    }

    // No mark over a password field of the shared app: its fields are read once per
    // frame and window, off the UI thread. A read that fails or takes too long hides the mark.
    async void CheckSecure(ScreenMark m,int seq){
        string key=seq+":"+m.Hwnd.ToInt64();
        Task<List<Box>> read;
        if(!secureChecks.TryGetValue(key,out read)){
            var hwnd=m.Hwnd;
            secureChecks[key]=read=Task.Run(()=>Overlay.PasswordFields(hwnd));
        }
        var first=await Task.WhenAny(read,Task.Delay(Theme.SecureWait));
        if(!screenMarks.Contains(m))return;
        if(first!=read || read.IsFaulted || read.IsCanceled){RemoveMark(m,"Jump Master could not check the app for password fields");return;}
        var now=Overlay.Rect(m.Hwnd);
        var here=MarkGeometry.Follow(m.At,m.Window,m.Scale,now,MonitorMap.ScaleAt(MonitorsNow(),now));
        if(here==null || read.Result.Any(r=>r.Intersects(here) || here.W==0 && r.Contains(here.X,here.Y))){RemoveMark(m,null);return;}
        m.Pending=false;
        TrackOverlays();
    }

    // ---- drawing: the signature mark (DESIGN.md section 6), one thin Signal line
    // with a 1 px Ground edge so it reads on any app, and a small label on Raised.
    void MarkView(ScreenMark m){
        var canvas=new Canvas{IsHitTestVisible=false};
        var view=new Window{WindowStyle=WindowStyle.None,AllowsTransparency=true,Background=Brushes.Transparent,
            ShowInTaskbar=false,Topmost=true,ShowActivated=false,Focusable=false,ResizeMode=ResizeMode.NoResize,
            IsHitTestVisible=false,Content=canvas,Title="Jump Master mark"};
        view.SetResourceReference(Window.FontFamilyProperty,"FontSans");
        view.SourceInitialized+=delegate{Overlay.Seal(view,true);};
        m.View=view;m.Canvas=canvas;
    }
    static Shape Outline(bool round,double w,double h,string token,double thickness){
        Shape s=round?(Shape)new Ellipse():new Rectangle{RadiusX=Theme.RadiusControl.TopLeft,RadiusY=Theme.RadiusControl.TopLeft};
        s.Width=w;s.Height=h;s.StrokeThickness=thickness;s.Fill=Brushes.Transparent;
        Ui.Paint(s,Shape.StrokeProperty,token);
        return s;
    }
    static void Put(Canvas c,UIElement e,double x,double y){Canvas.SetLeft(e,x);Canvas.SetTop(e,y);c.Children.Add(e);}
    // A step given as a point (no rectangle) is a small ring on it. A step with
    // its control's rectangle is outlined around the whole control instead, so no
    // stroke crosses the control's text.
    static bool Ring(ScreenMark m,Box dip){return m.Shape=="step" && !(dip.W>0 && dip.H>0);}
    // What a mark covers on screen (device independent pixels): its ring or
    // outline with the number badge for a step, else the marked rectangle.
    static Box MarkTarget(ScreenMark m,Box dip){
        if(m.Shape!="step")return dip;
        double b=Theme.StepBadge/2;
        if(Ring(m,dip)){
            double r=Theme.MarkRing/2;
            return new Box(dip.X-r-b,dip.Y-r-b,Theme.MarkRing+b,Theme.MarkRing+b);
        }
        double o=Theme.MarkOutset;
        return new Box(dip.X-o-b,dip.Y-o-b,dip.W+2*o+b,dip.H+2*o+b);
    }
    // `avoid` is every other mark's target and the labels placed before this one.
    void DrawMark(ScreenMark m,Box dip,Box screen,IList<Box> avoid){
        var c=m.Canvas;c.Children.Clear();
        double pad=Theme.MarkPad, edge=Theme.MarkStroke+2*Theme.MarkEdge;
        bool ring=Ring(m,dip);
        double w=dip.W, h=dip.H;
        if(ring){w=h=Theme.MarkRing;}
        else if(m.Shape=="step"){w=dip.W+2*Theme.MarkOutset;h=dip.H+2*Theme.MarkOutset;}
        double cx=ring?dip.X:dip.CenterX, cy=ring?dip.Y:dip.CenterY;
        FrameworkElement note=null;
        Box noteAt=null;
        if(m.Label.Length>0){
            var text=Ui.Text(m.Label,Theme.Small,Token.Ink);text.MaxWidth=Theme.MarkLabelMax;
            var tag=new Border{Child=text,CornerRadius=Theme.RadiusControl,Padding=Theme.TipPad,BorderThickness=Theme.Hairline};
            Ui.Paint(tag,Border.BackgroundProperty,Token.Raised);Ui.Paint(tag,Border.BorderBrushProperty,Token.Line);
            tag.Measure(new Size(Double.PositiveInfinity,Double.PositiveInfinity));
            noteAt=MarkGeometry.Label(MarkTarget(m,dip),tag.DesiredSize.Width,tag.DesiredSize.Height,Theme.S2,screen,avoid);
            if(noteAt!=null)note=tag;
        }
        m.Note=noteAt;
        // The window spans the mark (with room for its edge) and its label.
        double originX=cx-w/2-pad, originY=cy-h/2-pad, right=cx+w/2+pad, bottom=cy+h/2+pad;
        if(noteAt!=null){
            originX=Math.Min(originX,noteAt.X);originY=Math.Min(originY,noteAt.Y);
            right=Math.Max(right,noteAt.Right);bottom=Math.Max(bottom,noteAt.Bottom);
        }
        double ox=cx-originX, oy=cy-originY;   // the mark's centre inside the canvas
        bool round=m.Shape=="circle" || ring;
        var under=Outline(round,w,h,Token.Ground,edge);
        var line=Outline(round,w,h,Token.Signal,Theme.MarkStroke);
        Put(c,under,ox-w/2,oy-h/2);Put(c,line,ox-w/2,oy-h/2);
        if(m.Shape=="step"){
            // On the top-left corner of the ring or outline, off the control's text.
            var badge=new Grid{Width=Theme.StepBadge,Height=Theme.StepBadge};
            var dot=new Ellipse();Ui.Paint(dot,Shape.FillProperty,Token.Signal);Ui.Paint(dot,Shape.StrokeProperty,Token.Ground);dot.StrokeThickness=Theme.MarkEdge;
            var number=Ui.Text(m.N.ToString(System.Globalization.CultureInfo.InvariantCulture),Theme.StepNumber,Token.OnSignal);
            number.HorizontalAlignment=HorizontalAlignment.Center;number.VerticalAlignment=VerticalAlignment.Center;number.TextTrimming=TextTrimming.None;
            badge.Children.Add(dot);badge.Children.Add(number);
            Put(c,badge,ox-w/2-Theme.StepBadge/2,oy-h/2-Theme.StepBadge/2);
        }
        if(note!=null)Put(c,note,noteAt.X-originX,noteAt.Y-originY);
        double width=right-originX, height=bottom-originY;
        c.Width=width;c.Height=height;
        var v=m.View;
        v.Left=originX;v.Top=originY;v.Width=width;v.Height=height;
        m.Dip=dip;
    }

    // ---- following the app: every Theme.MarkTrack while marks or pinned answers are up.
    // Windows can briefly report no foreground window during an app switch.
    // Do not leave an app's answers or instructions over an unknown window.
    // A gap shorter than Theme.ForegroundSwitch keeps them as they are (no
    // flicker on every switch); a longer one hides them until an app is known.
    const int SwitchingFront=-1;
    DateTime frontUnknownSince=DateTime.MinValue;
    static bool CanShowOverApp(int frontPid,int appPid){
        return frontPid==SwitchingFront || (frontPid>0 && (frontPid==appPid || frontPid==SelfPid));
    }
    int FrontForOverlays(int pid,DateTime now){
        if(pid!=0){frontUnknownSince=DateTime.MinValue;return pid;}
        if(frontUnknownSince==DateTime.MinValue)frontUnknownSince=now;
        return now-frontUnknownSince<Theme.ForegroundSwitch?SwitchingFront:0;
    }
    void TrackOverlays(){
        IntPtr front=Overlay.GetForegroundWindow();
        TrackForForeground(FrontForOverlays(front==IntPtr.Zero?0:Overlay.ProcessOf(front),DateTime.UtcNow));
    }
    void TrackForForeground(int frontPid){
        // Every display as it is now: a mark goes through the display under it (#23, MonitorMap.cs).
        var monitors=MonitorsNow();
        var now=DateTime.UtcNow;
        var drawn=new List<Tuple<ScreenMark,Box,Box,bool>>();
        bool moved=false;
        foreach(var m in screenMarks.ToArray()){
            if(!m.Keep && now>m.Until){RemoveMark(m,null);continue;}
            Box window;
            bool show=!sessionLocked && !m.Pending;
            if(m.Hwnd==IntPtr.Zero){int on_=MonitorMap.Find(monitors,m.Window);window=on_<0?null:monitors[on_].Physical;}
            else{
                if(!Overlay.IsWindow(m.Hwnd)){RemoveMark(m,"the app closed");continue;}
                if(!Overlay.Showing(m.Hwnd)){Conceal(m.View);continue;}
                window=Overlay.Rect(m.Hwnd);
                // Off every display for now: hidden, not removed.
                if(window!=null && Double.IsNaN(MonitorMap.ScaleAt(monitors,window))){Conceal(m.View);continue;}
                // Another app in front: the mark would sit on it.
                if(!CanShowOverApp(frontPid,m.Pid))show=false;
            }
            var at=MarkGeometry.Follow(m.At,m.Window,m.Scale,window,MonitorMap.ScaleAt(monitors,window));
            var display=MonitorMap.Holding(monitors,at);
            var dip=MonitorMap.ToDip(display,at);
            if(at==null){RemoveMark(m,m.Hwnd==IntPtr.Zero?"the screen changed":"the app changed size");continue;}
            if(dip==null){Conceal(m.View);continue;}
            if(m.Dip==null || !dip.SameAs(m.Dip,0.25))moved=true;
            drawn.Add(Tuple.Create(m,dip,MonitorMap.Whole(display),show));
        }
        // One mark moved or came: every label is placed again, in order, so
        // none covers another mark, its ring or a label placed before it.
        if(moved){
            var placed=new List<Box>();
            foreach(var d in drawn){
                var avoid=drawn.Where(o=>o.Item1!=d.Item1).Select(o=>MarkTarget(o.Item1,o.Item2)).Concat(placed).ToList();
                DrawMark(d.Item1,d.Item2,d.Item3,avoid);
                if(d.Item1.Note!=null)placed.Add(d.Item1.Note);
            }
        }
        foreach(var d in drawn){if(d.Item4)Reveal(d.Item1.View);else Conceal(d.Item1.View);}
        TrackCards(monitors,frontPid);
        if(screenMarks.Count==0 && pinned.Count==0)overlayTimer.Stop();
    }
    static void Reveal(Window w){
        if(w.IsVisible)return;
        bool first=!w.IsLoaded;
        w.Show();
        if(first && SystemParameters.ClientAreaAnimation)
            w.BeginAnimation(Window.OpacityProperty,new System.Windows.Media.Animation.DoubleAnimation(0,1,Theme.Motion));
    }
    static void Conceal(Window w){if(w.IsVisible)w.Hide();}

    void RemoveMark(ScreenMark m,string why){
        if(!screenMarks.Remove(m))return;
        m.View.Close();
        if(why!=null && !markNoted){markNoted=true;Add("Marks","Removed the marks because "+why+".");}
        RefreshMarkLists();
    }
    void RemoveMarks(){
        foreach(var m in screenMarks.ToArray())m.View.Close();
        screenMarks.Clear();
        RefreshMarkLists();
    }
    void DismissMark(ScreenMark m){
        RemoveMark(m,null);
        if(m.Id!=null)Send("marks",new Dictionary<string,object>{{"event","dismissed"},{"ids",new[]{m.Id}}});
    }

    // ---- the list beside the activity: dismiss one mark, or clear them all (Esc does too).
    static string MarkName(ScreenMark m){
        string kind=m.Shape=="step"?"Step "+m.N:m.Shape=="circle"?"Circle":"Box";
        return Ui.Facts(kind,m.Label);
    }
    static string MarkKind(ScreenMark m){return m.Shape=="step"?"step "+m.N:m.Shape;}
    FrameworkElement MarkList(){
        var panel=new StackPanel();
        var card=Ui.Card(panel);
        markLists.Add(Tuple.Create(card,panel));
        FillMarkList(card,panel);
        return card;
    }
    void RefreshMarkLists(){foreach(var l in markLists)FillMarkList(l.Item1,l.Item2);}
    void FillMarkList(FrameworkElement card,StackPanel panel){
        panel.Children.Clear();
        card.Visibility=Show(screenMarks.Count>0);
        if(screenMarks.Count==0)return;
        foreach(var m in screenMarks){
            var mark=m;
            var row=new DockPanel();
            var dismiss=Ui.Plain("Dismiss","Dismiss "+MarkKind(m),delegate{DismissMark(mark);});
            DockPanel.SetDock(dismiss,Dock.Right);row.Children.Add(dismiss);
            row.Children.Add(Ui.Text(MarkName(m),Theme.Body,Token.Ink));
            panel.Children.Add(row);
        }
        var clear=Ui.Plain("Clear marks","Clear all marks (Esc)",ClearMark);
        clear.HorizontalAlignment=HorizontalAlignment.Left;
        panel.Children.Add(clear);
    }

    // ---- self-test (Windows runner): a practice app, marks on its controls in both
    // palettes (<look>-<palette>-marks.png), then moving, dismissing, resizing, clearing.
    Window practice;
    Button practiceFormat, practiceStyle, practiceInsert;
    Border practiceChart;
    Window PracticeApp(){
        var w=new Window{Title="Practice app",WindowStyle=WindowStyle.None,ResizeMode=ResizeMode.NoResize,ShowInTaskbar=false,
            Width=Theme.PracticeWidth,Height=Theme.PracticeHeight,UseLayoutRounding=true,WindowStartupLocation=WindowStartupLocation.Manual};
        w.SetResourceReference(Window.FontFamilyProperty,"FontSans");w.FontSize=Theme.SizeBody;
        var frame=new Border{BorderThickness=Theme.Hairline};
        Ui.Paint(frame,Border.BackgroundProperty,Token.Ground);Ui.Paint(frame,Border.BorderBrushProperty,Token.Line);
        var body=new DockPanel{Margin=Theme.WindowPad};frame.Child=body;
        var title=Ui.Text("Quarterly sales",Theme.BodyStrong,Token.Ink);title.Margin=Theme.LabelGap;
        DockPanel.SetDock(title,Dock.Top);body.Children.Add(title);
        var tools=new StackPanel{Orientation=Orientation.Horizontal,Margin=Theme.Below};
        practiceFormat=Ui.Secondary("Format","Format",null);practiceStyle=Ui.Secondary("Chart style","Chart style",null);
        practiceInsert=Ui.Secondary("Insert","Insert",null);
        foreach(var b in new[]{practiceFormat,practiceStyle,practiceInsert}){b.Margin=Theme.After;tools.Children.Add(b);}
        DockPanel.SetDock(tools,Dock.Top);body.Children.Add(tools);
        practiceChart=new Border{BorderThickness=Theme.Hairline,Child=Ui.Text("Chart",Theme.Small,Token.InkSoft)};
        ((TextBlock)practiceChart.Child).HorizontalAlignment=HorizontalAlignment.Center;
        Ui.Paint(practiceChart,Border.BorderBrushProperty,Token.Line);
        body.Children.Add(practiceChart);
        w.Content=frame;
        return w;
    }
    // A control of the practice window in its frame's pixels (the frame is the window at 1:1).
    static Box InFrame(FrameworkElement e,Box region){
        var a=e.PointToScreen(new Point(0,0));var b=e.PointToScreen(new Point(e.ActualWidth,e.ActualHeight));
        return new Box(a.X-region.X,a.Y-region.Y,b.X-a.X,b.Y-a.Y);
    }
    void SendMark(string shape,Box r,int n,string label,string id){
        var d=new Dictionary<string,object>{{"kind","mark"},{"text",label},{"op","add"},{"shape",shape},{"seq",1},
            {"x",r.X},{"y",r.Y},{"w",r.W},{"h",r.H},{"keep",true}};
        if(n>0)d["n"]=n;
        if(id!=null)d["id"]=id;
        Dispatch(d);
    }
    // A picture of the practice app with the marks and pinned answers over it, as on screen.
    void SceneShot(string name,IEnumerable<Window> windows){
        var shown=windows.Where(w=>w!=null && w.IsVisible).ToList();
        foreach(var w in shown)w.UpdateLayout();
        double l=shown.Min(w=>w.Left), t=shown.Min(w=>w.Top), r=shown.Max(w=>w.Left+w.ActualWidth), b=shown.Max(w=>w.Top+w.ActualHeight);
        var pad=Theme.WindowPad;
        var image=new RenderTargetBitmap((int)(r-l+pad.Left+pad.Right),(int)(b-t+pad.Top+pad.Bottom),96,96,PixelFormats.Pbgra32);
        var visual=new DrawingVisual();
        using(var pen=visual.RenderOpen()){
            pen.DrawRectangle(Theme.Current.Ground,null,new Rect(0,0,image.PixelWidth,image.PixelHeight));
            foreach(var w in shown){
                var content=(FrameworkElement)w.Content;
                // 1:1 from the window's own layout box. Without the Viewbox a brush maps only the
                // drawn bounds, so a mark canvas (no background) was stretched and its labels squashed.
                var box=new Rect(0,0,content.ActualWidth,content.ActualHeight);
                pen.DrawRectangle(new VisualBrush(content){Stretch=Stretch.Fill,ViewboxUnits=BrushMappingMode.Absolute,Viewbox=box},null,
                    new Rect(w.Left-l+pad.Left,w.Top-t+pad.Top,content.ActualWidth,content.ActualHeight));
            }
        }
        image.Render(visual);
        var png=new PngBitmapEncoder();png.Frames.Add(BitmapFrame.Create(image));
        using(var file=System.IO.File.Create(name+".png"))png.Save(file);
    }
    static async Task Pause(){await Task.Delay(TimeSpan.FromTicks(Theme.MarkTrack.Ticks*4));await Settle();}
    static void Expect(bool ok,string what){if(!ok)throw new Exception("Marks: "+what);}

    // Practice window up, marks on, the frame = the window at 1:1. Returns the window's region.
    async Task<Box> PracticeUp(){
        practice=PracticeApp();practice.Left=Theme.S8*3;practice.Top=Theme.S8*3;practice.Show();practice.Activate();
        await Settle();
        IntPtr ph=new WindowInteropHelper(practice).Handle;
        // A hidden test launch can leave another process in front. Production
        // overlays must stay hidden in that case. Focus only our own fixture
        // before asserting visibility, leaving TrackOverlays unchanged.
        if(Overlay.GetForegroundWindow()!=ph){
            for(int attempt=0;attempt<8 && Overlay.GetForegroundWindow()!=ph;attempt++){
                // On the hosted test machine the runner's own console window
                // sometimes comes to the front and keeps it. After three
                // tries, minimise whatever foreign window is in front (this
                // is the self-test; the app never does it).
                IntPtr front=Overlay.GetForegroundWindow();
                if(attempt>=3 && front!=IntPtr.Zero && Overlay.ProcessOf(front)!=SelfPid)Overlay.ShowWindowAsync(front,6);
                practice.Activate();
                if(Overlay.GetForegroundWindow()!=ph){
                    await Task.Run(delegate{
                        if(Overlay.ProcessOf(ph)!=SelfPid)return;
                        try{System.Windows.Automation.AutomationElement.FromHandle(ph).SetFocus();}
                        catch(InvalidOperationException){}
                        catch(System.Windows.Automation.ElementNotAvailableException){}
                    });
                }
                await Task.Delay(100);
            }
            Expect(Overlay.GetForegroundWindow()==ph,"practice window could not get focus for the overlay check");
        }
        sharedWindowsForCheck=delegate{
            var list=new List<Tuple<IntPtr,Box>>();
            var rect=Overlay.IsWindow(ph)?Overlay.Rect(ph):null;
            if(rect!=null)list.Add(Tuple.Create(ph,rect));
            return list;
        };
        markScope=new RunPlan{Mode=1,Identity="",Task="Where do I change the chart style?"};
        var region=Overlay.Rect(ph);
        Expect(region!=null,"no rectangle for the practice window");
        Dispatch(new Dictionary<string,object>{{"kind","mark_frame"},{"text",""},{"seq",1},{"width",region.W},{"height",region.H},
            {"region",new object[]{region.X,region.Y,region.W,region.H}},{"display",1}});
        return region;
    }
    void PracticeDown(){
        RemoveMarks();RemoveCards();
        sharedWindowsForCheck=null;markScope=null;markFrames.Clear();
        if(practice!=null)practice.Close();
        practice=null;
    }

    async Task Check_Marks(){
        try{
            var region=await PracticeUp();
            var ph=new WindowInteropHelper(practice).Handle;
            SendMark("box",InFrame(practiceChart,region),0,"This chart","chart");
            SendMark("circle",InFrame(practiceStyle,region),0,"","style");
            var f=InFrame(practiceFormat,region);var s=InFrame(practiceStyle,region);var i=InFrame(practiceInsert,region);
            // Steps on the buttons' rectangles: outlined around each button, not through its text.
            SendMark("step",f,1,"Select the chart",null);
            SendMark("step",s,2,"Open the styles","s2");
            SendMark("step",i,3,"Pick one",null);
            answer="1. Select the chart.\n2. Click the chart style button.\n3. Pick a style from the list.";
            PinAnswer();
            await Pause();
            Expect(screenMarks.Count==5 && screenMarks.All(m=>m.View.IsVisible),"5 marks on screen, got "+screenMarks.Count(m=>m.View.IsVisible));
            Expect(pinned.Count==1 && pinned[0].View.IsVisible,"missing pinned answer before the app switch");
            // A brief gap during a switch keeps the overlays; one that lasts hides them.
            var t0=DateTime.UtcNow;frontUnknownSince=DateTime.MinValue;
            Expect(FrontForOverlays(0,t0)==SwitchingFront && FrontForOverlays(0,t0+Theme.ForegroundSwitch)==0 &&
                FrontForOverlays(SelfPid,t0)==SelfPid && FrontForOverlays(0,t0)==SwitchingFront,"foreground gap timing");
            frontUnknownSince=DateTime.MinValue;
            TrackForForeground(SwitchingFront);
            Expect(screenMarks.All(m=>m.View.IsVisible) && pinned[0].View.IsVisible,"overlays flickered during a brief app switch");
            foreach(int frontPid in new[]{0,SelfPid+1}){
                TrackForForeground(frontPid);
                Expect(screenMarks.All(m=>!m.View.IsVisible) && !pinned[0].View.IsVisible,
                    "an overlay stayed visible during an app switch");
                TrackOverlays();
                Expect(screenMarks.Count==5 && screenMarks.All(m=>m.View.IsVisible) && pinned[0].View.IsVisible,
                    "the overlays did not return with the practice app");
            }
            foreach(var m in screenMarks){
                var h=new WindowInteropHelper(m.View).Handle;
                int ex=Overlay.GetWindowLong(h,-20);
                uint affinity;
                Expect((ex&Overlay.ExTransparent)!=0 && (ex&Overlay.ExNoActivate)!=0 && (ex&Overlay.ExToolWindow)!=0,"a mark takes clicks or focus");
                Expect(Overlay.GetWindowDisplayAffinity(h,out affinity) && affinity==Overlay.ExcludeFromCapture,"a mark is in the capture");
                Expect(!m.View.IsActive,"a mark took focus");
            }
            // On the control: the circle's centre is the button's centre.
            var circle=screenMarks.First(m=>m.Id=="style");
            var mid=practiceStyle.TranslatePoint(new Point(practiceStyle.ActualWidth/2,practiceStyle.ActualHeight/2),practice);
            Expect(Math.Abs(circle.Dip.CenterX-(practice.Left+mid.X))<1.5 && Math.Abs(circle.Dip.CenterY-(practice.Top+mid.Y))<1.5,
                "the circle is not on the chart style button: "+circle.Dip+" vs "+(practice.Left+mid.X)+", "+(practice.Top+mid.Y));
            // Clicks go through to the app underneath.
            var p=practiceStyle.PointToScreen(new Point(practiceStyle.ActualWidth/2,practiceStyle.ActualHeight/2));
            Expect(Overlay.RootAt((int)p.X,(int)p.Y)==ph,"a mark is in the way of a click on the chart style button");
            // No count limit: 17 more marks are all kept, then removed again.
            for(int k=0;k<17;k++)SendMark("step",new Box(f.CenterX,f.CenterY,0,0),k+4,"",("many"+k));
            Expect(screenMarks.Count==22,"marks were dropped for a count limit, got "+screenMarks.Count);
            foreach(var m in screenMarks.Where(x=>x.Id!=null && x.Id.StartsWith("many")).ToList())RemoveMark(m,null);
            Expect(screenMarks.Count==5,"the extra marks were not removed");

            string first=Theme.Current.Name, second=first=="dark"?"light":"dark";
            foreach(var palette in new[]{first,second}){
                Theme.Use(palette);
                await Settle();
                var windows=new List<Window>{practice};
                windows.AddRange(screenMarks.Select(m=>m.View));
                windows.AddRange(pinned.Select(c=>c.View));
                SceneShot(Theme.Look+"-"+Theme.Current.Name+"-marks",windows);
                foreach(var c in pinned)
                    Expect(SignalUsers(c.View).Count==0 && FindAll<Button>(c.View).All(b=>!Ui.Filled(b)),"a pinned answer uses the signal colour or a filled button");
                CheckLog(Theme.Look+"-"+Theme.Current.Name+"-marks: "+screenMarks.Count+" marks, "+pinned.Count+" pinned, "+
                    pinned.Sum(c=>Words(c.View))+" words on cards");
            }
            Theme.Use(first);

            // The app moves: the marks move with it.
            double before=circle.Dip.X;
            practice.Left+=Theme.S8;
            await Pause();
            Expect(Math.Abs(circle.Dip.X-before-Theme.S8)<1.5,"the circle did not follow the moved app");

            // Dismiss only the middle step: the rest stay, nothing was posted.
            DismissMark(screenMarks.First(m=>m.Id=="s2"));
            Expect(screenMarks.Count==4 && screenMarks.All(m=>m.View.IsVisible),"dismissing step 2 removed more than step 2");

            // Coordinates outside the frame, a negative size or an unknown frame draw nothing.
            SendMark("box",new Box(-4,2,10,10),0,"",null);
            SendMark("box",new Box(2,2,region.W+10,10),0,"",null);
            var stale=new Dictionary<string,object>{{"kind","mark"},{"text",""},{"op","add"},{"shape","circle"},{"seq",99},{"x",4},{"y",4},{"w",4},{"h",4}};
            Dispatch(stale);
            Expect(screenMarks.Count==4,"a mark with bad coordinates was drawn");

            // The app changes size: the controls may have moved, so the marks go.
            practice.Width+=Theme.S8*2;
            await Pause();
            Expect(screenMarks.Count==0,"marks stayed on an app that changed size");

            // Esc (ClearMark), a scope change and the app closing each remove them.
            SendMark("circle",InFrame(practiceFormat,region),0,"",null);
            Expect(screenMarks.Count==0,"a mark planned before the resize was drawn");
            await PracticeAgain();
            ClearMark();
            Expect(screenMarks.Count==0,"Esc left marks");
            await PracticeAgain();
            Raise(ScopeChanged);
            Expect(screenMarks.Count==0,"a scope change left marks");
            await PracticeAgain();
            practice.Close();practice=null;
            await Pause();
            Expect(screenMarks.Count==0,"marks outlived their app");
        }finally{PracticeDown();}
    }
    // A fresh practice window with one mark on it.
    async Task PracticeAgain(){
        PracticeDown();
        var region=await PracticeUp();
        SendMark("circle",InFrame(practiceFormat,region),0,"",null);
        await Pause();
        Expect(screenMarks.Count==1 && screenMarks[0].View.IsVisible,"a fresh mark is not on screen");
    }
}

// Win32 for overlays. Rectangles are physical pixels: the calls run with
// per-monitor awareness on this thread, whatever the app's own awareness.
static class Overlay {
    [StructLayout(LayoutKind.Sequential)] struct RECT {public int Left,Top,Right,Bottom;}
    [StructLayout(LayoutKind.Sequential)] struct POINT {public int X,Y;}
    [StructLayout(LayoutKind.Sequential)] struct MONITORINFO {public int Size; public RECT Monitor, Work; public uint Flags;}
    delegate bool EnumProc(IntPtr h,IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc f,IntPtr l);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h,out uint pid);
    [DllImport("user32.dll")] public static extern bool IsWindow(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern bool ShowWindowAsync(IntPtr h,int cmd);  // 6: minimise
    [DllImport("user32.dll")] static extern IntPtr MonitorFromWindow(IntPtr h,uint flags);
    [DllImport("user32.dll")] static extern IntPtr MonitorFromPoint(POINT p,uint flags);
    [DllImport("user32.dll")] static extern bool GetMonitorInfo(IntPtr m,ref MONITORINFO info);
    [DllImport("shcore.dll")] static extern int GetDpiForMonitor(IntPtr m,int type,out uint x,out uint y);
    [DllImport("user32.dll")] static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
    [DllImport("dwmapi.dll")] static extern int DwmGetWindowAttribute(IntPtr h,int attr,out RECT r,int size);
    [DllImport("dwmapi.dll")] static extern int DwmGetWindowAttribute(IntPtr h,int attr,out int v,int size);
    [DllImport("user32.dll")] public static extern int GetWindowLong(IntPtr h,int index);
    [DllImport("user32.dll")] static extern int SetWindowLong(IntPtr h,int index,int value);
    [DllImport("user32.dll")] static extern bool SetWindowDisplayAffinity(IntPtr h,uint affinity);
    [DllImport("user32.dll")] public static extern bool GetWindowDisplayAffinity(IntPtr h,out uint affinity);
    [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(POINT p);
    [DllImport("user32.dll")] static extern bool GetCursorPos(out POINT p);
    [DllImport("user32.dll")] static extern short GetAsyncKeyState(int key);
    [DllImport("user32.dll")] static extern int GetSystemMetrics(int index);
    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr h,uint flags);

    public const int ExTransparent=0x20, ExToolWindow=0x80, ExNoActivate=0x08000000;
    public const uint ExcludeFromCapture=0x11;

    static T Physical<T>(Func<T> read){
        IntPtr old=IntPtr.Zero;
        try{old=SetThreadDpiAwarenessContext(new IntPtr(-4));}catch(EntryPointNotFoundException){}
        try{return read();}
        finally{if(old!=IntPtr.Zero)SetThreadDpiAwarenessContext(old);}
    }
    static Box BoxOf(RECT r){return new Box(r.Left,r.Top,r.Right-r.Left,r.Bottom-r.Top);}

    // The window as drawn (DWM extended frame bounds), physical pixels, or null.
    public static Box Rect(IntPtr h){
        return Physical<Box>(delegate{
            RECT r;
            if(DwmGetWindowAttribute(h,9,out r,Marshal.SizeOf(typeof(RECT)))!=0)return null;
            var b=BoxOf(r);
            return b.W>0 && b.H>0?b:null;
        });
    }
    // Visible, not minimized and not cloaked (another virtual desktop, a suspended app).
    public static bool Showing(IntPtr h){
        int cloaked;
        if(DwmGetWindowAttribute(h,14,out cloaked,4)!=0)cloaked=0;
        return IsWindowVisible(h) && !IsIconic(h) && cloaked==0;
    }
    static IntPtr Primary(){return MonitorFromPoint(new POINT(),1);}
    public static bool OnPrimary(IntPtr h){return MonitorFromWindow(h,2)==Primary();}
    // The primary screen's scale (1.0 at 100%) as it is now.
    public static double Scale(){
        return Physical<double>(delegate{
            uint x,y;
            try{return GetDpiForMonitor(Primary(),0,out x,out y)==0 && x>0?x/96.0:1.0;}
            catch(DllNotFoundException){return 1.0;}
        });
    }
    // The primary screen, or its work area, in physical pixels.
    public static Box Screen(bool work){
        return Physical<Box>(delegate{
            var info=new MONITORINFO{Size=Marshal.SizeOf(typeof(MONITORINFO))};
            if(!GetMonitorInfo(Primary(),ref info))return null;
            return BoxOf(work?info.Work:info.Monitor);
        });
    }
    public static int ProcessOf(IntPtr h){uint pid;GetWindowThreadProcessId(h,out pid);return (int)pid;}
    // The process's windows on screen, physical pixels.
    public static List<Tuple<IntPtr,Box>> WindowsOf(int pid){
        var found=new List<IntPtr>();
        EnumProc each=delegate(IntPtr h,IntPtr l){if(ProcessOf(h)==pid && Showing(h))found.Add(h);return true;};
        EnumWindows(each,IntPtr.Zero);
        GC.KeepAlive(each);
        var out_=new List<Tuple<IntPtr,Box>>();
        foreach(var h in found){var r=Rect(h);if(r!=null)out_.Add(Tuple.Create(h,r));}
        return out_;
    }
    // Where the pointer is, physical pixels, and whether the button that clicks is down or was pressed since the last look.
    public static Box Cursor(){return Physical<Box>(delegate{POINT p;return GetCursorPos(out p)?new Box(p.X,p.Y,0,0):null;});}
    public static bool MouseDown(){return GetAsyncKeyState(GetSystemMetrics(23)!=0?2:1)!=0;}
    // The top-level window that takes a click at this physical point.
    public static IntPtr RootAt(int x,int y){
        return Physical<IntPtr>(delegate{return GetAncestor(WindowFromPoint(new POINT{X=x,Y=y}),2);});
    }
    // An overlay never takes focus and is never captured; `clickThrough` also lets every click pass.
    public static void Seal(System.Windows.Window w,bool clickThrough){
        var h=new WindowInteropHelper(w).Handle;
        SetWindowLong(h,-20,GetWindowLong(h,-20)|ExNoActivate|ExToolWindow|(clickThrough?ExTransparent:0));
        SetWindowDisplayAffinity(h,ExcludeFromCapture);
    }
    // Password fields of a window, physical pixels. Runs off the UI thread.
    public static List<Box> PasswordFields(IntPtr h){
        return Physical<List<Box>>(delegate{
            var root=System.Windows.Automation.AutomationElement.FromHandle(h);
            var fields=root.FindAll(System.Windows.Automation.TreeScope.Descendants,
                new System.Windows.Automation.PropertyCondition(System.Windows.Automation.AutomationElement.IsPasswordProperty,true));
            var out_=new List<Box>();
            foreach(System.Windows.Automation.AutomationElement f in fields){
                var r=f.Current.BoundingRectangle;
                if(!r.IsEmpty)out_.Add(new Box(r.X,r.Y,r.Width,r.Height));
            }
            return out_;
        });
    }
}
