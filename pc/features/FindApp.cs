using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;

// Search only names and process IDs. The draft and selected scope stay untouched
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

    static IEnumerable<Tuple<string,string>> MatchingApps(IEnumerable<Tuple<string,string>> apps,string input){
        string q=input.Trim();
        return apps.Where(a=>a.Item1.Split('·')[0].IndexOf(q,StringComparison.OrdinalIgnoreCase)>=0 ||
                a.Item2.Split('-')[0]==q)
            .OrderByDescending(a=>a.Item1.StartsWith(q,StringComparison.OrdinalIgnoreCase))
            .ThenBy(a=>a.Item1,StringComparer.OrdinalIgnoreCase);
    }

    void FindApp(){
        if(!CanFindApp())return;
        var apps=RunningApps();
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
            foreach(var match in MatchingApps(apps,input.Text)){
                string id=match.Item2,label=match.Item1.Replace("   ·   "," · ");
                var button=Ui.Plain(label,"Choose "+label,delegate{pick=id;dialog.DialogResult=true;});
                button.HorizontalContentAlignment=HorizontalAlignment.Left;
                button.Content=Ui.Text(label,Theme.Small,Token.Ink);
                rows.Children.Add(button);
            }
            if(rows.Children.Count==0)rows.Children.Add(Ui.Note("No matching app is open."));
        };
        input.TextChanged+=delegate{redraw();};
        input.PreviewKeyDown+=(s,e)=>{
            if(e.Key==Key.Down){e.Handled=true;rows.MoveFocus(new TraversalRequest(FocusNavigationDirection.First));}
            if(e.Key!=Key.Enter)return;
            e.Handled=true;
            var choices=MatchingApps(apps,input.Text).Take(2).ToArray();
            if(!e.IsRepeat && choices.Length==1 && input.Text.Trim()!=""){
                pick=choices[0].Item2;dialog.DialogResult=true;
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
