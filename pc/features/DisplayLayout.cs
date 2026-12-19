using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text;

// Displays for the app list and the companion (#23). Pure arithmetic and
// text: no WPF and no Win32 here, so pc/tests/test_display_layout.py compiles
// this file on Linux and checks it with a negative-origin display at 150%
// beside a 100% primary, an unplugged display and titles that try to look
// like list separators. Rectangles are x, y, width, height.
sealed class ScreenArea {
    public readonly double X, Y, W, H;
    public ScreenArea(double x,double y,double w,double h){X=x;Y=y;W=w;H=h;}
    public double Right{get{return X+W;}}
    public double Bottom{get{return Y+H;}}
    public bool Valid{get{return Finite(X) && Finite(Y) && Finite(W) && Finite(H) && W>0 && H>0;}}
    public static bool Finite(double v){return !Double.IsNaN(v) && !Double.IsInfinity(v);}
    public bool Contains(double x,double y){return Valid && x>=X && x<=Right && y>=Y && y<=Bottom;}
    public double Overlap(ScreenArea o){
        if(o==null || !Valid || !o.Valid)return 0;
        double w=Math.Min(Right,o.Right)-Math.Max(X,o.X), h=Math.Min(Bottom,o.Bottom)-Math.Max(Y,o.Y);
        return w>0 && h>0?w*h:0;
    }
    public override string ToString(){
        return String.Format(CultureInfo.InvariantCulture,"{0:0.##} {1:0.##} {2:0.##} {3:0.##}",X,Y,W,H);
    }
}

static class DisplayLayout {
    public const int TitleMax=48;
    public const double DockGap=6;

    // Display numbers as the native client gives them: the primary display is
    // 1, the others follow from left to right, then top to bottom. Returns the
    // display number of each entry, in the order given (0 for an invalid one).
    public static int[] Numbers(ScreenArea[] bounds,int primary){
        var n=new int[bounds==null?0:bounds.Length];
        if(n.Length==0)return n;
        var order=Enumerable.Range(0,n.Length).Where(i=>bounds[i]!=null && bounds[i].Valid)
            .OrderBy(i=>i==primary?0:1).ThenBy(i=>bounds[i].X).ThenBy(i=>bounds[i].Y).ToList();
        for(int k=0;k<order.Count;k++)n[order[k]]=k+1;
        return n;
    }

    // The display holding most of a window (its index), or -1 when none does.
    // A tie keeps the primary display, then the lower index.
    public static int Holding(ScreenArea[] bounds,int primary,ScreenArea window){
        if(bounds==null || window==null || !window.Valid)return -1;
        int best=-1;double most=0;
        for(int i=0;i<bounds.Length;i++){
            double a=bounds[i]==null?0:bounds[i].Overlap(window);
            if(a>most || (a>0 && a==most && i==primary && best!=primary)){best=i;most=a;}
        }
        return best;
    }

    // Which display the companion docks on: the one the person chose if it is
    // still connected, else the one holding the shared app, else the primary.
    public static int DockScreen(string[] names,string chosen,int target,int primary){
        int count=names==null?0:names.Length;
        if(!String.IsNullOrEmpty(chosen))
            for(int i=0;i<count;i++)if(names[i]==chosen)return i;
        if(target>=0 && target<count)return target;
        return primary>=0 && primary<count?primary:0;
    }

    // Left, middle or right third (0, 1, 2) of a work area, from where the
    // companion's centre was dropped.
    public static int Third(ScreenArea work,double centerX){
        if(work==null || !work.Valid || !ScreenArea.Finite(centerX))return 1;
        return Math.Max(0,Math.Min(2,(int)Math.Floor((centerX-work.X)/work.W*3)));
    }

    // Where a companion of this width goes: the top-left, top-centre or
    // top-right of the work area (device independent pixels), kept inside it.
    public static ScreenArea Dock(ScreenArea work,double width,double height,int third){
        if(work==null || !work.Valid || !(width>0) || !(height>0))return null;
        third=Math.Max(0,Math.Min(2,third));
        double w=Math.Min(width,work.W);
        double x=work.X+(work.W-w)*third/2;
        return new ScreenArea(x,work.Y+DockGap,w,height);
    }

    // While Live or Drive acts, the companion is the pill: centred at the bottom
    // of the work area (above the taskbar), or at the top when a planned click or
    // typing target is under its bottom place. Width and height are its window's;
    // the visible gap to the edge is the window's own transparent shadow room.
    public static ScreenArea Pill(ScreenArea work,double width,double height,bool top){
        if(work==null || !work.Valid || !(width>0) || !(height>0))return null;
        double w=Math.Min(width,work.W), h=Math.Min(height,work.H);
        return new ScreenArea(work.X+(work.W-w)/2,top?work.Y:work.Bottom-h,w,h);
    }
    // The pill's width: what its content needs, kept between the narrowest and widest pill.
    public static double Fit(double need,double min,double max){
        if(!ScreenArea.Finite(need) || need<min)return min;
        return need>max?max:need;
    }
    // The part of a window the pill and its shadow take: the pill is centred in a
    // wider, transparent window, so only the middle `inner` of `outer` is hit.
    public static ScreenArea Middle(ScreenArea window,double outer,double inner){
        if(window==null || !window.Valid || !(outer>0) || !(inner>0))return window;
        double w=window.W*Math.Min(1,inner/outer);
        return new ScreenArea(window.X+(window.W-w)/2,window.Y,w,window.H);
    }
    // Progress along a move, 0 to 1 for time 0 to 1: fast at the start, slowing to
    // the end, never past it (ease-out cubic, no bounce, no overshoot).
    public static double Ease(double t){
        if(!ScreenArea.Finite(t) || t<=0)return 0;
        if(t>=1)return 1;
        return 1-Math.Pow(1-t,3);
    }

    // While Live or Drive acts, the companion keeps out of the way: the
    // bottom-right corner of the work area (above the taskbar), clear of the
    // title bars, tab strips and address bars at the top of the screen.
    public static ScreenArea Corner(ScreenArea work,double width,double height){
        if(work==null || !work.Valid || !(width>0) || !(height>0))return null;
        double w=Math.Min(width,work.W), h=Math.Min(height,work.H);
        return new ScreenArea(Math.Max(work.X,work.Right-w-DockGap),Math.Max(work.Y,work.Bottom-h-DockGap),w,h);
    }

    // Screen pixels as this process sees them to device independent pixels:
    // the app is system DPI aware, so one scale holds for every display.
    public static ScreenArea ToDip(ScreenArea px,double systemScale){
        if(px==null || !px.Valid || !ScreenArea.Finite(systemScale) || systemScale<0.5 || systemScale>5)return null;
        return new ScreenArea(px.X/systemScale,px.Y/systemScale,px.W/systemScale,px.H/systemScale);
    }

    // A window title for the app list, display only: control and format
    // characters and the list's own separator removed, spaces collapsed, at
    // most TitleMax characters. Never sent to the worker, the model or a log.
    public static string Title(string raw){
        if(String.IsNullOrEmpty(raw))return "";
        var sb=new StringBuilder();
        bool space=false;
        foreach(char c in raw){
            var cat=Char.GetUnicodeCategory(c);
            bool drop=Char.IsControl(c) || cat==UnicodeCategory.Format || cat==UnicodeCategory.LineSeparator ||
                cat==UnicodeCategory.ParagraphSeparator || cat==UnicodeCategory.Surrogate || cat==UnicodeCategory.PrivateUse;
            if(drop || Char.IsWhiteSpace(c) || c=='\u00B7' || c=='\u2022' || c=='\u2219' || c=='\u22C5'){
                space=sb.Length>0;
                continue;
            }
            if(space){sb.Append(' ');space=false;}
            sb.Append(c);
        }
        string t=sb.ToString();
        if(t.Length>TitleMax)t=t.Substring(0,TitleMax-1).TrimEnd()+"\u2026";
        return t;
    }

    // The words after an app in the list: its title and, with more than one
    // display, which one it is on ("display 2").
    public static string Tag(string title,int display,int displays){
        string t=Title(title);
        string d=displays>1 && display>0?"display "+display:"";
        if(t=="")return d==""?null:d;
        return d==""?t:t+" \u00B7 "+d;
    }
}
