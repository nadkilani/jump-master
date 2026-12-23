using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;

// Search only app names, program names and process IDs. The draft and selected scope stay untouched
// while the dialog is open. A choice always names one exact process instance.
partial class Desktop {
    void Init_FindApp(){win.PreviewKeyDown+=FindAppKey;}

    bool CanFindApp(){
        return !Demo && !Busy && !reviewing && !workspaceOpen && !live && !liveStarting &&
            !recording && speech==null && !speechPending && !replacing &&
            (Floating ? !paused : Home.IsVisible && AppMenu.IsEnabled);
    }

    void FindAppKey(object sender,KeyEventArgs e){
        if(e.Handled || e.IsRepeat || e.Key!=Key.K || Keyboard.Modifiers!=ModifierKeys.Control || !CanFindApp())return;
        e.Handled=true;FindApp();
    }

    // The window title of each listed app, by process number (Displays.cs fills it as the list is read).
    readonly Dictionary<string,string> appWindows=new Dictionary<string,string>();
    // The open apps with the names people know. An app's own name is read from its file, which can be slow or
    // refused, so all are asked at once, away from the window and once for each app. The list waits this long
    // at most, and an app that has not answered by then has its program name until the list opens again.
    const int AppNamesMs=250;
    List<AppEntry> NamedApps(List<Tuple<string,string>> apps){
        var ask=apps.Where(a=>!appTitles.ContainsKey(a.Item2)).ToList();
        if(ask.Count>0)Task.Run(delegate{Parallel.ForEach(ask,a=>AppTitle(a.Item1,a.Item2));}).Wait(AppNamesMs);
        string name,title;
        var named=apps.Select(a=>AppEntry.Of(a.Item1,a.Item2,appTitles.TryGetValue(a.Item2,out name)?name:"",
            appWindows.TryGetValue(a.Item2.Split('-')[0],out title)?title:"")).ToList();
        AppEntry.SetLabels(named);
        return named;
    }
    // What the app menu says for each entry of Scope.
    string[] ScopeLabels(){
        var entries=Scope.Items.Cast<object>().Select(o=>o.ToString()).ToArray();
        var labels=entries.Select(e=>e.Replace("   ·   "," · ")).ToArray();   // a display keeps its own words
        var apps=Enumerable.Range(0,entries.Length).Where(i=>!ScreenAt(i) && entries[i].Contains("   ·   ")).ToList();
        var named=NamedApps(apps.Select(i=>Tuple.Create(entries[i],identities[i])).ToList());
        for(int n=0;n<apps.Count;n++)labels[apps[n]]=named[n].Label;
        return labels;
    }

    async Task Check_FindApp(){
        int before=Scope.Items.Count;
        using(var self=Process.GetCurrentProcess()){
            string tail="   ·   "+self.Id+" · administrator", id=self.Id+"-"+self.StartTime.ToFileTimeUtc();
            try{
                Scope.Items.Add(self.ProcessName+tail);identities.Add(id);
                Scope.Items.Add("winword   ·   1 · never shared");identities.Add("1-1");   // no such app: the name is refused
                Scope.Items.Add("Display 2   ·   2560 × 1440");identities.Add(MonitorMap.Prefix+"2");
                for(int i=0;i<100 && !appTitles.ContainsKey(id);i++){ScopeLabels();await Task.Delay(20);}
                var labels=ScopeLabels();
                string own=self.MainModule.FileVersionInfo.FileDescription.Trim();
                if(own=="" || labels[before]!=own+" · administrator" || labels[before+1]!="winword · never shared")
                    throw new Exception("The app list says \""+labels[before]+"\" and \""+labels[before+1]+"\", not the names people know");
                if(labels[before+2]!="Display 2 · 2560 × 1440")throw new Exception("The app list says \""+labels[before+2]+"\" for a display");
                if(Scope.Items[before].ToString()!=self.ProcessName+tail || AppTitle(before)!=own)
                    throw new Exception("The entry behind the list changed: "+Scope.Items[before]);
            }finally{
                while(Scope.Items.Count>before){Scope.Items.RemoveAt(before);identities.RemoveAt(before);}
            }
        }
    }

    void FindApp(){
        if(!CanFindApp())return;
        var apps=NamedApps(RunningApps());
        var dialog=new Window{Title="Find an app",Owner=Floating?bubble:win,ShowInTaskbar=false,
            WindowStartupLocation=WindowStartupLocation.CenterOwner,Width=Theme.DialogWidth,
            SizeToContent=SizeToContent.Height,ResizeMode=ResizeMode.NoResize};
        Ui.Paint(dialog,Window.BackgroundProperty,Token.Ground);Ui.Paint(dialog,Window.ForegroundProperty,Token.Ink);
        dialog.SetResourceReference(Window.FontFamilyProperty,"FontSans");dialog.FontSize=Theme.SizeBody;
        dialog.SourceInitialized+=delegate{Chrome(dialog);};
        var stack=new StackPanel{Margin=Theme.WindowPad};
        var input=Ui.TextField("App name or process ID",120);
        stack.Children.Add(Ui.Field("App name or process ID",input,Ui.Note("Enter selects a single match. Esc keeps your current app.")));
        var rows=new StackPanel();
        stack.Children.Add(new ScrollViewer{Content=rows,Height=Theme.MenuMax,Margin=Theme.Above,
            VerticalScrollBarVisibility=ScrollBarVisibility.Auto});
        string pick=null;
        Action redraw=delegate{
            rows.Children.Clear();
            foreach(var match in AppEntry.Find(apps,input.Text)){
                string id=match.Id,label=match.Label;
                var button=Ui.Plain(label,"Choose "+label,delegate{pick=id;dialog.DialogResult=true;});
                button.HorizontalContentAlignment=HorizontalAlignment.Left;
                button.Content=Ui.Text(label,Theme.Small,Token.Ink);
                button.ToolTip=match.Item.Replace("   ·   "," · ");
                rows.Children.Add(button);
            }
            if(rows.Children.Count==0)rows.Children.Add(Ui.Note("No matching app is open."));
        };
        input.TextChanged+=delegate{redraw();};
        input.PreviewKeyDown+=(s,e)=>{
            if(e.Key==Key.Down){e.Handled=true;rows.MoveFocus(new TraversalRequest(FocusNavigationDirection.First));}
            if(e.Key!=Key.Enter)return;
            e.Handled=true;
            var choices=AppEntry.Find(apps,input.Text).Take(2).ToArray();
            if(!e.IsRepeat && choices.Length==1 && input.Text.Trim()!=""){
                pick=choices[0].Id;dialog.DialogResult=true;
            }
        };
        dialog.PreviewKeyDown+=(s,e)=>{if(e.Key==Key.Escape){e.Handled=true;dialog.DialogResult=false;}};
        dialog.Content=stack;dialog.Loaded+=delegate{input.Focus();};redraw();
        if(dialog.ShowDialog()!=true || pick==null || !CanFindApp())return;
        // A closed or replaced process must never fall back to the whole desktop.
        listing=true;
        try{ListScopes();}finally{listing=false;}
        int index=identities.IndexOf(pick);
        Scope.SelectedIndex=index;
        if(index<0)Add("Issue","That app closed. Press Ctrl + K to choose another.");
        UpdateFloat();
        if(Floating)draft.Focus();else Prompt.Focus();
    }
}
