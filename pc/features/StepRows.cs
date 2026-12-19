using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;

// The activity rows say each step in words (StepWords.cs), with the app the task acts in.
partial class Desktop {
    string stepApp="";   // the app of the running task by its product name ("Notepad"), or "" for a screen or the demo

    void Init_StepRows(){
        TaskStarting+=plan=>{stepApp=StepApp(plan.Identity);};
    }
    // The app an identity ("pid-starttime") names, as Windows names it, or "".
    string StepApp(string identity){
        if(String.IsNullOrEmpty(identity))return "";
        try{
            int pid;
            if(!Int32.TryParse(identity.Split('-')[0],out pid))return "";
            using(var p=Process.GetProcessById(pid))return AppName(p.MainWindowHandle);
        }catch(Exception){return "";}
    }
    // The words for a step row on the home screen and in the companion.
    string StepRow(string line){return StepWords.Plain(line,stepApp,!Acting(mode));}

    Task Check_StepRows(){
        var failures=new List<string>();
        StepWordChecks.Run((ok,what)=>{if(!ok)failures.Add(what);});
        string savedApp=stepApp;
        Restore();Back();
        try{
            stepApp="Notepad";
            Dispatch(new Dictionary<string,object>{{"kind","step"},{"text","click 640 360"}});
            var row=Feed.Children.OfType<FrameworkElement>().LastOrDefault();
            var texts=row==null?new List<string>():RowTexts(row).ToList();
            string want=Acting(mode)?"Clicked in Notepad":"Click in Notepad";
            if(!texts.Contains(want) || texts.Any(t=>t.Contains("640")))
                failures.Add("the step row reads \""+String.Join(" | ",texts)+"\", want \""+want+"\"");
        }finally{stepApp=savedApp;Back();}
        if(failures.Count>0)throw new Exception(String.Join("\n",failures));
        return Task.FromResult(true);
    }
}
