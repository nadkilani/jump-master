using System;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Shapes;

// The plan is disposable. Only the host knows how to commit a reviewed result.
sealed class BudgetView : StackPanel {
    readonly BudgetPlan plan;
    readonly TextBlock total=Ui.Text("",Theme.Heading,Token.Ink);
    readonly TextBlock delta=Ui.Note(""), hint=Ui.Note(""), detail=Ui.Note("");
    readonly TextBox command=Ui.TextField("What would you change?",181);
    readonly ComboBox choice;
    readonly Slider scale=new Slider{Minimum=0,Maximum=200,SmallChange=1,LargeChange=10,TickFrequency=1,IsSnapToTickEnabled=true};
    readonly Button undo,reset,commit,export;
    readonly WrapPanel controls=new WrapPanel{Margin=Theme.Above};
    readonly StackPanel lines=new StackPanel();
    bool syncing;
    bool dragging,startedDrag;

    public BudgetView(BudgetPlan source,string description,string action,Action review,Action save=null){
        plan=source;Margin=Theme.WindowPad;
        Children.Add(Ui.Text("What if",Theme.SayLarge,Token.Ink));
        Children.Add(Ui.Note(description));
        total.TextWrapping=TextWrapping.Wrap;
        Children.Add(total);Children.Add(delta);
        choice=Ui.Choice("Row to adjust",Enumerable.Range(0,plan.Count).Select(plan.Label));
        Children.Add(Ui.Field("Adjust one row",choice));
        Children.Add(detail);
        AutomationProperties.SetName(scale,"Percentage of the original amount");
        Children.Add(scale);
        var entry=new DockPanel();
        var run=Ui.Secondary("Try","Preview this request",Request);
        run.Margin=Theme.Before;DockPanel.SetDock(run,Dock.Right);
        entry.Children.Add(run);entry.Children.Add(command);
        Children.Add(Ui.Field("What would you change?",entry));
        Children.Add(hint);
        undo=Ui.Secondary("Undo","Undo the last change",delegate{plan.Undo();Refresh();});
        reset=Ui.Plain("Reset","Reset all amounts",delegate{plan.Reset();Refresh();});
        commit=Ui.Primary(action,action,review);
        if(save!=null)export=Ui.Secondary("Review export","Review a new Excel workbook",save);
        foreach(var b in new[]{commit,export,undo,reset}){
            if(b==null)continue;
            b.Margin=Theme.After;controls.Children.Add(b);
        }
        Children.Add(controls);
        Children.Add(Ui.Note("Original and proposed amounts. Choose a row to adjust it."));
        Children.Add(lines);
        choice.SelectionChanged+=delegate{
            if(syncing || choice.SelectedIndex<0)return;
            plan.Select(choice.SelectedIndex);Refresh();
        };
        command.KeyDown+=(s,e)=>{if(e.Key==Key.Enter){e.Handled=true;Request();}};
        command.TextChanged+=delegate{if(!syncing)UpdateActions();};
        scale.PreviewMouseLeftButtonDown+=delegate{dragging=true;startedDrag=false;};
        scale.LostMouseCapture+=delegate{dragging=false;};
        scale.PreviewMouseLeftButtonUp+=delegate{dragging=false;};
        scale.ValueChanged+=delegate{
            if(syncing)return;
            decimal next=plan.Scaled((int)scale.Value);
            if(next>BudgetPlan.Maximum){Refresh();hint.Text="That amount exceeds the row limit.";return;}
            if(next!=plan.Amount(plan.Selected)){
                plan.Set(plan.Selected,next,dragging && startedDrag);
                startedDrag=dragging;
            }
            Refresh(false);
        };
        Refresh();
    }
    public void AddConversation(Window page,AskInWords ask){
        controls.Children.Add(Ui.Plain("Ask a local model","Review a question for a local model",delegate{
            string rows=plan.Render();
            int index=plan.Selected;
            string snapshot="Selected row: "+plan.Label(index)+"\nProposal\n"+rows+"\nOriginal amounts\n"+
                String.Join("\n",Enumerable.Range(0,plan.Count).Select(i=>plan.Label(i)+"\t"+BudgetPlan.Number(plan.Before(i))));
            string next=ask(page,command.Text,QuestionWords.Budget+" | total N (adjust selected row)",snapshot,plan.CanPreview);
            if(next!=null && page.IsVisible && index==plan.Selected && rows==plan.Render())Ask(next);
        }));
    }
    public void AddPresentation(Func<Window> create){
        var present=Ui.Secondary("Present totals","Open a separate window to present just the totals",delegate{
            if(!commit.IsEnabled)return;
            var window=create();
            new BudgetPresentation(window,plan.Start,plan.Total);
            window.ShowDialog();
        });
        present.SetBinding(Button.IsEnabledProperty,new System.Windows.Data.Binding("IsEnabled"){Source=commit});
        controls.Children.Add(present);
    }
    void UpdateActions(){
        commit.IsEnabled=plan.Changed && String.IsNullOrWhiteSpace(command.Text);
        if(export!=null)export.IsEnabled=commit.IsEnabled;
    }
    public void Ask(string text){command.Text=text;Request();}
    void Request(){
        string note;
        string issue=plan.TryRequest(command.Text,out note);
        if(issue!=null){hint.Text=issue;command.Focus();return;}
        command.Clear();Refresh();
        if(note!=null)hint.Text=note;
    }
    void Refresh(bool moveSlider=true){
        syncing=true;
        try{
            int i=plan.Selected;decimal value=plan.Amount(i),before=plan.Before(i);
            choice.SelectedIndex=i;
            total.Text=BudgetPlan.Number(plan.Total);
            delta.Text=String.Format("Proposed total · Original {0} · Change {1:+0.00;-0.00;0.00}",
                BudgetPlan.Number(plan.Start),plan.Total-plan.Start);
            scale.IsEnabled=before>0;
            decimal percent=before==0?0:100*value/before;
            if(moveSlider)scale.Value=(double)Math.Min(200,Decimal.Round(percent));
            detail.Text=String.Format("{0} · {1} to {2} · ",plan.Label(i),BudgetPlan.Number(before),BudgetPlan.Number(value))+
                (before==0?"Use a request to set an amount.":percent>200?"Above the slider range.":String.Format("{0:0.##}% of original",percent));
            hint.Text=String.Format("Try “set {0} to 500” or “total 2800” for this row. To adjust the other rows, try “get to 2700 without changing {0}”.",plan.Label(i));
            undo.IsEnabled=plan.CanUndo;reset.IsEnabled=plan.CanUndo;
            UpdateActions();
            DrawRows();
        }finally{syncing=false;}
    }
    sealed class AmountRow {
        readonly TextBlock label=Ui.Text("",Theme.Body,Token.Ink);
        readonly Grid before=Bar(Token.InkSoft),after=Bar(Token.Ink);
        public readonly Button Button;
        static Grid Bar(string token){
            var bar=new Grid{Height=Theme.S1,Margin=Theme.LabelGap};
            bar.ColumnDefinitions.Add(new ColumnDefinition());
            bar.ColumnDefinitions.Add(new ColumnDefinition());
            var fill=new Rectangle();
            Ui.Paint(fill,Shape.FillProperty,token);
            bar.Children.Add(fill);return bar;
        }
        static void Width(Grid bar,decimal fraction){
            bar.ColumnDefinitions[0].Width=new GridLength((double)fraction,GridUnitType.Star);
            bar.ColumnDefinitions[1].Width=new GridLength((double)(1-fraction),GridUnitType.Star);
        }
        public AmountRow(Action select){
            Button=Ui.Plain("","",select);
            Button.HorizontalContentAlignment=HorizontalAlignment.Stretch;
            label.TextWrapping=TextWrapping.Wrap;
            Button.Content=new StackPanel{Children={label,before,after}};
        }
        public void Update(BudgetPlan model,int i,decimal max){
            label.Text=String.Format("{0} · {1} to {2}",model.Label(i),BudgetPlan.Number(model.Before(i)),BudgetPlan.Number(model.Amount(i)));
            label.FontWeight=i==model.Selected?FontWeights.SemiBold:FontWeights.Normal;
            AutomationProperties.SetName(Button,label.Text);
            Width(before,model.Before(i)/max);Width(after,model.Amount(i)/max);
        }
    }
    AmountRow[] rows;
    void DrawRows(){
        if(rows==null){
            rows=new AmountRow[plan.Count];
            for(int i=0;i<plan.Count;i++){
                int index=i;
                rows[i]=new AmountRow(delegate{choice.SelectedIndex=index;choice.Focus();choice.BringIntoView();});
                lines.Children.Add(rows[i].Button);
            }
        }
        decimal max=1;
        for(int i=0;i<plan.Count;i++)max=Math.Max(max,Math.Max(plan.Amount(i),plan.Before(i)));
        for(int i=0;i<plan.Count;i++)rows[i].Update(plan,i,max);
    }
    public static void Check(){
        var plan=new BudgetPlan(BudgetPlan.Sample);
        var view=new BudgetView(plan,"Sample","Review",delegate{},delegate{});
        view.Ask("get to 2700 without changing rent");
        if(!view.commit.IsEnabled || !view.export.IsEnabled || !view.hint.Text.Contains("1800.00") || plan.Total!=2700)
            throw new Exception("Missing allocation preview");
        view.Ask("get to 1000 without changing rent");
        if(plan.Total!=2700 || view.export.IsEnabled || view.commit.IsEnabled)throw new Exception("Invalid allocation");
        view.command.Clear();
        view.undo.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        if(plan.Changed || plan.CanUndo || view.commit.IsEnabled)throw new Exception("Partial allocation undo");
        view.command.Text="cut travel by 10%";view.Request();
        if(plan.Total!=2940 || !view.commit.IsEnabled || !view.export.IsEnabled || view.choice.SelectedIndex!=1)throw new Exception("Budget request");
        view.dragging=true;
        view.scale.Value=60;view.scale.Value=50;
        view.dragging=false;
        if(plan.Total!=2700)throw new Exception("Budget slider");
        view.undo.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        if(plan.Total!=2940)throw new Exception("Drag must undo as one change");
        view.scale.Value=50;
        view.command.Text="total 1";view.Request();
        if(plan.Total!=2700 || view.commit.IsEnabled || view.export.IsEnabled)throw new Exception("Invalid total");
    }
}

partial class Desktop {
    Task Check_Budget(){
        BudgetView.Check();
        BudgetWorkbook.Check();
        return Task.FromResult(0);
    }
    sealed partial class Workspace {
        void ExploreBudget(){OpenBudget(null);}
        void OpenBudget(string request){
            string before=editor.Text,heading=title.Text;
            bool selection=editor.SelectionLength>0;
            int start=selection?editor.SelectionStart:0;
            int length=selection?editor.SelectionLength:before.Length;
            int end=start+length;
            if((start>0 && before[start-1]!='\n') ||
                (end<before.Length && before[end]!='\r' && before[end]!='\n' && before[end-1]!='\n')){
                Tell("Select whole rows for the preview.");return;
            }
            var note=active;
            BudgetPlan plan;
            try{plan=new BudgetPlan(before.Length==0?BudgetPlan.Sample:before.Substring(start,length));}
            catch(FormatException problem){Tell(problem.Message+" Paste a label and cost per row from a spreadsheet, or try an empty note.");return;}
            var page=Sheet("What if");
            string description=before.Length==0?"Sample budget. Try changing a row, then review before adding it to your empty draft.":
                "Preview only. Percent changes use the original amounts. Your note stays unchanged until you review.";
            var preview=new BudgetView(plan,description,"Review draft",delegate{
                string replacement=plan.Render();
                string after=before.Remove(start,length).Insert(start,replacement);
                if(after.Length>editor.MaxLength){MessageBox.Show(page,"This would exceed the note length limit.");return;}
                if(!Compare("Review budget",heading,before,heading,after,"Apply to draft",page))return;
                if(note!=active || editor.Text!=before || title.Text!=heading){
                    MessageBox.Show(page,"The note changed. Close the preview and select the rows again.");return;
                }
                editor.Select(start,length);
                editor.SelectedText=replacement;
                bool exact=editor.Text==after;
                if(!exact && editor.Text!=before && editor.CanUndo)editor.Undo();
                page.DialogResult=true;
                Tell(exact?"Draft updated. Use Ctrl + Z to undo before saving.":"Could not verify the draft. Check the note before saving.");
            },delegate{host.ReviewBudgetFile(page,plan,"Workspace draft");});
            if(!standalone)preview.AddConversation(page,host.Converse);
            preview.AddPresentation(delegate{return host.PreviewPage(page,"Budget totals",true);});
            if(request!=null)preview.Ask(request);
            page.Content=ScrollArea(preview);
            page.KeyDown+=(s,e)=>{if(e.Key==Key.Escape)page.Close();};
            page.ShowDialog();
            editor.Focus();
        }
    }
}
