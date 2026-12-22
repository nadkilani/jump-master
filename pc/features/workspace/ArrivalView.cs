using System;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Shapes;

partial class Desktop {
    sealed partial class Workspace {
        void RehearseArrivals(){
            var view=Sheet("Rehearse arrivals");
            view.Content=ScrollArea(new ArrivalView());
            view.KeyDown+=(s,e)=>{if(e.Key==Key.Escape)view.Close();};
            view.ShowDialog();
        }
    }
    Task Check_Arrivals(){
        ArrivalView.Check();
        return Task.FromResult(0);
    }
}

sealed class ArrivalView : StackPanel {
    readonly TextBlock result=Ui.Text("",Theme.SayLarge,Token.Ink);
    readonly TextBlock detail=Ui.Note("");
    readonly TextBlock arithmetic=Ui.Note("");
    readonly CheckBox extra=Ui.Toggle("Use the side entrance for the second bus");
    readonly Slider delay,riders,rate;
    readonly UniformGrid main=new UniformGrid{Columns=8},side=new UniformGrid{Columns=8};
    readonly UniformGrid spill=new UniformGrid{Columns=8};

    readonly TextBox question=Ui.TextField("Rehearsal question",180);
    readonly TextBlock reply=Ui.Note("");
    readonly TextBox draft=Ui.TextArea("Unsent staffing request",800);
    public ArrivalView(){
        Margin=Theme.WindowPad;
        Children.Add(Ui.Text("Two buses at ten",Theme.SayLarge,Token.Ink));
        Children.Add(Ui.Note("Fictional rehearsal. Each dot is one person waiting when the second bus arrives. No doors or schedules are connected."));
        result.TextWrapping=TextWrapping.Wrap;result.Margin=Theme.Above;
        Children.Add(result);
        Children.Add(detail);
        var plan=new UniformGrid{Columns=3,Rows=1,Margin=Theme.RowGap};
        plan.Children.Add(Ui.Field("Main entrance",main));
        plan.Children.Add(Ui.Field("Walkway",spill));
        plan.Children.Add(Ui.Field("Side entrance",side));
        Children.Add(plan);
        delay=Dial("Second bus delay in minutes",0,ArrivalModel.Capacity,0);
        riders=Dial("People per bus",1,ArrivalModel.Capacity,32);
        rate=Dial("Admissions per minute at each door",1,10,4);
        extra.Checked+=delegate{Update();};extra.Unchecked+=delegate{Update();};
        extra.Margin=Theme.RowGap;Children.Add(extra);
        Children.Add(arithmetic);
        var commands=new WrapPanel{Margin=Theme.Above};
        commands.Children.Add(Ui.Secondary("Clear walkway","Delay the second bus just enough to clear the walkway",delegate{
            delay.Value+=Current().WaitToFit;
        }));
        commands.Children.Add(Ui.Plain("Reset","Reset both buses and the doors",delegate{
            riders.Value=32;rate.Value=4;delay.Value=0;extra.IsChecked=false;
        }));
        Children.Add(commands);
        var input=new DockPanel();
        var run=Ui.Secondary("Try","Update the rehearsal",Ask);run.Margin=Theme.Before;
        DockPanel.SetDock(run,Dock.Right);input.Children.Add(run);input.Children.Add(question);
        var change=Ui.Field("Change the rehearsal",input);change.Margin=Theme.RowGap;
        Children.Add(change);
        question.KeyDown+=(s,e)=>{
            if(e.Key==Key.Enter){e.Handled=true;if(!e.IsRepeat)Ask();}
        };
        Children.Add(Ui.Note("Try “move the second bus six minutes later” or “try both doors”."));
        Children.Add(reply);
        draft.IsReadOnly=true;draft.Margin=Theme.RowGap;
        Children.Add(draft);
        Children.Add(Ui.Note("Assumes instant unloading and room for 40 people at each door. This exercise cannot establish safe crowd limits."));
        Update();
    }
    Slider Dial(string name,int min,int max,int value){
        var input=new Slider{Minimum=min,Maximum=max,Value=value,TickFrequency=1,IsSnapToTickEnabled=true,SmallChange=1};
        AutomationProperties.SetName(input,name);
        var label=Ui.FieldLabel(name+" · "+value);
        input.ValueChanged+=delegate{label.Text=name+" · "+input.Value;Update();};
        Children.Add(new StackPanel{Margin=Theme.RowGap,Children={label,input}});
        return input;
    }
    ArrivalModel Current(){
        return new ArrivalModel((int)riders.Value,(int)delay.Value,(int)rate.Value,extra.IsChecked==true);
    }
    static void Dots(UniformGrid grid,int count){
        grid.Children.Clear();
        for(int i=0;i<ArrivalModel.Capacity;i++){
            var dot=new Ellipse{Width=Theme.DotSize,Height=Theme.DotSize,Margin=Theme.LabelGap};
            if(i<count)Ui.Paint(dot,Shape.FillProperty,Token.Ink);
            else{Ui.Paint(dot,Shape.StrokeProperty,Token.Line);dot.StrokeThickness=Theme.MarkEdge;}
            grid.Children.Add(dot);
        }
    }
    void Ask(){
        switch(ArrivalModel.Follow(question.Text)){
            case ArrivalModel.Action.Split:
                // The original arrivals were simultaneous. Restore that
                // timing even when the person has tried a different delay.
                delay.Value=0;extra.IsChecked=true;break;
            case ArrivalModel.Action.Stagger:
                delay.Value=6;extra.IsChecked=false;break;
            case ArrivalModel.Action.Together:
                delay.Value=0;extra.IsChecked=false;break;
            case ArrivalModel.Action.Staffing:
                if(extra.IsChecked!=true){reply.Text="Try both doors first.";return;}
                Staffing();question.Clear();return;
            default:reply.Text="Try both doors or both buses at ten.";return;
        }
        question.Clear();Update();
    }
    void Staffing(){
        reply.Text="No staff list is connected. Unsent draft for this rehearsal only.";
        draft.Text=String.Format("Could someone staff the side entrance at 10:{0:00} for the second group of {1} people? Please confirm availability before any change.",delay.Value,riders.Value);
        draft.Visibility=Visibility.Visible;draft.Focus();draft.SelectAll();
    }
    void Update(){
        draft.Visibility=Visibility.Collapsed;draft.Clear();
        reply.Text=extra.IsChecked==true?"Try “draft a staffing request” to see an unsent note.":"";
        var now=Current();
        int inside=Math.Min(ArrivalModel.Capacity,now.Main);
        Dots(main,inside);Dots(spill,now.Overflow);Dots(side,now.Side);
        result.Text=String.Format("10:{0:00} · {1} in the walkway",delay.Value,now.Overflow);
        detail.Text=String.Format("{0} at the main entrance. {1} at the side. ",inside,now.Side)+
            (now.Side>0?"Who will staff the second door?":
             now.Overflow>0?String.Format("Delay the second bus another {0} min to clear the walkway.",now.WaitToFit):"The line fits at one door.");
        arithmetic.Text=String.Format("{0} people arrive on two buses. {1} admitted before the second bus arrives. {2} still waiting.",
            2*riders.Value,now.Admitted,now.Main+now.Side);
    }
    public static void Check(){
        var view=new ArrivalView();
        if(view.Current().Overflow!=24)throw new Exception("Initial queue");
        view.delay.Value=6;
        if(view.Current().Overflow!=0 || view.Current().Main!=40)throw new Exception("Staggered arrivals");
        view.extra.IsChecked=true;
        if(view.Current().Side!=32 || view.Current().Main!=8)throw new Exception("Second entrance");
        view.question.Text="Keep the arrivals. Open the side entrance instead.";view.Ask();
        if(view.delay.Value!=0 || view.Current().Side!=32 || view.Current().Main!=32)throw new Exception("Lost arrivals");
        view.question.Text="Who will be at that door?";view.Ask();
        if(!view.draft.Text.Contains("10:00") || !view.draft.Text.Contains("32"))throw new Exception("Missing staffing draft");
        view.riders.Value=28;
        if(view.draft.Text!="" || view.draft.Visibility==Visibility.Visible)throw new Exception("Stale staffing draft");
    }
}
