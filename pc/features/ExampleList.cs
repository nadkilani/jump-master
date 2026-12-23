using System;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;

// What you can ask: the two example requests on the home screen fit the app that is chosen, and "See all" (or the words
// "what can you do") lists the rest. The sentences are in ExampleRules.cs. A click puts one in the task field, where the
// person can change it. Nothing is sent and nothing starts.
partial class Desktop {
    Window exampleWindow;

    void Init_ExampleList(){
        SeeAll.Click+=delegate{OpenExamples();};
        AppClosing+=delegate{if(exampleWindow!=null)exampleWindow.Close();};
    }
    // The home screen's two, for the app that is chosen now.
    string[] ExamplePair(){
        int index=Scope.SelectedIndex;
        string app=index<0 || ScreenAt(index)?null:VideoApp(),title=app==null?"":MailTitle(index);
        return ExampleRules.Two(ExampleRules.Site(app,title,app!=null && MailRules.Fit("what needs an answer",app,title)==MailFit.Yes),mode==3,DateTime.Today);
    }
    // From Run (App.cs): true when the words were taken.
    bool TryExamples(string task){
        if(cfg.Vendor==7 || Demo || live || mcpTaskId>0 || !ExampleRules.Asked(task))return false;
        Prompt.Clear();OpenExamples();
        return true;
    }
    void OpenExamples(){
        if(exampleWindow!=null){exampleWindow.Activate();return;}
        var view=exampleWindow=new Window{Title="What you can ask",Width=Theme.PageWidth,Height=Math.Min(Theme.PageWidth,SystemParameters.WorkArea.Height),
            MinWidth=Theme.PracticeWidth,MinHeight=Theme.DialogWidth,WindowStartupLocation=WindowStartupLocation.CenterScreen,UseLayoutRounding=true};
        DeskStyle(view);
        view.Closed+=delegate{if(exampleWindow==view)exampleWindow=null;};
        var pane=new DockPanel{Margin=Theme.WindowPad};
        var head=new StackPanel();DeskDock(pane,head,Theme.Below);
        head.Children.Add(Ui.Text("What you can ask",Theme.SayLarge,Token.Ink));
        head.Children.Add(DeskGap(Ui.Note("Choose one to put it in the task field. Change the words as you like."),Theme.NoteGap));
        var body=new StackPanel();
        foreach(var group in ExampleRules.All.GroupBy(a=>a.Group)){
            body.Children.Add(DeskGap(Ui.Text(group.Key,Theme.Body,Token.InkSoft),body.Children.Count==0?Theme.NoBorder:Theme.Above));
            foreach(var line in group){
                string words=line.Words;
                var ask=Ui.Plain(Quoted(words),"Put this in the task field",delegate{
                    if(Busy || paused)return;
                    view.Close();Restore();if(!Home.IsVisible)ReturnHome();TryRequest(words);
                });
                ask.HorizontalAlignment=HorizontalAlignment.Left;ask.FontSize=Theme.SizeField;ask.Padding=Theme.TryPad;ask.MinHeight=0;
                body.Children.Add(ask);
                var says=Ui.Note(line.Says);says.Margin=Theme.LabelGap;body.Children.Add(says);   // with its own request, not the next
            }
        }
        pane.Children.Add(new ScrollViewer{Content=body,VerticalScrollBarVisibility=ScrollBarVisibility.Auto});
        view.Content=pane;view.Show();
    }

    // ---- self-test: nothing is asked of a model
    async Task Check_ExampleList(){
        string palette=Theme.Current.Name,identity=cfg.ScopeIdentity;
        int was=mode,vendor=cfg.Vendor,scope=Scope.SelectedIndex,items=Scope.Items.Count,ids=identities.Count;
        try{
            Restore();Back();
            cfg.Vendor=1;Scope.SelectedIndex=0;ShowHome();await Settle();
            string before=(string)TryFirst.Content;
            if(OfflineStart || !SeeAll.IsVisible || ExampleRules.All.All(a=>Quoted(a.Words)!=before))throw new Exception("The home screen offers "+before);
            Scope.Items.Add("WINWORD   \u00b7   4323");identities.Add("4323-1");
            Scope.SelectedIndex=Scope.Items.Count-1;await Settle();
            foreach(var b in new[]{TryFirst,TrySecond})
                if(!ExampleRules.All.Any(a=>a.Sites.Contains(AskSite.Writing) && Quoted(a.Words)==(string)b.Content))throw new Exception("With Word chosen the home screen offers "+b.Content);
            if(GapBelow(TrySecond,Foot)<0)throw new Exception("The examples do not fit above the footer");
            Snapshot(Theme.Look+"-"+Theme.Current.Name+"-home-examples");
            // A button puts in what it says, also when the mode has changed since.
            Scope.SelectedIndex=0;SetMode(1,false);await Settle();
            string shown=(string)TryFirst.Content;
            TryFirst.RaiseEvent(new RoutedEventArgs(ButtonBase.ClickEvent));
            if(Quoted(Prompt.Text)!=shown || shown.Contains("Notepad") || ((string)TrySecond.Content).Contains("Notepad"))throw new Exception("In Guide the home screen shows "+shown+" and puts in "+Prompt.Text);
            Prompt.Clear();
            if(TryExamples("what can you do about my essay") || exampleWindow!=null || !TryExamples("What can you do?") || exampleWindow==null || Busy)throw new Exception("The words for the list are not told from others");
            await Settle();
            var rows=FindAll<Button>(exampleWindow).Where(b=>ExampleRules.All.Any(a=>Quoted(a.Words)==(string)b.Content)).ToList();
            if(rows.Count!=ExampleRules.All.Length)throw new Exception("The list shows "+rows.Count+" of "+ExampleRules.All.Length+" requests");
            foreach(string p in new[]{"dark","light"}){Theme.Use(p);await Settle();Snapshot(Theme.Look+"-"+p+"-examples",exampleWindow);}
            rows[1].RaiseEvent(new RoutedEventArgs(ButtonBase.ClickEvent));await Settle();
            if(exampleWindow!=null || Quoted(Prompt.Text)!=(string)rows[1].Content || Busy || !Home.IsVisible)throw new Exception("A request from the list is not in the task field: "+Prompt.Text);
        }finally{
            if(exampleWindow!=null)exampleWindow.Close();
            Theme.Use(palette);cfg.Vendor=vendor;Scope.SelectedIndex=scope;
            while(Scope.Items.Count>items)Scope.Items.RemoveAt(Scope.Items.Count-1);
            while(identities.Count>ids)identities.RemoveAt(identities.Count-1);
            cfg.ScopeIdentity=identity;SetMode(was,false);Prompt.Clear();Back();
        }
    }
}
