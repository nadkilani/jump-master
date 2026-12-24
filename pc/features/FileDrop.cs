using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Threading;

// Drop a file on the window: a list of what it can become. A click is the same as typing the words and choosing the
// file, so the feature the words belong to does the rest (Slides.cs, FileTable.cs, FileDates.cs, Form.cs, CheckFile.cs).
// Nothing is read or sent before the click. The offers are in DropRules.cs.
partial class Desktop {
    Window dropWindow;
    Border dropVeil;
    string givenFile;             // only while the clicked words are taken: the file that needs no choosing
    DispatcherTimer dropGone;

    void Init_FileDrop(){
        AppClosing+=delegate{if(dropWindow!=null)dropWindow.Close();};
        var root=(Grid)win.Content;
        var words=new StackPanel{HorizontalAlignment=HorizontalAlignment.Center,VerticalAlignment=VerticalAlignment.Center};
        words.Children.Add(Ui.Text("Drop it here",Theme.SayLarge,Token.Ink));
        words.Children.Add(Ui.Note("A PDF, a Word file or a picture"));
        dropVeil=new Border{Child=words,Visibility=Visibility.Collapsed,IsHitTestVisible=false};
        Ui.Paint(dropVeil,Border.BackgroundProperty,Token.Ground);
        Grid.SetRowSpan(dropVeil,2);root.Children.Add(dropVeil);
        // Leaving one control for another is a "leave" too, so the veil goes when no word of a drag came for a while.
        dropGone=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(400)};
        dropGone.Tick+=delegate{dropGone.Stop();dropVeil.Visibility=Visibility.Collapsed;};
        win.AllowDrop=true;
        DragEventHandler over=(s,e)=>{
            if(!e.Data.GetDataPresent(DataFormats.FileDrop))return;   // words go into the task field as before
            e.Effects=DragDropEffects.Copy;e.Handled=true;   // also when nothing can be dropped now: the drop then says why
            if(DropRefused()!=null)return;
            dropVeil.Visibility=Visibility.Visible;dropGone.Stop();dropGone.Start();
        };
        win.PreviewDragEnter+=over;win.PreviewDragOver+=over;
        win.PreviewDrop+=(s,e)=>{
            if(!e.Data.GetDataPresent(DataFormats.FileDrop))return;
            e.Effects=DragDropEffects.Copy;e.Handled=true;dropGone.Stop();   // never a move, which would take the file awaydropVeil.Visibility=Visibility.Collapsed;
            string[] files=null;
            try{files=e.Data.GetData(DataFormats.FileDrop) as string[];}catch(Exception x){if(!(x is System.Runtime.InteropServices.COMException || x is IOException || x is OutOfMemoryException))throw;}
            // The app the file came from waits until this returns.
            win.Dispatcher.BeginInvoke(new Action(()=>DropShow(files)));
        };
    }
    // Why nothing can be dropped now, or null.
    string DropRefused(){
        return Prefs.IsVisible?"Settings is open. Close it, then drop the file again.":
            walkGoal!=null?"A walkthrough is under way. End it, then drop the file again.":
            Busy || paused || live || livePending || reviewing || recording || speechPending || speech!=null?"Something is still under way. Finish or stop it, then drop the file again.":
            Demo || cfg.Vendor==7?"Working with a file needs a model. Choose one in Settings, then drop it again.":null;
    }
    // Whether these words ask for something of a file, so that they go first in the list.
    bool DropWords(string words){
        int index=Scope.SelectedIndex;string app=index<0?null:ScreenAt(index)?"":VideoApp();
        var slides=SlideRules.Match(words,app);
        return slides==SlideAsk.File || slides==SlideAsk.Paper || FileTableRules.Match(words,!String.IsNullOrEmpty(app)) || DateRules.FromFile(words) || CheckRules.Fit(words,app)==TableFit.Yes || FormRules.Fit(words,app)==TableFit.Yes;
    }
    void DropShow(string[] files){
        string problem=DropRefused()??DropRules.Problem(files)??CheckProblem(files[0]);
        if(problem!=null){Add("Issue",problem);if(Prefs.IsVisible)MessageBox.Show(win,problem,"Jump Master");return;}
        if(dropWindow!=null)dropWindow.Close();
        string file=files[0],name=Path.GetFileName(file),draft=Prompt.Text.Trim();
        int index=Scope.SelectedIndex,named=cfg.Vendor;string at=AddressFor(named);
        var view=dropWindow=new Window{Title=name,Width=Theme.PracticeWidth,SizeToContent=SizeToContent.Height,ResizeMode=ResizeMode.NoResize,
            WindowStartupLocation=win.IsVisible?WindowStartupLocation.CenterOwner:WindowStartupLocation.CenterScreen,UseLayoutRounding=true};
        if(win.IsVisible)view.Owner=win;
        DeskStyle(view);
        view.PreviewKeyDown+=(s,e)=>{if(e.Key==System.Windows.Input.Key.Escape){e.Handled=true;view.Close();}};
        view.Closed+=delegate{if(dropWindow==view)dropWindow=null;};
        var pane=new StackPanel{Margin=Theme.WindowPad};
        var title=Ui.Text(name,Theme.SayLarge,Token.Ink);title.TextTrimming=TextTrimming.CharacterEllipsis;title.TextWrapping=TextWrapping.NoWrap;title.ToolTip=name;pane.Children.Add(title);
        pane.Children.Add(DeskGap(Ui.Note("What should it become? Once you choose, "+Names[named]+" gets its first pages or its words."),Theme.NoteGap));
        var list=new StackPanel{Margin=Theme.Above};pane.Children.Add(list);
        foreach(var o in DropRules.Offers(name,DropWords(draft)?draft:"",index>=0 && !ScreenAt(index))){
            string words=o.Words;
            var choose=Ui.Plain(o.Label,o.Label,delegate{
                view.Close();
                // The file goes to the service this window names, or nowhere.
                if(cfg.Vendor!=named || AddressFor(named)!=at)Add("Issue","You chose another model service since. Drop the file again.");
                else DropGive(file,words);
            });
            choose.ToolTip="Same as typing: "+words;choose.Content=new TextBlock{Text=o.Label,TextWrapping=TextWrapping.Wrap};
            choose.HorizontalAlignment=HorizontalAlignment.Left;choose.FontSize=Theme.SizeField;choose.Padding=Theme.TryPad;
            list.Children.Add(choose);
        }
        view.Content=pane;view.Show();
        ((Button)list.Children[0]).Focus();
    }
    // As if the words were typed and the file was chosen. What stood in the task field comes back.
    void DropGive(string file,string words){
        string problem=DropRefused(),draft=Prompt.Text;
        if(problem!=null){Add("Issue",problem);return;}
        Restore();if(!Home.IsVisible)ReturnHome();
        Prompt.Text=words;givenFile=file;
        try{var t=Run();}   // the file is asked for before its first wait
        finally{givenFile=null;}
        if((Prompt.Text=="" || Prompt.Text==words) && draft.Trim()!=words)Prompt.Text=draft;   // also when the wish was refused
    }

    // ---- self-test: no drag, no model, no dialog
    async Task Check_FileDrop(){
        int vendor=cfg.Vendor,scope=Scope.SelectedIndex;string palette=Theme.Current.Name,key=cfg.Keys[1];
        string folder=Path.Combine(Path.GetTempPath(),"jm-drop-"+Guid.NewGuid().ToString("N")),file=Path.Combine(folder,"syllabus.pdf");
        bool picked=false;
        checkPick=delegate{picked=true;return null;};
        try{
            Restore();Back();Directory.CreateDirectory(folder);File.WriteAllText(file,"x");
            Scope.SelectedIndex=-1;cfg.Vendor=7;
            DropShow(new[]{file});
            if(dropWindow!=null || !lastError.Contains("needs a model"))throw new Exception("A dropped file without a model: "+lastError);
            cfg.Vendor=1;cfg.Keys[1]="sk-test";
            DropShow(new[]{file,file});
            if(dropWindow!=null || !lastError.Contains("one file"))throw new Exception("Two dropped files: "+lastError);
            if(!win.AllowDrop || dropVeil.IsVisible)throw new Exception("The window takes no file, or is covered");
            foreach(string p in new[]{"dark","light"}){
                Theme.Use(p);dropVeil.Visibility=Visibility.Visible;await Settle();Snapshot(Theme.Look+"-"+p+"-drop-here");dropVeil.Visibility=Visibility.Collapsed;
                DropShow(new[]{file});await Settle();Snapshot(Theme.Look+"-"+p+"-dropped",dropWindow);
            }
            var offers=FindAll<Button>(dropWindow).Where(b=>b.IsVisible && ((b.ToolTip as string)??"").StartsWith("Same as")).Reverse().ToList();   // it finds the last first
            if(offers.Count!=5 || ((TextBlock)offers[0].Content).Text!="Add its dates to my calendar")throw new Exception("What a syllabus can become: "+String.Join(" | ",offers.Select(o=>((TextBlock)o.Content).Text)));
            // A click is the words and the file, without a dialog, and the words that stood there come back.
            Dictionary<string,object> asked=null;
            ownCheck=async delegate(Dictionary<string,object> fields,Action<Dictionary<string,object>> heard){asked=fields;await Settle();};
            Prompt.Text="my own words";
            offers[0].RaiseEvent(new RoutedEventArgs(ButtonBase.ClickEvent));
            await Settle();await Settle();
            var wish=asked==null || !asked.ContainsKey("file_dates")?null:(Dictionary<string,object>)asked["file_dates"];
            if(wish==null || (string)wish["file"]!=file || picked || dropWindow!=null || givenFile!=null || Prompt.Text!="my own words")throw new Exception("A click on an offer: "+lastError+" "+Prompt.Text);
            DatesClose();
            // After another service was chosen the window names the wrong one: nothing goes out.
            asked=null;DropShow(new[]{file});await Settle();
            cfg.Vendor=2;string second=cfg.Keys[2];cfg.Keys[2]="sk-test";
            try{FindAll<Button>(dropWindow).First(b=>b.IsVisible && ((b.ToolTip as string)??"").StartsWith("Same as")).RaiseEvent(new RoutedEventArgs(ButtonBase.ClickEvent));await Settle();}
            finally{cfg.Vendor=1;cfg.Keys[2]=second;}
            if(asked!=null || dropWindow!=null || !lastError.Contains("another model service"))throw new Exception("A dropped file went to a service its window did not name: "+lastError);
            // Words that no feature takes never become a task, and the own words are back.
            Prompt.Text="my own words";asked=null;
            DropGive(file,"tidy up this page");
            await Settle();
            if(asked!=null || Busy || !lastError.Contains("Drop the file again") || Prompt.Text!="my own words")throw new Exception("A dropped file with words of a task: "+lastError+" "+Prompt.Text);
            walkGoal="x";string held=DropRefused();walkGoal=null;
            if(held==null || !held.Contains("walkthrough"))throw new Exception("A file dropped into a walkthrough: "+held);
            // Words that ask for something of a file go first.
            Prompt.Text="make slides from this PDF for parents";
            DropShow(new[]{file});await Settle();
            offers=FindAll<Button>(dropWindow).Where(b=>b.IsVisible && ((b.ToolTip as string)??"").StartsWith("Same as")).Reverse().ToList();
            if(offers.Count!=6 || !((TextBlock)offers[0].Content).Text.Contains("for parents"))throw new Exception("The typed words are not the first offer: "+((TextBlock)offers[0].Content).Text);
        }finally{
            checkPick=null;ownCheck=null;givenFile=null;if(dropWindow!=null)dropWindow.Close();DatesClose();dropVeil.Visibility=Visibility.Collapsed;
            cfg.Vendor=vendor;cfg.Keys[1]=key;Theme.Use(palette);Scope.SelectedIndex=scope;Prompt.Clear();Back();
            if(Directory.Exists(folder))Directory.Delete(folder,true);
        }
    }
}
