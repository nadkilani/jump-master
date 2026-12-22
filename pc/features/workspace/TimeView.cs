using System;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Shapes;
using Microsoft.Win32;

sealed class TimeView : StackPanel {
    readonly TimeQuestion plan;
    readonly Slider strip=new Slider{Minimum=0,SmallChange=1,LargeChange=4,TickFrequency=1,IsSnapToTickEnabled=true};
    readonly TextBlock day=Ui.Text("",Theme.SayLarge,Token.Ink);
    readonly TextBlock first=Ui.Text("",Theme.SayLarge,Token.Ink);
    readonly TextBlock second=Ui.Text("",Theme.SayLarge,Token.Ink);
    readonly TextBlock overlap=Ui.Note(""),status=Ui.Note("");
    readonly Grid band=new Grid{Height=Theme.S2,Margin=Theme.Above};
    readonly Button earlier,later,best;
    readonly DateTime start;
    bool updating;
    public TimeView(TimeQuestion question){
        plan=question;start=plan.Day;
        Margin=Theme.WindowPad;
        Children.Add(Ui.Text("Find a time",Theme.Heading,Token.Ink));
        Children.Add(Ui.Note("30 minutes · Local times with offsets from UTC. This checks the clock only. No calendar or contacts are read."));
        day.Margin=Theme.Above;Children.Add(day);
        earlier=Ui.Secondary("Previous day","Previous day",delegate{Choose(-1);});
        later=Ui.Secondary("Next day","Next day",delegate{Choose(1);});
        best=Ui.Secondary("First overlap","First start within both workdays",delegate{strip.Value=plan.Preferred();});
        earlier.Margin=later.Margin=Theme.After;
        Children.Add(new WrapPanel{Margin=Theme.Above,Children={earlier,later,best}});
        first.TextWrapping=second.TextWrapping=TextWrapping.Wrap;
        var near=Ui.Field(plan.Left,first);var far=Ui.Field(plan.Right,second);
        near.Margin=far.Margin=Theme.RowGap;
        Children.Add(near);Children.Add(far);
        Children.Add(band);
        AutomationProperties.SetName(strip,"Meeting start in steps of fifteen minutes");
        Children.Add(strip);Children.Add(overlap);
        Children.Add(Ui.Note("The highlighted part of the strip shows starts that fit between 09:00 and 17:00 in both places. Weekends are included."));
        var save=Ui.Primary("Save calendar draft","Save a tentative meeting as a new calendar file",Save);save.Margin=Theme.RowGap;
        Children.Add(save);
        Children.Add(Ui.Note("The unencrypted file contains the meeting time and a generic title. No invitations are sent."));
        Children.Add(status);
        strip.ValueChanged+=delegate{if(!updating)Refresh();};
        Choose(0);
    }
    void Choose(int shift){
        updating=true;
        try{
            plan.Choose(plan.Day.AddDays(shift));
            day.Text=plan.Left+" · "+plan.Day.ToString("D");
            earlier.IsEnabled=plan.Day>start;
            later.IsEnabled=plan.Day<start.AddDays(365);
            strip.Maximum=plan.Count-1;strip.Value=plan.Preferred();
            best.IsEnabled=plan.Shared(plan.Preferred());
            band.Children.Clear();band.ColumnDefinitions.Clear();
            for(int i=0;i<plan.Count;i++){
                band.ColumnDefinitions.Add(new ColumnDefinition());
                var slot=new Rectangle();
                Ui.Paint(slot,Shape.FillProperty,plan.Shared(i)?Token.Ink:Token.Line);
                Grid.SetColumn(slot,i);band.Children.Add(slot);
            }
        }finally{updating=false;}
        Refresh();
    }
    void Refresh(){
        int index=(int)strip.Value;
        first.Text=plan.Range(index,plan.First);
        second.Text=plan.Range(index,plan.Second);
        overlap.Text=plan.Shared(index)?"Within both workdays.":best.IsEnabled?"Outside one or both workdays.":"No full half hour overlaps on this date.";
        AutomationProperties.SetHelpText(strip,plan.Left+" "+first.Text+" · "+plan.Right+" "+second.Text+" · "+overlap.Text);
        status.Text="";
    }
    void Save(){
        int index=(int)strip.Value;
        var instant=plan.Start(index);
        var owner=Window.GetWindow(this);
        var dialog=new SaveFileDialog{Title="Save a new calendar draft",Filter="Calendar draft (*.ics)|*.ics",
            DefaultExt=".ics",FileName="Meeting.ics",AddExtension=true,OverwritePrompt=false};
        if(dialog.ShowDialog(owner)!=true || !owner.IsVisible || (int)strip.Value!=index || plan.Start(index)!=instant)return;
        try{plan.Save(dialog.FileName,index);status.Text="Saved and verified the calendar draft. Nothing was sent.";}
        catch(Exception){status.Text="Could not verify the draft. Check for a partial file and try a new name.";}
    }
}

partial class Desktop {
    void ShowTime(Window owner,string request){
        var plan=new TimeQuestion(request);
        var page=PreviewPage(owner,"Find a time");
        page.Content=new ScrollViewer{Content=new TimeView(plan),VerticalScrollBarVisibility=ScrollBarVisibility.Auto};
        page.ShowDialog();
    }
    void AskTime(string request){
        reviewing=true;
        try{ShowTime(Floating?bubble:win,request);if(Prompt.Text.Trim()==request)Prompt.Clear();}
        catch(FormatException issue){Add("Issue",issue.Message);}
        catch(Exception){Add("Issue","Could not compare these time zones.");}
        finally{reviewing=false;}
    }
    Task Check_TimeView(){
        var window=new Window{Width=Theme.PageWidth,Height=Theme.PageWidth+Theme.S8,ShowInTaskbar=false,ShowActivated=false};
        try{
            var plan=new TimeQuestion("find a time for new york and berlin");
            plan.Choose(new DateTime(2026,3,16));
            window.Content=new TimeView(plan);
            window.Show();window.UpdateLayout();
            // Each label, time and button sits 12 below what is above it.
            var near=(FrameworkElement)TextIn(window,t=>t==plan.Left).Parent;
            var far=(FrameworkElement)TextIn(window,t=>t==plan.Right).Parent;
            ExpectRowGap(ButtonIn(window,"First overlap"),near,plan.Left);
            ExpectRowGap(near,far,plan.Right);
            ExpectRowGap(TextIn(window,t=>t.StartsWith("The highlighted part of the strip")),ButtonIn(window,"Save calendar draft"),"Save calendar draft");
            Snapshot("question-time",window);
        }finally{window.Close();}
        return Task.FromResult(0);
    }
}
