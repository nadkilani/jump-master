using System;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Shapes;

partial class Desktop {
    sealed partial class Workspace {
        void OpenVisitChart(){
            ShowWeek(Sheet("Visit chart"),VisitWeek.Sample(),true);
        }
        void ShowWeek(Window page,VisitWeek week,bool practice){
            var preview=new VisitPreview(week,practice);
            preview.AddRequests(page);
            if(!standalone)preview.AddConversation(page,host.Converse);
            if(practice)preview.Children.Add(Ui.Secondary("Paste visits","Open a separate chart from pasted rows",()=>PasteVisits(page)));
            preview.AddPresentation(delegate{
                var window=Sheet("Visit presentation");
                window.Owner=page;
                return window;
            });
            page.Content=ScrollArea(preview);
            page.KeyDown+=(s,e)=>{
                if(e.Key!=Key.Escape)return;
                e.Handled=true;
                if(!e.IsRepeat && !preview.CancelPreview())page.Close();
            };
            page.ShowDialog();
        }
    }

    Task Check_VisitPreview(){
        VisitPreview.Check();
        VisitPreview.CheckLesson();
        // Synthetic data only. The Windows build uploads these renders.
        var page=new Window{Width=Theme.PageWidth+Theme.CardWidth,Height=Theme.PageWidth+Theme.S8,
            ShowInTaskbar=false,ShowActivated=false};
        try{
            var preview=new VisitPreview(VisitWeek.Sample());
            preview.AddRequests(page);
            page.Content=new ScrollViewer{Content=preview,VerticalScrollBarVisibility=ScrollBarVisibility.Auto};
            page.Show();page.UpdateLayout();
            // The lesson's tick box, the day and the request field each sit 12 below what is above them.
            var choose=(FrameworkElement)TextIn(page,t=>t=="Choose a day").Parent;
            var guide=FindAll<CheckBox>(page).First(c=>(c.Content as string)=="Show me how to do that");
            ExpectRowGap(guide,choose,"Choose a day");
            ExpectRowGap(choose,(FrameworkElement)TextIn(page,t=>t=="Type or speak one request").Parent,"Type or speak one request");
            preview.ExerciseRequests(delegate(string name){Snapshot(name,page);});
            var table=new CountTable("Region\torders\treturns\nNorth\t460\t65\nWest\t650\t80\nSouth\t540\t23");
            var custom=QuestionChart(page,table,"Selected rows","what if west had no returns?",-1);
            custom.CheckQuestion();
            Snapshot("question-correction",page);
            custom.CheckPair();
            Snapshot("question-comparison",page);
            custom.CheckShortCaption();
            Snapshot("question-short-caption",page);
            page.Content=new ArrivalView();
            Snapshot("arrival-rehearsal",page);
            // The plan, each slider, the tick box and the request sit 12 below what is above them.
            ExpectRowGap(TextIn(page,t=>t.Contains(" at the main entrance. ")),TextIn(page,t=>t=="Main entrance"),"Main entrance");
            Func<string,Slider> dial=name=>FindAll<Slider>(page).First(s=>AutomationProperties.GetName(s).StartsWith(name));
            ExpectRowGap(dial("Second bus delay"),TextIn(page,t=>t.StartsWith("People per bus")),"People per bus");
            ExpectRowGap(dial("People per bus"),TextIn(page,t=>t.StartsWith("Admissions per minute")),"Admissions per minute");
            ExpectRowGap(dial("Admissions per minute"),FindAll<CheckBox>(page).First(),"Use the side entrance");
            ExpectRowGap(ButtonIn(page,"Clear walkway"),TextIn(page,t=>t=="Change the rehearsal"),"Change the rehearsal");
            ExpectBeside(FindAll<TextBox>(page).First(t=>t.IsVisible),ButtonIn(page,"Try"),"Try");
        }finally{page.Close();}
        return Task.FromResult(0);
    }
}

sealed partial class VisitPreview : StackPanel {
    enum Stage { Source, Compare, Draft, Added }
    Stage stage;
    bool following;
    int? baseline;
    bool brief;
    bool CanShorten {get{return stage==Stage.Draft && (baseline.HasValue || Selected>0);}}
    readonly VisitWeek week;
    readonly CountTable data;
    readonly Canvas plot=new Canvas{Height=Theme.FeedMinHeight,Margin=Theme.Below};
    readonly ComboBox day=Ui.Choice("Row to explore",null);
    readonly Slider share=new Slider{Minimum=0,Maximum=100,TickFrequency=5,IsSnapToTickEnabled=true,SmallChange=5,LargeChange=10};
    readonly TextBlock report=Ui.Text("",Theme.Say,Token.Ink);
    readonly TextBlock caption=Ui.Note("");
    readonly FrameworkElement control;
    readonly Button compare,explain,accept,length,cancel,undo;
    int Selected {get{return day.SelectedIndex;}}

    readonly TextBlock exportStatus=Ui.Note("");
    readonly StackPanel export=new StackPanel();
    public VisitPreview(VisitWeek source,bool practice=true):this(new CountTable(source),null,5,source,practice){}
    public VisitPreview(CountTable table,string description,int initial,VisitWeek source=null,bool practice=false){
        data=table;week=source;
        Margin=Theme.WindowPad;
        Children.Add(Ui.Text(week==null?data.Whole:"Gallery visits",Theme.SayLarge,Token.Ink));
        Children.Add(Ui.Note(week==null?description:practice?"Practice data. Closing this chart clears the caption. Nothing is saved.":"Pasted values. Closing this chart clears the caption. Saved reports stay on disk."));
        Children.Add(plot);
        AddLesson();
        for(int i=0;i<data.Count;i++)day.Items.Add(data.Summary(i));
        day.SelectedIndex=initial;
        var choose=Ui.Field(week==null?"Choose a row":"Choose a day",day);choose.Margin=Theme.RowGap;
        Children.Add(choose);
        AutomationProperties.SetName(share,"Percentage to keep · "+data.Part);
        control=Ui.Field(data.Part+" to keep (%)",share);
        Children.Add(control);
        report.TextWrapping=TextWrapping.Wrap;
        report.Margin=Theme.Above;
        Children.Add(report);
        Children.Add(caption);
        var buttons=new WrapPanel{Margin=Theme.Above};
        compare=Ui.Secondary(week==null?"Try a smaller share":"Try fewer school visits","Adjust the included count",()=>Change(Stage.Compare));
        explain=Ui.Secondary("Explain original","Discard the preview and explain the original values",()=>Change(Stage.Draft));
        accept=Ui.Primary("Add caption","Add the proposed caption to this chart",()=>Change(Stage.Added));
        length=Ui.Secondary("Shorten","Shorten",delegate{SetBrief(!brief);});
        cancel=Ui.Secondary("Discard preview","Discard preview",delegate{CancelPreview();});
        undo=Ui.Secondary("Undo caption","Remove this caption",()=>Change(Stage.Source));
        foreach(var b in new[]{compare,explain,accept,length,cancel,undo}){
            b.Margin=Theme.After;buttons.Children.Add(b);
        }
        Children.Add(buttons);
        if(week!=null && !practice){
            export.Children.Add(Ui.Note("Save the original totals and this caption in a new unencrypted HTML file. The caption includes school counts."));
            export.Children.Add(Ui.Secondary("Save report","Save a new report with the caption",ExportReport));
            export.Children.Add(exportStatus);
            Children.Add(export);
        }
        var rows=new StackPanel();
        for(int i=0;i<data.Count;i++)rows.Children.Add(Ui.Note(data.Summary(i)));
        Children.Add(new Expander{Header="Inspect source rows",Content=rows,Margin=Theme.Above});
        plot.SizeChanged+=delegate{Draw();};
        plot.Background=Brushes.Transparent;
        plot.MouseLeftButtonUp+=(s,e)=>{
            if(!day.IsEnabled || plot.ActualWidth<=0)return;
            int index=(int)(e.GetPosition(plot).X*data.Count/plot.ActualWidth);
            if(index>=0 && index<data.Count)day.SelectedIndex=index;
        };
        day.SelectionChanged+=delegate{if(Selected>=0)Change(following?stage:Stage.Source);};
        share.ValueChanged+=delegate{Refresh();};
        Refresh();
    }

    void SetBrief(bool value){
        if(!CanShorten)return;
        EndListening();
        revision++;
        brief=value;
        Refresh();
    }
    void Change(Stage next,int? reference=null){
        if(stage==Stage.Compare && next==Stage.Draft)Record(ChartTrial.Event.Correct);
        revision++;
        EndListening();
        exportStatus.Text="";
        if(!following && next!=Stage.Added){
            baseline=reference;
            brief=false;
        }
        if(showAll!=null)showAll.IsChecked=false;
        stage=next;
        if(stage==Stage.Compare && !following)share.Value=0;
        Refresh();
        Record(next==Stage.Compare?ChartTrial.Event.Compare:next==Stage.Draft?ChartTrial.Event.Propose:
            next==Stage.Added?ChartTrial.Event.Accept:ChartTrial.Event.Return);
        if(next==Stage.Compare)share.Focus();
        if(next==Stage.Draft)cancel.Focus();
        if(next==Stage.Added)undo.Focus();
        if(next==Stage.Source)day.Focus();
    }
    public bool CancelPreview(){
        if(stage!=Stage.Compare && stage!=Stage.Draft)return false;
        Change(Stage.Source);
        return true;
    }
    public Action<int,int?> MarkChanged;
    public readonly TextBlock MarkStatus=Ui.Note("");
    public void UpdateMark(){
        if(MarkChanged!=null)MarkChanged(Selected,stage==Stage.Compare?(int?)data.Scenario(Selected,(int)share.Value):null);
    }
    void Refresh(){
        int i=Selected;
        day.IsEnabled=stage!=Stage.Added;
        requests.Visibility=stage==Stage.Added?Visibility.Collapsed:Visibility.Visible;
        compare.Visibility=stage==Stage.Source?Visibility.Visible:Visibility.Collapsed;
        compare.IsEnabled=i>=0 && data.PartOf(i)>0;
        explain.IsEnabled=i>=0;
        explain.Visibility=stage==Stage.Source || stage==Stage.Compare?Visibility.Visible:Visibility.Collapsed;
        control.Visibility=stage==Stage.Compare?Visibility.Visible:Visibility.Collapsed;
        accept.Visibility=stage==Stage.Draft?Visibility.Visible:Visibility.Collapsed;
        length.Visibility=CanShorten?Visibility.Visible:Visibility.Collapsed;
        length.Content=brief?"Show details":"Shorten";
        AutomationProperties.SetName(length,(string)length.Content);
        cancel.Visibility=stage==Stage.Compare || stage==Stage.Draft?Visibility.Visible:Visibility.Collapsed;
        export.Visibility=stage==Stage.Added?Visibility.Visible:Visibility.Collapsed;
        if(present!=null)present.Visibility=export.Visibility;
        undo.Visibility=stage==Stage.Added?Visibility.Visible:Visibility.Collapsed;
        GuideStep();
        if(i<0){report.Text=CountTable.Pick;Draw();return;}
        report.Text=stage==Stage.Compare && data.PartOf(i)==0 ?
            String.Format("Preview at {0}%. No change to {1:N0} {2}. {3} is already zero.",share.Value,data.Total(i),data.Whole,data.Part):
            stage==Stage.Compare ?
            String.Format("Preview at {0}%. Dashed line shows {1:N0} {3}. Original stays at {2:N0}.",share.Value,data.Scenario(i,(int)share.Value),data.Total(i),data.Whole):
            stage==Stage.Draft?"Proposed caption":stage==Stage.Added?"Caption on this chart":"The ring marks the selected row.";
        caption.Text=stage==Stage.Added || stage==Stage.Draft?data.Caption(i,baseline,brief):"";
        Draw();UpdateMark();
    }
    void Draw(){
        DrawPlot(plot,Enumerable.Range(0,data.Count).Select(data.Total).ToArray(),Selected,
            stage==Stage.Compare?(int?)data.Scenario(Selected,(int)share.Value):null,data.Name);
    }
    static void DrawPlot(Canvas plot,int[] totals,int selected,int? alternative,Func<int,string> name=null){
        plot.Children.Clear();
        double width=plot.ActualWidth;
        if(width<=0)return;
        double step=width/totals.Length,height=plot.Height-Theme.ControlHeight;
        double max=Math.Max(1,totals.Max());
        var line=new Polyline{StrokeThickness=Theme.MarkStroke};
        Ui.Paint(line,Shape.StrokeProperty,Token.Ink);
        plot.Children.Add(line);
        for(int i=0;i<totals.Length;i++){
            double x=(i+0.5)*step;
            double y=Theme.S4+height*(1-totals[i]/max);
            line.Points.Add(new Point(x,y));
            double size=i==selected?Theme.CheckSize:Theme.DotSize;
            var dot=new Ellipse{Width=size,Height=size,StrokeThickness=Theme.MarkStroke};
            Ui.Paint(dot,Shape.FillProperty,Token.Ground);Ui.Paint(dot,Shape.StrokeProperty,Token.Ink);
            Canvas.SetLeft(dot,x-size/2);Canvas.SetTop(dot,y-size/2);plot.Children.Add(dot);
            var label=Ui.Text(name==null?VisitWeek.Day(i):name(i),Theme.Small,Token.InkSoft);
            label.Width=step;label.TextAlignment=TextAlignment.Center;
            Canvas.SetLeft(label,i*step);Canvas.SetTop(label,plot.Height-Theme.S4);plot.Children.Add(label);
        }
        if(alternative.HasValue){
            int i=selected;
            var alt=new Polyline{StrokeThickness=Theme.MarkStroke,StrokeDashArray=new DoubleCollection{Theme.S1,Theme.MarkStroke}};
            Ui.Paint(alt,Shape.StrokeProperty,Token.InkSoft);
            if(i>0)alt.Points.Add(line.Points[i-1]);
            alt.Points.Add(new Point(line.Points[i].X,Theme.S4+height*(1-alternative.Value/max)));
            if(i+1<totals.Length)alt.Points.Add(line.Points[i+1]);
            plot.Children.Add(alt);
        }
    }

    public void CheckQuestion(){
        if(Selected!=1 || stage!=Stage.Compare || !report.Text.Contains("570"))throw new Exception("Named point");
        Interpret("keep 25%");
        if(!report.Text.Contains("590"))throw new Exception("Share");
        share.Value=40;
        phrase.Text="what about south?";
        applyRequest.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        if(stage!=Stage.Compare || Selected!=2 || share.Value!=40 || !report.Text.Contains("526"))
            throw new Exception("Follow-up lost the slider");
        Interpret("next row",false);
        if(Selected!=2 || share.Value!=40 || speechStatus.Text=="")throw new Exception("Wrapped past last row");
        Interpret("previous row",false);
        if(Selected!=1 || !report.Text.Contains("602"))throw new Exception("Lost comparison");
        Interpret("wait keep the numbers just explain the spike");
        if(stage!=Stage.Draft || caption.Text!=data.Caption(1))throw new Exception("Correction");
        Interpret("what about south?");
        if(stage!=Stage.Draft || caption.Text!=data.Caption(2))throw new Exception("Stale follow-up");
        Change(Stage.Added);
        Interpret("previous row");
        if(Selected!=2 || stage!=Stage.Added)throw new Exception("Moved accepted caption");
        Change(Stage.Source);
        Interpret("previous row");
        if(stage!=Stage.Source || caption.Text!="")throw new Exception("Restored discarded draft");
        Interpret("explain west");
    }
    public void CheckPair(){
        Interpret("keep half");
        Interpret("compare south with north");
        if(stage!=Stage.Draft || Selected!=2 || caption.Text!=data.Caption(2,0) || control.Visibility==Visibility.Visible)
            throw new Exception("Did not compare the original rows");
        Interpret("previous row",false);
        if(caption.Text!=data.Caption(1,0))throw new Exception("Lost the comparison row");
        Interpret("previous row",false);
        if(Selected!=1 || caption.Text!=data.Caption(1,0) || speechStatus.Text=="")
            throw new Exception("Compared a row with itself");
        Interpret("compare with south");
        Change(Stage.Added);
        if(caption.Text!=data.Caption(1,2))throw new Exception("Changed the approved comparison");
        Change(Stage.Source);
        Interpret("explain south");
        if(caption.Text!=data.Caption(2))throw new Exception("Kept an old comparison");
        Interpret("compare with north");
    }
    public void CheckShortCaption(){
        string original=caption.Text;
        length.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        if(stage!=Stage.Draft || caption.Text!=data.Caption(2,0,true) || caption.Text==original)
            throw new Exception("Could not shorten the proposal");
        Interpret("show details",false);
        if(caption.Text!=original)throw new Exception("Lost the comparison");
        Interpret("make it shorter",false);
        Interpret("previous row",false);
        if(caption.Text!=data.Caption(1,0,true))throw new Exception("Lost short format on follow-up");
        Change(Stage.Added);
        Interpret("show details");
        if(length.Visibility==Visibility.Visible || caption.Text!=data.Caption(1,0,true))
            throw new Exception("Changed an accepted caption");
        Change(Stage.Source);
        Interpret("make it shorter");
        if(stage!=Stage.Source || caption.Text!="")throw new Exception("Created an unexpected caption");
        Interpret("explain north");
        if(length.Visibility==Visibility.Visible || brief)throw new Exception("Shortened a lone row");
        Interpret("compare south with north");
        Interpret("make it shorter");
    }
    public void ExerciseRequests(Action<string> render){
        Interpret("keep half");
        Interpret("previous row",false);
        if(Selected!=4 || !report.Text.Contains("already zero"))throw new Exception("Empty subset");
        Interpret("next row",false);
        if(Selected!=5 || share.Value!=50)throw new Exception("Lost share after empty subset");
        Interpret("previous row",false);
        Interpret("keep 25%");
        if(share.Value!=25 || !report.Text.Contains("already zero"))throw new Exception("Ignored percentage on empty subset");
        Interpret("next row",false);
        if(share.Value!=25 || !report.Text.Contains(1890.ToString("N0")))throw new Exception("Carried the wrong percentage");
        Interpret("keep half");
        render("visit-scenario");
        Interpret("Keep the groups. Just explain the spike.",false);
        if(control.Visibility==Visibility.Visible || caption.Text!=data.Caption(5))throw new Exception("Lost the pointed row");
        Interpret("compare it with "+data.Name(3),false);
        if(Selected!=5 || caption.Text!=data.Caption(5,3))throw new Exception("Lost the spoken comparison");
        Interpret("what would that look like at half",false);
        if(stage!=Stage.Compare || share.Value!=50)throw new Exception("Missing follow-up");
        Interpret("wait, keep them, just explain the spike");
        if(stage!=Stage.Draft || listening!=null)throw new Exception("Correction changed microphone state");
        render("visit-correction");
        Interpret("save report");
        if(stage!=Stage.Draft || requests.Visibility!=Visibility.Visible)
            throw new Exception("Missing correction controls");
        phrase.Text="discard preview";
        applyRequest.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        if(stage!=Stage.Source || caption.Text!="")throw new Exception("Draft remained after discard");
    }

    public static void Check(){
        var view=new VisitPreview(VisitWeek.Sample());
        view.Interpret("keep half");
        if(!view.report.Text.Contains(2080.ToString("N0")))throw new Exception("Chart preview");
        if(!view.CancelPreview() || view.stage!=Stage.Source)throw new Exception("Cancel preview");
        view.Change(Stage.Compare);view.Interpret("keep them and explain");
        if(view.control.Visibility!=Visibility.Collapsed || view.caption.Text!=view.week.Caption(5))throw new Exception("Draft mismatch");
        view.day.SelectedIndex=3;
        if(view.stage!=Stage.Source || view.caption.Text!="")throw new Exception("Stale caption");
        view.Change(Stage.Draft);view.Change(Stage.Added);
        if(view.day.IsEnabled || view.CancelPreview())throw new Exception("Caption lost");
        view.Change(Stage.Source);
        if(view.caption.Text!="" || view.week.Total(5)!=2460)throw new Exception("Undo caption");
    }
}
