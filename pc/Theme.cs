using System;
using System.Collections.Generic;
using System.Reflection;
using System.Windows;
using System.Windows.Media;

// The only place a colour, font, font size, spacing value, corner radius,
// border thickness or duration is written (pc/tests/test_tokens.py checks it).
// The values come from pc/DESIGN.md section 3. Tokens are named by job.
//
// One palette is in use at a time, for every window: dark or light, from the
// Windows app theme setting. Three looks (DESIGN.md section 9) change token
// values only; FREEFALL_PC_LOOK=A|B|C picks one at startup (A by default).
// That variable is a design-review switch for the Windows workflow, not a setting.
//
// Code and Main.xaml read colours as resources by token name
// ({DynamicResource Ink}, or Ui.Paint in code), so a palette change reaches
// every window at once. See pc/ARCHITECTURE.md, "Looks and words".

// The nine colour tokens. Every palette fills every one.
sealed class Palette {
    public readonly string Name;
    public readonly bool Dark;
    public Palette(string name,bool dark){Name=name;Dark=dark;}

#pragma warning disable 0649 // set by name in Theme.Fill
    public SolidColorBrush Ground,   // window background
        Raised,                      // the task field, menus, the companion
        Line,                        // hairlines and row rules (decoration)
        Edge,                        // the border of a field or menu you type in or pick from
        Ink,                         // text, icons, the filled button
        InkSoft,                     // secondary text, labels, planned steps
        InkFaint,                    // placeholder, disabled
        Signal,                      // live: sharing or acting. Nothing else
        OnSignal;                    // text on a signal fill
#pragma warning restore 0649

    public IEnumerable<KeyValuePair<string,SolidColorBrush>> Tokens(){
        foreach(var f in typeof(Palette).GetFields(BindingFlags.Public|BindingFlags.Instance))
            if(f.FieldType==typeof(SolidColorBrush))
                yield return new KeyValuePair<string,SolidColorBrush>(f.Name,(SolidColorBrush)f.GetValue(this));
    }
    public SolidColorBrush Get(string token){return (SolidColorBrush)typeof(Palette).GetField(token).GetValue(this);}
    public void Set(string token,Color color){typeof(Palette).GetField(token).SetValue(this,Theme.Brush(color));}
    // Throws when a palette left a token empty.
    public Palette Checked(){
        foreach(var t in Tokens()) if(t.Value==null) throw new InvalidOperationException("Palette "+Name+" has no "+t.Key);
        return this;
    }
}

// Token names, for Ui.Paint and SetResourceReference.
static class Token {
    public const string Ground="Ground", Raised="Raised", Line="Line", Ink="Ink", InkSoft="InkSoft",
        InkFaint="InkFaint", Signal="Signal", OnSignal="OnSignal", Edge="Edge";
}

sealed class TextStyle {
    public readonly FontFamily Family;
    public readonly double Size;
    public readonly FontWeight Weight;
    public readonly bool Tabular;
    public TextStyle(FontFamily family,double size,FontWeight weight,bool tabular=false){Family=family;Size=size;Weight=weight;Tabular=tabular;}
    public T Apply<T>(T text) where T:System.Windows.Controls.Control{
        text.FontFamily=Family;text.FontSize=Size;text.FontWeight=Weight;
        if(Tabular)System.Windows.Documents.Typography.SetNumeralAlignment(text,FontNumeralAlignment.Tabular);
        return text;
    }
    public System.Windows.Controls.TextBlock Apply(System.Windows.Controls.TextBlock text){
        text.FontFamily=Family;text.FontSize=Size;text.FontWeight=Weight;
        if(Tabular)System.Windows.Documents.Typography.SetNumeralAlignment(text,FontNumeralAlignment.Tabular);
        return text;
    }
}

static class Theme {
    // Print at fixed contrast regardless of the display palette.
    public static readonly Brush PaperBackground=Brushes.White,PaperInk=Brushes.Black;
    public static readonly Thickness PaperPadding=new Thickness(72);
    public const double PaperText=16;
    // ---- look and palette
    // A: Checklist, amber signal (default). B: Margin note, warm paper and a teal pen.
    // C: Windows native, system fonts and the person's Windows accent colour.
    public static readonly string Look=ReadLook();
    public static Palette Current;

    // Which palette starts: "dark" or "light", from the Windows app theme setting.
    // The self-test forces each one with Use().
    public static Func<string> Startup=delegate{return AppsUseLightTheme()?"light":"dark";};

    // Look A ("Flight Deck"), from DESIGN.md section 3: token, dark, light.
    // Dark uses machined Cockpit Slate neutrals with Aviation Signal Amber;
    // Light uses architectural Instrument Chalk with Signal Vermilion-Amber.
    // Every text pair passes WCAG 4.5:1 in both palettes (pc/tests/test_tokens.py).
    static readonly string[,] LookA={
        {"Ground",   "#0D0F12", "#F5F5F0"},
        {"Raised",   "#16191F", "#FFFFFF"},
        {"Line",     "#262C35", "#DADAD0"},
        {"Edge",     "#646C78", "#84877F"},
        {"Ink",      "#F1F3F6", "#121417"},
        {"InkSoft",  "#9AA3B0", "#525962"},
        {"InkFaint", "#858F9D", "#606873"},
        {"Signal",   "#FF9F10", "#C2410C"},
        {"OnSignal", "#0D0F12", "#FFFFFF"},
    };
    // Look B overrides: warm paper and ink, the teal pen as the signal.
    static readonly string[,] LookB={
        {"Ground",   "#1A1712", "#F6F1E6"},
        {"Raised",   "#221E18", "#FFFCF5"},
        {"Line",     "#3A342B", "#E2D9C6"},
        {"Edge",     "#7A705E", "#8A7F6B"},
        {"Ink",      "#F1EADC", "#2A2318"},
        {"InkSoft",  "#B9AF9E", "#5F5646"},
        {"InkFaint", "#968C7B", "#716856"},
        {"Signal",   "#5EEAD4", "#0F766E"},
        {"OnSignal", "#1A1712", "#FFFFFF"},
    };
    // Look C overrides: Windows 11 neutrals. Signal here is the fallback when the
    // accent colour cannot be read; a real accent is made legible (Legible).
    static readonly string[,] LookC={
        {"Ground",   "#202020", "#F3F3F3"},
        {"Raised",   "#2B2B2B", "#FFFFFF"},
        {"Line",     "#3D3D3D", "#E0E0E0"},
        {"Edge",     "#7A7A7A", "#858585"},
        {"Ink",      "#FFFFFF", "#1A1A1A"},
        {"InkSoft",  "#C8C8C8", "#5C5C5C"},
        {"InkFaint", "#A0A0A0", "#6E6E6E"},
        {"Signal",   "#4CC2FF", "#005FB8"},
        {"OnSignal", "#000000", "#FFFFFF"},
    };
    // Every text colour and the background it is drawn on: at least 4.5 to 1 in
    // every palette and look. pc/tests/test_tokens.py and the --check self-test read this.
    public static readonly string[,] TextOn={
        {"Ink","Ground"},{"Ink","Raised"},{"InkSoft","Ground"},{"InkSoft","Raised"},
        {"InkFaint","Ground"},{"InkFaint","Raised"},{"Signal","Ground"},{"Signal","Raised"},
        {"OnSignal","Signal"},{"Ground","Ink"},{"Ink","Line"},{"InkSoft","Line"},
    };
    public const double MinContrast=4.5;
    // The edge of a field or menu against the page and its own fill: at least 3 to 1
    // (WCAG 1.4.11, non-text contrast). Line stays weak, for decoration only.
    public static readonly string[,] EdgeOn={{"Edge","Ground"},{"Edge","Raised"}};
    public const double MinEdgeContrast=3;

    static string ReadLook(){
        var v=(Environment.GetEnvironmentVariable("FREEFALL_PC_LOOK")??"").Trim().ToUpperInvariant();
        return v=="B" || v=="C"?v:"A";
    }
    static bool AppsUseLightTheme(){
        try{
            using(var key=Microsoft.Win32.Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")){
                var v=key==null?null:key.GetValue("AppsUseLightTheme");
                return !(v is int) || (int)v!=0;
            }
        }catch{return true;}
    }
    // Look C: the Windows accent colour (DWM AccentColor, 0xAABBGGRR), or null.
    static Color? WindowsAccent(){
        try{
            using(var key=Microsoft.Win32.Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\DWM")){
                var v=key==null?null:key.GetValue("AccentColor");
                if(!(v is int))return null;
                uint abgr=unchecked((uint)(int)v);
                return Color.FromRgb((byte)(abgr&0xFF),(byte)((abgr>>8)&0xFF),(byte)((abgr>>16)&0xFF));
            }
        }catch{return null;}
    }

    public static void Select(string name){
        bool dark=name!="light";
        var p=new Palette(dark?"dark":"light",dark);
        Fill(p,LookA);
        if(Look=="B")Fill(p,LookB);
        if(Look=="C"){
            Fill(p,LookC);
            var accent=WindowsAccent();
            if(accent.HasValue)p.Set(Token.Signal,Legible(accent.Value,p));
        }
        Current=p.Checked();
    }
    static void Fill(Palette p,string[,] table){
        for(int i=0;i<table.GetLength(0);i++)p.Set(table[i,0],(Color)ColorConverter.ConvertFromString(table[i,p.Dark?1:2]));
    }
    // Move a colour toward Ink until it reads on Ground and Raised, and OnSignal reads on it.
    static Color Legible(Color c,Palette p){
        for(int i=0;i<20;i++){
            if(Contrast(c,p.Ground.Color)>=MinContrast && Contrast(c,p.Raised.Color)>=MinContrast && Contrast(p.OnSignal.Color,c)>=MinContrast)return c;
            var to=p.Ink.Color;
            c=Color.FromRgb((byte)(c.R+(to.R-c.R)*.15),(byte)(c.G+(to.G-c.G)*.15),(byte)(c.B+(to.B-c.B)*.15));
        }
        return p.Ink.Color;
    }
    // WCAG 2 contrast ratio.
    public static double Contrast(Color a,Color b){
        double x=Luminance(a),y=Luminance(b);
        return (Math.Max(x,y)+.05)/(Math.Min(x,y)+.05);
    }
    static double Luminance(Color c){return .2126*Channel(c.R)+.7152*Channel(c.G)+.0722*Channel(c.B);}
    static double Channel(byte v){double s=v/255.0;return s<=.04045?s/12.92:Math.Pow((s+.055)/1.055,2.4);}

    public static SolidColorBrush Brush(Color c){var b=new SolidColorBrush(c);b.Freeze();return b;}

    // ---- type (DESIGN.md section 3): one family, Segoe UI Variable. Display for the
    // headings, Text for the rest (Segoe UI where Variable is missing). Say is what
    // Jump Master tells you, Body and Small what you act on, Figure for times, counts
    // and coordinates. No serif anywhere (the 17 December mock-up, DESIGN.md section 9).
    public static readonly FontFamily Sans=new FontFamily("Segoe UI Variable Text, Segoe UI");
    public static readonly FontFamily Display=new FontFamily("Segoe UI Variable Display, Segoe UI");
    public static readonly FontFamily Glyphs=new FontFamily("Segoe MDL2 Assets");
    public const double SizeHeading=34, SizeSayLarge=22, SizeLarge=17, SizeSay=16, SizeField=15, SizeBody=14, SizeFoot=13, SizeSmall=12,
        SizeGlyph=14, SizeGoGlyph=18, SizeTick=10;
    public static readonly TextStyle Heading=new TextStyle(Display,SizeHeading,FontWeights.SemiBold);
    public static readonly TextStyle SayLarge=new TextStyle(Display,SizeSayLarge,FontWeights.SemiBold);
    public static readonly TextStyle Say=new TextStyle(Sans,SizeSay,FontWeights.Normal);
    public static readonly TextStyle Large=new TextStyle(Sans,SizeLarge,FontWeights.Normal);
    public static readonly TextStyle Body=new TextStyle(Sans,SizeBody,FontWeights.Normal);
    public static readonly TextStyle BodyStrong=new TextStyle(Sans,SizeBody,FontWeights.SemiBold);
    public static readonly TextStyle Small=new TextStyle(Sans,SizeSmall,FontWeights.Normal);
    public static readonly TextStyle ActivityLabel=new TextStyle(Sans,SizeFoot,FontWeights.SemiBold);
    public static readonly TextStyle Pill=new TextStyle(Sans,SizeSmall,FontWeights.Medium);   // the pointer's label
    public static readonly TextStyle Figure=new TextStyle(Sans,SizeBody,FontWeights.Normal,true);
    public static readonly TextStyle StepNumber=new TextStyle(Sans,SizeSmall,FontWeights.SemiBold,true);

    // ---- spacing scale, shape, motion
    public const double S1=4, S2=8, S3=12, S4=16, S6=24, S8=32;
    // RadiusSurface also rounds the large buttons and the task field. RadiusPill: the pill
    // (the companion while Live or Drive works) is a capsule, half its height; its buttons too.
    public static readonly CornerRadius RadiusControl=new CornerRadius(6), RadiusSurface=new CornerRadius(10),
        RadiusPill=new CornerRadius(24), RadiusPillButton=new CornerRadius(16);
    // A tick box is 16 across, so the control radius would round it into a circle, which reads as a choice of one.
    public static readonly CornerRadius RadiusCheck=new CornerRadius(4);
    public static readonly Thickness Hairline=new Thickness(1), NoBorder=new Thickness(0), Rule=new Thickness(0,0,0,1),
        FocusLine=new Thickness(2), FocusGap=new Thickness(-3);
    // Motion is for a change of state or place only, never decoration, and none when Windows
    // animations are off: Motion cross-fades words, Slide moves and resizes the pill (ease-out,
    // no bounce). PillLinger: how long the pill shows a result before the idle bar returns.
    public static readonly TimeSpan Motion=TimeSpan.FromMilliseconds(120), Slide=TimeSpan.FromMilliseconds(200),
        PillLinger=TimeSpan.FromSeconds(3);
    // The Live level meter redraws this often (about 15 times a second); a step or pointer
    // move this recent makes the Live state "Working".
    public static readonly TimeSpan MeterTick=TimeSpan.FromMilliseconds(66), WorkingFor=TimeSpan.FromSeconds(2);
    // Guide marks without `keep` stay this long; overlays follow their app this often.
    public static readonly TimeSpan MarkLinger=TimeSpan.FromSeconds(20), MarkTrack=TimeSpan.FromMilliseconds(50),
        SecureWait=TimeSpan.FromSeconds(2),   // the longest a password field read may take before marks hide
        ForegroundSwitch=TimeSpan.FromMilliseconds(500);   // no foreground window for longer: app overlays hide

    // ---- named layout values, all from the scale
    public static readonly Thickness
        WindowPad=new Thickness(S8,S6,S8,S6),
        ButtonPad=new Thickness(S4,S1,S4,S1), GlyphPad=new Thickness(S2,S1,S2,S1),
        FieldPad=new Thickness(S2,S1,S2,S1), MenuPad=new Thickness(S1), MenuItemPad=new Thickness(S3,S2,S3,S2),
        SurfacePad=new Thickness(S3,S2,S3,S2), TipPad=new Thickness(S2,S1,S2,S1),
        RowPad=new Thickness(0,S3/2,0,S3/2), LinePad=new Thickness(0,S1,0,S1), FieldRowPad=new Thickness(0,0,0,S4), RuleAbove=new Thickness(0,1,0,0), RowLabelNudge=new Thickness(0,S1/2,S3,0), TranscriptGap=new Thickness(0,0,0,S2), FigureGap=new Thickness(S3,S1/2,0,0),
        LabelGap=new Thickness(0,0,0,S2), NoteGap=new Thickness(0,S2,0,0),
        After=new Thickness(0,0,S2,0), Before=new Thickness(S2,0,0,0), Between=new Thickness(S2,0,S2,0), CaretNudge=new Thickness(S1/2,0,0,0),
        Above=new Thickness(0,S4,0,0), Below=new Thickness(0,0,0,S4), BelowLarge=new Thickness(0,0,0,S6),
        SectionGap=new Thickness(0,S4,0,S2), SectionFirst=new Thickness(0,0,0,S2), ActionsRow=new Thickness(0,S6,0,S2),
        CheckGap=new Thickness(S2,0,0,0), ScrollThumb=new Thickness(S1/2,S1/2,S1/2,S1/2),
        // A text-only button whose words line up with the edge of the column it sits in
        // (Clear activity, Save report, the Workspace's note list): no side padding.
        LinkPad=new Thickness(0,S1,0,S1),
        // Architectural chrome dividers (Flight Deck): top header, Settings & Approval footers, Companion telemetry strip.
        HeaderPad=new Thickness(0,0,0,S3),
        SettingsHeadPad=new Thickness(0,0,0,S3), SettingsFootPad=new Thickness(0,S3,0,0),
        CompanionFootPad=new Thickness(0,S2,0,0), ApprovalFootPad=new Thickness(0,S4,0,0),
        // The home screen: heading, Start Live, the task field, Try, the footer.
        HeadingGap=new Thickness(0,S6,0,0), PageGap=new Thickness(0,S4,0,0), StartGap=new Thickness(0,S6,0,0), LiveStartGap=new Thickness(0,S4,0,0),
        FieldGap=new Thickness(0,S6,0,0), FieldInset=new Thickness(S4,0,S2,0), TryGap=new Thickness(0,S6,0,0),
        TryLabelGap=new Thickness(0,0,0,S1/2), TryPad=new Thickness(0,S1,0,S1), SaidGap=new Thickness(0,S6-S1,0,0),
        FeedGap=new Thickness(0,S4,0,0), FootGap=new Thickness(0,S4,0,0), FootPad=new Thickness(0,S2,0,0),
        Beside=new Thickness(S1,0,S1,0), BeforeWide=new Thickness(S4,0,0,0), GlyphGap=new Thickness(0,0,S3,0),
        LargePad=new Thickness(S4+S1,0,S6,0), LargeTextPad=new Thickness(S6,0,S6,0),
        MeterGap=new Thickness(0,0,S4,0), MeterBarGap=new Thickness(0,0,S1,0),
        // The pill, and room around the companion for its one shadow (also the pill's gap to the taskbar).
        WorkPad=new Thickness(S4,0,S2,0), WorkGap=new Thickness(0,0,S3,0), ShadowRoom=new Thickness(S4),
        // The pointer's label: beside and below the ring.
        PillPad=new Thickness(S2,S1,S2,S1), PillAt=new Thickness(S1,S4,0,0),
        // Settings: the gap above a section heading. The row above it ends with FieldRowPad's
        // 16, or with a check box row's 6 and CheckTail's 10, so every gap is 32.
        SectionTail=new Thickness(0,0,0,S4-S3/2);
    // The tool windows: 12 above a field, or a button, that follows other text (DESIGN.md: 12 between rows).
    public static readonly Thickness RowGap=new Thickness(0,S3,0,0);
    public const double ControlHeight=36, PromptHeight=72, AreaHeight=72, MenuMax=270, CheckSize=16, ScrollWidth=S2,
        DotSize=8, RowLabelWidth=100, FeedMinHeight=148, PageWidth=630, CompanionWidth=480, ReplyMax=104, DraftMax=104, TaskMax=96,
        SettingsNavWidth=208, DialogWidth=460, MarkRing=28, MarkStroke=1.5, MarkLabelMax=220, MarkWidth=340, MarkHeight=96,
        ReviewWidth=398, ReviewMax=210,
        StepBadge=20, MarkEdge=1, MarkOutset=4, MarkPad=32, CardWidth=320, CardMaxHeight=280, PracticeWidth=560, PracticeHeight=320,
        // The home screen and the Live meter.
        HeadingLine=39, LargeHeight=54, FieldHeight=48, SendSize=32, TranscriptMax=48, ActivityLine=20, ReplyLine=23, FootHeight=28,
        VoiceToggleWidth=108,
        MeterHeight=34, BarMeterHeight=26, MeterBar=5, MeterMin=6, CompanionBarHeight=58,
        // The pill: a capsule 48 high, as wide as its words need between 240 and 420, its buttons 32 high.
        PillHeight=48, PillMinWidth=240, PillMaxWidth=420, PillButton=S8,
        // Desks (features/Desks.cs): the window, a desk's tile (three fit the window) with its
        // live picture (a desk's page is 1280 x 800, so 272 x 170), and the window that shows
        // one desk at full size.
        DeskWidth=960, DeskHeight=760, DeskTileWidth=288, DeskPictureWidth=272, DeskPictureHeight=170, TakeoverWidth=1344, TakeoverHeight=960,
        ShadowBlur=14, ShadowDepth=3, ShadowOpacity=.22;

    // Every token as an application resource: brushes by token name, every
    // public double, Thickness and CornerRadius by field name, fonts as FontSans,
    // FontDisplay and FontGlyphs. Call again after Select (Use does both).
    public static void Install(ResourceDictionary r){
        if(Current==null)Select(Startup());
        foreach(var t in Current.Tokens())r[t.Key]=t.Value;
        foreach(var f in typeof(Theme).GetFields(BindingFlags.Public|BindingFlags.Static)){
            if(f.FieldType==typeof(double) || f.FieldType==typeof(CornerRadius) || f.FieldType==typeof(Thickness))r[f.Name]=f.GetValue(null);
        }
        r["FontSans"]=Sans;r["FontDisplay"]=Display;r["FontGlyphs"]=Glyphs;
    }
    // The one shadow in the app: under the companion bar (DESIGN.md section 9).
    public static System.Windows.Media.Effects.DropShadowEffect BarShadow(){
        return new System.Windows.Media.Effects.DropShadowEffect{Color=Colors.Black,BlurRadius=ShadowBlur,ShadowDepth=ShadowDepth,Direction=270,Opacity=ShadowOpacity};
    }
    // Switch palette ("dark" or "light") in every open window.
    public static void Use(string name){
        Select(name);
        Install(Application.Current.Resources);
    }
}
