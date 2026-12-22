using System;
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Automation.Text;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Threading;
using Microsoft.Win32;

partial class Desktop {
    [DllImport("user32.dll")]
    static extern bool GetPhysicalCursorPos(out System.Drawing.Point point);

    // The temporary shortcut is the read gesture. Never walk the desktop,
    // send Copy, open the clipboard or fall back to an entire document.
    sealed class PointSelection {
        public IntPtr Handle;
        public int Pid;
        public long Started;
        public string App,Title;
        public System.Drawing.Point At;
        public AutomationElement Element;
        public SelectedPassage Passage;
        public bool Released;
        TextPatternRange original;
        static int reading;

        public bool SameWindow(){
            try{
                if(Overlay.ProcessOf(Handle)!=Pid || !Overlay.WindowsOf(Pid).Any(t=>t.Item1==Handle))return false;
                using(var process=Process.GetProcessById(Pid))
                    return process.StartTime.ToFileTimeUtc()==Started && process.ProcessName==App;
            }catch(Exception){return false;}
        }
        public static PointSelection Pin(){
            System.Drawing.Point point;
            if(!GetPhysicalCursorPos(out point))return null;
            IntPtr handle=Overlay.RootAt(point.X,point.Y);
            if(handle==IntPtr.Zero || handle!=Overlay.GetForegroundWindow())return null;
            int pid=Overlay.ProcessOf(handle);
            if(pid==SelfPid || pid<=0)return null;
            using(var process=Process.GetProcessById(pid))
                return new PointSelection{Handle=handle,Pid=pid,Started=process.StartTime.ToFileTimeUtc(),
                    At=point,App=process.ProcessName};
        }
        static bool AtSelection(Rect[] rectangles,Point at){
            return rectangles!=null && rectangles.Any(r=>!r.IsEmpty && r.Width>0 && r.Height>0 && r.Contains(at));
        }
        static bool SameRange(Func<TextPatternRangeEndpoint,int> compare){
            return compare(TextPatternRangeEndpoint.Start)==0 && compare(TextPatternRangeEndpoint.End)==0;
        }
        SelectedPassage Read(bool first,CancellationToken token){
            if(token.IsCancellationRequested || !SameWindow())return null;
            var root=AutomationElement.FromHandle(Handle);
            string title=root.Current.Name;
            if(!first && title!=Title)return null;
            var at=new Point(At.X,At.Y);
            var node=first?AutomationElement.FromPoint(at):Element;
            AutomationElement owner=null;
            TextPattern text=null;
            bool attached=false;
            for(int n=0;n<48 && node!=null && !token.IsCancellationRequested;n++){
                var state=node.Current;
                if(state.ProcessId!=Pid || state.IsPassword || state.IsOffscreen || !state.IsEnabled)return null;
                object pattern;
                if(owner==null && node.TryGetCurrentPattern(TextPattern.Pattern,out pattern)){
                    text=(TextPattern)pattern;
                    owner=node;
                }
                if(Automation.Compare(root,node)){attached=true;break;}
                node=TreeWalker.RawViewWalker.GetParent(node);
            }
            if(!attached || owner==null || (!first && owner!=Element) || token.IsCancellationRequested)return null;
            var ranges=text.GetSelection();
            if(ranges.Length!=1 || !AtSelection(ranges[0].GetBoundingRectangles(),at))return null;
            if(first && (Overlay.GetForegroundWindow()!=Handle || Overlay.RootAt(At.X,At.Y)!=Handle))return null;
            if(token.IsCancellationRequested || owner.Current.IsPassword || root.Current.Name!=title)return null;
            // Duplicate passages can overlap at the same point. Compare both
            // endpoints without asking for text outside the selected range.
            var pinned=first?ranges[0].Clone():original;
            if(pinned==null || !SameRange(end=>pinned.CompareEndpoints(end,ranges[0],end)))return null;
            string value=ranges[0].GetText(PlainWriting.Limit+1);
            if(String.IsNullOrWhiteSpace(value) || value.Length>PlainWriting.Limit || token.IsCancellationRequested ||
               !SameWindow() || root.Current.Name!=title || owner.Current.IsPassword)return null;
            var id=owner.GetRuntimeId();
            if(id==null || id.Length==0)return null;
            var latest=text.GetSelection();
            if(latest.Length!=1 || !SameRange(end=>pinned.CompareEndpoints(end,latest[0],end)))return null;
            if(first){Element=owner;Title=title;original=pinned;}
            return new SelectedPassage{Document=id,Text=value};
        }
        public async Task<bool> Check(Desktop app,bool first,CancellationToken token){
            if(Released || token.IsCancellationRequested || app.sessionLocked || app.closing || app.IsHidden(App) ||
               Interlocked.CompareExchange(ref reading,1,0)!=0)return false;
            using(var stop=CancellationTokenSource.CreateLinkedTokenSource(token)){
                var cancel=stop.Token;
                var task=Task.Run(delegate{
                    try{return Read(first,cancel);}
                    catch(Exception){return null;}
                    finally{Interlocked.Exchange(ref reading,0);}
                });
                if(await Task.WhenAny(task,Task.Delay(6500,cancel))!=task){stop.Cancel();return false;}
                var current=await task;
                if(Released || current==null || cancel.IsCancellationRequested || app.sessionLocked || app.closing ||
                   app.IsHidden(App) || !SameWindow())return false;
                if(first)Passage=current;
                return Passage.Matches(current);
            }
        }
        public static void CheckPoint(){
            // Two identical overlapping passages, plus one changed endpoint.
            if(SameRange(end=>-1) || SameRange(end=>end==TextPatternRangeEndpoint.Start?0:1) ||
               SameRange(end=>end==TextPatternRangeEndpoint.End?0:-1) || !SameRange(end=>0))
                throw new Exception("Accepted a different range");
            var boxes=new[]{new Rect(-380,30,90,20),new Rect(-380,80,30,20)};
            if(!AtSelection(boxes,new Point(-350,35)) || AtSelection(boxes,new Point(-350,70)) ||
               AtSelection(new Rect[0],new Point(-350,35)))throw new Exception("Missed selection bounds");
            var before=new SelectedPassage{Text="one",Document=new[]{3,9}};
            if(before.Matches(new SelectedPassage{Text="one",Document=new[]{4,9}}) ||
               before.Matches(new SelectedPassage{Text="two",Document=new[]{3,9}}))
                throw new Exception("Stale selection");
        }
    }

    sealed class PointPicker {
        const int Id=174;
        readonly Window page;
        readonly Desktop app;
        readonly TextBox source;
        readonly TextBlock status;
        readonly Button point;
        readonly DispatcherTimer timer=new DispatcherTimer{Interval=TimeSpan.FromSeconds(30)};
        readonly Stopwatch elapsed=new Stopwatch();
        HwndSource hook;
        CancellationTokenSource read;
        public PointSelection Selection {get;private set;}
        public bool Busy {get{return hook!=null || read!=null;}}
        public PointPicker(Desktop host,Window window,Panel panel,TextBox input,TextBlock note,Action beforeArm=null){
            app=host;page=window;source=input;status=note;
            point=Ui.Secondary("Point to a selection","Point to a selection in another app",delegate{if(beforeArm!=null)beforeArm();Arm();});
            panel.Children.Add(point);
            source.TextChanged+=delegate{
                if(source.Text==""){Drop();source.IsReadOnly=false;point.IsEnabled=true;}
                else point.IsEnabled=false;
                if(Busy)Cancel();
            };
            timer.Tick+=delegate{Cancel();};
            page.Closing+=delegate{Cancel();Drop();};
            page.Closed+=delegate{SystemEvents.SessionSwitch-=OnSwitch;};
            page.Loaded+=delegate{SystemEvents.SessionSwitch+=OnSwitch;};
        }
        public void Clear(){
            if(Selection==null){source.Clear();return;}
            // Keep both import and release outside the editable undo stack.
            source.IsUndoEnabled=false;
            try{source.Text="";}
            finally{source.IsUndoEnabled=true;}
        }
        void Drop(){
            if(Selection!=null)Selection.Released=true;
            Selection=null;
        }
        void OnSwitch(object sender,SessionSwitchEventArgs e){
            page.Dispatcher.BeginInvoke(new Action(delegate{Cancel();if(Selection!=null)Clear();}),DispatcherPriority.Send);
        }
        void Arm(){
            if(Busy){Cancel();return;}
            if(app.sessionLocked || source.Text!="")return;
            var window=(HwndSource)PresentationSource.FromVisual(page);
            if(window==null || !RegisterHotKey(window.Handle,Id,ModNoRepeat|ModCtrl|ModAlt,'J')){
                status.Text="The shortcut is in use. Paste the selection instead.";return;
            }
            hook=window;hook.AddHook(Receive);elapsed.Restart();timer.Start();
            point.Content="Cancel pointing";
            status.Text="In the next 30 seconds, switch apps, point inside selected text and press Ctrl + Alt + J to read up to 8,000 characters here. The same selection is checked before saving.";
        }
        void Release(){
            if(hook==null)return;
            UnregisterHotKey(hook.Handle,Id);hook.RemoveHook(Receive);hook=null;
        }
        void Cancel(){
            timer.Stop();Release();
            if(read!=null){read.Cancel();read=null;}
            point.Content="Point to a selection";
            status.Text="";
        }
        IntPtr Receive(IntPtr hwnd,int message,IntPtr key,IntPtr data,ref bool handled){
            if(message==0x0312 && key.ToInt32()==Id && hook!=null){
                handled=true;
                Release();
                if(elapsed.Elapsed>=timer.Interval){Cancel();return IntPtr.Zero;}
                Capture();
            }
            return IntPtr.Zero;
        }
        async void Capture(){
            var pending=read=new CancellationTokenSource();
            PointSelection target=null;
            try{
                target=PointSelection.Pin();
                if(target!=null && !await target.Check(app,true,pending.Token))target=null;
            }catch(Exception){target=null;}
            finally{pending.Dispose();}
            if(read!=pending)return;
            if(!page.IsVisible){read=null;Cancel();return;}
            read=null;Cancel();
            if(target!=null && (app.sessionLocked || Overlay.GetForegroundWindow()!=target.Handle))target=null;
            if(!app.sessionLocked)page.Activate();
            if(target==null){status.Text="Could not confirm the selection. Point inside selected text in a visible app or paste it here.";return;}
            Bind(target);
        }
        void Bind(PointSelection target){
            Selection=target;
            source.IsUndoEnabled=false;
            source.IsReadOnly=true;source.Text=target.Passage.Text;
            source.IsUndoEnabled=true;
            status.Text="Selected in "+target.App+". Clear the selection to use a different source.";
        }
        public static void CheckRelease(Desktop app){
            var page=new Window();
            try{
                var box=Ui.TextArea("Selection",12001);
                var picker=new PointPicker(app,page,new StackPanel(),box,Ui.Note(""));
                var target=new PointSelection{App="example",Passage=new SelectedPassage{Text="sample"}};
                picker.Bind(target);
                if(!box.IsReadOnly || box.CanUndo)throw new Exception("Unbound import");
                picker.Clear();
                if(box.CanUndo || box.Text!="" || !target.Released || picker.Selection!=null || box.IsReadOnly || !box.IsUndoEnabled)
                    throw new Exception("Restored a released selection");
            }finally{page.Close();}
        }
    }
    Task Check_PointSelection(){
        PointSelection.CheckPoint();PointPicker.CheckRelease(this);
        return Task.FromResult(0);
    }
}
