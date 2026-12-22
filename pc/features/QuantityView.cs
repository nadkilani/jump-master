using System;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

sealed class QuantityView : StackPanel {
    readonly QuantityTool tool;
    readonly ComboBox left,right,op;
    readonly Slider first=new Slider(),second=new Slider();
    readonly TextBlock before=Ui.Note(""),after=Ui.Note("");
    readonly TextBox a=Ui.TextField("Exact first value",32),b=Ui.TextField("Exact second value",32);
    readonly Button askButton;
    bool setting;

    public QuantityView(QuantityTool numbers,string origin,string text,Window page,AskInWords ask){
        tool=numbers;Margin=Theme.WindowPad;
        System.Windows.Automation.AutomationProperties.SetName(first,"First value");
        System.Windows.Automation.AutomationProperties.SetName(second,"Second value");
        Children.Add(Ui.Text("Explore numbers",Theme.SayLarge,Token.Ink));
        Children.Add(Ui.Note(origin+" · Check the two bracketed numbers and their units. Changes stay here."));
        left=Ui.Choice("First number",tool.Names);
        right=Ui.Choice("Second number",tool.Names);
        op=Ui.Choice("Operation",new[]{"Add","Subtract","Multiply","Divide"});
        Children.Add(Ui.Field("First number",left));
        Children.Add(Ui.Field("Try a different first value",first));
        Children.Add(Ui.Field("Exact first value",a));
        Children.Add(Ui.Field("Operation",op));
        Children.Add(Ui.Field("Second number",right));
        Children.Add(Ui.Field("Try a different second value",second));
        Children.Add(Ui.Field("Exact second value",b));
        Children.Add(before);Children.Add(after);
        Children.Add(Ui.Secondary("Reset values","Use the original numbers",delegate{tool.Reset();Sync();}));
        askButton=Ui.Plain("Ask a local model","Review a different calculation with a local model",delegate{
            string material=QuantityTool.Material(text)+"\nCurrent #"+(tool.Left+1)+" and #"+(tool.Right+1)+"\n"+before.Text+"\n"+after.Text;
            var check=new QuantityTool(text);
            string request=ask(page,"",QuantityTool.Syntax,material,q=>QuantityTool.Accepts(q) && check.Parse(q));
            if(request!=null && tool.Parse(request))Sync();
        });
        Children.Add(askButton);
        a.TextChanged+=delegate{Edit();};
        b.TextChanged+=delegate{Edit();};
        left.SelectionChanged+=delegate{Choose(true);};
        right.SelectionChanged+=delegate{Choose(false);};
        op.SelectionChanged+=delegate{if(!setting && op.SelectedIndex>=0){tool.Op=op.SelectedIndex;Edit();}};
        first.ValueChanged+=delegate{if(!setting){a.Text=QuantityTool.Format(Decimal.Round((decimal)first.Value,4));}};
        second.ValueChanged+=delegate{if(!setting){b.Text=QuantityTool.Format(Decimal.Round((decimal)second.Value,4));}};
        Sync();
    }
    void Choose(bool changeLeft){
        if(setting || left.SelectedIndex<0 || right.SelectedIndex<0)return;
        int l=left.SelectedIndex,r=right.SelectedIndex;
        if(l==r){
            if(changeLeft)r=tool.Left;else l=tool.Right;
        }
        tool.Left=l;tool.Right=r;tool.Reset();Sync();
    }
    static void Scale(Slider control,decimal original,decimal value){
        control.Maximum=Math.Max(control.Maximum,(double)Math.Min(999999999.9999m,Math.Max(1,Math.Max(original*2,value))));
        control.SmallChange=control.Maximum/200;control.LargeChange=control.Maximum/20;
        control.Value=(double)value;
    }
    void Sync(){
        setting=true;
        left.SelectedIndex=tool.Left;right.SelectedIndex=tool.Right;op.SelectedIndex=tool.Op;
        a.Text=QuantityTool.Format(tool.A);b.Text=QuantityTool.Format(tool.B);
        first.Maximum=second.Maximum=1;
        setting=false;Edit();
    }
    void Edit(){
        if(setting)return;
        before.Text="Original · "+tool.Equation(false);
        askButton.IsEnabled=tool.Set(a.Text,b.Text);
        if(!askButton.IsEnabled){
            after.Text="Use up to nine digits and four decimal places with a period.";
            return;
        }
        setting=true;
        Scale(first,tool.Values[tool.Left],tool.A);
        Scale(second,tool.Values[tool.Right],tool.B);
        setting=false;
        after.Text="Preview · "+tool.Equation(true);
    }
    public void Check(){
        first.Value=150;
        if(!before.Text.EndsWith("2160") || !after.Text.EndsWith("2700"))throw new Exception("Preview calculation");
        a.Text="800";
        if(first.Value!=800 || !after.Text.EndsWith("14400"))throw new Exception("Limited to slider");
        b.Text="bad";
        op.SelectedIndex=0;
        if(!before.Text.EndsWith("120 + 18 = 138"))throw new Exception("Stale original operation");
        if(askButton.IsEnabled || after.Text.Contains("14400"))throw new Exception("Stale calculation");
        b.Text="18";
        op.SelectedIndex=3;second.Value=0;
        if(!after.Text.Contains("undefined"))throw new Exception("Zero denominator");
        left.SelectedIndex=1;
        if(right.SelectedIndex!=0 || tool.A!=18 || tool.B!=120)throw new Exception("Changed operands");
    }
}

partial class Desktop {
    Task Check_QuantityView(){
        var tool=new QuantityTool(QuantityTool.Sample);
        tool.Parse("Explore numbers");
        new QuantityView(tool,"Sample",QuantityTool.Sample,null,Converse).Check();
        return Task.FromResult(0);
    }
}
