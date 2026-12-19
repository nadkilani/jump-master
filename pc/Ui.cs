using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Media;

// The component kit (pc/DESIGN.md section 3, "Components"). Feature files build
// their controls here instead of setting colours, fonts or spacing themselves.
// Colours are resource references to the tokens, so a palette change reaches
// every control. Rules: one filled button in view (Primary, or Stop while live);
// every button has an accessible name; no box inside a box.
static class Ui {
    // Button roles, kept in Button.Tag. The self-test counts the filled ones.
    public const string RolePrimary="primary", RoleLive="live", RoleSecondary="secondary", RolePlain="plain";

    // Colour an element with a token: Paint(text, TextBlock.ForegroundProperty, Token.InkSoft).
    public static void Paint(FrameworkElement e,DependencyProperty property,string token){e.SetResourceReference(property,token);}
    public static void Paint(FrameworkContentElement e,DependencyProperty property,string token){e.SetResourceReference(property,token);}

    public static bool Filled(Button b){var r=b.Tag as string;return r==RolePrimary || r==RoleLive;}

    // Give a button (built here or declared in Main.xaml) its look.
    // primary: ink fill. live: signal fill (Stop while a task runs). secondary: bordered. plain: text only.
    public static Button Role(Button b,string role){
        b.Tag=role;
        if(role==RolePrimary || role==RoleLive){
            Paint(b,Control.BackgroundProperty,role==RoleLive?Token.Signal:Token.Ink);
            Paint(b,Control.ForegroundProperty,role==RoleLive?Token.OnSignal:Token.Ground);
            b.BorderThickness=Theme.NoBorder;b.FontWeight=FontWeights.SemiBold;
        }else{
            if(role==RoleSecondary)Paint(b,Control.BackgroundProperty,Token.Raised);
            else b.Background=Brushes.Transparent;
            Paint(b,Control.ForegroundProperty,Token.Ink);
            Paint(b,Control.BorderBrushProperty,Token.Line);
            b.BorderThickness=role==RoleSecondary?Theme.Hairline:Theme.NoBorder;
            b.FontWeight=role==RoleSecondary?FontWeights.SemiBold:FontWeights.Normal;
        }
        return b;
    }
    static Button Make(object content,string name,Action click,string role){
        var b=new Button{Content=content};
        AutomationProperties.SetName(b,name);
        if(click!=null)b.Click+=delegate{click();};
        return Role(b,role);
    }
    // The one main action in view.
    public static Button Primary(string text,string name,Action click){return Make(text,name,click,RolePrimary);}
    // Any other action: bordered.
    public static Button Secondary(string text,string name,Action click){return Make(text,name,click,RoleSecondary);}
    // A quiet action: text only. The name is its tooltip when it differs from the text.
    public static Button Plain(string text,string name,Action click){
        var b=Make(text,name,click,RolePlain);
        if(name!=text)b.ToolTip=name;
        return b;
    }
    // A Plain button showing one Segoe MDL2 Assets glyph; the name is its tooltip and accessible name.
    public static Button Glyph(string glyph,string name,Action click){
        return AsGlyph(Plain(glyph,name,click),name);
    }
    // A large button (the home screen's Start Live, End, Stop, Mute and Pause): 54 high, 17 semibold, radius 8.
    public static Button Large(Button b){
        b.Height=Theme.LargeHeight;b.FontSize=Theme.SizeLarge;b.Padding=Theme.LargeTextPad;
        b.Resources["RadiusControl"]=Theme.RadiusSurface;   // the shared button template reads this
        return b;
    }
    public static Button AsGlyph(Button b,string name){
        b.FontFamily=Theme.Glyphs;b.FontSize=Theme.SizeGlyph;b.Padding=Theme.GlyphPad;b.MinWidth=Theme.ControlHeight;
        b.ToolTip=name;AutomationProperties.SetName(b,name);
        return b;
    }

    public static TextBox TextField(string name,int maxLength){
        var t=new TextBox{MaxLength=maxLength};
        AutomationProperties.SetName(t,name);
        return t;
    }
    public static TextBox TextArea(string name,int maxLength){
        var t=TextField(name,maxLength);
        t.TextWrapping=TextWrapping.Wrap;t.AcceptsReturn=true;t.Height=Theme.AreaHeight;
        t.VerticalContentAlignment=VerticalAlignment.Top;
        t.VerticalScrollBarVisibility=ScrollBarVisibility.Auto;
        return t;
    }
    public static PasswordBox SecretField(string name,int maxLength){
        var t=new PasswordBox{MaxLength=maxLength};
        AutomationProperties.SetName(t,name);
        return t;
    }
    public static CheckBox Toggle(string text){
        return new CheckBox{Content=text};
    }
    public static ComboBox Choice(string name,IEnumerable<string> items){
        var c=new ComboBox();
        AutomationProperties.SetName(c,name);
        if(items!=null)foreach(var item in items)c.Items.Add(item);
        return c;
    }

    // Text in one of the Theme text styles and a colour token.
    public static TextBlock Text(string text,TextStyle style,string token){
        var t=style.Apply(new TextBlock{Text=text,VerticalAlignment=VerticalAlignment.Center,TextTrimming=TextTrimming.CharacterEllipsis});
        Paint(t,TextBlock.ForegroundProperty,token);
        return t;
    }
    // The label above a field: says what the value is.
    static readonly object fieldCaption=new object();
    public static TextBlock FieldLabel(string text){
        var t=Text(text,Theme.Small,Token.InkSoft);t.Tag=fieldCaption;t.Margin=Theme.LabelGap;
        return t;
    }
    // Called once during Settings construction, before loading the profile. Only
    // visit declared labels and toggles. Never descend into editors or pickers.
    public static IEnumerable<string> SettingsCaptions(UIElement item){
        var label=item as TextBlock;
        if(label!=null && label.Tag==fieldCaption)yield return label.Text;
        var toggle=item as CheckBox;
        if(toggle!=null && toggle.Content is string)yield return (string)toggle.Content;
        var panel=item as Panel;
        if(panel!=null)foreach(UIElement child in panel.Children)
            foreach(var caption in SettingsCaptions(child))yield return caption;
        var border=item as Border;
        if(border!=null)foreach(var caption in SettingsCaptions(border.Child))yield return caption;
    }
    // A label, its control and at most one sentence under it.
    public static StackPanel Field(string label,FrameworkElement control,TextBlock note=null){
        var s=new StackPanel();
        s.Children.Add(FieldLabel(label));s.Children.Add(control);
        if(note!=null)s.Children.Add(note);
        return s;
    }
    // One sentence the person must know to choose. No box.
    public static TextBlock Note(string text){
        var t=Text(text,Theme.Small,Token.InkSoft);
        t.TextWrapping=TextWrapping.Wrap;t.TextTrimming=TextTrimming.None;t.Margin=Theme.NoteGap;
        return t;
    }
    // One line of facts joined by " · " (empty facts are left out). Prefer this to a grid of labelled tiles.
    public static TextBlock FactLine(params string[] facts){
        var t=Text(Facts(facts),Theme.Small,Token.InkSoft);t.TextWrapping=TextWrapping.Wrap;
        return t;
    }
    public static string Facts(params string[] facts){
        return String.Join(" · ",facts.Where(f=>!String.IsNullOrWhiteSpace(f)).Select(f=>f.Trim()));
    }

    // Settings rows (see SettingsRow).
    class RuledRows:StackPanel{}
    public static StackPanel Rows(params UIElement[] body){
        var s=new RuledRows();
        foreach(var e in body)if(e!=null)s.Children.Add(SettingsRow(e));
        return s;
    }
    static Border Ruled(UIElement e){
        var b=new Border{Child=e,BorderThickness=Theme.Rule,Padding=Theme.RowPad};
        Paint(b,Border.BorderBrushProperty,Token.Line);
        return b;
    }
    // A settings row. A row with no border of its own (a check box) gets a rule above it;
    // a row holding a bordered field gets space only, so no rule sits under a border.
    // A row whose control is collapsed (or a panel whose controls all are) collapses too,
    // so a hidden row leaves no gap.
    static Border SettingsRow(UIElement e){
        Border b;
        if(!(e is CheckBox))b=new Border{Child=e,Padding=Theme.FieldRowPad};
        else{
            b=new Border{Child=e,BorderThickness=Theme.RuleAbove,Padding=Theme.RowPad};
            Paint(b,Border.BorderBrushProperty,Token.Line);
        }
        FollowVisibility(b,e);
        return b;
    }
    static void FollowVisibility(Border row,UIElement e){
        var visibility=System.ComponentModel.DependencyPropertyDescriptor.FromProperty(UIElement.VisibilityProperty,typeof(UIElement));
        EventHandler sync=delegate{row.Visibility=Shows(e)?Visibility.Visible:Visibility.Collapsed;};
        visibility.AddValueChanged(e,sync);
        var panel=e as Panel;
        if(panel!=null)foreach(UIElement c in panel.Children)visibility.AddValueChanged(c,sync);
        sync(null,EventArgs.Empty);
    }
    static bool Shows(UIElement e){
        if(e.Visibility!=Visibility.Visible)return false;
        var panel=e as Panel;
        if(panel==null || panel.Children.Count==0)return true;
        foreach(UIElement c in panel.Children)if(c.Visibility==Visibility.Visible)return true;
        return false;
    }
    // Does this settings section end with a check box row? Its 6 px tail then gets
    // SectionTail, so the gap to the next heading is the same as after a field row.
    public static bool EndsWithToggle(Panel section){
        if(section.Children.Count==0)return false;
        var last=section.Children[section.Children.Count-1];
        var rows=last as RuledRows;
        if(rows!=null)last=rows.Children.Count==0?null:rows.Children[rows.Children.Count-1];
        var row=last as Border;
        return row!=null && row.Child is CheckBox;
    }
    // A group of settings: a heading and ruled rows, no box. No title: no heading,
    // and the rows continue the section above.
    public static StackPanel Section(string title,bool first,params UIElement[] body){
        var s=new StackPanel();
        if(!String.IsNullOrEmpty(title)){
            var h=Text(title,Theme.BodyStrong,Token.Ink);h.Margin=first?Theme.SectionFirst:Theme.SectionGap;
            s.Children.Add(h);
        }
        foreach(var e in body){
            if(e==null)continue;
            if(e is RuledRows)s.Children.Add(e);else s.Children.Add(SettingsRow(e));
        }
        return s;
    }
    // A feature's block on the home screen or in the companion: a ruled row, never a box.
    public static FrameworkElement Card(UIElement child){return Ruled(child);}

    // A step in a task: label, text, optional figure (a time or count the worker
    // reported, or "Simulated" for the demo). Planned steps are InkSoft; steps
    // that ran are Ink. What Jump Master says is in the Say style.
    public static FrameworkElement Row(string label,string text,string figure=null,bool planned=false,TextStyle style=null){
        var g=new Grid();
        g.ColumnDefinitions.Add(new ColumnDefinition{Width=new GridLength(Theme.RowLabelWidth)});
        g.ColumnDefinitions.Add(new ColumnDefinition());
        g.ColumnDefinitions.Add(new ColumnDefinition{Width=GridLength.Auto});
        var l=Text(label,Theme.ActivityLabel,Token.InkSoft);l.TextWrapping=TextWrapping.Wrap;l.TextTrimming=TextTrimming.None;l.VerticalAlignment=VerticalAlignment.Top;l.Margin=Theme.RowLabelNudge;
        var body=Text(text,style??Theme.Body,planned?Token.InkSoft:Token.Ink);
        body.LineHeight=style==Theme.Say?Theme.ReplyLine:Theme.ActivityLine;
        body.TextWrapping=TextWrapping.Wrap;body.TextTrimming=TextTrimming.None;body.VerticalAlignment=VerticalAlignment.Top;
        Grid.SetColumn(body,1);g.Children.Add(l);g.Children.Add(body);
        if(!String.IsNullOrEmpty(figure)){
            var f=Text(figure,Theme.Figure,Token.InkSoft);f.VerticalAlignment=VerticalAlignment.Top;f.Margin=Theme.FigureGap;
            Grid.SetColumn(f,2);g.Children.Add(f);
        }
        var row=Ruled(g);row.Tag=stepRow;
        return row;
    }
    static readonly object stepRow=new object();
    // The rows of a panel as plain lines (the main window during Live, DESIGN.md section 6) or
    // as ruled rows again. A plain line has no label column and no rule, so its words start at
    // the panel's left edge; the label it hides becomes the start of its accessible name.
    public static void Plain(Panel rows,bool plain){
        foreach(var child in rows.Children){
            var row=child as Border;
            if(row==null || row.Tag!=stepRow)continue;
            var g=(Grid)row.Child;
            var label=(TextBlock)g.Children[0];var body=(TextBlock)g.Children[1];
            row.BorderThickness=plain?Theme.NoBorder:Theme.Rule;
            row.Padding=plain?Theme.LinePad:Theme.RowPad;
            label.Visibility=plain?Visibility.Collapsed:Visibility.Visible;
            g.ColumnDefinitions[0].Width=plain?GridLength.Auto:new GridLength(Theme.RowLabelWidth);
            if(plain)AutomationProperties.SetName(body,label.Text+": "+body.Text);
            else body.ClearValue(AutomationProperties.NameProperty);
        }
    }
}
