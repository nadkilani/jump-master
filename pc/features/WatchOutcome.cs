using System;
using System.Globalization;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Automation;

// Paired local outcome helper for ControlWatch: scans one scoped process for two
// distinct visible Text or Button names in one pass per window. Read-only; never
// reads other controls, values, or passwords, and never acts, logs, or stores names.
partial class Desktop {
    static bool WatchOutcomeInputs(string id,string ready,string failed,out int pid,out string readyName,out string failedName){
        pid=0;
        readyName=null;
        failedName=null;
        if(String.IsNullOrWhiteSpace(id) || String.IsNullOrWhiteSpace(ready) || String.IsNullOrWhiteSpace(failed))return false;
        var parts=id.Split('-');
        long started;
        if(parts.Length!=2 ||
            !Int32.TryParse(parts[0],NumberStyles.None,CultureInfo.InvariantCulture,out pid) || pid<=0 ||
            !Int64.TryParse(parts[1],NumberStyles.None,CultureInfo.InvariantCulture,out started) || started<=0)return false;
        readyName=ready.Trim();
        failedName=failed.Trim();
        if(readyName.Length==0 || failedName.Length==0 ||
            String.Equals(readyName,failedName,StringComparison.OrdinalIgnoreCase))return false;
        return true;
    }

    static bool WatchVisibleBounds(Rect bounds){
        return !bounds.IsEmpty &&
            !Double.IsNaN(bounds.X) && !Double.IsNaN(bounds.Y) &&
            !Double.IsNaN(bounds.Width) && !Double.IsNaN(bounds.Height) &&
            !Double.IsInfinity(bounds.X) && !Double.IsInfinity(bounds.Y) &&
            !Double.IsInfinity(bounds.Width) && !Double.IsInfinity(bounds.Height) &&
            bounds.Width>0 && bounds.Height>0;
    }

    static int WatchOutcomeState(int readyCount,int failedCount){
        if(readyCount<0 || failedCount<0)return -1;
        if(readyCount==0 && failedCount==0)return 0;
        if(readyCount==1 && failedCount==0)return 1;
        if(readyCount==0 && failedCount==1)return 2;
        return -1;
    }

    // Returns -1 (unreadable, ambiguous, cancelled, or scope lost),
    // 0 (waiting), 1 (unique visible success), or 2 (unique visible failure).
    static int WatchOutcome(string id,string ready,string failed,CancellationToken stop){
        int pid;
        string readyName,failedName;
        if(stop.IsCancellationRequested || !WatchOutcomeInputs(id,ready,failed,out pid,out readyName,out failedName))return -1;
        if(Interlocked.CompareExchange(ref scanActive,1,0)!=0)return -1;
        try{
            if(stop.IsCancellationRequested || !GuideAlive(id))return -1;
            var windows=Overlay.WindowsOf(pid);
            if(windows==null)return -1;
            var filter=new AndCondition(
                new PropertyCondition(AutomationElement.ProcessIdProperty,pid),
                new PropertyCondition(AutomationElement.IsPasswordProperty,false),
                new PropertyCondition(AutomationElement.IsOffscreenProperty,false),
                new PropertyCondition(AutomationElement.IsEnabledProperty,true),
                new OrCondition(
                    new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Button),
                    new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Text)),
                new OrCondition(
                    new PropertyCondition(AutomationElement.NameProperty,readyName,PropertyConditionFlags.IgnoreCase),
                    new PropertyCondition(AutomationElement.NameProperty,failedName,PropertyConditionFlags.IgnoreCase)));
            int readyCount=0,failedCount=0;
            foreach(var window in windows){
                if(stop.IsCancellationRequested || !GuideAlive(id))return -1;
                if(window==null)return -1;
                IntPtr handle=window.Item1;
                if(handle==IntPtr.Zero || window.Item2==null || window.Item2.W<=0 || window.Item2.H<=0 ||
                    !Overlay.IsWindow(handle) || Overlay.ProcessOf(handle)!=pid || !Overlay.Showing(handle))continue;
                var root=AutomationElement.FromHandle(handle);
                if(root==null)return -1;
                var rootInfo=root.Current;
                if(rootInfo.ProcessId!=pid || rootInfo.IsOffscreen)continue;
                var matches=root.FindAll(TreeScope.Descendants,filter);
                if(matches==null)return -1;
                foreach(AutomationElement item in matches){
                    if(stop.IsCancellationRequested || !GuideAlive(id))return -1;
                    if(item==null)return -1;
                    var info=item.Current;
                    if(info.ProcessId!=pid || info.IsPassword)return -1;
                    if(!ControlType.Button.Equals(info.ControlType) && !ControlType.Text.Equals(info.ControlType))return -1;
                    if(info.IsOffscreen || !info.IsEnabled || !WatchVisibleBounds(info.BoundingRectangle))continue;
                    string name=info.Name;
                    if(String.Equals(name,readyName,StringComparison.OrdinalIgnoreCase))readyCount++;
                    else if(String.Equals(name,failedName,StringComparison.OrdinalIgnoreCase))failedCount++;
                    else return -1;
                    if(readyCount>1 || failedCount>1 || (readyCount>0 && failedCount>0))return -1;
                }
            }
            if(stop.IsCancellationRequested || !GuideAlive(id))return -1;
            return WatchOutcomeState(readyCount,failedCount);
        }catch(Exception){return -1;}
        finally{Interlocked.Exchange(ref scanActive,0);}
    }

    Task Check_WatchOutcome(){
        if(WatchOutcomeState(0,0)!=0 || WatchOutcomeState(1,0)!=1 || WatchOutcomeState(0,1)!=2 ||
           WatchOutcomeState(1,1)!=-1 || WatchOutcomeState(2,0)!=-1 || WatchOutcomeState(0,2)!=-1 ||
           WatchOutcome("0-0","Done","Failed",CancellationToken.None)!=-1 ||
           WatchOutcome("1-1","Done","Failed",CancellationToken.None)!=-1 ||
           WatchOutcome("1-1","Done","done",CancellationToken.None)!=-1 ||
           WatchOutcome("1-1","Done","",CancellationToken.None)!=-1 ||
           WatchOutcome("1-1","Done","Failed",new CancellationToken(true))!=-1)
            throw new Exception("A paired watch accepted a missing app or ambiguous outcome");
        return Task.FromResult(true);
    }
}
