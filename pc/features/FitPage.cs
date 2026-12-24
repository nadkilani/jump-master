using System;
using System.Windows;
using System.Windows.Interop;

// A window that lists things opens as high as what it says, up to the usual page, so its buttons stand under the last
// row and not at the foot of an empty page. After that it is the person's to resize.
partial class Desktop {
    const string FitKey="FittedHeight";
    static void FitPage(Window view){
        FitHeight(view,Theme.PracticeHeight);
        EventHandler shown=null;
        shown=delegate{view.ContentRendered-=shown;FitDone(view);};
        view.ContentRendered+=shown;
    }
    // More came in while it was open: it grows for that, never shrinks, and keeps a size the person gave it.
    static void FitMore(Window view){
        if(view==null || !view.IsLoaded || view.WindowState!=WindowState.Normal || !view.Resources.Contains(FitKey))return;
        double was=view.ActualHeight;
        if(Math.Abs(was-(double)view.Resources[FitKey])>1)return;
        FitHeight(view,was);
        view.UpdateLayout();
        FitDone(view);
        var room=FitRoom(view);
        if(view.Top+view.ActualHeight>room.Bottom)view.Top=Math.Max(room.Top,room.Bottom-view.ActualHeight);
    }
    // The free area of the display the window is on, in the window's own units.
    static Rect FitRoom(Window view){
        var at=PresentationSource.FromVisual(view) as HwndSource;
        if(at==null || at.CompositionTarget==null)return SystemParameters.WorkArea;
        var area=System.Windows.Forms.Screen.FromHandle(at.Handle).WorkingArea;
        var units=at.CompositionTarget.TransformFromDevice;
        return new Rect(units.Transform(new Point(area.Left,area.Top)),units.Transform(new Point(area.Right,area.Bottom)));
    }
    static void FitHeight(Window view,double least){
        double most=Math.Min(Theme.PageWidth,FitRoom(view).Height);
        view.MinHeight=Math.Min(least,most);view.MaxHeight=most;
        view.SizeToContent=SizeToContent.Height;
    }
    static void FitDone(Window view){
        view.SizeToContent=SizeToContent.Manual;
        view.MaxHeight=Double.PositiveInfinity;view.MinHeight=Theme.PracticeHeight;
        view.Resources[FitKey]=view.ActualHeight;
    }
}
