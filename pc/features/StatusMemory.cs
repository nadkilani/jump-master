using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.Linq;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;
using Microsoft.Win32;

// Local in-memory status watch for one chosen eligible window.
// Uses scoped UI Automation events under that window or its visible StatusBar,
// supplemented with a bounded initial read. Never logs, sends, clicks or writes files.
partial class Desktop {
    Window statusMemoryWindow;
    StatusWatchSession statusMemorySession;
    static int statusWatchActive;

    sealed class StatusMemoryEntry {
        public readonly DateTime Timestamp;
        public readonly string Text;
        public StatusMemoryEntry(DateTime timestamp,string text){Timestamp=timestamp;Text=text;}
        public string TimeLabel(){return Timestamp.ToString("HH:mm:ss",CultureInfo.InvariantCulture);}
    }

    sealed class StatusMemoryStore {
        public const int MaxEntries=5, MaxLineLength=140, MaxKeywordLength=60, WatchSeconds=120;
        static readonly TimeSpan DedupWindow=TimeSpan.FromSeconds(2);
        readonly object gate=new object();
        readonly List<StatusMemoryEntry> entries=new List<StatusMemoryEntry>();
        string keyword="";

        public static int RemainingSeconds(TimeSpan elapsed){
            return Math.Max(0,WatchSeconds-(int)elapsed.TotalSeconds);
        }
        public static string NormalizeText(string text,int maxLength){
            if(String.IsNullOrWhiteSpace(text))return "";
            var sb=new StringBuilder(Math.Min(text.Length,maxLength));
            bool space=false;
            for(int i=0;i<text.Length;i++){
                char c=text[i];
                if(Char.IsWhiteSpace(c) || c<' ' || c=='\x7f'){if(sb.Length>0)space=true;continue;}
                if(space){if(sb.Length+1>=maxLength)break;sb.Append(' ');space=false;}
                if(sb.Length>=maxLength)break;
                sb.Append(c);
            }
            return sb.ToString().Trim();
        }
        public bool SetKeyword(string raw){
            string clean=NormalizeText(raw,MaxKeywordLength);
            lock(gate){keyword=clean;entries.Clear();}
            return clean.Length>0;
        }
        public bool TryRecord(string rawText,DateTime now,out StatusMemoryEntry[] snapshot){
            snapshot=null;
            string line=NormalizeText(rawText,MaxLineLength);
            if(line.Length==0)return false;
            lock(gate){
                if(keyword.Length==0 || line.IndexOf(keyword,StringComparison.OrdinalIgnoreCase)<0)return false;
                if(entries.Count>0){
                    var last=entries[entries.Count-1];
                    if(String.Equals(last.Text,line,StringComparison.Ordinal) &&
                       (now-last.Timestamp).Duration()<DedupWindow)return false;
                }
                if(entries.Count>=MaxEntries)entries.RemoveAt(0);
                entries.Add(new StatusMemoryEntry(now,line));
                snapshot=entries.ToArray();
                return true;
            }
        }
        public int Count{get{lock(gate){return entries.Count;}}}
        public StatusMemoryEntry[] Snapshot(){lock(gate){return entries.ToArray();}}
        public void Clear(){lock(gate){entries.Clear();keyword="";}}
    }

    sealed class StatusTarget {
        public string Identity, ProcessName;
        public int Pid;
        public IntPtr Handle;

        public static bool TryParseIdentity(string id,out int pid){
            pid=0;
            if(String.IsNullOrEmpty(id))return false;
            int dash=id.IndexOf('-');
            if(dash<=0 || dash==id.Length-1)return false;
            long started;
            return Int32.TryParse(id.Substring(0,dash),NumberStyles.None,CultureInfo.InvariantCulture,out pid) &&
                pid>0 && pid!=SelfPid &&
                Int64.TryParse(id.Substring(dash+1),NumberStyles.None,CultureInfo.InvariantCulture,out started) &&
                started>0;
        }
        public static IntPtr SelectSingleWindowHandle(IList<IntPtr> visibleWindows,IntPtr mainWindowHandle){
            if(visibleWindows==null || visibleWindows.Count!=1 || mainWindowHandle==IntPtr.Zero)return IntPtr.Zero;
            IntPtr sole=visibleWindows[0];
            return sole!=IntPtr.Zero && sole==mainWindowHandle?sole:IntPtr.Zero;
        }
    }

    static class StatusElementRules {
        static readonly int[] BlockedContainers={
            ControlType.Edit.Id, ControlType.Document.Id, ControlType.ComboBox.Id,
            ControlType.Menu.Id, ControlType.MenuBar.Id, ControlType.ToolBar.Id, ControlType.TitleBar.Id,
            ControlType.List.Id, ControlType.Tree.Id, ControlType.Table.Id, ControlType.DataGrid.Id, ControlType.ScrollBar.Id
        };
        static readonly string[] StatusHints={
            "status","statusbar","statusstrip","toast","banner","alert","notification","snackbar","infobar"
        };

        public static bool IsBlockedContainer(int controlTypeId){
            for(int i=0;i<BlockedContainers.Length;i++)if(BlockedContainers[i]==controlTypeId)return true;
            return false;
        }
        public static bool HasStatusHint(string text){
            if(String.IsNullOrWhiteSpace(text))return false;
            for(int i=0;i<StatusHints.Length;i++)
                if(text.IndexOf(StatusHints[i],StringComparison.OrdinalIgnoreCase)>=0)return true;
            return false;
        }
        // Strict allowlist: never read password, offscreen, invisible, editable, document or unrelated controls.
        public static bool IsCarrier(int controlTypeId,bool insideStatusBar,bool isPassword,bool isOffscreen,
            bool hasVisibleBounds,bool isEditable){
            if(isPassword || isOffscreen || !hasVisibleBounds || isEditable)return false;
            if(insideStatusBar){
                return controlTypeId==ControlType.StatusBar.Id || controlTypeId==ControlType.Text.Id ||
                    controlTypeId==ControlType.Custom.Id || controlTypeId==ControlType.Pane.Id ||
                    controlTypeId==ControlType.Group.Id;
            }
            return controlTypeId==ControlType.Text.Id || controlTypeId==ControlType.Custom.Id ||
                controlTypeId==ControlType.Pane.Id;
        }
        public static bool IsEligibleKind(int controlTypeId,bool insideStatusBar,bool isPassword,bool isOffscreen,
            bool hasVisibleBounds,bool isEditable,bool isLiveRegion,bool hasItemStatus,string hintText){
            return IsCarrier(controlTypeId,insideStatusBar,isPassword,isOffscreen,hasVisibleBounds,isEditable) &&
                (insideStatusBar || isLiveRegion || hasItemStatus || HasStatusHint(hintText));
        }
        // A property event is a wakeup only. Its old payload may describe a different
        // control state, before this element passed the current privacy checks.
        public static string CurrentValue(bool allowed,bool readOnly,Func<string> read){
            return allowed && readOnly?read():null;
        }
        public static bool HasVisibleBounds(Rect bounds){
            return !bounds.IsEmpty && bounds.Width>0 && bounds.Height>0;
        }
    }

    sealed class StatusWatchSession {
        const int MaxStatusBarSearchNodes=256, MaxStatusBarSearchDepth=10;
        const int MaxInitialStatusBarNodes=64, MaxInitialWindowNodes=160, MaxInitialDepth=8;
        const int MaxStructureNodes=16, MaxStructureDepth=3, MaxAncestorDepth=32;

        readonly Desktop owner;
        readonly string identity;
        readonly StatusMemoryStore store;
        readonly Action onMatch;
        readonly Action<string> onFatal;
        readonly CancellationTokenSource cancel=new CancellationTokenSource();
        readonly CancellationToken token;
        readonly object subLock=new object();

        readonly Stopwatch clock=Stopwatch.StartNew();
        int active=1, slotHeld, starting=1, structureWalkBusy;
        StatusTarget target;
        AutomationElement windowRoot, subRoot;
        AutomationPropertyChangedEventHandler propHandler;
        StructureChangedEventHandler structHandler;
        AutomationEventHandler liveHandler;

        public StatusWatchSession(Desktop owner,string identity,StatusMemoryStore store,
            Action onMatch,Action<string> onFatal){
            this.owner=owner;this.identity=identity;this.store=store;
            this.onMatch=onMatch;this.onFatal=onFatal;this.token=cancel.Token;
        }
        public int Remaining{get{return StatusMemoryStore.RemainingSeconds(clock.Elapsed);}}
        public bool Active{get{return Volatile.Read(ref active)!=0 && !token.IsCancellationRequested && Remaining>0;}}
        public StatusTarget Target{get{return target;}}

        public Task<string> StartAsync(){
            if(Interlocked.CompareExchange(ref statusWatchActive,1,0)!=0)
                return Task.FromResult("Another status watch is still closing. Try again in a moment.");
            Interlocked.Exchange(ref slotHeld,1);
            return Task.Run(delegate{
                string failure=null;
                try{
                    if(!Active)return null;
                    string problem;
                    var resolved=owner.ResolveStatusTarget(identity,out problem);
                    if(resolved==null){failure=problem;return failure;}
                    if(!Active)return null;

                    var root=AutomationElement.FromHandle(resolved.Handle);
                    if(root==null){failure="Could not read this app. Watching stopped.";return failure;}
                    var rootInfo=root.Current;
                    int expectedHwnd=unchecked((int)resolved.Handle.ToInt64());
                    if(rootInfo.ProcessId!=resolved.Pid || rootInfo.IsPassword || rootInfo.IsOffscreen ||
                       (rootInfo.NativeWindowHandle!=0 && rootInfo.NativeWindowHandle!=expectedHwnd)){
                        failure="Could not match this window. Watching stopped.";
                        return failure;
                    }
                    target=resolved;windowRoot=root;
                    var bars=FindVisibleStatusBars(root,resolved.Pid);
                    bool scopedToBar=bars.Count==1;
                    var scopeRoot=scopedToBar?bars[0]:root;
                    if(!Active)return null;

                    Subscribe(scopeRoot);
                    if(!Active){UnsubscribeAll();return null;}
                    ReadBounded(scopeRoot,scopedToBar?MaxInitialStatusBarNodes:MaxInitialWindowNodes,MaxInitialDepth);
                    return null;
                }catch(Exception){
                    failure="Could not read this app. Watching stopped.";
                    return failure;
                }finally{
                    Interlocked.Exchange(ref starting,0);
                    if(!Active || failure!=null){
                        Interlocked.Exchange(ref active,0);
                        UnsubscribeAll();
                        ReleaseSlot();
                    }
                }
            });
        }

        void Subscribe(AutomationElement scopeRoot){
            AutomationPropertyChangedEventHandler prop=(s,e)=>OnPropertyChanged(s as AutomationElement,e);
            StructureChangedEventHandler structure=(s,e)=>OnStructureChanged(s as AutomationElement,e);
            AutomationEventHandler live=(s,e)=>OnLiveRegionChanged(s as AutomationElement);

            // Register cleanup before each add. A provider may fail partway
            // through setup, and Stop can race a blocked registration.
            lock(subLock){subRoot=scopeRoot;propHandler=prop;}
            Automation.AddAutomationPropertyChangedEventHandler(scopeRoot,TreeScope.Subtree,prop,
                AutomationElement.NameProperty,AutomationElement.ItemStatusProperty,ValuePattern.ValueProperty);
            if(!Active)return;
            lock(subLock){structHandler=structure;}
            Automation.AddStructureChangedEventHandler(scopeRoot,TreeScope.Subtree,structure);
            if(!Active)return;
            lock(subLock){liveHandler=live;}
            try{
                Automation.AddAutomationEventHandler(AutomationElementIdentifiers.LiveRegionChangedEvent,
                    scopeRoot,TreeScope.Subtree,live);
            }catch(Exception){}
        }

        void UnsubscribeAll(){
            AutomationElement root;
            AutomationPropertyChangedEventHandler prop;
            StructureChangedEventHandler structure;
            AutomationEventHandler live;
            lock(subLock){
                root=subRoot;prop=propHandler;structure=structHandler;live=liveHandler;
                subRoot=null;propHandler=null;structHandler=null;liveHandler=null;
            }
            if(root==null)return;
            if(prop!=null)try{Automation.RemoveAutomationPropertyChangedEventHandler(root,prop);}catch(Exception){}
            if(structure!=null)try{Automation.RemoveStructureChangedEventHandler(root,structure);}catch(Exception){}
            if(live!=null)try{Automation.RemoveAutomationEventHandler(AutomationElementIdentifiers.LiveRegionChangedEvent,root,live);}catch(Exception){}
        }

        void ReleaseSlot(){if(Interlocked.Exchange(ref slotHeld,0)!=0)Interlocked.Exchange(ref statusWatchActive,0);}

        public void StopWatchingOnly(){
            if(Interlocked.Exchange(ref active,0)==0)return;
            try{cancel.Cancel();}catch(Exception){}
            // Startup owns cleanup until its last provider call returns.
            if(Volatile.Read(ref starting)==0)
                Task.Run(delegate{try{UnsubscribeAll();}finally{ReleaseSlot();}});
        }

        public void CloseAndClear(){store.Clear();StopWatchingOnly();}

        bool TargetStillPinned(){
            var t=target;
            return Active && t!=null && GuideAlive(t.Identity) &&
                Overlay.IsWindow(t.Handle) && Overlay.Showing(t.Handle) && Overlay.ProcessOf(t.Handle)==t.Pid;
        }

        List<AutomationElement> FindVisibleStatusBars(AutomationElement root,int pid){
            var found=new List<AutomationElement>();
            var queue=new Queue<Tuple<AutomationElement,int>>();
            queue.Enqueue(Tuple.Create(root,0));
            int visited=0;
            while(queue.Count>0 && visited<MaxStatusBarSearchNodes && Active){
                var pair=queue.Dequeue();
                var node=pair.Item1;int depth=pair.Item2;visited++;
                if(depth>0){
                    AutomationElement.AutomationElementInformation info;
                    try{info=node.Current;}catch(Exception){continue;}
                    if(info.ProcessId!=pid || info.IsPassword || info.IsOffscreen)continue;
                    int typeId=info.ControlType.Id;
                    if(StatusElementRules.IsBlockedContainer(typeId))continue;
                    if(typeId==ControlType.StatusBar.Id){
                        if(StatusElementRules.HasVisibleBounds(info.BoundingRectangle)){
                            found.Add(node);
                            if(found.Count>1)return found;
                        }
                        continue;
                    }
                }
                if(depth>=MaxStatusBarSearchDepth)continue;
                AutomationElement child;
                try{child=TreeWalker.ControlViewWalker.GetFirstChild(node);}catch(Exception){continue;}
                while(child!=null && visited+queue.Count<MaxStatusBarSearchNodes && Active){
                    queue.Enqueue(Tuple.Create(child,depth+1));
                    try{child=TreeWalker.ControlViewWalker.GetNextSibling(child);}catch(Exception){break;}
                }
            }
            return found;
        }

        void ReadBounded(AutomationElement startNode,int maxNodes,int maxDepth){
            if(!TargetStillPinned())return;
            var queue=new Queue<Tuple<AutomationElement,int>>();
            queue.Enqueue(Tuple.Create(startNode,0));
            int visited=0;
            while(queue.Count>0 && visited<maxNodes && Active){
                var pair=queue.Dequeue();
                var node=pair.Item1;int depth=pair.Item2;visited++;
                if(!TargetStillPinned())return;
                AutomationElement.AutomationElementInformation info;
                try{info=node.Current;}catch(Exception){continue;}
                if(info.ProcessId!=target.Pid || info.IsPassword || info.IsOffscreen)continue;
                if(depth>0 && StatusElementRules.IsBlockedContainer(info.ControlType.Id))continue;
                InspectElement(node,null);
                if(depth>=maxDepth)continue;
                AutomationElement child;
                try{child=TreeWalker.ControlViewWalker.GetFirstChild(node);}catch(Exception){continue;}
                while(child!=null && visited+queue.Count<maxNodes && Active){
                    queue.Enqueue(Tuple.Create(child,depth+1));
                    try{child=TreeWalker.ControlViewWalker.GetNextSibling(child);}catch(Exception){break;}
                }
            }
        }

        void OnPropertyChanged(AutomationElement element,AutomationPropertyChangedEventArgs e){
            if(!Active || element==null || e==null)return;
            try{
                if(!TargetStillPinned()){NotifyFatal();return;}
                InspectElement(element,e.Property);
            }catch(Exception){}
        }

        void OnLiveRegionChanged(AutomationElement element){
            if(!Active || element==null)return;
            try{
                if(!TargetStillPinned()){NotifyFatal();return;}
                InspectElement(element,null);
            }catch(Exception){}
        }

        void OnStructureChanged(AutomationElement element,StructureChangedEventArgs e){
            if(!Active || element==null || e==null)return;
            if(e.StructureChangeType!=StructureChangeType.ChildAdded &&
               e.StructureChangeType!=StructureChangeType.ChildrenBulkAdded &&
               e.StructureChangeType!=StructureChangeType.ChildrenInvalidated)return;
            if(Interlocked.CompareExchange(ref structureWalkBusy,1,0)!=0)return;
            try{
                if(!TargetStillPinned()){NotifyFatal();return;}
                ReadBounded(element,MaxStructureNodes,MaxStructureDepth);
            }catch(Exception){}
            finally{Interlocked.Exchange(ref structureWalkBusy,0);}
        }

        void NotifyFatal(){
            if(!Active)return;
            StopWatchingOnly();
            onFatal("The watched app is no longer available. Watching stopped.");
        }

        bool IsInsidePinnedWindow(AutomationElement element,out bool insideStatusBar,out string parentHint){
            insideStatusBar=false;parentHint="";
            var root=windowRoot;var t=target;
            if(root==null || t==null)return false;
            var node=element;
            for(int hop=0;hop<MaxAncestorDepth && node!=null && Active;hop++){
                AutomationElement.AutomationElementInformation info;
                try{info=node.Current;}catch(Exception){return false;}
                if(info.ProcessId!=t.Pid || info.IsPassword || info.IsOffscreen)return false;
                if(Automation.Compare(node,root))return true;
                int typeId=info.ControlType.Id;
                if(StatusElementRules.IsBlockedContainer(typeId))return false;
                if(typeId==ControlType.StatusBar.Id && StatusElementRules.HasVisibleBounds(info.BoundingRectangle))
                    insideStatusBar=true;
                if(hop==1 && parentHint.Length==0)
                    parentHint=(info.AutomationId??"")+" "+(info.ClassName??"")+" "+(info.LocalizedControlType??"");
                try{node=TreeWalker.RawViewWalker.GetParent(node);}catch(Exception){return false;}
            }
            return false;
        }

        static bool IsLiveRegion(AutomationElement element){
            try{
                object value=element.GetCurrentPropertyValue(AutomationElementIdentifiers.LiveSettingProperty,true);
                return value!=null && value!=AutomationElement.NotSupported && Convert.ToInt32(value,CultureInfo.InvariantCulture)!=0;
            }catch(Exception){return false;}
        }

        void InspectElement(AutomationElement element,AutomationProperty changedProp){
            if(!Active || target==null)return;
            AutomationElement.AutomationElementInformation info;
            try{info=element.Current;}catch(Exception){return;}
            if(info.ProcessId!=target.Pid || info.IsPassword || info.IsOffscreen)return;
            bool insideStatusBar;string parentHint;
            if(!IsInsidePinnedWindow(element,out insideStatusBar,out parentHint) || !Active)return;
            object pattern;
            if(element.TryGetCurrentPattern(TextPattern.Pattern,out pattern))return;
            var value=element.TryGetCurrentPattern(ValuePattern.Pattern,out pattern)?(ValuePattern)pattern:null;
            if(value!=null && !value.Current.IsReadOnly)return;

            // ItemStatus itself is content. Check the carrier and its bounds
            // before querying it, even if it might be the only status hint.
            if(!StatusElementRules.IsCarrier(info.ControlType.Id,insideStatusBar,info.IsPassword,info.IsOffscreen,
                StatusElementRules.HasVisibleBounds(info.BoundingRectangle),false) || !Active)return;
            string itemStatus=info.ItemStatus??"";
            string hint=(info.AutomationId??"")+" "+(info.ClassName??"")+" "+(info.LocalizedControlType??"")+" "+parentHint;
            if(!StatusElementRules.IsEligibleKind(info.ControlType.Id,insideStatusBar,info.IsPassword,info.IsOffscreen,
                StatusElementRules.HasVisibleBounds(info.BoundingRectangle),false,IsLiveRegion(element),
                !String.IsNullOrWhiteSpace(itemStatus),hint) || !Active)return;

            if(changedProp==null || changedProp==AutomationElement.NameProperty)DeliverCandidate(info.Name);
            if(changedProp==null || changedProp==AutomationElement.ItemStatusProperty)DeliverCandidate(itemStatus);
            if(changedProp==null || changedProp==ValuePattern.ValueProperty)
                DeliverCandidate(StatusElementRules.CurrentValue(Active,value!=null && value.Current.IsReadOnly,
                    ()=>value.Current.Value));
        }

        void DeliverCandidate(string text){
            if(!Active || String.IsNullOrWhiteSpace(text))return;
            StatusMemoryEntry[] snapshot;
            if(store.TryRecord(text,DateTime.Now,out snapshot))onMatch();
        }
    }

    void Init_StatusMemory(){
        ScopeChanged+=CloseStatusMemory;
        SettingsSaved+=CloseStatusMemory;
        TaskStarting+=delegate{CloseStatusMemory();};
        AppClosing+=CloseStatusMemory;
        win.Closing+=delegate{CloseStatusMemory();};
        if(!testing){
            SessionSwitchEventHandler locked=delegate(object s,SessionSwitchEventArgs e){
                if(e.Reason!=SessionSwitchReason.SessionLock)return;
                win.Dispatcher.BeginInvoke(new Action(CloseStatusMemory));
            };
            SystemEvents.SessionSwitch+=locked;
            AppClosing+=delegate{SystemEvents.SessionSwitch-=locked;};
        }
    }

    void CloseStatusMemory(){
        var session=statusMemorySession;statusMemorySession=null;
        if(session!=null)session.CloseAndClear();
        var dialog=statusMemoryWindow;statusMemoryWindow=null;
        if(dialog!=null){try{dialog.Close();}catch(Exception){}}
    }

    StatusTarget ResolveStatusTarget(string id,out string problem){
        problem="Could not read this app. Watching stopped.";
        int pid;
        if(!StatusTarget.TryParseIdentity(id,out pid) || !GuideAlive(id))return null;
        try{
            using(var process=Process.GetProcessById(pid)){
                if(process.HasExited || process.Id+"-"+process.StartTime.ToFileTimeUtc()!=id || IsHidden(process.ProcessName))
                    return null;
                var visible=Overlay.WindowsOf(pid).Select(w=>w.Item1).Distinct().ToList();
                if(visible.Count==0){problem="Could not find a visible window for this app. Watching stopped.";return null;}
                if(visible.Count>1){problem="More than one window is open for this app. Keep one window open and try again.";return null;}
                IntPtr handle=StatusTarget.SelectSingleWindowHandle(visible,process.MainWindowHandle);
                if(handle==IntPtr.Zero || !Overlay.IsWindow(handle) || !Overlay.Showing(handle) || Overlay.ProcessOf(handle)!=pid){
                    problem="Could not match this window. Watching stopped.";
                    return null;
                }
                return new StatusTarget{Identity=id,Pid=pid,ProcessName=process.ProcessName,Handle=handle};
            }
        }catch(Exception){return null;}
    }

    bool IsStatusTargetStillAllowed(string id,StatusTarget pinned){
        if(!CanWatch(id))return false;
        if(pinned==null)return true;
        string problem;
        var current=ResolveStatusTarget(id,out problem);
        return current!=null && current.Identity==pinned.Identity && current.Handle==pinned.Handle;
    }

    void OpenStatusMemory(string id){
        if(statusMemoryWindow!=null || watchWindow!=null || !CanWatch(id))return;
        var dialog=new Window{Owner=Floating?bubble:win,Title="Watch for a status",
            Width=Theme.DialogWidth,WindowStartupLocation=WindowStartupLocation.CenterOwner,
            SizeToContent=SizeToContent.Height,ResizeMode=ResizeMode.NoResize};
        statusMemoryWindow=dialog;
        Ui.Paint(dialog,Window.BackgroundProperty,Token.Ground);
        Ui.Paint(dialog,Window.ForegroundProperty,Token.Ink);
        dialog.SourceInitialized+=delegate{Chrome(dialog);};

        var panel=new StackPanel{Margin=Theme.WindowPad};
        var input=Ui.TextField("Status keyword",StatusMemoryStore.MaxKeywordLength);
        var status=Ui.Note("For up to two minutes, remember up to 5 visible status lines in memory. Nothing is sent or saved.");
        var results=new StackPanel{Margin=Theme.RowGap,Visibility=Visibility.Collapsed};
        var selectedApp=Scope.SelectedItem==null?"":Scope.SelectedItem.ToString();
        panel.Children.Add(Ui.Field("Status keyword",input,Ui.Note(selectedApp)));
        panel.Children.Add(status);
        panel.Children.Add(results);

        var store=new StatusMemoryStore();
        var timer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(500)};
        bool started=false, ended=false;

        Action<StatusMemoryEntry[]> render=delegate(StatusMemoryEntry[] items){
            results.Children.Clear();
            if(items==null || items.Length==0){results.Visibility=Visibility.Collapsed;return;}
            for(int i=0;i<items.Length;i++)results.Children.Add(Ui.Row(items[i].TimeLabel(),items[i].Text));
            results.Visibility=Visibility.Visible;
        };

        Button close=null;
        Action<string> finishWatching=delegate(string message){
            if(ended)return;
            ended=true;
            timer.Stop();
            var activeSession=statusMemorySession;
            if(activeSession!=null)activeSession.StopWatchingOnly();
            status.Text=message;
            if(close!=null){close.Content="Close";AutomationProperties.SetName(close,"Close");}
        };

        Button start=null;
        start=Ui.Primary("Start watch","Watch for status text",async delegate{
            if(started || ended || !CanWatch(id) || !store.SetKeyword(input.Text))return;
            started=true;
            input.IsEnabled=false;
            start.Visibility=Visibility.Collapsed;
            status.Text="Starting local watch.";

            StatusWatchSession session=null;
            int renderPending=0;
            session=new StatusWatchSession(this,id,store,
                delegate{
                    // Queue one refresh, never a copy of every previous result.
                    if(Interlocked.Exchange(ref renderPending,1)!=0)return;
                    win.Dispatcher.BeginInvoke(new Action(delegate{
                        Interlocked.Exchange(ref renderPending,0);
                        if(statusMemoryWindow!=dialog || statusMemorySession!=session || ended)return;
                        if(!IsStatusTargetStillAllowed(id,session.Target)){CloseStatusMemory();return;}
                        if(session.Active)render(store.Snapshot());
                    }));
                },
                delegate(string problem){
                    win.Dispatcher.BeginInvoke(new Action(delegate{
                        if(statusMemoryWindow!=dialog || statusMemorySession!=session || ended)return;
                        if(!IsStatusTargetStillAllowed(id,session.Target)){CloseStatusMemory();return;}
                        finishWatching(problem);
                    }));
                });
            statusMemorySession=session;
            timer.Start();
            string error=await session.StartAsync();
            if(statusMemoryWindow!=dialog || statusMemorySession!=session || ended)return;
            if(!IsStatusTargetStillAllowed(id,session.Target)){CloseStatusMemory();return;}
            if(error!=null){finishWatching(error);return;}
            if(!session.Active)return;
            status.Text="Watching locally. Seconds left: "+session.Remaining;
            render(store.Snapshot());
        });
        start.IsEnabled=false;
        input.TextChanged+=delegate{start.IsEnabled=!started && !String.IsNullOrWhiteSpace(input.Text);};
        close=Ui.Plain("Stop","Stop watching and close",CloseStatusMemory);
        panel.Children.Add(start);
        panel.Children.Add(close);

        timer.Tick+=delegate{
            if(ended || statusMemoryWindow!=dialog)return;
            var session=statusMemorySession;
            if(session==null || !IsStatusTargetStillAllowed(id,session.Target)){CloseStatusMemory();return;}
            int remaining=session.Remaining;
            if(remaining<=0){
                finishWatching(store.Count>0?
                    "Two minutes elapsed. Watching stopped. Recent matches stay here until you close.":
                    "Two minutes elapsed. Watching stopped. No matching status appeared.");
                return;
            }
            status.Text="Watching locally. Seconds left: "+remaining;
        };

        dialog.Content=panel;
        dialog.PreviewKeyDown+=delegate(object s,KeyEventArgs e){
            if(e.Key==Key.Escape){e.Handled=true;CloseStatusMemory();}
            else if(e.Key==Key.Enter && !started && start.IsEnabled){
                e.Handled=true;start.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            }
        };
        dialog.Closed+=delegate{
            ended=true;timer.Stop();
            var session=statusMemorySession;
            if(session!=null)session.CloseAndClear();
            store.Clear();results.Children.Clear();input.Clear();
            if(statusMemoryWindow==dialog)statusMemoryWindow=null;
            statusMemorySession=null;
        };
        dialog.Loaded+=delegate{input.Focus();};
        dialog.ShowDialog();
    }

    Task Check_StatusMemory(){
        if(StatusMemoryStore.RemainingSeconds(TimeSpan.FromSeconds(119.9))!=1 ||
           StatusMemoryStore.RemainingSeconds(TimeSpan.FromSeconds(120))!=0 ||
           StatusMemoryStore.RemainingSeconds(TimeSpan.FromMinutes(3))!=0)
            throw new Exception("A blocked status provider extended the watch.");
        int reads=0;
        Func<string> read=delegate{reads++;return "Current";};
        if(StatusElementRules.CurrentValue(false,true,read)!=null ||
           StatusElementRules.CurrentValue(true,false,read)!=null || reads!=0 ||
           StatusElementRules.CurrentValue(true,true,read)!="Current" || reads!=1)
            throw new Exception("A status value was read outside the allowed scope.");
        var store=new StatusMemoryStore();
        if(store.SetKeyword("   ") || !store.SetKeyword("  Export  "))
            throw new Exception("Status keyword check failed");
        var t0=new DateTime(2026,12,20,14,0,0);
        StatusMemoryEntry[] snap;
        if(store.TryRecord("Saved draft",t0,out snap))
            throw new Exception("Unmatched status was stored");
        if(!store.TryRecord("Export\tfailed,\r\nfile   busy",t0,out snap) || snap.Length!=1 || snap[0].Text!="Export failed, file busy")
            throw new Exception("Matching status was not normalized and stored");
        if(store.TryRecord("Export failed, file busy",t0.AddSeconds(1),out snap))
            throw new Exception("Immediate duplicate status was stored twice");
        if(!store.TryRecord("Export failed, file busy",t0.AddSeconds(3),out snap) || snap.Length!=2)
            throw new Exception("Repeated status after window was not stored");
        for(int i=0;i<5;i++)
            if(!store.TryRecord("Export step "+i+" "+new string('x',200),t0.AddSeconds(10+i*3),out snap))
                throw new Exception("Expected bounded status line to record");
        if(store.Count!=StatusMemoryStore.MaxEntries || snap.Length!=StatusMemoryStore.MaxEntries ||
           snap[snap.Length-1].Text.Length>StatusMemoryStore.MaxLineLength || !snap[0].Text.StartsWith("Export step 0"))
            throw new Exception("Status memory cap or line limit failed");
        store.Clear();
        if(store.Count!=0 || store.TryRecord("Export done",t0.AddSeconds(40),out snap))
            throw new Exception("Status memory did not clear");

        string problem;
        if(ResolveStatusTarget("0-0",out problem)!=null || ResolveStatusTarget("",out problem)!=null)
            throw new Exception("Status target accepted an invalid identity");
        IntPtr h1=new IntPtr(101), h2=new IntPtr(202);
        if(StatusTarget.SelectSingleWindowHandle(new IntPtr[0],h1)!=IntPtr.Zero ||
           StatusTarget.SelectSingleWindowHandle(new[]{h1,h2},h1)!=IntPtr.Zero ||
           StatusTarget.SelectSingleWindowHandle(new[]{h1},h2)!=IntPtr.Zero ||
           StatusTarget.SelectSingleWindowHandle(new[]{h1},IntPtr.Zero)!=IntPtr.Zero ||
           StatusTarget.SelectSingleWindowHandle(new[]{h1},h1)!=h1)
            throw new Exception("Window disambiguation failed closed check");

        if(StatusElementRules.IsEligibleKind(ControlType.Text.Id,true,true,false,true,false,true,true,"status") ||
           StatusElementRules.IsEligibleKind(ControlType.Text.Id,true,false,true,true,false,true,true,"status") ||
           StatusElementRules.IsEligibleKind(ControlType.Text.Id,true,false,false,false,false,true,true,"status") ||
           StatusElementRules.IsEligibleKind(ControlType.Edit.Id,true,false,false,true,false,true,true,"status") ||
           StatusElementRules.IsEligibleKind(ControlType.Document.Id,true,false,false,true,false,true,true,"status") ||
           StatusElementRules.IsEligibleKind(ControlType.Text.Id,true,false,false,true,true,true,true,"status") ||
           StatusElementRules.IsEligibleKind(ControlType.Text.Id,false,false,false,true,false,false,false,"label") ||
           !StatusElementRules.IsEligibleKind(ControlType.Text.Id,true,false,false,true,false,false,false,"") ||
           !StatusElementRules.IsEligibleKind(ControlType.Text.Id,false,false,false,true,false,true,false,"") ||
           !StatusElementRules.IsEligibleKind(ControlType.Text.Id,false,false,false,true,false,false,false,"ExportStatus"))
            throw new Exception("Status element filter check failed");

        int savedVendor=cfg.Vendor;
        try{
            cfg.Vendor=0;
            var emptyMenu=new ContextMenu();
            AddWatchChoice(emptyMenu,"");
            if(emptyMenu.Items.Count!=0)
                throw new Exception("Watch menu choices appeared outside Local commands");
            cfg.Vendor=7;
            var menu=new ContextMenu();
            AddWatchChoice(menu,"");
            var headers=menu.Items.OfType<MenuItem>().Select(m=>m.Header as string).ToArray();
            if(headers.Length!=2 || headers[0]!="Watch for a button" || headers[1]!="Watch for a status" ||
               menu.Items.OfType<MenuItem>().Any(m=>m.IsEnabled))
                throw new Exception("Watch menu choices were not added next to each other");
        }finally{cfg.Vendor=savedVendor;}
        return Task.FromResult(true);
    }
}
