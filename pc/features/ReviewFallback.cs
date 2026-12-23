using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

// Where the review of one sensitive action (issue 1, Session.cs ReviewAction) appears.
// Beside the shared app when the worker sent its screen region and the app is on the
// primary screen and not minimized. Otherwise (no region, minimized, off screen,
// another display) beside Jump Master's own window: the companion when it is open, else
// the main window, else the middle of the primary screen, with one line saying why.
// The window, its single-use token, its 45 s expiry and the recheck before the step
// runs are the same either way. It is always on top, so an app covering the shared
// one never hides it. The destination (recipient, address or path) is its own line
// when the worker could tell it; secret field values never reach the UI.
partial class Desktop {
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr w);
    string taskIdentity="";

    void Init_ReviewFallback(){
        TaskStarting+=p=>{taskIdentity=p.Identity??"";};
    }
    // The review event's destination line ("To · sam@example.com"), or null.
    static string ReviewDestination(Dictionary<string,object> data){
        object v;
        return data!=null && data.TryGetValue("destination",out v)?v as string:null;
    }
    // Whether the task's model said that the screen does not match the request. Never its words.
    static bool ReviewMismatch(Dictionary<string,object> data){
        object v;
        return data!=null && data.TryGetValue("mismatch",out v) && v is bool && (bool)v;
    }
    // The running task in the person's own words, or null: not one an MCP client asked for, one with items carried
    // from another app in it, or one the person changed since.
    string TypedRequest(){
        return mcpTaskId>0 || handoffRunIdentity!=null || taskChanged?null:currentTask;
    }
    // The shared app's main window is minimized or gone. Not known counts as not visible.
    bool TargetHidden(){
        if(String.IsNullOrEmpty(taskIdentity) || taskIdentity.StartsWith(MonitorMap.Prefix,StringComparison.Ordinal))return false;
        try{
            using(var p=Process.GetProcessById(Int32.Parse(taskIdentity.Split('-')[0]))){
                if(p.Id+"-"+p.StartTime.ToFileTimeUtc()!=taskIdentity)return true;
                var h=p.MainWindowHandle;
                return h==IntPtr.Zero || IsIconic(h);
            }
        }catch(Exception){return true;}
    }
    static bool Beside(IList region,out double x,out double y,out double right){
        x=y=right=0;
        if(region==null || region.Count!=4)return false;
        try{
            x=Convert.ToDouble(region[0]);y=Convert.ToDouble(region[1]);
            right=x+Convert.ToDouble(region[2]);
            return Convert.ToDouble(region[2])>0 && Convert.ToDouble(region[3])>0;
        }catch(Exception){return false;}
    }
    // Place the review window once it is loaded. True when it sits beside the app;
    // false when it fell back to Jump Master's own window (then `why` says so).
    bool PlaceReview(Window w,IList region,TextBlock why,string scope){
        var area=SystemParameters.WorkArea;
        double x,y,right;
        if(Beside(region,out x,out y,out right) && !TargetHidden()){
            var transform=PresentationSource.FromVisual(w).CompositionTarget.TransformFromDevice;
            Point left=transform.Transform(new Point(x,y));
            Point end=transform.Transform(new Point(right,0));
            if(left.X>=area.Left && end.X<=area.Right && left.Y>=area.Top && left.Y<area.Bottom){
                why.Visibility=Visibility.Collapsed;
                w.Left=end.X+Theme.S2+w.Width<area.Right?end.X+Theme.S2:Math.Max(area.Left,left.X-w.Width-Theme.S2);
                w.Top=Math.Max(area.Top,Math.Min(left.Y,area.Bottom-w.ActualHeight));
                return true;
            }
        }
        string app=String.IsNullOrEmpty(scope)?"The app":scope.Split(new[]{"   ·   "},StringSplitOptions.None)[0];
        why.Text=app+" is minimized or not on the main screen, so this review is shown here.";
        why.Visibility=Visibility.Visible;
        w.UpdateLayout();
        double left2, top;
        if(Floating){
            left2=bubble.Left+(bubble.ActualWidth-w.Width)/2;top=bubble.Top+bubble.ActualHeight+Theme.S2;
        }else if(win.IsVisible && win.WindowState!=WindowState.Minimized){
            left2=win.Left+(win.ActualWidth-w.Width)/2;top=win.Top+Theme.S8;
        }else{
            left2=area.Left+(area.Width-w.Width)/2;top=area.Top+(area.Height-w.ActualHeight)/2;
        }
        w.Left=Math.Max(area.Left,Math.Min(left2,area.Right-w.Width));
        w.Top=Math.Max(area.Top,Math.Min(top,area.Bottom-w.ActualHeight));
        return false;
    }

    // The fallback keeps the review's rules: one filled button, the safe choice focused,
    // declining closes it, and the destination is its own line.
    async Task Check_ReviewFallback(){
        Restore();Back();
        taskIdentity="";
        ReviewAction("Fixture   ·   1","press #2 (button \"send\")","fallback",null,"To · sam@example.test",DeskRules.Mismatch("take 5 days off"));
        await Task.Yield();
        await System.Windows.Threading.Dispatcher.Yield(System.Windows.Threading.DispatcherPriority.ApplicationIdle);
        if(actionReview==null || !reviewing)throw new Exception("No review without a region");
        var texts=FindAll<TextBlock>(actionReview);
        var first=((StackPanel)actionReview.Content).Children[0] as TextBlock;
        if(first==null || !first.IsVisible || first.Text!=DeskRules.Mismatch("take 5 days off"))throw new Exception("What may not match the request is not the review's first line");
        bool destination=false, why=false;
        foreach(var t in texts){
            if(t.Text=="To · sam@example.test" && t.IsVisible)destination=true;
            if(t.Text.StartsWith("Fixture is minimized") && t.IsVisible)why=true;
        }
        if(!destination)throw new Exception("The destination is not its own line");
        if(!why)throw new Exception("The fallback does not say why it is not beside the app");
        int filled=0;
        foreach(var b in FindAll<Button>(actionReview))if(b.IsVisible && Ui.Filled(b))filled++;
        if(filled!=1)throw new Exception("Fallback review: "+filled+" filled buttons in view, want 1");
        Decide(false);
        if(reviewing || challenge!=null || actionReview!=null)throw new Exception("Fallback review did not close.");
        var data=new Dictionary<string,object>{{"destination",null}};
        if(ReviewDestination(data)!=null || ReviewDestination(null)!=null)throw new Exception("Bad destination");
        data["mismatch"]="Allow once is right";
        if(ReviewMismatch(data) || ReviewMismatch(null))throw new Exception("Words count as a mismatch");
        data["mismatch"]=true;
        if(!ReviewMismatch(data))throw new Exception("A mismatch is not seen");
        string before=currentTask;int client=mcpTaskId;
        try{
            currentTask="take 5 days off";
            if(TypedRequest()!=currentTask)throw new Exception("The person's request is not named");
            mcpTaskId=1;
            if(TypedRequest()!=null)throw new Exception("What an MCP client asked for is named as the person's request");
        }finally{currentTask=before;mcpTaskId=client;}
    }
}
